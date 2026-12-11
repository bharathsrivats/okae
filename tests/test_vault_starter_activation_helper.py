"""The root side of activating a shipped card from the teacher console (owner's decision, 2026-12-11).

The tutor runs unprivileged and inside a systemd sandbox (NoNewPrivileges=true, an empty capability bounding set,
ProtectSystem=strict, PrivateDevices=true), so sudo cannot run from it and cryptsetup could not see the volume even
if it did. The narrowest root path is therefore a socket-activated unit: the tutor connects to one root-owned Unix
socket (mode 0660, the tutor's group), writes one JSON object, and systemd runs exactly one fixed command,
`/usr/local/sbin/okae-vault activate-starter --stdin-json`, with that socket as its stdin and stdout. Nothing the web
sends can reach an argv. These tests hold the state file the app reads, the JSON contract, and the units statically.
The starter value is generated per test; no real starter key appears here."""
import json
import os
import re
import secrets
import stat
from pathlib import Path

import pytest

from okae_vault import cli
from okae_vault import commands as C
from okae_vault import keys as K
from okae_vault import ops
from okae_vault import slots as S
from okae_vault.config import VaultConfig
from okae_vault.wordlist import WORDS
from tests.vault_fakes import FakeSystem

ROOT = Path(__file__).resolve().parent.parent
VAULT = ROOT / "deploy" / "pi" / "vault"
NEW = "river lantern maple 4821"
FIXED = "/usr/local/sbin/okae-vault activate-starter --stdin-json"


def _starter():
    return " ".join(secrets.choice(WORDS) for _ in range(6)) + " " + str(secrets.randbelow(900) + 100)


def _cfg(tmp_path):
    return VaultConfig(container=str(tmp_path / "var" / "vault.img"), mountpoint=str(tmp_path / "srv"),
                       state_dir=str(tmp_path / "state"), book_path=str(tmp_path / "etc" / "vault.json"),
                       run_dir=str(tmp_path / "run"), repo_dir=str(tmp_path / "repo"), size_mib=8,
                       etc_dir=str(tmp_path / "etc"), env_file=str(tmp_path / "etc" / "vault.env"),
                       flag_file=str(tmp_path / "encrypt.flag"), starter_file=str(tmp_path / "etc" / "starter.key"),
                       starter_state=str(tmp_path / "etc" / "starter.active"))


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("OKAE_VAULT_CONF", str(tmp_path / "etc" / "vault.conf"))
    cfg = _cfg(tmp_path)
    fs = FakeSystem(tmp_path)
    st = _starter()
    os.makedirs(cfg.etc_dir, exist_ok=True)
    Path(cfg.starter_file).write_text(st + "\n")
    os.chmod(cfg.starter_file, 0o600)
    yield cfg, fs, C.Runner(exec_fn=fs), st
    for root, dirs, _files in os.walk(tmp_path):
        for d in dirs:
            try:
                os.chmod(os.path.join(root, d), 0o700)
            except OSError:
                pass


def _call(cfg, run, payload):
    raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    return cli.stdin_json_call(cfg, run, raw)


# ---- the state file the app reads without root ---------------------------------------------------------------------

def test_provision_starter_writes_a_world_readable_state_file_that_holds_no_key(env):
    cfg, fs, run, st = env
    ops.provision_starter(cfg, run)
    assert os.path.exists(cfg.starter_state_path)
    assert stat.S_IMODE(os.stat(cfg.starter_state_path).st_mode) == 0o644, "the unprivileged app must be able to see it"
    body = Path(cfg.starter_state_path).read_text()
    for w in st.split():
        assert w not in body.split(), "the state file must not carry any part of the starter key"


def test_state_file_is_written_before_the_volume_exists(env):
    """Fail closed: if first boot dies part way, the app must already be locked."""
    cfg, fs, run, st = env
    seen = {}
    real = fs.__call__

    def spy(argv, pass_fds=()):
        if not seen and any("luksFormat" in a for a in argv):
            seen["state_at_format"] = os.path.exists(cfg.starter_state_path)
        return real(argv, pass_fds)
    ops.provision_starter(cfg, C.Runner(exec_fn=spy))
    assert seen.get("state_at_format") is True


def test_activation_removes_the_state_file_and_a_refusal_keeps_it(env):
    cfg, fs, run, st = env
    ops.provision_starter(cfg, run)
    code, out = _call(cfg, run, {"new": st})
    assert code == 2 and out["ok"] is False and os.path.exists(cfg.starter_state_path)
    code, out = _call(cfg, run, {"new": NEW})
    assert code == 0 and out["ok"] is True, out
    assert not os.path.exists(cfg.starter_state_path) and not os.path.exists(cfg.starter_file)


