"""Audit D-1, slice 1: the vault survives a power cut at every step of provisioning and of every key slot change.

A power cut is modelled honestly: the flow runs in a forked child that dies with os._exit right after step k, so no
except or finally block runs. What survives is what survives on a device: the files on disk, the LUKS header and the
sticks (the fake's snapshot). RAM, the open volume, the mounts and /run do not. The parent then "boots" and asks the
next operation to work, or to stop with a clear fault message.

Steps counted: every command the runner executes, plus every durable write the flow makes (the key book, the saved
settings, the intent record and its removal, the recovery-shown marker and its removal)."""
import io
import os
import pickle
import shutil
import traceback

import pytest

from okae_vault import cli, ops
from okae_vault import commands as C
from okae_vault import config as CONF
from okae_vault import keys as K
from okae_vault import slots as S
from okae_vault.config import VaultConfig
from tests.vault_fakes import FakeSystem

STICK, STICK2 = "/dev/sda1", "/dev/sdb1"
P1, P2, P3 = "first long passphrase", "second long passphrase", "third long passphrase"

# durable writes that count as a step; a name missing from a module (older code) is simply not counted
DURABLE = ((S, "save_book"), (CONF, "save_conf"), (ops, "_write_intent"), (ops, "_clear_intent"),
           (ops, "mark_recovery_shown"), (ops, "_clear_recovery_shown"))


def _volume_mounted(p):
    """ensure-ready asks whether the volume is mounted; the fake mounts nothing, so say yes for the volume only
    (bind targets must still read as not mounted, or provisioning would skip sealing them)."""
    return str(p).endswith("/srv")


def _cfg(tmp_path):
    return VaultConfig(container=str(tmp_path / "var" / "vault.img"), mountpoint=str(tmp_path / "srv"),
                       state_dir=str(tmp_path / "state"), book_path=str(tmp_path / "etc" / "vault.json"),
                       run_dir=str(tmp_path / "run"), repo_dir=str(tmp_path / "repo"), size_mib=8,
                       etc_dir=str(tmp_path / "etc"), env_file=str(tmp_path / "etc" / "vault.env"),
                       flag_file=str(tmp_path / "encrypt.flag"))


@pytest.fixture(autouse=True)
def _unseal_tmp(tmp_path):
    yield
    for root, dirs, _files in os.walk(tmp_path):                  # sealed mount points are mode 000; let pytest clean up
        for d in dirs:
            try:
                os.chmod(os.path.join(root, d), 0o700)
            except OSError:
                pass


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("OKAE_VAULT_CONF", str(tmp_path / "etc" / "vault.conf"))
    monkeypatch.setattr(os.path, "ismount", _volume_mounted)       # the tutor's "is the volume mounted" check
    cfg = _cfg(tmp_path)
    fs = FakeSystem(tmp_path)
    fs.sticks[STICK] = {}
    yield cfg, fs, C.Runner(exec_fn=fs)
    for root, dirs, _files in os.walk(tmp_path):
        for d in dirs:
            try:
                os.chmod(os.path.join(root, d), 0o700)
            except OSError:
                pass


