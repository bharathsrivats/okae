"""Audit D-1, slice 2a: what holds port 3000 after a boot of an encrypted (Box 3) build, for every combination of the
persistent artifacts and the stick (the 22 cells of the deep solve's boot table), and what a person reaches by doing
the one thing the page in front of them asks.

The model is built from the REAL unit files (as install_vault.sh installs them, drop-ins merged) and runs the REAL
vault code (cli.main, ops, the page server's request handler, the start-tutor script's commands) against the
cryptsetup model in vault_fakes. It models systemd's semantics, not systemd: ordering by After/Before, Requires,
Conditions, OnFailure, Conflicts (both ways, stop first), Restart, and ExecStartPre. The first-boot script's vault
block is mirrored in Python and its text is checked against the mirror. Nothing here boots a real unit; the VM run
is still owed.

A person in the model holds the school stick (they may plug it in and restart once) and, when the box has one, the
teacher passphrase. They do exactly what the page asks: write down a key and type its last four characters, type the
passphrase, or plug in the stick and restart."""
import io
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from okae_vault import cli, ops, server
from okae_vault import commands as C
from okae_vault import keys as K
from okae_vault import slots as S
from okae_vault.config import VaultConfig
from tests.test_vault_power_cut import P1, STICK, _cfg, _run_cut
from tests.vault_fakes import FakeSystem

ROOT = Path(__file__).resolve().parent.parent
PI = ROOT / "deploy" / "pi"
V = PI / "vault"
TUTOR, KIOSK, FIRSTBOOT = "edtech-tutor.service", "okae-kiosk.service", "okae-firstboot.service"
DOOR = "okae-vault-door.service"
DEFAULT = VaultConfig()


# ---- the unit files, as the installer lays them down ---------------------------------------------------------

def parse_unit(text: str) -> dict:
    d: dict = {}
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln or ln[0] in "#;[":
            continue
        m = re.match(r"^([A-Za-z]+)=(.*)$", ln)
        if m:
            d.setdefault(m.group(1), []).append(m.group(2).strip())
    return d


def installed_units() -> tuple:
    """({unit name: merged settings} for the encrypted build, the set of units enabled at boot)."""
    inst = (V / "install_vault.sh").read_text()
    units = {TUTOR: parse_unit((PI / "systemd" / "edtech-tutor.service").read_text()),
             KIOSK: parse_unit((PI / "systemd" / "okae-kiosk.service").read_text()),
             FIRSTBOOT: parse_unit((PI / "systemd" / "okae-firstboot.service").read_text())}
    m = re.search(r"for u in ([^;]+); do\s*\n\s*install -m 0644 \"\$HERE/systemd/\$u\.service\"", inst)
    assert m, "the installer's unit loop was not found"
    for u in m.group(1).split():
        units[u + ".service"] = parse_unit((V / "systemd" / (u + ".service")).read_text())
    for src, target in re.findall(r'install -m 0644 "\$HERE/dropins/([^"]+)" /etc/systemd/system/([^/]+)\.d/', inst):
        for k, v in parse_unit((V / "dropins" / src).read_text()).items():
            units.setdefault(target, {}).setdefault(k, []).extend(v)
    enabled = {TUTOR, KIOSK, FIRSTBOOT}            # setup.sh enables these on every build
    for line in re.findall(r"^systemctl enable ([^\n]+)$", inst, re.M):
        enabled |= {w if w.endswith(".service") else w + ".service" for w in line.split() if not w.startswith("-")}
    return units, enabled


def _vals(u: dict, key: str) -> list:
    out = []
    for v in u.get(key, []):
        out += v.split()
    return out


def _waits_on_a_person(u: dict) -> bool:
    """A start job that completes only when a person acts: a oneshot whose command serves a page."""
    cmds = " ".join(u.get("ExecStart", []) + u.get("ExecStartPre", []))
    return u.get("Type", ["simple"])[-1] == "oneshot" and " serve-" in cmds


def _after_closure(units: dict, name: str) -> set:
    """Every unit whose start job `name`'s start job waits for (After= on it, or Before= on the other side)."""
    seen, todo = set(), [name]
    while todo:
        n = todo.pop()
        deps = set(_vals(units.get(n, {}), "After"))
        deps |= {o for o, u in units.items() if n in _vals(u, "Before")}
        for d in deps - seen:
            seen.add(d)
            todo.append(d)
    return seen


# ---- the boot model ---------------------------------------------------------------------------------------------