# ---- the JSON contract ----------------------------------------------------------------------------------------------

def test_activation_returns_a_wellformed_recovery_key_that_opens_the_volume(env):
    cfg, fs, run, st = env
    ops.provision_starter(cfg, run)
    code, out = _call(cfg, run, {"new": NEW})
    assert code == 0 and set(out) == {"ok", "activated", "recovery_key"}
    assert re.fullmatch(r"[A-Z2-7]{4}(?:-[A-Z2-7]{4}){13}", out["recovery_key"])
    ops.close_all(cfg, run)
    assert ops.unlock_with_secret(cfg, run, out["recovery_key"]) is True
    ops.close_all(cfg, run)
    assert ops.unlock_with_secret(cfg, run, st) is False, "the starter opens nothing after activation"
    assert ops.unlock_with_secret(cfg, run, NEW) is True


def test_ack_needs_the_last_four_and_then_marks_the_recovery_key_acknowledged(env):
    cfg, fs, run, st = env
    ops.provision_starter(cfg, run)
    _code, out = _call(cfg, run, {"new": NEW})
    key = out["recovery_key"].replace("-", "")
    assert S.load_book(cfg.book_path).of_kind("recovery")[0].acked is False
    wrong = "AAAA" if key[-4:] != "AAAA" else "BBBB"
    assert _call(cfg, run, {"ack": wrong}) == (3, {"ok": False, "error": "not_confirmed"})
    assert S.load_book(cfg.book_path).of_kind("recovery")[0].acked is False
    code, res = _call(cfg, run, {"ack": key[-4:].lower()})
    assert code == 0 and res == {"ok": True, "acknowledged": True}
    assert S.load_book(cfg.book_path).of_kind("recovery")[0].acked is True
    assert not os.path.exists(cfg.reveal_file), "the RAM copy is wiped once acknowledged"
    assert _call(cfg, run, {"ack": key[-4:]})[0] == 3, "a second ack has nothing to confirm"


@pytest.mark.parametrize("raw", [
    b"", b"not json", b"[1,2]", b'"x"', b'{"new": 5}', b'{"new": "a", "ack": "b"}', b'{"other": "x"}',
    b'{"new": "' + b"a1" * 3000 + b'"}', b"\xff\xfe",
])
def test_malformed_input_is_refused_and_changes_nothing(env, raw):
    cfg, fs, run, st = env
    ops.provision_starter(cfg, run)
    slots = dict(fs.slots)
    code, out = _call(cfg, run, raw)
    assert code == 2 and out == {"ok": False, "error": "bad_request"}
    assert fs.slots == slots and os.path.exists(cfg.starter_state_path) and os.path.exists(cfg.starter_file)


def test_weak_passphrases_are_refused_with_the_policy_reason_and_no_secret_in_the_answer(env):
    cfg, fs, run, st = env
    ops.provision_starter(cfg, run)
    for bad in ("short1", "abcdefghijklmnop", "password1234", st.upper(), "  " + st + " "):
        code, out = _call(cfg, run, {"new": bad})
        assert code == 2 and out["ok"] is False and out["error"] == "refused", out
        blob = json.dumps(out)
        assert bad.strip() not in blob and st not in blob
    assert ops.starter_active(cfg)


def test_a_device_fault_is_reported_as_device_error_without_a_traceback(env):
    cfg, fs, run, st = env
    ops.provision_starter(cfg, run)

    def broken(argv, pass_fds=()):
        return C.Result(1, "", "boom")
    code, out = _call(cfg, C.Runner(exec_fn=broken), {"new": NEW})
    assert code == 2 and out["ok"] is False and out["error"] in ("device_error", "refused")
    assert os.path.exists(cfg.starter_state_path), "a failed activation leaves the lock in place"


def test_no_secret_on_any_command_line_through_the_json_path(env):
    cfg, fs, run, st = env
    ops.provision_starter(cfg, run)
    _code, out = _call(cfg, run, {"new": NEW})
    blob = b"\0".join(a.encode() for argv in fs.argv_log for a in argv)
    for secret in (st.encode(), NEW.encode(), out["recovery_key"].encode(), out["recovery_key"].replace("-", "").encode()):
        assert secret not in blob