def _run_cut(cfg, fs, op, cut_after, tmp_path):
    """Fork; in the child run op and die right after step `cut_after` (None: run to the end and report the steps).
    Returns (step names, child error text). The fake is rebooted into what survived."""
    out = str(tmp_path / f"cut-{cut_after}.pkl")
    pid = os.fork()
    if pid == 0:                                                   # child: never returns
        names, err = [], ""
        try:
            def tick(name):
                names.append(name)
                if cut_after is not None and len(names) == cut_after:
                    with open(out, "wb") as fh:
                        pickle.dump((names, "", fs.snapshot()), fh)
                    os._exit(0)

            def wrap_exec(argv, pass_fds):
                res = fs(argv, pass_fds)
                if res.returncode == 0:
                    tick(" ".join(argv[:2]))
                return res

            for mod, attr in DURABLE:
                fn = getattr(mod, attr, None)
                if fn is not None:
                    def w(*a, _fn=fn, _n=attr, **k):
                        r = _fn(*a, **k)
                        tick(_n)
                        return r
                    setattr(mod, attr, w)
            op(cfg, C.Runner(exec_fn=wrap_exec))
        except BaseException:  # noqa: BLE001
            err = traceback.format_exc()
        with open(out, "wb") as fh:
            pickle.dump((names, err, fs.snapshot()), fh)
        os._exit(0)
    os.waitpid(pid, 0)
    with open(out, "rb") as fh:
        names, err, snap = pickle.load(fh)
    fs.reboot_into(snap)
    shutil.rmtree(cfg.run_dir, ignore_errors=True)                 # tmpfs is gone
    return names, err


def _ensure_ready(cfg, run, capsys):
    code = cli.main(["ensure-ready"], cfg=cfg, runner=run)
    return code, capsys.readouterr().err


def _unlocks(cfg, fs, run, text):
    ops.close_all(cfg, run)
    try:
        return ops.unlock_with_secret(cfg, run, text)
    finally:
        ops.close_all(cfg, run)


def _base_state(tmp_path, with_passphrase=True, second_stick=False):
    """A provisioned box, recovery key acknowledged, optionally a passphrase and a second stick. Returns the pieces
    and the keys a person holds."""
    cfg = _cfg(tmp_path)
    fs = FakeSystem(tmp_path)
    fs.sticks[STICK] = {}
    run = C.Runner(exec_fn=fs)
    rec = K.format_recovery_key(ops.provision(cfg, run, STICK))
    ops.mark_recovery_shown(cfg)
    if with_passphrase:
        ops.set_passphrase(cfg, run, None, P1)
    sid2 = None
    if second_stick:
        fs.sticks[STICK2] = {}
        sid2 = ops.add_stick(cfg, run, P1, STICK2, "Spare")
    ops.close_all(cfg, run)
    return cfg, fs, run, rec, sid2


def _first_stick_id(cfg):
    return S.load_book(cfg.book_path).of_kind("stick")[0].ref


# (name, base-state options, the operation, passphrases that may legitimately be current afterwards)
SLOT_CHANGES = [
    ("first passphrase", dict(with_passphrase=False), lambda cfg, run: ops.set_passphrase(cfg, run, None, P1), ()),
    ("change passphrase", {}, lambda cfg, run: ops.set_passphrase(cfg, run, P1, P2), (P1, P2)),
    ("rotate recovery", {}, lambda cfg, run: ops.rotate_recovery(cfg, run, None), (P1,)),
    ("add stick", {}, lambda cfg, run: ops.add_stick(cfg, run, P1, STICK2, "Spare"), (P1,)),
    ("revoke stick", dict(second_stick=True), lambda cfg, run: ops.revoke_stick(cfg, run, P1, _first_stick_id(cfg)), (P1,)),
]


def _prepare(tmp_path, opts, name):
    cfg, fs, run, rec, _sid2 = _base_state(tmp_path, **opts)
    if name == "add stick":
        fs.sticks[STICK2] = {}
    if name == "revoke stick":
        fs.sticks.pop(STICK, None)                                 # the stick being revoked is not the one plugged in
        fs.stick_labels.pop(STICK, None)
    return cfg, fs, run, rec


def _steps_of(tmp_path, opts, name, op):
    d = tmp_path / "count"
    d.mkdir()
    cfg, fs, run, _rec = _prepare(d, opts, name)
    names, err = _run_cut(cfg, fs, op, None, d)
    assert not err, err
    return names