class Box:
    def __init__(self, cfg, fs, has_passphrase, firstboot_done, monkeypatch):
        self.cfg, self.fs = cfg, fs

        def exec_fn(argv, pass_fds):            # okae-vault runs the start-tutor helper as a step: the model runs it
            if argv and argv[0] == "/usr/local/sbin/okae-vault-start-tutor":
                return C.Result(self._start_tutor_script())
            return fs(argv, pass_fds)
        self.run = C.Runner(exec_fn=exec_fn)
        self.has_passphrase = has_passphrase
        self.firstboot_done = firstboot_done
        self.units, self.enabled = installed_units()
        self.state: dict = {}                    # unit -> active | failed | skipped | inactive | activating
        self.page = None                         # (unit, server.Context) while a page holds port 3000
        self.blocked = None
        self.shown_keys: list = []
        self.log: list = []
        self.old_key = None
        monkeypatch.setattr(os.path, "ismount", lambda p: str(p) in fs.mounts)
        monkeypatch.setattr(ops.time, "sleep", lambda s: None)
        monkeypatch.setattr(server, "serve", self._capture_page)
        monkeypatch.setattr(cli.subprocess, "run", self._sudo)
        monkeypatch.setattr(cli, "_ask_tty", lambda prompt: "", raising=False)

    def _path(self, p: str):
        return {DEFAULT.book_path: self.cfg.book_path, DEFAULT.mountpoint: self.cfg.mountpoint,
                DEFAULT.reveal_file: self.cfg.reveal_file, "/etc/okae/.firstboot-done": None}.get(p, p)

    def _cond_ok(self, u: dict) -> bool:
        for key in [k for k in u if k.startswith(("Condition", "Assert"))]:
            for v in u[key]:
                neg, p = v.startswith("!"), v.lstrip("!")
                if key.endswith("PathExists"):
                    real = self._path(p)
                    have = self.firstboot_done if real is None else os.path.exists(real)
                elif key.endswith("PathIsMountPoint"):
                    have = os.path.ismount(self._path(p))
                else:
                    have = True
                if have == neg:
                    return False
        return True

    def _cli(self, args, stdin=""):
        old = sys.stdin
        sys.stdin = io.StringIO(stdin)
        try:
            return cli.main(list(args), cfg=self.cfg, runner=self.run)
        finally:
            sys.stdin = old

    def _firstboot(self) -> int:
        """Mirror of the vault block of okae-firstboot.sh (its text is checked below); later steps succeed."""
        if not os.path.exists(self.cfg.book_path):
            if len(self.fs.sticks) != 1:
                return 1
            return 0 if self._cli(["provision", "--stick", next(iter(self.fs.sticks))]) == 0 else 1
        if not os.path.ismount(self.cfg.mountpoint):
            return 0 if self._cli(["unlock-auto", "--wait", "20"]) == 0 else 1
        return 0

    def _exec(self, cmd: str) -> int:
        cmd = cmd.lstrip("+-!@:")
        words = cmd.split()
        if words[0] == "/usr/local/sbin/okae-vault":
            return self._cli(words[1:])
        if words[0] == "/usr/local/bin/okae-firstboot":
            return self._firstboot()
        if cmd == "/usr/bin/touch /etc/okae/.firstboot-done":
            self.firstboot_done = True
        return 0                                  # the tutor's and the kiosk's own commands

    def start(self, name: str) -> bool:
        if self.state.get(name) in ("active", "skipped"):
            return True
        u = self.units.get(name)
        if u is None:
            return False
        for req in _vals(u, "Requires"):
            if not self.start(req):
                self.log.append(f"{name}: dependency {req} failed")
                return False
        for other, ou in self.units.items():     # Conflicts= works both ways; the stop job runs first
            if (other in _vals(u, "Conflicts") or name in _vals(ou, "Conflicts")) and self.state.get(other) == "active":
                self.stop(other)
        if not self._cond_ok(u):
            self.state[name] = "skipped"
            self.log.append(f"{name}: skipped by a condition")
            return True
        if _waits_on_a_person(u) and [n for n in (TUTOR, KIOSK) if name in _after_closure(self.units, n)]:
            self.blocked = name
            self.state[name] = "activating"
            return False
        self.state[name] = "active"
        ok = True
        okcodes = {0} | {int(c) for c in _vals(u, "SuccessExitStatus") if c.isdigit()}
        for cmd in u.get("ExecStartPre", []) + u.get("ExecStart", []):
            if self._exec(cmd) not in okcodes:
                ok = False
                break
            if self.page and self.page[0] is None:
                self.page = (name, self.page[1])
        if ok:
            for cmd in u.get("ExecStartPost", []):
                self._exec(cmd)
        if self.state.get(name) == "active":
            self.state[name] = "active" if ok else "failed"
        self.log.append(f"{name}: {self.state[name]}")
        serves = any(" serve-" in c for c in u.get("ExecStart", []))
        if ok and serves and self.state.get(name) == "active" and not (self.page and self.page[0] == name):
            self.state[name] = "inactive"         # the page process returned without serving: Restart= decides
            self.restarts = getattr(self, "restarts", 0) + 1
            if self.restarts <= 6 and u.get("Restart", ["no"])[-1] in ("always", "on-success"):
                return self.start(name)
            return False
        if not ok:
            for tgt in _vals(u, "OnFailure"):
                self.start(tgt)
        return ok and self.state.get(name) == "active"

    def stop(self, name: str) -> None:
        """systemd stop: what Requires this unit stops first, then this unit's ExecStop= commands run (for
        okae-vault-ready that closes the volume), then the unit is inactive."""
        was = self.state.get(name)
        self.state[name] = "stopping"
        for other, ou in self.units.items():
            if name in _vals(ou, "Requires") and self.state.get(other) == "active":
                self.stop(other)
        if was == "active":
            for cmd in self.units.get(name, {}).get("ExecStop", []):
                self._exec(cmd)
        self.state[name] = "inactive"
        if self.page and self.page[0] == name:
            self.page = None

    def restart(self, name: str) -> bool:
        if self.state.get(name) == "active":
            self.stop(name)
        self.state.pop(name, None)
        return self.start(name)

    def _capture_page(self, ctx, host="0.0.0.0", port=3000):
        ctx.sleep = lambda s: None
        self.page = (None, ctx)

    def _sudo(self, argv, input=None, **kw):
        """The page's sudo commands, exactly as the sudo rule names them; anything else fails the cell."""
        assert argv[:2] == ["sudo", "-n"], argv
        if argv[2:] == ["/usr/local/sbin/okae-vault", "helper-unlock"]:
            code = self._cli(["helper-unlock"], input or "")
        elif argv[2:] == ["/usr/local/sbin/okae-vault-start-tutor"]:
            code = self._start_tutor_script()
        else:
            raise AssertionError(f"not in the sudo rule: {argv}")
        return subprocess.CompletedProcess(argv, code, "", "")

    def _start_tutor_script(self) -> int:
        """Interprets okae-vault-start-tutor: `set -e`, `a && b && exit 0`, systemctl restart/start."""
        errexit = False
        for ln in (V / "okae-vault-start-tutor").read_text().splitlines():
            ln = ln.strip()
            if not ln or ln.startswith("#"):
                continue
            if ln.startswith("set "):
                errexit = "e" in ln.split()[1]
                continue
            parts = [p.strip() for p in ln.split("&&")]
            for p in parts:
                if p.startswith("exit"):
                    return int(p.split()[1])
                w = [x for x in p.split() if not x.startswith("--")]
                if w[0] == "/usr/local/sbin/okae-vault":
                    ok = self._cli(w[1:]) == 0
                elif w[0] == "mountpoint":
                    ok = os.path.ismount(self._path(w[-1]))
                else:
                    assert w[0] == "systemctl" and w[1] in ("restart", "start"), p
                    ok = self.restart(w[2]) if w[1] == "restart" else self.start(w[2])
                if not ok:
                    if errexit and len(parts) == 1:
                        return 1
                    break
        return 0

    def boot(self) -> None:
        self.state, self.page, self.blocked = {}, None, None
        self.fs.reboot_into(self.fs.snapshot())
        shutil.rmtree(self.cfg.run_dir, ignore_errors=True)      # tmpfs
        txn, todo = set(self.enabled), list(self.enabled)
        while todo:
            n = todo.pop()
            for d in _vals(self.units.get(n, {}), "Requires") + _vals(self.units.get(n, {}), "Wants"):
                if d not in txn and d in self.units:
                    txn.add(d)
                    todo.append(d)
        left = set(txn)
        while left:
            ready = sorted(n for n in left if not (_after_closure(self.units, n) & left))
            n = (ready or sorted(left))[0]
            left.discard(n)
            if n in self.state or n == KIOSK:
                continue
            self.start(n)
            if self.blocked:
                return

    def outcome(self) -> str:
        if self.blocked:
            return "KEY PAGE HIDDEN BEHIND A WAITING START JOB"
        if self.state.get(TUTOR) == "active":
            if not self.volume_mounted():
                return "TUTOR WITH THE VOLUME NOT MOUNTED"
            return "TUTOR"
        if self.page is None:
            return "NOTHING ON PORT 3000"
        return "PAGE:" + _page_kind(self.page[1])

    def volume_mounted(self) -> bool:
        return bool(self.fs.open_name) and self.cfg.mountpoint in self.fs.mounts

    @staticmethod
    def _post(ctx, path, obj):
        return server.handle(server.Request("POST", path, {"Host": "localhost:3000", "Content-Type": "application/json"},
                                            json.dumps(obj).encode(), "127.0.0.1"), ctx)

    def person(self, plug_in, max_steps=10) -> str:
        restarted = False
        for _ in range(max_steps):
            out = self.outcome()
            if not out.startswith("PAGE:"):
                return out
            unit, ctx = self.page
            kind = _page_kind(ctx)
            if kind == "key":
                body = server.handle(server.Request("GET", "/", {"Host": "localhost:3000"}, b"", "127.0.0.1"), ctx).body
                key = re.search(r"<pre id=k>([A-Z2-7\-]+)</pre>", body.decode()).group(1)
                self.shown_keys.append(key)
                if self._post(ctx, "/api/vault/ack", {"confirm": key.replace("-", "")[-4:]}).status != 200:
                    return "PAGE:key (acknowledgement refused)"
            elif kind == "locked" and self.has_passphrase:
                r = self._post(ctx, "/api/vault/unlock", {"secret": P1})
                if r.status != 200:
                    return "PAGE:locked (passphrase refused)"
                if json.loads(r.body).get("key"):
                    continue                     # the same page now shows a new recovery key
            elif kind in ("locked", "setup", "stick") and not restarted and plug_in():
                restarted = True
                self.boot()
                continue
            else:
                return "PAGE:" + kind
            if ctx.done.is_set():
                if ctx.after_close:
                    ctx.after_close()
                if self.page and self.page[0] == unit and self.state.get(unit) == "active":
                    self.page = None             # the page's process returns; Restart= decides what comes back
                    self.state[unit] = "inactive"
                    if self.units[unit].get("Restart", ["no"])[-1] in ("always", "on-success"):
                        self.start(unit)
        return self.outcome()


