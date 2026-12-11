"""The flows (provision, unlock, slot changes) against a model of cryptsetup. The model reads every key from the pipe
the runner passes, so a flow that put a key anywhere else would fail here."""
import os

import pytest

from okae_vault import commands as C
from okae_vault import keys as K
from okae_vault import ops
from okae_vault import slots as S
from okae_vault.config import VaultConfig
from tests.vault_fakes import FakeSystem

STICK = "/dev/sda1"


@pytest.fixture
def env(tmp_path):
    cfg = VaultConfig(container=str(tmp_path / "var" / "vault.img"), mountpoint=str(tmp_path / "srv"),
                      state_dir=str(tmp_path / "state"), book_path=str(tmp_path / "etc" / "vault.json"),
                      run_dir=str(tmp_path / "run"), repo_dir=str(tmp_path / "repo"), size_mib=8, etc_dir=str(tmp_path / "etc"), env_file=str(tmp_path / "etc" / "vault.env"),
                      flag_file=str(tmp_path / "encrypt.flag"))
    fs = FakeSystem(tmp_path)
    fs.sticks[STICK] = {}
    yield cfg, fs, C.Runner(exec_fn=fs)
    for root, dirs, _files in os.walk(tmp_path):
        for d in dirs:
            try:
                os.chmod(os.path.join(root, d), 0o700)   # sealed mount points are mode 000; let pytest clean up
            except OSError:
                pass


@pytest.fixture(autouse=True)
def _no_terminal(monkeypatch):
    """A terminal confirmation is never read from the real /dev/tty in a test; a test that needs one supplies it."""
    from okae_vault import cli
    monkeypatch.setattr(cli, "_ask_tty", lambda prompt: "")


def _provisioned(env):
    cfg, fs, run = env
    rec = ops.provision(cfg, run, STICK)
    return cfg, fs, run, K.format_recovery_key(rec)


def test_provision_creates_stick_volume_recovery_and_book(env):
    cfg, fs, run, rec = _provisioned(env)
    assert fs.formatted and sorted(fs.slots) == [0, 1] and fs.open_name == cfg.mapper
    assert fs.stick_labels[STICK] == "OKAE-KEY" and "okae.key" in fs.sticks[STICK]
    book = S.load_book(cfg.book_path)
    assert [s.kind for s in book.slots] == ["stick", "recovery"] and book.volume_uuid == fs.uuid
    assert K.parse_recovery_key(rec).reveal() == fs.slots[1]
    assert os.path.isdir(os.path.join(cfg.mountpoint, "db")) and os.path.isdir(os.path.join(cfg.repo_dir, "data", "backups"))
    assert open(cfg.env_file).read() == f"OKAE_DB_PATH={cfg.mountpoint}/db/tutor.db\n"


def test_no_key_ever_appears_on_a_command_line(env):
    cfg, fs, run, rec = _provisioned(env)
    ops.close_all(cfg, run)
    assert ops.unlock_with_sticks(cfg, run)
    ops.set_passphrase(cfg, run, None, "a good long passphrase")
    blob = b"\0".join(a.encode() for argv in fs.argv_log for a in argv)
    for key in list(fs.slots.values()) + [b"a good long passphrase"]:
        assert key not in blob
    sk = K.parse_stick_file(fs.sticks[STICK]["okae.key"])
    assert sk.key.reveal() not in blob and rec.replace("-", "").encode() not in blob
    key_args = [a for argv in fs.argv_log for a in argv if a.startswith("/dev/fd/")]
    assert key_args, "keys must travel through /dev/fd pipes"


def test_unlock_by_stick_after_reboot_and_unknown_stick_is_ignored(env):
    cfg, fs, run, _ = _provisioned(env)
    ops.close_all(cfg, run)
    assert fs.open_name is None
    assert ops.unlock_with_sticks(cfg, run) is not None and fs.open_name == cfg.mapper
    ops.close_all(cfg, run)
    # a stick from another device: valid file, id not in this device's book
    other = K.new_stick_key()
    fs.sticks[STICK] = {"okae.key": K.encode_stick_file(other)}
    opens_before = len([a for a in fs.argv_log if a[:2] == ["cryptsetup", "open"]])
    assert ops.unlock_with_sticks(cfg, run) is None and fs.open_name is None
    opens_after = len([a for a in fs.argv_log if a[:2] == ["cryptsetup", "open"]])
    assert opens_after == opens_before, "a stick that is not in the book must not even be tried against the volume"


