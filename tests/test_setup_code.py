"""The first-boot wizard needs a one-time setup code from any device that is not the kit itself.

Threat model R-8 (2026-11-10): on a kit installed with setup.sh there is no teacher yet, and the first
device on the classroom Wi-Fi to open /setup became the teacher; the Wi-Fi password was the only gate.
Now the kit holds a one-time code (shown at the end of installation, readable on the device). A request
from the kit's own screen (loopback, no forwarding header) needs no code: whoever is at the device has it
in their hands. Everything else must present the code. Fail closed: a missing, unreadable or empty code
file never lets a remote visitor through. Each scenario runs on a fresh database in a subprocess, so
"no teacher yet" is real."""
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from app.services import setup_token as st

ROOT = Path(__file__).resolve().parent.parent
GOOD = {"name": "Ms Rivera", "password": "CorrectHorse42x"}
REMOTE = "192.168.4.23"

_DRIVER = textwrap.dedent("""
    import json, os, stat, sys
    from app.main import app
    from app.models.database import standalone_db
    steps = json.loads(sys.argv[1])
    tok_path = os.environ["OKAE_SETUP_TOKEN_FILE"]
    c = app.test_client()
    c.set_cookie("okae_csrf", "tok_sc")
    out = []
    def admins():
        with standalone_db() as conn:
            return conn.execute("SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0]
    def token():
        try:
            return open(tok_path, encoding="utf-8").read().strip()
        except OSError:
            return None
    for s in steps:
        env = {"REMOTE_ADDR": s.get("addr", "127.0.0.1")}
        headers = {"X-CSRF-Token": "tok_sc", **s.get("headers", {})}
        if s["do"] == "get":
            r = c.get("/setup", environ_base=env, headers=s.get("headers", {}))
            body = r.get_data(as_text=True)
            t = token()
            out.append({"status": r.status_code, "has_field": 'id="setup-code"' in body,
                        "leaks_token": bool(t) and t in body.replace("-", "")})
        else:
            payload = dict(s["payload"])
            if payload.get("setup_code") == "@REAL":
                payload["setup_code"] = token()
            if payload.get("setup_code") == "@REAL_PRETTY":
                t = token(); payload["setup_code"] = (t[:5] + "-" + t[5:]).lower() + " "
            r = c.post("/api/setup/create-founder-teacher", json=payload, headers=headers, environ_base=env)
            out.append({"status": r.status_code, "body": r.get_json(), "admins": admins()})
    mode = None
    if os.path.isfile(tok_path):
        mode = oct(stat.S_IMODE(os.stat(tok_path).st_mode))
    print("RESULT" + json.dumps({"steps": out, "token": token(), "token_mode": mode, "token_exists": os.path.isfile(tok_path)}))
""")


def _run(tmp_path, steps, token_file=None, prepare=None):
    tok = token_file or (tmp_path / "setup.token")
    if prepare:
        prepare(tok)
    env = dict(os.environ, OKAE_DB_PATH=str(tmp_path / "fresh.db"), OKAE_SETUP_TOKEN_FILE=str(tok))
    p = subprocess.run([sys.executable, "-c", _DRIVER, json.dumps(steps)], env=env, capture_output=True, text=True,
                       timeout=180, cwd=ROOT)
    line = [ln for ln in p.stdout.splitlines() if ln.startswith("RESULT")]
    assert line, p.stderr[-2000:]
    return json.loads(line[-1][6:])


def _post(addr, code=None, headers=None):
    payload = dict(GOOD)
    if code is not None:
        payload["setup_code"] = code
    return {"do": "post", "addr": addr, "payload": payload, "headers": headers or {}}


def test_a_remote_visitor_needs_the_code_and_the_code_works_once(tmp_path):
    r = _run(tmp_path, [
        {"do": "get", "addr": REMOTE},
        _post(REMOTE),                       # no code
        _post(REMOTE, "AAAAAAAAAA"),         # wrong code
        _post(REMOTE, "@REAL_PRETTY"),       # right code, typed in lower case with a dash and a space
        _post(REMOTE, "@REAL"),              # the wizard is closed now
    ])
    page, none, wrong, right, again = r["steps"]
    assert page["status"] == 200 and page["has_field"] is True and page["leaks_token"] is False
    assert none["status"] == 403 and none["body"]["code_required"] is True and none["admins"] == 0
    assert wrong["status"] == 403 and wrong["admins"] == 0
    assert right["status"] == 200 and right["body"]["ok"] is True and right["admins"] == 1
    assert again["status"] == 409 and again["admins"] == 1
    assert r["token_exists"] is False, "the code is single use: it is removed once the teacher exists"


def test_the_code_file_is_private_and_well_formed(tmp_path):
    r = _run(tmp_path, [{"do": "get", "addr": REMOTE}])
    assert re.fullmatch(r"[A-HJ-NP-Z2-9]{10}", r["token"]), r["token"]
    assert r["token_mode"] == "0o600"


def test_the_kit_s_own_screen_needs_no_code(tmp_path):
    r = _run(tmp_path, [{"do": "get", "addr": "127.0.0.1"}, _post("127.0.0.1")])
    page, made = r["steps"]
    assert page["status"] == 200 and page["has_field"] is False
    assert made["status"] == 200 and made["admins"] == 1