def _page_kind(ctx) -> str:
    if ctx.mode == "reveal":
        return "key"
    body = server.handle(server.Request("GET", "/", {"Host": "localhost:3000"}, b"", "127.0.0.1"), ctx).body.decode()
    if ctx.mode == "locked" and "id=s" in body:
        return "locked"
    low = body.lower()
    if "do not erase" in low:
        return "fault"
    if "exactly one" in low:
        return "setup"
    if "stick" in low:
        return "stick"
    return ctx.mode


# ---- the 22 cells -------------------------------------------------------------------------------------------------
# F first boot finished, C container, B key book, M recovery key acknowledged, P passphrase slot, S stick plugged in.

def _cells():
    out = []
    for F in (0, 1):
        for S_ in (0, 1):
            for C_, B, M, P in ((0, 0, 0, 0), (1, 0, 0, 0)) + tuple((1, 1, m, p) for m in (0, 1) for p in (0, 1)):
                if F and not C_:
                    continue                      # an encrypted build cannot finish first boot without a volume
                out.append((F, C_, B, M, P, S_))
    return out


CELLS = _cells()
FAULT_CELLS = {c for c in CELLS if c[0] == 1 and c[1] == 1 and c[2] == 0}   # book lost after first boot


def _cell_id(c):
    return "F%d-C%d-B%d-M%d-P%d-S%d" % c