@pytest.mark.parametrize("name,opts,op,passphrases", SLOT_CHANGES, ids=[c[0] for c in SLOT_CHANGES])
def test_power_cut_after_every_step_of_a_slot_change_leaves_the_next_change_working(tmp_path, monkeypatch, capsys,
                                                                                     name, opts, op, passphrases):
    """Probes B, C, E, F of the deep solve. For every step k: cut after k, boot, then
    (1) ensure-ready either refuses with a message or, if it says ready, the recovery key the person holds still opens;
    (2) a stick still opens the volume, and a change of passphrase leaves the old or the new one working;
    (3) the next rotate-recovery and set-passphrase both work and their keys open the volume;
    (4) once the new recovery key is acknowledged, ensure-ready says ready."""
    monkeypatch.setenv("OKAE_VAULT_CONF", str(tmp_path / "unused.conf"))
    monkeypatch.setattr(os.path, "ismount", _volume_mounted)
    steps = _steps_of(tmp_path, opts, name, op)
    assert len(steps) >= 2, steps
    failures = []
    for k in range(1, len(steps) + 1):
        d = tmp_path / f"k{k}"
        d.mkdir()
        cfg, fs, run, rec = _prepare(d, opts, name)
        _run_cut(cfg, fs, op, k, d)
        where = f"{name}: cut after step {k} of {len(steps)} ({steps[k - 1]})"
        try:
            code, msg = _ensure_ready(cfg, run, capsys)
            assert code in (0, 1), (where, code, msg)
            if code == 1:
                assert msg.strip(), (where, "refused without a message")
            else:
                assert _unlocks(cfg, fs, run, rec), (where, "ready, but the recovery key the person holds does not open")
            ops.close_all(cfg, run)
            assert ops.unlock_with_sticks(cfg, run) is not None, (where, "the stick no longer opens the volume")
            ops.close_all(cfg, run)
            if passphrases:
                assert any(_unlocks(cfg, fs, run, p) for p in passphrases), (where, "neither passphrase opens")
            new_rec = K.format_recovery_key(ops.rotate_recovery(cfg, run, None))
            ops.set_passphrase(cfg, run, None, P3)
            assert _unlocks(cfg, fs, run, new_rec), (where, "the re-issued recovery key does not open")
            assert _unlocks(cfg, fs, run, P3), (where, "the new passphrase does not open")
            ops.mark_recovery_shown(cfg)
            code, msg = _ensure_ready(cfg, run, capsys)
            assert code == 0, (where, "not ready after a clean re-issue", msg)
        except AssertionError as e:
            failures.append(str(e))
        except Exception as e:  # noqa: BLE001
            failures.append(f"{where}: {type(e).__name__}: {e}")
    assert not failures, f"{len(failures)} of {len(steps)} cut points broke the box:\n" + "\n".join(failures)


def test_power_cut_after_every_step_of_provision_recovers(env, tmp_path, capsys):
    """Probe A. For every step k of provisioning: cut after k, boot. Before the book exists, first boot retries
    provisioning and it must succeed; after, the box is 'issued, not shown' and a rotate-recovery with the stick
    must re-issue a key that opens, after which ensure-ready says ready."""
    cfg0, fs0, _ = env
    steps, err = _run_cut(cfg0, fs0, lambda cfg, run: ops.provision(cfg, run, STICK), None, tmp_path / "")
    assert not err, err
    assert len(steps) >= 10, steps
    failures = []
    for k in range(1, len(steps) + 1):
        d = tmp_path / f"p{k}"
        d.mkdir()
        cfg = _cfg(d)
        fs = FakeSystem(d)
        fs.sticks[STICK] = {}
        run = C.Runner(exec_fn=fs)
        _run_cut(cfg, fs, lambda c, r: ops.provision(c, r, STICK), k, d)
        where = f"provision: cut after step {k} of {len(steps)} ({steps[k - 1]})"
        try:
            if not os.path.exists(cfg.book_path):
                rec = K.format_recovery_key(ops.provision(cfg, run, STICK))
            else:
                code, msg = _ensure_ready(cfg, run, capsys)
                assert code == 1 and msg.strip(), (where, "ready before any recovery key was shown", msg)
                assert ops.unlock_with_sticks(cfg, run) is not None, (where, "the stick does not open")
                rec = K.format_recovery_key(ops.rotate_recovery(cfg, run, None))
            ops.mark_recovery_shown(cfg)
            code, msg = _ensure_ready(cfg, run, capsys)
            assert code == 0, (where, "not ready after recovery", msg)
            assert _unlocks(cfg, fs, run, rec), (where, "the recovery key does not open")
        except AssertionError as e:
            failures.append(str(e))
        except Exception as e:  # noqa: BLE001
            failures.append(f"{where}: {type(e).__name__}: {e}")
    assert not failures, f"{len(failures)} of {len(steps)} cut points broke provisioning:\n" + "\n".join(failures)


