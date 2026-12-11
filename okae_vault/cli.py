"""Command line for the root helper and for provisioning. Installed root-owned as /usr/local/sbin/okae-vault.

Secrets are read from stdin as one JSON object, never from argv, so they cannot show up in `ps` or a shell history:
  {"authority": "<passphrase or recovery key; omit to use a plugged-in stick>", "new": "<new passphrase>"}
`--dry-run` prints every command with secrets shown as <fd:name> and changes nothing.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

from . import commands as C
from . import ops
from . import state as ST
from .config import VaultConfig
from .keys import format_recovery_key


def _stdin_json() -> dict:
    raw = sys.stdin.read(4096)
    if not raw.strip():
        return {}
    d = json.loads(raw)
    if not isinstance(d, dict):
        raise ValueError("stdin must be a JSON object")
    return d


def _show_recovery_once(cfg, runner, rec, a, out) -> None:
    """Show a new recovery key once (terminal) or hand it to the one-time page; shared by rotate and activation."""
    try:
        if not a.dry_run:
            if sys.stdout.isatty():
                # the deploying team runs this at its own terminal: show the new key there, once, and nowhere
                # else; it counts as acknowledged only when its last four characters are typed back (D-1)
                print("New recovery key (shown once; write it down now, it is not stored anywhere):")
                print("  " + format_recovery_key(rec))
                sys.stdout.flush()
                acked = False
                for _ in range(3):
                    typed = _ask_tty("Type the last four characters of the key to confirm you wrote it down: ")
                    if ops._confirms(rec, typed):
                        acked = ops.acknowledge_recovery(cfg, runner, rec)
                        break
                res = {"recovery_key": "shown once on this terminal", "acknowledged": acked}
                if not acked:
                    res["next"] = "not confirmed: the device shows a new key on its own screen at the next start"
                out(res)
            else:
                ops.reveal_write(cfg, rec)
                out({"recovery_key": "written for the one-time page on the device screen"})
            _restart_tutor(runner)    # D-1: the tutor runs again, or the door shows the key page
    finally:
        rec.zero()


MAX_STDIN_JSON = 4096


def stdin_json_call(cfg: VaultConfig, runner: C.Runner, raw: bytes) -> tuple[int, dict]:
    """The teacher console's one root call (activate-starter --stdin-json; systemd hands it the tutor's socket as stdin
    and stdout). Input: exactly one JSON object with exactly one key, {"new": <passphrase>} or {"ack": <last four>}.
    Output: one JSON object, one of
      {"ok": true, "activated": true, "recovery_key": "<grouped key>"}     exit 0 (the key is shown once by the page)
      {"ok": true, "acknowledged": true}                                   exit 0
      {"ok": false, "error": "not_confirmed"}                              exit 3
      {"ok": false, "error": "bad_request" | "refused" | "device_error" | "not_allowed", "message"?: <reason>}  exit 2
    Never a passphrase, the starter key or a traceback. Never restarts the tutor: the tutor is the caller."""
    try:
        if len(raw) > MAX_STDIN_JSON:
            raise ValueError("too long")
        d = json.loads(raw.decode("utf-8"))
        if not isinstance(d, dict) or len(d) != 1 or not (set(d) <= {"new", "ack"}):
            raise ValueError("shape")
        (field, value), = d.items()
        if not isinstance(value, str) or len(value) > 512:
            raise ValueError("value")
    except (ValueError, UnicodeDecodeError):
        return 2, {"ok": False, "error": "bad_request"}
    try:
        if field == "ack":
            if ops.helper_ack(cfg, runner, value):
                return 0, {"ok": True, "acknowledged": True}
            return 3, {"ok": False, "error": "not_confirmed"}
        rec = ops.activate_starter(cfg, runner, value)
    except C.StepFailed:
        return 2, {"ok": False, "error": "device_error"}
    except ops.VaultError as e:
        return 2, {"ok": False, "error": "refused", "message": str(e)[:300]}
    except Exception as e:  # noqa: BLE001 - the page gets an honest code, the journal gets the type only
        print(f"okae-vault: {type(e).__name__}", file=sys.stderr)
        return 2, {"ok": False, "error": "device_error"}
    try:
        text = format_recovery_key(rec)
        try:
            ops.stash_for_ack(cfg, rec)
        except OSError:
            pass                       # the page still shows it; without the RAM copy the ack fails and D-1 re-issues
    finally:
        rec.zero()
    return 0, {"ok": True, "activated": True, "recovery_key": text}


def _peer_allowed(cfg: VaultConfig) -> bool:
    """When stdin is a socket (systemd Accept=yes), only root or the tutor's own user may be on the other end. The
    socket's mode already says so; this is the second check. Not a socket (a root terminal, a test): allowed."""
    import socket as _s
    import struct
    fd = os.dup(0)
    try:
        sk = _s.socket(fileno=fd)
    except OSError:
        os.close(fd)
        return True
    try:
        if not hasattr(_s, "SO_PEERCRED"):
            return False
        _pid, uid, _gid = struct.unpack("3i", sk.getsockopt(_s.SOL_SOCKET, _s.SO_PEERCRED, struct.calcsize("3i")))
        if uid == 0:
            return True
        import pwd
        try:
            return bool(cfg.owner) and uid == pwd.getpwnam(cfg.owner).pw_uid
        except KeyError:
            return False
    finally:
        sk.close()                     # closes the duplicate only; fd 0 stays open for the request