def test_stick_without_the_key_file_or_with_a_corrupt_one_unlocks_nothing(env):
    cfg, fs, run, _ = _provisioned(env)
    ops.close_all(cfg, run)
    for content in ({}, {"okae.key": b"garbage"}, {"okae.key": b"x" * 900}):
        fs.sticks[STICK] = content
        assert ops.unlock_with_sticks(cfg, run) is None


def test_passphrase_and_recovery_unlock_and_wrong_ones_do_not(env):
    cfg, fs, run, rec = _provisioned(env)
    assert ops.unlock_with_secret(cfg, run, "whatever") is False          # no passphrase set yet
    ops.set_passphrase(cfg, run, None, "a good long passphrase")
    ops.close_all(cfg, run)
    assert ops.unlock_with_secret(cfg, run, "a good long passphrase") and fs.open_name
    ops.close_all(cfg, run)
    assert not ops.unlock_with_secret(cfg, run, "a good long passphras")
    assert not ops.unlock_with_secret(cfg, run, "completely different") and fs.open_name is None
    assert ops.unlock_with_secret(cfg, run, rec.lower()) and fs.open_name
    ops.close_all(cfg, run)
    bad_rec = rec[:-1] + ("A" if rec[-1] != "A" else "B")
    assert not ops.unlock_with_secret(cfg, run, bad_rec)
    # the stick key cannot be used as a typed passphrase for the stick slot: typed secrets only try their own slot
    assert not ops.unlock_with_secret(cfg, run, K.format_recovery_key(K.new_recovery_key()))


def test_changing_the_passphrase_keeps_the_old_one_until_the_new_one_is_proven(env):
    cfg, fs, run, _ = _provisioned(env)
    ops.set_passphrase(cfg, run, None, "first long passphrase")
    fs.fail_next["cryptsetup:open"] = 2          # the proof step of the change fails
    with pytest.raises(C.StepFailed):
        ops.set_passphrase(cfg, run, "first long passphrase", "second long passphrase")
    assert len(fs.slots) == 3, "the half-added key must be removed again"
    assert S.load_book(cfg.book_path).of_kind("passphrase")[0].index in fs.slots
    ops.close_all(cfg, run)
    assert ops.unlock_with_secret(cfg, run, "first long passphrase")     # the old one still works


def test_weak_new_passphrase_is_refused_before_anything_runs(env):
    cfg, fs, run, _ = _provisioned(env)
    before = len([a for a in fs.argv_log if a[0] == "cryptsetup"])
    with pytest.raises(ops.VaultError):
        ops.set_passphrase(cfg, run, None, "short")
    assert len([a for a in fs.argv_log if a[0] == "cryptsetup"]) == before


def test_new_stick_works_and_a_revoked_stick_no_longer_unlocks(env):
    cfg, fs, run, _ = _provisioned(env)
    ops.set_passphrase(cfg, run, None, "a good long passphrase")
    old = dict(fs.sticks[STICK])
    fs.sticks["/dev/sdb1"] = {}
    new_id = ops.add_stick(cfg, run, "a good long passphrase", "/dev/sdb1", "Spare")
    new = dict(fs.sticks["/dev/sdb1"])
    assert len(fs.slots) == 4 and S.load_book(cfg.book_path).stick_by_id(new_id)
    old_id = K.parse_stick_file(old["okae.key"]).stick_id
    ops.revoke_stick(cfg, run, "a good long passphrase", old_id)
    assert len(fs.slots) == 3
    ops.close_all(cfg, run)
    fs.sticks, fs.stick_labels = {"/dev/sda1": old}, {"/dev/sda1": "OKAE-KEY"}
    assert ops.unlock_with_sticks(cfg, run) is None and fs.open_name is None, "a revoked stick must no longer unlock"
    fs.sticks, fs.stick_labels = {"/dev/sdb1": new}, {"/dev/sdb1": "OKAE-KEY"}
    assert ops.unlock_with_sticks(cfg, run) == new_id and fs.open_name == cfg.mapper