def test_cli_stdin_json_mode_prints_exactly_one_json_line(env, monkeypatch, capsys):
    cfg, fs, run, st = env
    ops.provision_starter(cfg, run)
    import io
    monkeypatch.setattr(cli.sys, "stdin", io.TextIOWrapper(io.BytesIO(json.dumps({"new": NEW}).encode())))
    rc = cli.main(["activate-starter", "--stdin-json"], cfg=cfg, runner=run)
    lines = [ln for ln in capsys.readouterr().out.splitlines() if ln.strip()]
    assert rc == 0 and len(lines) == 1 and json.loads(lines[0])["ok"] is True


def test_cli_stdin_json_mode_never_restarts_the_tutor_it_answers(env, monkeypatch):
    """The caller is the tutor: restarting it would cut the answer and lose the one-time key."""
    cfg, fs, run, st = env
    ops.provision_starter(cfg, run)
    called = []
    monkeypatch.setattr(cli, "_restart_tutor", lambda r: called.append(1))
    cli.stdin_json_call(cfg, run, json.dumps({"new": NEW}).encode())
    assert called == []


# ---- the units: one fixed command, nothing else --------------------------------------------------------------------

def _unit(name):
    return (VAULT / "systemd" / name).read_text(encoding="utf-8")


def _directives(text):
    out = []
    for ln in text.splitlines():
        ln = ln.strip()
        if ln and not ln.startswith(("#", ";", "[")):
            k, _, v = ln.partition("=")
            out.append((k.strip(), v.strip()))
    return out


def test_service_runs_exactly_one_fixed_command_with_the_socket_as_stdin():
    d = _directives(_unit("okae-vault-activate@.service"))
    execs = [v for k, v in d if k.startswith("Exec")]
    assert execs == [FIXED], "exactly one Exec line, the fixed command, no prefix, no other step"
    assert "%" not in FIXED and "$" not in FIXED, "no systemd specifier or variable can put caller data in argv"
    kv = dict(d)
    assert kv.get("StandardInput") == "socket" and kv.get("StandardOutput") == "socket"
    assert kv.get("User", "root") == "root"
    assert "Environment" not in kv and "EnvironmentFile" not in kv, "the caller cannot shape the environment"
    assert "RuntimeMaxSec" in kv


def test_socket_is_root_owned_group_only_one_connection_at_a_time():
    kv = dict(_directives(_unit("okae-vault-activate.socket")))
    assert kv["ListenStream"] == "/run/okae-vault-activate.sock"
    assert kv["SocketUser"] == "root" and kv["SocketMode"] == "0660"
    assert kv["SocketGroup"] == "@@APPGROUP@@", "filled with the tutor's group at install, never a wide group"
    assert kv["Accept"] == "yes" and kv["MaxConnections"] == "1"


def test_installer_fills_the_group_refuses_root_and_enables_the_socket():
    t = (VAULT / "install_vault.sh").read_text(encoding="utf-8")
    assert "okae-vault-activate.socket" in t and "okae-vault-activate@.service" in t
    assert "@@APPGROUP@@" in t and "enable okae-vault-activate.socket" in t
    assert re.search(r'APPGROUP.*=.*stat -c .%G', t), "the group comes from the installed repository's owner"
    assert 'refusing: the application group' in t


def test_build_image_installs_the_vault_support_that_carries_the_socket():
    t = (ROOT / "deploy" / "pi" / "build_image.sh").read_text(encoding="utf-8")
    assert "vault/install_vault.sh" in t


def test_no_new_sudo_rule_widens_the_tutor():
    """The existing door rule is the only sudo rule, and it does not name the tutor's user or activate-starter."""
    rules = [p for p in VAULT.iterdir() if p.name.startswith("sudoers")]
    assert [p.name for p in rules] == ["sudoers-okae-vault"]
    body = rules[0].read_text(encoding="utf-8")
    assert "activate-starter" not in body
    grants = [ln for ln in body.splitlines() if "NOPASSWD" in ln]
    assert len(grants) == 1 and grants[0].split()[0] == "okae-vault"


def test_the_tutor_sandbox_is_not_loosened():
    t = (ROOT / "deploy" / "pi" / "systemd" / "edtech-tutor.service").read_text(encoding="utf-8")
    for need in ("NoNewPrivileges=true", "RestrictSUIDSGID=true", "CapabilityBoundingSet=", "ProtectSystem=strict",
                 "PrivateDevices=true"):
        assert need in t
    drop = (VAULT / "dropins" / "edtech-tutor-10-vault.conf").read_text(encoding="utf-8")
    assert "NoNewPrivileges" not in drop and "CapabilityBoundingSet" not in drop