def main(argv=None, cfg: VaultConfig | None = None, runner: C.Runner | None = None) -> int:
    ap = argparse.ArgumentParser(prog="okae-vault")
    ap.add_argument("--dry-run", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("migrate", "migrate-undo", "migrate-finalize", "status", "ensure-ready", "helper-unlock", "close",
                 "door-prepare", "serve-door", "rotate-recovery", "set-passphrase", "retire", "provision-starter"):
        sub.add_parser(name)
    p = sub.add_parser("activate-starter")
    p.add_argument("--stdin-json", action="store_true",
                   help="the teacher console's call: one JSON object in, one JSON object out (see stdin_json_call)")
    p = sub.add_parser("unlock-auto")
    p.add_argument("--wait", type=int, default=0, help="seconds to wait for a USB stick to appear")
    p = sub.add_parser("provision")
    p.add_argument("--stick", required=True, help="the FAT-formatted USB stick, for example /dev/sda1")
    p = sub.add_parser("add-stick")
    p.add_argument("--stick", required=True)
    p.add_argument("--label", default="School stick")
    p = sub.add_parser("revoke-stick")
    p.add_argument("--id", required=True)
    a = ap.parse_args(argv)

    cfg = cfg or VaultConfig.from_env()
    runner = runner or C.Runner(dry_run=a.dry_run, out=print)
    out = lambda o: print(json.dumps(o))  # noqa: E731
    if a.cmd == "activate-starter" and a.stdin_json:
        if not _peer_allowed(cfg):
            code, res = 2, {"ok": False, "error": "not_allowed"}
        else:
            code, res = stdin_json_call(cfg, runner, sys.stdin.buffer.read(MAX_STDIN_JSON + 1))
        out(res)
        sys.stdout.flush()
        return code
    try:
        if a.cmd == "status":
            out(ops.status(cfg, runner))
        elif a.cmd == "provision":
            rec = ops.provision(cfg, runner, a.stick)
            if not a.dry_run:
                ops.reveal_write(cfg, rec)
            out({"provisioned": True, "recovery_key": "shown once on the device screen" if not a.dry_run else "dry run"})
        elif a.cmd == "unlock-auto":
            if not a.dry_run and ops.is_open(cfg, runner) and os.path.ismount(cfg.mountpoint):
                out({"unlocked": True})          # first boot already opened it: running twice is not an error
                return 0
            sid = ops.unlock_with_sticks(cfg, runner, a.wait)
            how = "stick" if sid else None
            if not sid and ops.unlock_with_starter(cfg, runner):
                how = "factory starter key"   # unattended until activation replaces it; the app shows the red banner
            if how:
                ops.mount_and_bind(cfg, runner)
            out({"unlocked": bool(how)})
            return 0 if how else 1
        elif a.cmd == "helper-unlock":
            # The door page's one helper (through sudo, exactly as the sudo rule names it); the secret arrives on stdin.
            # {"secret": ...}: 0 opened and mounted, 3 does not open, 4 opened but the recovery key was not
            # acknowledged, so a new one was issued for the one-time page. {"ack": "<last four>"}: 0 acknowledged and
            # mounted, 3 not confirmed.
            d = _stdin_json()
            if "ack" in d:
                return 0 if ops.helper_ack(cfg, runner, str(d.get("ack") or "")) else 3
            r = ops.helper_unlock(cfg, runner, str(d.get("secret") or ""))
            return {ops.OPENED: 0, ops.KEY_ISSUED: 4}.get(r, 3)
        elif a.cmd == "door-prepare":       # the door unit's root step (ExecStartPre=+), before its page is served
            door = ops.door_prepare(cfg, runner)
            if not a.dry_run:
                ops.write_door(cfg, door)
            out({"door": door["mode"]})
        elif a.cmd == "ensure-ready":
            # D-1 slice 1: resolves an interrupted change first; refuses on drift, an unacknowledged key or a fault
            code, msg = ops.ensure_ready(cfg, runner)
            if msg:
                print(f"okae-vault: {msg}", file=sys.stderr)
            return code
        elif a.cmd in ("migrate", "migrate-undo", "migrate-finalize"):
            from . import migrate as M
            active = lambda: subprocess.run(["systemctl", "is-active", "--quiet", "edtech-tutor"]).returncode == 0  # noqa: E731
            if a.cmd == "migrate":
                out({"migrated": [h["name"] for h in M.migrate(cfg, runner, active)["holds"]]})
            elif a.cmd == "migrate-undo":
                M.undo(cfg, runner, active)
                out({"undone": True})
            else:
                out({"plaintext_files_removed": M.finalize(cfg)})
        elif a.cmd == "close":
            ops.close_all(cfg, runner)
        elif a.cmd == "add-stick":
            d = _stdin_json()
            sid = ops.add_stick(cfg, runner, d.get("authority"), a.stick, a.label)
            out({"added": sid})
        elif a.cmd == "revoke-stick":
            ops.revoke_stick(cfg, runner, _stdin_json().get("authority"), a.id)
            out({"revoked": a.id})
        elif a.cmd == "set-passphrase":
            d = _stdin_json()
            ops.set_passphrase(cfg, runner, d.get("authority"), d.get("new", ""))
            out({"passphrase": "set"})
        elif a.cmd == "rotate-recovery":
            rec = ops.rotate_recovery(cfg, runner, _stdin_json().get("authority"))
            _show_recovery_once(cfg, runner, rec, a, out)
        elif a.cmd == "provision-starter":
            # first boot of a shipped card with no stick: this card's own volume, unlocked by the factory starter key
            ops.provision_starter(cfg, runner)
            out({"provisioned": True, "unlock": "factory starter key (replace it: okae-vault activate-starter)"})
        elif a.cmd == "activate-starter":
            # the activator's new passphrase arrives on stdin as {"new": ...}; never on a command line
            rec = ops.activate_starter(cfg, runner, _stdin_json().get("new", ""))
            _show_recovery_once(cfg, runner, rec, a, out)
        elif a.cmd == "retire":
            ops.retire(cfg, runner, _stdin_json().get("confirm", ""))
            out({"retired": True})
        elif a.cmd == "serve-door":
            return _serve_door(cfg, runner)
    except (ops.VaultError, C.StepFailed, __import__("okae_vault.migrate", fromlist=["x"]).MigrationError) as e:
        print(f"okae-vault: {e}", file=sys.stderr)
        return 2
    except (ValueError, OSError) as e:
        print(f"okae-vault: {type(e).__name__}", file=sys.stderr)
        return 2
    return 0


START_TUTOR = "/usr/local/sbin/okae-vault-start-tutor"
HELPER = ["/usr/local/sbin/okae-vault", "helper-unlock"]


def _ask_tty(prompt: str) -> str:  # pragma: no cover  (a person at a terminal; tests replace it)
    try:
        with open("/dev/tty", "r+", encoding="utf-8") as t:
            t.write(prompt)
            t.flush()
            return t.readline().strip()
    except OSError:
        return ""


def _restart_tutor(runner: C.Runner) -> None:
    """After a terminal rotation or acknowledgement: the gate is checked again and the tutor started, or the door
    takes port 3000 (the key page, the locked page). Exit 1 from the helper means the door took over."""
    try:
        runner.run(C.Step("restart the tutor behind its gate (or bring up the door page)", (START_TUTOR,)))
    except C.StepFailed:
        pass


def door_context(cfg: VaultConfig, runner: C.Runner):
    """The page the door serves, from what door-prepare (root) decided. Runs as the unprivileged page user; every
    privileged act goes through the page's two sudo commands, exactly as the sudo rule names them. None: no page
    (the tutor was started)."""
    from . import server
    door = ops.read_door(cfg)
    mode = door["mode"]

    def start_tutor():
        subprocess.run(["sudo", "-n", START_TUTOR], timeout=120)

    def helper(payload: dict) -> int:
        p = subprocess.run(["sudo", "-n", *HELPER], input=json.dumps(payload), capture_output=True, text=True,
                           timeout=180)
        return p.returncode

    def ack(typed: str) -> bool:
        return helper({"ack": typed}) == 0

    if mode == "tutor":
        start_tutor()
        return None
    if mode == "locked":
        ctx = server.Context(mode="locked")
        ctx.limiter = ST.RateLimiter(ST.FileStore(cfg.attempts_path), __import__("time").time)

        def unlock(secret: str):
            code = helper({"secret": secret})
            if code == 0:
                return True
            if code == 3:
                return False
            if code == 4:
                return "key"                 # a new recovery key was issued: this page now shows it
            raise RuntimeError("helper failed")
        ctx.unlock = unlock
        ctx.load_reveal = lambda: ops.read_page_key(cfg)
        ctx.ack = ack
        ctx.after_close = start_tutor
        return ctx
    if mode == "key":
        try:
            text = ops.read_page_key(cfg)
        except OSError:
            return server.Context(mode="notice", notice_title="This device needs help",
                                  notice_text="The recovery key page could not be prepared. Restart the device; "
                                              + ops.FAULT_HELP + ".")
        ctx = server.Context(mode="reveal", reveal_text=text)
        ctx.ack = ack
        ctx.after_close = start_tutor
        return ctx
    return server.Context(mode="notice", notice_title=door["title"], notice_text=door["message"])


def _serve_door(cfg: VaultConfig, runner: C.Runner) -> int:
    from . import server
    ctx = door_context(cfg, runner)
    if ctx is not None:
        server.serve(ctx, "0.0.0.0", int(os.environ.get("OKAE_VAULT_PORT", "3000")))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