def test_revoking_the_only_daily_key_is_refused_and_nothing_is_killed(env):
    cfg, fs, run, _ = _provisioned(env)
    sid = S.load_book(cfg.book_path).of_kind("stick")[0].ref
    with pytest.raises(S.SlotError):
        ops.revoke_stick(cfg, run, None, sid)
    assert sorted(fs.slots) == [0, 1]


def test_rotating_the_recovery_key_retires_the_old_one(env):
    cfg, fs, run, rec = _provisioned(env)
    new = K.format_recovery_key(ops.rotate_recovery(cfg, run, None))
    ops.set_passphrase(cfg, run, None, "a good long passphrase")
    ops.close_all(cfg, run)
    assert ops.unlock_with_secret(cfg, run, new)
    ops.close_all(cfg, run)
    assert not ops.unlock_with_secret(cfg, run, rec)


def test_provision_fails_before_formatting_when_the_stick_cannot_hold_the_key(env):
    cfg, fs, run = env
    fs.fail_next["fatlabel"] = 1
    with pytest.raises(C.StepFailed):
        ops.provision(cfg, run, STICK)
    assert not fs.formatted and not os.path.exists(cfg.container) and not os.path.exists(cfg.book_path)


def test_a_failure_during_format_leaves_no_half_made_volume(env):
    cfg, fs, run = env
    fs.fail_next["mkfs.ext4"] = 1
    with pytest.raises(C.StepFailed):
        ops.provision(cfg, run, STICK)
    assert not os.path.exists(cfg.container) and not os.path.exists(cfg.book_path)


def test_provisioning_twice_is_refused_and_does_not_reformat(env):
    cfg, fs, run, _ = _provisioned(env)
    slots = dict(fs.slots)
    with pytest.raises(ops.VaultError, match="already"):
        ops.provision(cfg, run, STICK)
    assert fs.slots == slots


def test_dry_run_runs_nothing_changes_nothing_and_shows_no_key(env, tmp_path):
    cfg, fs, _ = env
    lines = []
    dry = C.Runner(dry_run=True, exec_fn=fs, out=lines.append)
    ops.provision(cfg, dry, STICK)
    assert fs.argv_log == [], "a dry run must execute nothing"
    for p in (cfg.container, cfg.book_path, cfg.mountpoint, cfg.repo_dir, cfg.run_dir, cfg.state_dir):
        assert not os.path.exists(p), p
    text = "\n".join(lines)
    assert "cryptsetup luksFormat" in text and "<fd:stick>" in text and "<fd:recovery>" in text
    assert "/dev/fd/" not in text


def test_retire_needs_the_typed_phrase_then_makes_the_data_unreadable(env):
    cfg, fs, run, _ = _provisioned(env)
    with pytest.raises(ops.VaultError):
        ops.retire(cfg, run, "yes")
    assert fs.slots
    ops.retire(cfg, run, "ERASE THIS DEVICE")
    assert fs.slots == {} and not os.path.exists(cfg.book_path)


def test_reveal_files_are_private_and_the_ack_is_proven_recorded_on_the_slot_and_wipes_them(env, monkeypatch):
    """D-1 slice 2: the key's RAM copies are 0600 (root's, the proof) and 0400 (the page's, for display); the
    acknowledgement needs the last four characters AND the key opening the recovery slot, is recorded on the slot in
    the key book, opens and mounts the volume with that key, and wipes both copies. A wrong confirmation changes
    nothing."""
    monkeypatch.setattr(os.path, "ismount", lambda p: str(p) in fs_mounts(env))
    cfg, fs, run, rec = _provisioned(env)
    ops.close_all(cfg, run)
    ops.reveal_write(cfg, K.parse_recovery_key(rec))
    assert oct(os.stat(cfg.reveal_file).st_mode & 0o777) == "0o600"
    assert oct(os.stat(ops.page_key_path(cfg)).st_mode & 0o777) == "0o400"
    assert open(cfg.reveal_file).read() == rec == ops.read_page_key(cfg)
    assert not ops.helper_ack(cfg, run, "WXYZ" if not rec.endswith("WXYZ") else "ABCD")
    assert ops.recovery_unshown(cfg) and os.path.exists(cfg.reveal_file) and fs.open_name is None
    assert ops.helper_ack(cfg, run, rec[-4:].lower())
    assert not ops.recovery_unshown(cfg) and S.load_book(cfg.book_path).of_kind("recovery")[0].acked is True
    assert not os.path.exists(cfg.reveal_file) and not os.path.exists(ops.page_key_path(cfg))
    assert fs.open_name and cfg.mountpoint in fs.mounts, "the acknowledged key opened and mounted the volume"