def test_an_unconfigured_proxy_does_not_make_everyone_local(tmp_path):
    r = _run(tmp_path, [
        {"do": "get", "addr": "127.0.0.1", "headers": {"X-Forwarded-For": REMOTE}},
        _post("127.0.0.1", headers={"X-Forwarded-For": REMOTE}),
        _post("127.0.0.1", headers={"X-Real-IP": REMOTE}),
        _post("127.0.0.1", headers={"Forwarded": f"for={REMOTE}"}),
    ])
    page, a, b, c = r["steps"]
    assert page["has_field"] is True
    assert [a["status"], b["status"], c["status"]] == [403, 403, 403]
    assert c["admins"] == 0


def test_an_unreadable_code_file_fails_closed_for_remote_and_still_works_at_the_device(tmp_path):
    blocked = tmp_path / "is_a_dir"
    r = _run(tmp_path, [_post(REMOTE, ""), _post(REMOTE, "AAAAAAAAAA"), _post("127.0.0.1")],
             token_file=blocked, prepare=lambda p: p.mkdir())
    a, b, local = r["steps"]
    assert a["status"] == 403 and b["status"] == 403 and b["admins"] == 0
    assert local["status"] == 200 and local["admins"] == 1


def test_an_empty_code_file_never_matches_an_empty_answer(tmp_path):
    r = _run(tmp_path, [_post(REMOTE, ""), _post(REMOTE)], prepare=lambda p: p.write_text("", encoding="utf-8"))
    assert [s["status"] for s in r["steps"]] == [403, 403] and r["steps"][-1]["admins"] == 0


def test_guessing_is_throttled(tmp_path):
    r = _run(tmp_path, [_post(REMOTE, "AAAAAAAAA" + ch) for ch in "BCDEFGH"])
    statuses = [s["status"] for s in r["steps"]]
    assert 429 in statuses and 200 not in statuses, statuses
    assert r["steps"][-1]["admins"] == 0


@pytest.mark.parametrize("addr,headers,local", [
    ("127.0.0.1", {}, True),
    ("::1", {}, True),
    ("192.168.4.23", {}, False),
    ("192.168.4.1", {}, False),
    ("", {}, False),
    (None, {}, False),
    ("127.0.0.1", {"X-Forwarded-For": "10.0.0.5"}, False),
    ("127.0.0.1", {"X-Real-Ip": "10.0.0.5"}, False),
    ("127.0.0.1", {"Forwarded": "for=10.0.0.5"}, False),
    ("127.0.0.1", {"Via": "1.1 proxy"}, False),
])
def test_what_counts_as_the_device_s_own_screen(addr, headers, local):
    assert st.is_local(addr, headers) is local


def test_code_matching_is_forgiving_about_typing_and_strict_about_content(tmp_path, monkeypatch):
    f = tmp_path / "setup.token"
    monkeypatch.setenv("OKAE_SETUP_TOKEN_FILE", str(f))
    tok = st.ensure()
    assert st.display(tok) == tok[:5] + "-" + tok[5:]
    assert st.matches(tok) and st.matches(" " + tok.lower()[:5] + "-" + tok.lower()[5:] + " ")
    assert not st.matches(tok[:-1]) and not st.matches(tok + "A") and not st.matches("") and not st.matches(None)
    assert not st.matches(12345)
    assert st.ensure() == tok, "asking again must not mint a new code"
    st.clear()
    assert not f.exists() and not st.matches(tok)


def test_the_installer_command_prints_the_code_only_while_no_teacher_exists(tmp_path):
    env = dict(os.environ, OKAE_DB_PATH=str(tmp_path / "fresh.db"), OKAE_SETUP_TOKEN_FILE=str(tmp_path / "setup.token"))
    p = subprocess.run([sys.executable, "-m", "scripts.setup_token"], env=env, capture_output=True, text=True,
                       timeout=180, cwd=ROOT)
    shown = p.stdout.strip()
    assert p.returncode == 0 and re.fullmatch(r"[A-HJ-NP-Z2-9]{5}-[A-HJ-NP-Z2-9]{5}", shown), (p.stdout, p.stderr[-500:])
    assert shown.replace("-", "") == (tmp_path / "setup.token").read_text(encoding="utf-8").strip()
    # once a teacher exists it prints nothing
    r = _run(tmp_path, [_post("127.0.0.1")])
    assert r["steps"][0]["admins"] == 1
    p2 = subprocess.run([sys.executable, "-m", "scripts.setup_token"], env=env, capture_output=True, text=True,
                        timeout=180, cwd=ROOT)
    assert p2.returncode == 0 and p2.stdout.strip() == ""


def test_the_installer_shows_the_code_and_the_script_still_parses():
    sh = (ROOT / "deploy" / "pi" / "setup.sh").read_text(encoding="utf-8")
    assert "scripts.setup_token" in sh and "Setup code" in sh
    assert "The first visitor sees a wizard" not in sh, "the banner must no longer promise the wizard to the first visitor"
    bash = shutil.which("bash")
    if bash:
        r = subprocess.run([bash, "-n", str(ROOT / "deploy" / "pi" / "setup.sh")], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[-500:]


def test_the_wizard_page_sends_the_code():
    html = (ROOT / "app" / "templates" / "setup.html").read_text(encoding="utf-8")
    assert 'id="setup-code"' in html and "setup_code" in html and "needs_code" in html