@pytest.fixture
def unseal(tmp_path):
    yield
    for root, dirs, _files in os.walk(tmp_path):
        for d in dirs:
            try:
                os.chmod(os.path.join(root, d), 0o700)
            except OSError:
                pass


def _boot_cell(tmp_path, monkeypatch, cell, boot=True):
    """Build the cell's card, header and stick; keep the provisioned stick aside when the cell has none plugged in;
    boot; let the person act. Returns (box, outcome of the first boot, outcome after the person acts)."""
    F, C_, B, M, P, S_ = cell
    monkeypatch.setenv("OKAE_VAULT_CONF", str(tmp_path / "etc" / "vault.conf"))
    cfg = _cfg(tmp_path)
    fs = FakeSystem(tmp_path)
    fs.sticks[STICK] = {}
    run = C.Runner(exec_fn=fs)
    monkeypatch.setattr(os.path, "ismount", lambda p: str(p) in fs.mounts)
    old_key = None
    if C_ and B:
        old_key = K.format_recovery_key(ops.provision(cfg, run, STICK))
        if P:
            ops.set_passphrase(cfg, run, None, P1)
        if M:
            ops.mark_recovery_shown(cfg)
        ops.close_all(cfg, run)
    elif C_ and not F:                            # a first boot cut by a power failure inside provisioning
        d = tmp_path / "count"
        d.mkdir()
        fs_c = FakeSystem(d)
        fs_c.sticks[STICK] = {}
        names, err = _run_cut(_cfg(d), fs_c, lambda c, r: ops.provision(c, r, STICK), None, d)
        assert not err, err
        _run_cut(cfg, fs, lambda c, r: ops.provision(c, r, STICK), names.index("cryptsetup luksAddKey") + 1, tmp_path)
    elif C_:                                      # first boot finished, then the key book was lost
        ops.provision(cfg, run, STICK)
        ops.mark_recovery_shown(cfg)
        ops.close_all(cfg, run)
        os.unlink(cfg.book_path)
    aside = (dict(fs.sticks.get(STICK, {})), fs.stick_labels.get(STICK))
    if not S_:
        fs.sticks.pop(STICK, None)
        fs.stick_labels.pop(STICK, None)
    box = Box(cfg, fs, bool(P), bool(F), monkeypatch)
    box.old_key = old_key

    def plug_in():
        if STICK in fs.sticks:
            return False
        fs.sticks[STICK] = dict(aside[0])
        if aside[1]:
            fs.stick_labels[STICK] = aside[1]
        return True
    if not boot:
        return box, None, None
    box.boot()
    first = box.outcome()
    return box, first, box.person(plug_in)