def test_an_ack_with_a_key_that_is_not_the_current_recovery_key_is_refused(env, monkeypatch):
    monkeypatch.setattr(os.path, "ismount", lambda p: str(p) in fs_mounts(env))
    cfg, fs, run, rec = _provisioned(env)
    ops.close_all(cfg, run)
    other = K.new_recovery_key()
    ops.reveal_write(cfg, other)
    assert not ops.helper_ack(cfg, run, K.format_recovery_key(other)[-4:])
    assert ops.recovery_unshown(cfg) and fs.open_name is None


def fs_mounts(env):
    return env[1].mounts


def test_a_missing_or_damaged_book_fails_closed(env):
    cfg, fs, run, _ = _provisioned(env)
    ops.close_all(cfg, run)
    os.unlink(cfg.book_path)
    assert ops.unlock_with_sticks(cfg, run) is None
    with pytest.raises(ops.VaultError):
        ops.unlock_with_secret(cfg, run, "anything at all")


def test_drift_between_book_and_header_is_reported(env):
    cfg, fs, run, _ = _provisioned(env)
    assert ops.check_drift(cfg, run) == []
    fs.slots[9] = b"someone added a key outside the tool"
    assert ops.check_drift(cfg, run) == ["the volume has a key the book does not list"]


def test_a_wrong_passphrase_as_authority_is_stopped_at_the_proof_step_and_changes_nothing(env):
    cfg, fs, run, _ = _provisioned(env)
    ops.set_passphrase(cfg, run, None, "a good long passphrase")
    slots_before, book_before = dict(fs.slots), open(cfg.book_path).read()
    for call in (lambda: ops.set_passphrase(cfg, run, "not the passphrase", "another long passphrase"),
                 lambda: ops.revoke_stick(cfg, run, "not the passphrase", S.load_book(cfg.book_path).of_kind("stick")[0].ref),
                 lambda: ops.rotate_recovery(cfg, run, "not the passphrase")):
        with pytest.raises(C.StepFailed) as e:
            call()
        assert e.value.purpose.startswith("check that the key"), e.value.purpose
    assert fs.slots == slots_before and open(cfg.book_path).read() == book_before


def test_secrets_are_bound_from_inside_the_volume_and_the_placeholders_are_private(env):
    cfg, fs, run, _ = _provisioned(env)
    for f in ("db.key", "backup.passphrase"):
        dst = os.path.join(cfg.etc_dir, f)
        assert fs.mounts[dst] == os.path.join(cfg.mountpoint, "secrets", f)
        assert os.stat(dst).st_mode & 0o777 == 0, "the card-side placeholder is sealed: no permissions"
    assert fs.mounts[os.path.join(cfg.repo_dir, "data", "session.secret")] == os.path.join(cfg.mountpoint, "secrets", "session.secret")
    assert oct(os.stat(os.path.join(cfg.mountpoint, "secrets")).st_mode & 0o777) == "0o700"
    ops.close_all(cfg, run)
    assert not any(k.startswith((cfg.etc_dir, cfg.repo_dir)) for k in fs.mounts), "closing must unbind the secrets too"


def test_a_slow_usb_stick_is_waited_for(env):
    cfg, fs, run, _ = _provisioned(env)
    ops.close_all(cfg, run)
    stick = fs.sticks.pop(STICK)
    waits = []

    def plug_in_after_three(_s):
        waits.append(1)
        if len(waits) == 3:
            fs.sticks[STICK] = stick
    assert ops.unlock_with_sticks(cfg, run, wait_s=10, sleep=plug_in_after_three) is not None and len(waits) == 3
    ops.close_all(cfg, run)
    fs.sticks.pop(STICK)
    waits.clear()
    assert ops.unlock_with_sticks(cfg, run, wait_s=4, sleep=lambda s: waits.append(s)) is None and len(waits) == 4