def _provision_cut_after(cfg, fs, tmp_path, step="cryptsetup luksAddKey"):
    """Cut provisioning right after the first step with this name: a container exists, the book does not."""
    d = tmp_path / "count-p"
    d.mkdir()
    fs_c = FakeSystem(d)
    fs_c.sticks[STICK] = {}
    names, err = _run_cut(_cfg(d), fs_c, lambda c, r: ops.provision(c, r, STICK), None, d)
    assert not err, err
    _run_cut(cfg, fs, lambda c, r: ops.provision(c, r, STICK), names.index(step) + 1, tmp_path)


# ---- single behaviours -------------------------------------------------------------------------------

def test_book_save_syncs_its_directory_after_the_rename(tmp_path, monkeypatch):
    """A rename is durable only once its directory is synced; without it a power cut can bring back the old book."""
    events, paths = [], {}
    real_open, real_fsync, real_replace = os.open, os.fsync, os.replace

    def spy_open(path, flags, *a, **k):
        fd = real_open(path, flags, *a, **k)
        paths[fd] = str(path)
        return fd

    def spy_fsync(fd):
        events.append(("fsync", paths.get(fd, "file")))
        return real_fsync(fd)

    def spy_replace(a, b):
        events.append(("replace", str(b)))
        return real_replace(a, b)
    monkeypatch.setattr(os, "open", spy_open)
    monkeypatch.setattr(os, "fsync", spy_fsync)
    monkeypatch.setattr(os, "replace", spy_replace)
    book = S.initial_book("u", "a" * 16)
    target = tmp_path / "etc" / "vault.json"
    S.save_book(book, str(target))
    i = events.index(("replace", str(target)))
    assert ("fsync", str(tmp_path / "etc")) in events[i + 1:], events
    assert any(e[0] == "fsync" for e in events[:i]), "the file itself is synced before the rename"


def test_free_slot_skips_a_header_slot_the_book_does_not_list(env):
    """Probes B and E without an intent record: a slot added before a power cut must not make every later change fail
    with 'slot in use'."""
    cfg, fs, run = env
    ops.provision(cfg, run, STICK)
    fs.slots[2] = b"orphan left by a power cut"
    ops.set_passphrase(cfg, run, None, P1)
    new = K.format_recovery_key(ops.rotate_recovery(cfg, run, None))
    assert _unlocks(cfg, fs, run, P1) and _unlocks(cfg, fs, run, new)
    assert 2 in fs.slots, "an unexplained slot is never removed silently"


def test_ensure_ready_refuses_when_header_and_book_differ_with_no_intent(env, capsys):
    cfg, fs, run = env
    ops.provision(cfg, run, STICK)
    ops.mark_recovery_shown(cfg)
    assert _ensure_ready(cfg, run, capsys)[0] == 0
    fs.slots[5] = b"a key added outside the tool"
    code, msg = _ensure_ready(cfg, run, capsys)
    assert code == 1 and "differ" in msg, msg
    del fs.slots[5]
    del fs.slots[1]                                               # the book lists a recovery slot the header lacks
    fs.slots[3] = b"x"
    code, msg = _ensure_ready(cfg, run, capsys)
    assert code == 1 and "differ" in msg, msg