def _key_opens(box, text) -> bool:
    ops.close_all(box.cfg, box.run)
    key = K.parse_recovery_key(text)
    slot = S.load_book(box.cfg.book_path).of_kind("recovery")[0].index
    try:
        box.run.run(S._open_test(box.cfg.container, slot, "k"), {"k": key})
        return True
    except C.StepFailed:
        return False


def test_the_model_has_the_22_cells_of_the_deep_solve():
    assert len(CELLS) == 22 and len(set(CELLS)) == 22


@pytest.mark.parametrize("cell", CELLS, ids=_cell_id)
def test_every_boot_cell_ends_with_the_tutor_or_a_page(tmp_path, monkeypatch, unseal, cell):
    """The boot ends with the tutor or a page on port 3000 (never nothing, never a page hidden behind a waiting start
    job), and the person who does what the page asks reaches the tutor; the one exception is a key book lost after
    first boot, which ends on the fault page by design (no rule rebuilds it safely). Whenever the tutor runs, the
    recovery slot is acknowledged in the key book, the last key the person was shown opens it, and every key that
    was never acknowledged no longer opens."""
    box, first, final = _boot_cell(tmp_path, monkeypatch, cell)
    where = f"{_cell_id(cell)}: first boot -> {first}; after the person acts -> {final}; log tail {box.log[-6:]}"
    assert first == "TUTOR" or first.startswith("PAGE:"), where
    if cell in FAULT_CELLS:
        assert final == "PAGE:fault", where
        return
    assert final == "TUTOR", where
    assert not ops.recovery_unshown(box.cfg), where + " (tutor with an unacknowledged recovery slot)"
    held = box.shown_keys[-1] if box.shown_keys else box.old_key
    assert held and _key_opens(box, held), where + " (the key the person holds does not open)"
    for older in [k for k in [box.old_key] + box.shown_keys[:-1] if k and k != held]:
        assert not _key_opens(box, older), where + " (a key that was never acknowledged still opens)"