def test_closing_an_already_closed_volume_is_not_an_error(env):
    """Found on real cryptsetup 2.7 in the VM: close on a closed volume exits 4. A locked boot must still shut down cleanly."""
    cfg, fs, run, _ = _provisioned(env)
    ops.close_all(cfg, run)
    ops.close_all(cfg, run)
    assert fs.open_name is None


def test_provisioning_saves_its_paths_so_the_boot_units_find_the_app(env):
    """The boot units run okae-vault with no environment: without the saved settings a reboot would skip the binds."""
    cfg, fs, run = env
    ops.provision(cfg, run, STICK)
    conf = os.path.join(cfg.etc_dir, "vault.conf")
    text = open(conf).read()
    assert f"OKAE_VAULT_REPO_DIR={cfg.repo_dir}" in text
    from okae_vault.config import VaultConfig
    again = VaultConfig.from_env({"OKAE_VAULT_CONF": conf})
    assert again.repo_dir == cfg.repo_dir and again.mountpoint == cfg.mountpoint and again.container == cfg.container
    assert VaultConfig.from_env({"OKAE_VAULT_CONF": conf, "OKAE_VAULT_REPO_DIR": "/x"}).repo_dir == "/x"   # env still wins
    assert VaultConfig.from_env({"OKAE_VAULT_CONF": "/nonexistent"}).repo_dir == ""                        # no file: defaults


def test_every_bind_target_is_sealed_before_the_first_bind(env):
    """Found in the VM: with the volume locked, a write to the logs folder landed on the card in plaintext."""
    cfg, fs, run, _ = _provisioned(env)
    sealed = [a[2] for a in fs.argv_log if a[:2] == ["chattr", "+i"]]
    targets = [dst for _s, dst, _k in ops.bind_pairs(cfg)]
    assert sorted(sealed) == sorted(targets)
    first_bind = next(i for i, a in enumerate(fs.argv_log) if a[:2] == ["mount", "--bind"])
    last_seal = max(i for i, a in enumerate(fs.argv_log) if a[:2] == ["chattr", "+i"])
    assert last_seal < first_bind
    ops.close_all(cfg, run)
    with pytest.raises(PermissionError):
        open(os.path.join(cfg.repo_dir, "logs", "written-while-locked.txt"), "w")


def test_sealing_refuses_a_target_that_still_holds_files(env):
    cfg, fs, run = env
    os.makedirs(os.path.join(cfg.repo_dir, "logs"), exist_ok=True)
    open(os.path.join(cfg.repo_dir, "logs", "old.log"), "w").write("x")
    with pytest.raises(ops.VaultError, match="not empty"):
        ops.seal_targets(cfg, run)


def test_rotate_recovery_from_a_terminal_shows_the_key_once_there_and_writes_no_file(env, monkeypatch, capsys):
    """The one-time page cannot start on a running device (the tutor holds port 3000), so a terminal run shows the key."""
    from okae_vault import cli
    cfg, fs, run, rec = _provisioned(env)
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("{}"))
    monkeypatch.setattr("sys.stdout.isatty", lambda: True, raising=False)
    assert cli.main(["rotate-recovery"], cfg=cfg, runner=run) == 0
    shown = capsys.readouterr().out
    keyline = [ln.strip() for ln in shown.splitlines() if K.looks_like_recovery_key(ln.strip())]
    assert len(keyline) == 1 and keyline[0] != rec
    assert not os.path.exists(cfg.reveal_file)
    ops.close_all(cfg, run)
    assert ops.unlock_with_secret(cfg, run, keyline[0])


def _power_cycle(cfg):
    import shutil
    shutil.rmtree(cfg.run_dir, ignore_errors=True)    # tmpfs is gone; the recovery-shown marker was never written


def test_power_cycle_before_ack_blocks_the_tutor(env, monkeypatch):
    """D-1: the recovery key is tmpfs-only; a reboot before reveal_ack used to let the tutor start with no key ever shown."""
    from okae_vault import cli
    cfg, fs, run, _rec = _provisioned(env)
    ops.reveal_write(cfg, K.parse_recovery_key(_rec))
    _power_cycle(cfg)
    monkeypatch.setattr(os.path, "ismount", lambda p: True)
    assert ops.recovery_unshown(cfg)
    assert cli.main(["ensure-ready"], cfg=cfg, runner=run) == 1