def test_marker_is_cleared_before_a_page_route_rotation_so_a_reboot_cannot_start_the_tutor(env, capsys, monkeypatch):
    """Referee 2, concern 2: acknowledged key, rotated through the page route, reboot before the page is acknowledged:
    old key dead, new key gone. The tutor must not start."""
    cfg, fs, run = env
    old = K.format_recovery_key(ops.provision(cfg, run, STICK))
    ops.mark_recovery_shown(cfg)
    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))
    monkeypatch.setattr("sys.stdout.isatty", lambda: False, raising=False)
    assert cli.main(["rotate-recovery"], cfg=cfg, runner=run) == 0
    capsys.readouterr()
    shutil.rmtree(cfg.run_dir)                                    # reboot before the page was acknowledged
    assert not _unlocks(cfg, fs, run, old)
    code, msg = _ensure_ready(cfg, run, capsys)
    assert code == 1 and msg.strip(), msg


def test_a_damaged_intent_record_is_a_fault_and_nothing_is_rolled_back_or_deleted(env, tmp_path, capsys):
    cfg, fs, run = env
    _provision_cut_after(cfg, fs, tmp_path)
    assert os.path.exists(cfg.container) and not os.path.exists(cfg.book_path)
    intent = os.path.join(cfg.state_dir, "intent.json")
    assert os.path.exists(intent), "provisioning writes an intent record before its first irreversible step"
    with open(intent, "w") as fh:
        fh.write("{not json")
    slots = dict(fs.slots)
    code, msg = _ensure_ready(cfg, run, capsys)
    assert code == 1 and "damaged" in msg, msg
    with pytest.raises(ops.VaultError, match="damaged"):
        ops.provision(cfg, run, STICK)
    assert os.path.exists(cfg.container) and fs.slots == slots and open(intent).read() == "{not json"


def test_provision_rollback_quarantines_a_container_whose_id_does_not_match_the_intent(env, tmp_path, capsys):
    cfg, fs, run = env
    _provision_cut_after(cfg, fs, tmp_path)
    assert os.path.exists(cfg.container) and fs.formatted
    fs.uuid = "99999999-0000-0000-0000-000000000000"              # not the container the intent describes
    with pytest.raises(ops.VaultError, match="set aside"):
        ops.provision(cfg, run, STICK)
    aside = [f for f in os.listdir(os.path.dirname(cfg.container)) if ".quarantine-" in f]
    assert len(aside) == 1 and not os.path.exists(cfg.container), "renamed aside, never deleted"
    code, msg = _ensure_ready(cfg, run, capsys)                    # the fault is sticky across boots
    assert code == 1 and "set aside" in msg, msg
    with pytest.raises(ops.VaultError, match="set aside"):
        ops.provision(cfg, run, STICK)


def test_provision_rollback_quarantines_a_container_the_tutor_has_used(env, tmp_path, capsys):
    """The rollback deletes only a container that was never mounted for the tutor."""
    cfg, fs, run = env
    _provision_cut_after(cfg, fs, tmp_path)
    import json
    u = json.load(open(os.path.join(cfg.state_dir, "intent.json")))["uuid"]
    with open(os.path.join(cfg.state_dir, "tutor-served"), "w") as fh:
        fh.write(u + "\n")
    with pytest.raises(ops.VaultError, match="set aside"):
        ops.provision(cfg, run, STICK)
    assert any(".quarantine-" in f for f in os.listdir(os.path.dirname(cfg.container)))


def test_ensure_ready_records_that_the_tutor_used_this_volume(env, capsys):
    cfg, fs, run = env
    ops.provision(cfg, run, STICK)
    ops.mark_recovery_shown(cfg)
    assert _ensure_ready(cfg, run, capsys)[0] == 0
    assert open(os.path.join(cfg.state_dir, "tutor-served")).read().strip() == fs.uuid