def test_fallback_page_has_no_condition_and_hard_dependencies_fail_over_to_it():
    """One fallback unit serves every page. It cannot skip itself (no Condition or Assert line), it excludes the tutor,
    its root step closes the volume before it decides a page, and its page process comes back if it exits. Every
    unit the tutor Requires fails over to it, and the start-tutor helper returns to it when the tutor cannot start."""
    units, _enabled = installed_units()
    assert DOOR in units, "no fallback unit is installed"
    u = units[DOOR]
    assert not [k for k in u if k.startswith(("Condition", "Assert"))], u
    assert TUTOR in _vals(u, "Conflicts")
    pre = u.get("ExecStartPre", [])
    assert pre and pre[0].startswith("+") and pre[0].split()[-1] == "door-prepare", pre
    src = (ROOT / "okae_vault" / "ops.py").read_text()
    body = src[src.index("def door_prepare"):]
    body = body[:body.index("\ndef ", 10)]
    assert body.index("close_all(") < body.index("return "), "the door closes the volume before it decides a page"
    assert u.get("Restart", ["no"])[-1] == "always", "a page process that exits must come back"
    servers = [n for n, uu in units.items() if any(" serve-" in c for c in uu.get("ExecStart", []))]
    assert servers == [DOOR], f"one page unit only, found {servers}"
    for req in _vals(units[TUTOR], "Requires"):
        assert DOOR in _vals(units[req], "OnFailure"), f"{req} is required by the tutor but does not fail over to the door"
    assert re.search(r"systemctl start (--no-block )?okae-vault-door\.service", (V / "okae-vault-start-tutor").read_text())


def test_no_start_job_before_the_tutor_or_kiosk_waits_on_a_person():
    """The deep solve's reveal deadlock: the kiosk waits for the tutor, which waited for a oneshot that serves the key
    page until someone acknowledges it, so the page never reached the HDMI screen."""
    units, _enabled = installed_units()
    for target in (TUTOR, KIOSK):
        for n in sorted(_after_closure(units, target)):
            assert n not in units or not _waits_on_a_person(units[n]), f"{target} waits for {n}, which waits for a person"


def test_unlock_unit_and_first_boot_are_ordered():
    units, _ = installed_units()
    assert FIRSTBOOT in _vals(units["okae-vault-unlock.service"], "After")


def test_firstboot_mirror_matches_the_script():
    t = (PI / "okae-firstboot.sh").read_text()
    block = t[t.index('if [ -e "$VAULT_FLAG" ]; then'):t.index("# --- 1. per-device DB encryption key")]
    assert 'if [ ! -e /etc/okae/vault.json ]; then' in block
    assert '"${#STICKS[@]}" -ne 1' in block and 'okae-vault provision --stick "${STICKS[0]}"' in block
    assert "elif ! mountpoint -q /srv/okae-vault; then" in block and "okae-vault unlock-auto --wait 20" in block


# ---- the re-issue, the acknowledgement on the slot, the gate --------------------------------------------------------

@pytest.mark.parametrize("route", ["stick", "passphrase"])
def test_unacknowledged_key_is_reissued_under_stick_or_passphrase_and_the_old_key_dies(tmp_path, monkeypatch, unseal,
                                                                                      route):
    """Issued, never acknowledged, the RAM copy lost at a reboot. With the stick the box shows a new key at boot;
    without it, the passphrase typed at the locked page does. Either way the page is the one-time key page, the new
    key opens, the old one no longer does, and acknowledging starts the tutor."""
    cell = (1, 1, 1, 0, 1, 1 if route == "stick" else 0)
    box, first, final = _boot_cell(tmp_path, monkeypatch, cell)
    assert first == ("PAGE:key" if route == "stick" else "PAGE:locked"), (first, box.log)
    assert final == "TUTOR", (final, box.log)
    assert box.shown_keys and box.shown_keys[-1] != box.old_key
    assert _key_opens(box, box.shown_keys[-1])
    assert not _key_opens(box, box.old_key), "the never-acknowledged key must die"