def test_terminal_rotate_recovery_after_a_power_cycle_clears_the_block_and_the_new_key_works(env, monkeypatch, capsys):
    """D-1 referee case: the only way out after a reboot is a terminal rotate-recovery (the page cannot be acknowledged
    because its key file is gone). It must write the marker, or the box refuses to start forever."""
    import io

    from okae_vault import cli
    cfg, fs, run, old = _provisioned(env)
    ops.reveal_write(cfg, K.parse_recovery_key(old))
    _power_cycle(cfg)
    monkeypatch.setattr(os.path, "ismount", lambda p: True)
    assert cli.main(["ensure-ready"], cfg=cfg, runner=run) == 1
    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))          # authority: the plugged-in school stick
    monkeypatch.setattr("sys.stdout.isatty", lambda: True, raising=False)
    seen = []

    def type_last_four(prompt):                                    # the person at the terminal copies the key
        seen.append(capsys.readouterr().out)
        keys = [ln.strip() for ln in seen[-1].splitlines() if K.looks_like_recovery_key(ln.strip())]
        return keys[-1][-4:] if keys else ""
    monkeypatch.setattr(cli, "_ask_tty", type_last_four)
    assert cli.main(["rotate-recovery"], cfg=cfg, runner=run) == 0
    shown = "".join(seen) + capsys.readouterr().out
    keyline = [ln.strip() for ln in shown.splitlines() if K.looks_like_recovery_key(ln.strip())]
    assert len(keyline) == 1 and keyline[0] != old
    assert not ops.recovery_unshown(cfg)
    assert S.load_book(cfg.book_path).of_kind("recovery")[0].acked is True
    assert any("okae-vault-start-tutor" in r for r in run.ran), "the tutor is restarted after a terminal rotation"
    assert cli.main(["ensure-ready"], cfg=cfg, runner=run) == 0
    ops.close_all(cfg, run)
    assert ops.unlock_with_secret(cfg, run, keyline[0])
    ops.close_all(cfg, run)
    assert not ops.unlock_with_secret(cfg, run, old), "the lost key must no longer open the volume"


def test_failed_terminal_rotate_recovery_does_not_clear_the_block(env, monkeypatch, capsys):
    import io

    from okae_vault import cli
    cfg, fs, run, old = _provisioned(env)
    _power_cycle(cfg)
    fs.sticks[STICK] = {}                                         # no stick, no authority typed: rotation must fail
    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))
    monkeypatch.setattr("sys.stdout.isatty", lambda: True, raising=False)
    assert cli.main(["rotate-recovery"], cfg=cfg, runner=run) == 2
    assert ops.recovery_unshown(cfg)


def test_non_terminal_rotate_recovery_waits_for_the_page_acknowledgement(env, monkeypatch, capsys):
    import io

    from okae_vault import cli
    cfg, fs, run, _old = _provisioned(env)
    _power_cycle(cfg)
    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))
    monkeypatch.setattr("sys.stdout.isatty", lambda: False, raising=False)
    assert cli.main(["rotate-recovery"], cfg=cfg, runner=run) == 0
    assert os.path.exists(cfg.reveal_file) and ops.recovery_unshown(cfg)
    assert any("okae-vault-start-tutor" in r for r in run.ran), "the gate is re-run so the door shows the key page"
    ops.close_all(cfg, run)
    assert ops.helper_ack(cfg, run, open(cfg.reveal_file).read()[-4:])
    assert not ops.recovery_unshown(cfg) and not os.path.exists(cfg.reveal_file)


def test_terminal_rotation_not_confirmed_stays_unacknowledged_and_the_gate_still_runs(env, monkeypatch, capsys):
    import io

    from okae_vault import cli
    cfg, fs, run, _old = _provisioned(env)
    ops.mark_recovery_shown(cfg)
    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))
    monkeypatch.setattr("sys.stdout.isatty", lambda: True, raising=False)
    monkeypatch.setattr(cli, "_ask_tty", lambda prompt: "ZZZZ")
    assert cli.main(["rotate-recovery"], cfg=cfg, runner=run) == 0
    assert '"acknowledged": false' in capsys.readouterr().out
    assert ops.recovery_unshown(cfg), "a key nobody confirmed is not acknowledged"
    assert any("okae-vault-start-tutor" in r for r in run.ran)