def test_tutor_never_starts_while_the_header_recovery_slot_is_unacknowledged(tmp_path, monkeypatch, unseal):
    """Probes C and D. The acknowledgement is a property of the recovery slot in the key book, born false in the same
    write that drops the old slot, so nothing outside the book (a marker file left by older code, or planted) can
    stand in for it: after a rotation whose new key nobody acknowledged, ensure-ready refuses."""
    monkeypatch.setenv("OKAE_VAULT_CONF", str(tmp_path / "etc" / "vault.conf"))
    cfg = _cfg(tmp_path)
    fs = FakeSystem(tmp_path)
    fs.sticks[STICK] = {}
    run = C.Runner(exec_fn=fs)
    monkeypatch.setattr(os.path, "ismount", lambda p: str(p) == cfg.mountpoint)
    ops.provision(cfg, run, STICK)
    ops.mark_recovery_shown(cfg)
    assert cli.main(["ensure-ready"], cfg=cfg, runner=run) == 0
    monkeypatch.setattr(cli, "_ask_tty", lambda prompt: "", raising=False)
    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))
    monkeypatch.setattr("sys.stdout.isatty", lambda: False, raising=False)
    assert cli.main(["rotate-recovery"], cfg=cfg, runner=run) == 0
    shutil.rmtree(cfg.run_dir, ignore_errors=True)                          # reboot: the new key's RAM copy is gone
    os.makedirs(cfg.state_dir, exist_ok=True)
    with open(os.path.join(cfg.state_dir, "recovery-shown"), "w") as fh:    # a stale or planted marker file
        fh.write("shown\n")
    assert cli.main(["ensure-ready"], cfg=cfg, runner=run) == 1
    rec = [s for s in json.loads(open(cfg.book_path).read())["slots"] if s["kind"] == "recovery"]
    assert rec and rec[0].get("acked") is False, "the new recovery slot is born unacknowledged in the key book"


def test_intent_writer_sets_0600_whatever_the_umask(tmp_path):
    """Referee F, K13: under a umask of 0277 the vault would write a 0400 record and then refuse its own record after
    a power cut. The writer's fchmod prevents it; this cell fails when the fchmod is removed."""
    cfg = _cfg(tmp_path)
    os.makedirs(cfg.state_dir, mode=0o700)          # the box's state directory exists (installer); only the umask is hostile
    old = os.umask(0o277)
    try:
        ops._write_intent(cfg, {"op": "provision", "uuid": "u", "container": cfg.container, "started": "t"})
    finally:
        os.umask(old)
    assert os.stat(ops.intent_path(cfg)).st_mode & 0o7777 == 0o600
    assert ops._read_intent(cfg)["uuid"] == "u"


def test_power_cut_at_every_step_of_the_acknowledgement_still_ends_with_the_tutor(tmp_path, monkeypatch, unseal):
    """Transition 3 cut by a power failure after each of its steps (the forked-child cut of the slice-1 tests): the
    next boot ends with the tutor or a page, the person reaches the tutor, the key they hold last opens, and any key
    shown but never acknowledged no longer opens."""
    def shown_key_box(d, m):
        box, _f, _x = _boot_cell(d, m, (1, 1, 1, 0, 0, 1), boot=False)
        box.boot()
        assert box.outcome() == "PAGE:key", box.log
        key = box.page[1].reveal_text
        box.shown_keys.append(key)
        return box, key

    d0 = tmp_path / "count"
    d0.mkdir()
    with monkeypatch.context() as m:
        box, key = shown_key_box(d0, m)
        steps, err = _run_cut(box.cfg, box.fs, lambda c, r: ops.helper_ack(c, r, key[-4:]), None, d0)
    assert not err and len(steps) >= 3, (steps, err)
    failures = []
    for k in range(1, len(steps) + 1):
        d = tmp_path / f"k{k}"
        d.mkdir()
        with monkeypatch.context() as m:
            box, key = shown_key_box(d, m)
            _run_cut(box.cfg, box.fs, lambda c, r: ops.helper_ack(c, r, key[-4:]), k, d)
            box.boot()
            first = box.outcome()
            final = box.person(lambda: False)
            where = f"cut after step {k} of {len(steps)} ({steps[k - 1]}): first {first}, final {final}"
            try:
                assert first == "TUTOR" or first.startswith("PAGE:"), where
                assert final == "TUTOR", where
                assert _key_opens(box, box.shown_keys[-1]), where + " (the key the person holds does not open)"
                for older in box.shown_keys[:-1]:
                    assert not _key_opens(box, older), where + " (a key never acknowledged still opens)"
            except AssertionError as e:
                failures.append(str(e))
    assert not failures, "\n".join(failures)



# ---- referee I (D-1b): the restart after a terminal rotation, the mount invariant, core dumps ---------------------

@pytest.mark.parametrize("cell", [(1, 1, 1, 1, 1, 0), (1, 1, 1, 1, 1, 1), (1, 1, 1, 1, 0, 1)], ids=_cell_id)
def test_confirmed_terminal_rotation_while_the_tutor_runs_ends_with_the_tutor(tmp_path, monkeypatch, unseal, cell):
    """Referee I, point 1: the tutor runs; the deploying team rotates the recovery key at a terminal (with the
    passphrase, or the stick) and types the last four characters back. The helper the CLI then runs must bring the
    tutor back with the volume still open: it must not stop the unit whose ExecStop closes the volume. The model runs
    ExecStop on every stop, as systemd does."""
    box, first, final = _boot_cell(tmp_path, monkeypatch, cell)
    assert final == "TUTOR", (final, box.log)
    seen = []

    def type_last_four(prompt):
        import re as _re
        keys = _re.findall(r"[A-Z2-7]{4}(?:-[A-Z2-7]{4}){13}", "".join(seen))
        return keys[-1].replace("-", "")[-4:] if keys else ""
    monkeypatch.setattr(cli, "_ask_tty", type_last_four)

    class Tee(io.StringIO):
        def isatty(self):
            return True

        def write(self, t):
            seen.append(t)
            return super().write(t)
    old = sys.stdout
    sys.stdout = Tee()
    try:
        authority = {"authority": P1} if cell[4] else {}
        code = box._cli(["rotate-recovery"], json.dumps(authority))
    finally:
        sys.stdout = old
    assert code == 0, box.log
    assert not ops.recovery_unshown(box.cfg), "the terminal confirmation was recorded on the slot"
    assert box.outcome() == "TUTOR", (box.outcome(), box.log[-8:])


def test_tutor_never_runs_without_the_volume_mounted_by_construction():
    """Referee I, point 2 (mutant R3): the tutor Requires and is ordered after the gate; the gate's command is
    ensure-ready, which refuses an unmounted volume; the start-tutor helper checks the mount itself and runs the gate
    before it starts the tutor."""
    units, _ = installed_units()
    tutor = units[TUTOR]
    assert "okae-vault-ready.service" in _vals(tutor, "Requires") and "okae-vault-ready.service" in _vals(tutor, "After")
    assert units["okae-vault-ready.service"]["ExecStart"] == ["/usr/local/sbin/okae-vault ensure-ready"]
    src = (ROOT / "okae_vault" / "ops.py").read_text()
    er = src[src.index("def ensure_ready"):]
    er = er[:er.index("\ndef ")]
    assert "if not os.path.ismount(cfg.mountpoint):\n            return 1" in er
    script = [ln.strip() for ln in (V / "okae-vault-start-tutor").read_text().splitlines()
              if ln.strip() and not ln.startswith("#")]
    start = [ln for ln in script if "systemctl" in ln and "edtech-tutor.service" in ln]
    assert start, script
    for ln in start:
        before = ln[:ln.index("edtech-tutor.service")]
        assert "mountpoint -q " + DEFAULT.mountpoint + " &&" in before, ln
        assert "/usr/local/sbin/okae-vault ensure-ready &&" in before, ln
        assert "systemctl restart okae-vault-ready" not in ln, "restarting the gate runs its ExecStop: the volume closes"


def test_tutor_with_the_volume_unmounted_is_caught_by_the_model(tmp_path, monkeypatch, unseal):
    """The model's own check of the Safe invariant bites: a gate that lets the tutor start with the volume closed is
    reported, not counted as the tutor."""
    box, first, final = _boot_cell(tmp_path, monkeypatch, (1, 1, 1, 1, 1, 1))
    assert final == "TUTOR"
    ops.close_all(box.cfg, box.run)
    assert box.outcome() == "TUTOR WITH THE VOLUME NOT MOUNTED"


def test_key_page_process_cannot_dump_core():
    """Referee I, P2: the door process holds the recovery key in memory while the key page is up; a crash must not
    write that memory to the card."""
    units, _ = installed_units()
    assert units[DOOR].get("LimitCORE") == ["0"]


def test_stopping_the_gate_closes_the_volume(tmp_path, monkeypatch, unseal):
    """A clean power-down stops okae-vault-ready after the tutor, and its ExecStop closes the volume. This is why the
    start-tutor helper must never restart the gate (referee I), and the model must run it (it does)."""
    units, _ = installed_units()
    assert units["okae-vault-ready.service"].get("ExecStop") == ["/usr/local/sbin/okae-vault close"]
    box, _first, final = _boot_cell(tmp_path, monkeypatch, (1, 1, 1, 1, 0, 1))
    assert final == "TUTOR" and box.volume_mounted()
    box.stop("okae-vault-ready.service")
    assert box.state.get(TUTOR) == "inactive" and not box.volume_mounted()
