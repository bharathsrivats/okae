"""While a shipped card still uses the factory starter key, the app is locked and says so (owner's decision, 2026-12-11).

Matrix held here:
  state:    standard build / encrypted + starter active / encrypted + activated / state unreadable / flag unreadable
  surface:  every route in the app's own route table (HTML and API), signed in as the master teacher, a teacher,
            a student and nobody
  language: English and Spanish banner
  helper:   ok, refused, malformed reply, wrong key format, timeout, unreachable, and a real Unix socket served by the
            real vault JSON contract over a model of cryptsetup (the journey: page -> socket -> vault -> key -> ack)
The starter value is generated per test; no real starter key appears here."""
import json
import os
import re
import secrets
import socket
import tempfile
import threading
from pathlib import Path

import pytest
from werkzeug.security import generate_password_hash

import app.main as m
from app.models.database import get_db
from app.services import starter_gate as SG

CSRF = {"X-CSRF-Token": "tok_starter"}
MASTER_PW = "MasterPass2026x"
TEACHER_PW = "Classroom7Blue9"
NEW = "river lantern maple 4821"
KEY = "-".join(["ABCD"] * 13 + ["WXYZ"])
BANNER_EN = SG.BANNER["en"]
BANNER_ES = SG.BANNER["es"]
ROOT = Path(__file__).resolve().parent.parent


# ---- fixtures -------------------------------------------------------------------------------------------------------

@pytest.fixture
def vault(tmp_path, monkeypatch):
    """An encrypted image with the starter key active. Returns the paths; delete `state` to model activation."""
    flag, state = tmp_path / "encrypt.flag", tmp_path / "starter.active"
    flag.write_text("1\n")
    state.write_text("factory starter key in use\n")
    monkeypatch.setenv("OKAE_VAULT_CONF", str(tmp_path / "none.conf"))
    monkeypatch.setenv("OKAE_VAULT_FLAG_FILE", str(flag))
    monkeypatch.setenv("OKAE_VAULT_STARTER_STATE", str(state))
    return {"flag": flag, "state": state, "dir": tmp_path}


@pytest.fixture
def helper(monkeypatch):
    """Replace the socket with a recorder. Set `.reply` (bytes) or `.exc` per test."""
    class H:
        calls: list = []
        reply = (json.dumps({"ok": True, "activated": True, "recovery_key": KEY}) + "\n").encode()
        exc = None
        on_call = None

        def __call__(self, data, timeout):
            self.calls.append(json.loads(data))
            if self.on_call:
                self.on_call(json.loads(data))
            if self.exc:
                raise self.exc
            return self.reply
    h = H()
    h.calls = []
    monkeypatch.setattr(SG, "_transport", h)
    return h


def _mk(name, role="student", pw="x"):
    db = get_db()
    row = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    db.execute("INSERT INTO users (name, pin_hash, role) VALUES (?, ?, ?)",
               (name, generate_password_hash(pw) if pw != "x" else "x", role))
    db.commit()
    return db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]


def _master():
    uid = _mk("sg_master", "admin", MASTER_PW)
    db = get_db()
    db.execute("INSERT INTO app_settings (key, value) VALUES ('master_admin_id', ?) "
               "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (str(uid),))
    db.commit()
    return uid


def _as(client, uid, lang=None):
    m._RATE_LIMIT_BUCKETS.clear()
    m._UNAUTH_IP_BUCKETS.clear()
    with client.session_transaction() as s:
        s.clear()
        if uid:
            s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_starter")
    if lang:
        client.set_cookie("okae_lang", lang)
    else:
        client.delete_cookie("okae_lang")


def _activate(client, **over):
    body = {"passphrase": NEW, "passphrase2": NEW, "confirmed": True}
    body.update(over)
    return client.post("/api/admin/activate", json=body, headers=CSRF)


def _audit_rows(action):
    return get_db().execute("SELECT * FROM admin_audit WHERE action = ? ORDER BY id DESC", (action,)).fetchall()


# ---- 1. state detection, no root ------------------------------------------------------------------------------------

def test_standard_build_has_no_starter_state(tmp_path, monkeypatch):
    monkeypatch.setenv("OKAE_VAULT_CONF", str(tmp_path / "none.conf"))
    monkeypatch.setenv("OKAE_VAULT_FLAG_FILE", str(tmp_path / "absent.flag"))
    monkeypatch.setenv("OKAE_VAULT_STARTER_STATE", str(tmp_path / "absent.state"))
    assert SG.starter_key_active() is False


def test_encrypted_build_state_present_absent(vault):
    assert SG.starter_key_active() is True
    vault["state"].unlink()
    assert SG.starter_key_active() is False


def test_unreadable_state_or_flag_fails_closed(tmp_path, monkeypatch):
    """A real permission wall (a 000 folder), not a mock: the app cannot see inside, so it stays locked."""
    if os.geteuid() == 0:
        pytest.skip("root sees through permissions")
    wall = tmp_path / "etc"
    wall.mkdir()
    (wall / "encrypt.flag").write_text("1\n")
    monkeypatch.setenv("OKAE_VAULT_CONF", str(tmp_path / "none.conf"))
    monkeypatch.setenv("OKAE_VAULT_FLAG_FILE", str(wall / "encrypt.flag"))
    monkeypatch.setenv("OKAE_VAULT_STARTER_STATE", str(wall / "starter.active"))
    os.chmod(wall, 0)
    try:
        assert SG.starter_key_active() is True, "flag behind a wall: cannot tell the build, so locked"
    finally:
        os.chmod(wall, 0o700)
    wall2 = tmp_path / "etc2"
    wall2.mkdir()
    flag = tmp_path / "encrypt.flag"
    flag.write_text("1\n")
    monkeypatch.setenv("OKAE_VAULT_FLAG_FILE", str(flag))
    monkeypatch.setenv("OKAE_VAULT_STARTER_STATE", str(wall2 / "starter.active"))
    os.chmod(wall2, 0)
    try:
        assert SG.starter_key_active() is True, "encrypted build, state behind a wall: locked"
    finally:
        os.chmod(wall2, 0o700)


def test_app_paths_equal_the_vault_defaults():
    from okae_vault.config import VaultConfig
    assert SG.FLAG_FILE == VaultConfig().flag_file and SG.STATE_FILE == VaultConfig().starter_state_path


# ---- 2. the banner ---------------------------------------------------------------------------------------------------

LOCKED_PAGES = ["/", "/admin", "/admin/activate", "/about", "/credits", "/library", "/admin/activity"]


@pytest.mark.parametrize("lang,text", [("en", BANNER_EN), ("es", BANNER_ES)])
def test_red_banner_on_every_page_while_the_starter_is_active(client, app_ctx, vault, lang, text):
    _master()
    for who in (None, _master(), _mk("sg_student")):
        _as(client, who, lang)
        for p in LOCKED_PAGES:
            r = client.get(p)
            body = r.get_data(as_text=True)
            assert r.status_code in (200, 423), (p, r.status_code)
            assert 'id="okae-starter-banner"' in body and text in body, (p, lang)
            assert body.index('id="okae-starter-banner"') < body.index("</body>")


def test_banner_is_red_full_width_and_announced(client, app_ctx, vault):
    _master()
    _as(client, None)
    body = client.get("/about").get_data(as_text=True)
    tag = re.search(r'<div id="okae-starter-banner"[^>]*>', body).group(0)
    assert 'role="alert"' in tag and "width:100%" in tag.replace(" ", "")
    assert re.search(r"background:\s*#b00020", tag)


def test_every_template_has_a_body_tag_the_banner_lands_in():
    tdir = ROOT / "app" / "templates"
    pages = [p for p in tdir.glob("*.html") if not p.name.startswith("_")]
    assert {"chat.html", "admin.html", "setup.html", "activate.html", "not_ready.html"} <= {p.name for p in pages}
    for p in pages:
        html = p.read_text(encoding="utf-8")
        out = m._insert_starter_banner(html, "en")
        assert out.count('id="okae-starter-banner"') == 1, p.name


def test_no_banner_and_no_lock_after_activation_or_on_a_standard_build(client, app_ctx, vault):
    vault["state"].unlink()
    _as(client, _master())
    for p in ("/", "/admin", "/about"):
        body = client.get(p).get_data(as_text=True)
        assert "okae-starter-banner" not in body
    assert client.get("/api/admin/overview").status_code == 200
    assert client.get("/admin/activate").status_code == 302


# ---- 3. the lock, over the app's whole route table -------------------------------------------------------------------

OPEN = {"/setup", "/api/setup/create-founder-teacher", "/admin/activate", "/api/admin/activate",
        "/api/admin/activate/ack", "/api/admin/login", "/api/auth/logout", "/livez", "/healthz", "/readyz",
        "/healthz/<subsystem>", "/api/health", "/about", "/credits"}


def _concrete(rule):
    return re.sub(r"<(?:[a-z]+:)?([a-z_]+)>", lambda mm: "1" if "int" in mm.group(0) else "x", rule.rule)


def test_every_route_but_the_open_few_is_locked(client, app_ctx, vault, helper):
    """Signed in as the master teacher (the strongest account), every route outside the open list answers 423, and
    no handler runs (the helper is never called, no user is created)."""
    _as(client, _master())
    users_before = get_db().execute("SELECT COUNT(*) c FROM users").fetchone()["c"]
    checked, leaks = 0, []
    for rule in m.app.url_map.iter_rules():
        if rule.endpoint == "static" or rule.rule in OPEN:
            continue
        for meth in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            m._RATE_LIMIT_BUCKETS.clear()
            m._UNAUTH_IP_BUCKETS.clear()
            r = client.open(_concrete(rule), method=meth, json={"name": "Leak Kid", "pin": "1234"}, headers=CSRF)
            checked += 1
            if r.status_code != 423:
                leaks.append((meth, rule.rule, r.status_code))
            elif rule.rule.startswith("/api/"):
                j = r.get_json()
                assert j["ok"] is False and j["code"] == "activation_required"
    assert not leaks, leaks
    assert checked > 100, checked
    assert helper.calls == []
    assert get_db().execute("SELECT COUNT(*) c FROM users").fetchone()["c"] == users_before


def test_open_list_is_exactly_what_the_gate_allows():
    assert m._STARTER_OPEN_PATHS == frozenset(OPEN - {"/healthz/<subsystem>"})


@pytest.mark.parametrize("lang", ["en", "es"])
def test_student_sees_the_not_set_up_message_and_cannot_create_data(client, app_ctx, vault, lang):
    _master()
    _as(client, None, lang)
    r = client.get("/")
    assert r.status_code == 423 and SG.NOT_READY[lang] in r.get_data(as_text=True)
    n = get_db().execute("SELECT COUNT(*) c FROM users").fetchone()["c"]
    for path, body in (("/api/auth/register", {"name": "New Kid", "pin": "1234", "grade": 5}),
                       ("/api/auth/login", {"name": "sg_student", "pin": "1234"}),
                       ("/api/chat", {"message": "hello"})):
        r = client.post(path, json=body, headers=CSRF)
        assert r.status_code == 423 and r.get_json()["error"] == SG.NOT_READY["en"], path
    assert get_db().execute("SELECT COUNT(*) c FROM users").fetchone()["c"] == n


def test_teacher_api_is_423_with_the_activation_pointer(client, app_ctx, vault):
    _as(client, _master())
    r = client.get("/api/admin/overview")
    assert r.status_code == 423 and "/admin/activate" in r.get_json()["error"]


def test_teacher_html_routes_serve_the_activation_page(client, app_ctx, vault):
    _as(client, _master())
    for p in ("/admin", "/library", "/admin/activity"):
        r = client.get(p)
        assert r.status_code == 423 and 'id="activate-form"' in r.get_data(as_text=True), p


def test_before_setup_every_page_goes_to_the_wizard(client, app_ctx, vault, monkeypatch):
    monkeypatch.setattr(m, "_admin_count", lambda: 0)
    _as(client, None)
    for p in ("/", "/admin", "/library", "/admin/activate"):
        r = client.get(p)
        assert r.status_code == 302 and r.headers["Location"].endswith("/setup"), p
    assert client.post("/api/auth/register", json={"name": "Early Kid", "pin": "1234"}, headers=CSRF).status_code == 423


def test_after_setup_the_wizard_sends_the_founder_to_activation(vault):
    assert m._after_setup_next() == "/admin/activate"
    vault["state"].unlink()
    assert m._after_setup_next() == "/admin"


def test_sign_in_and_sign_out_stay_open(client, app_ctx, vault):
    _master()
    _as(client, None)
    r = client.post("/api/admin/login", json={"name": "sg_master", "pin": MASTER_PW}, headers=CSRF)
    assert r.status_code == 200 and r.get_json()["ok"] is True
    client.set_cookie("okae_csrf", "tok_starter")
    assert client.post("/api/auth/logout", headers=CSRF).status_code == 200


# ---- 4. the activation page and API --------------------------------------------------------------------------------

def test_activation_page_shows_sign_in_then_the_form_to_the_master_only(client, app_ctx, vault):
    _as(client, None)
    _master()
    body = client.get("/admin/activate").get_data(as_text=True)
    assert 'id="activate-signin"' in body and 'id="activate-form"' not in body
    _as(client, _mk("sg_teacher", "admin", TEACHER_PW))
    body = client.get("/admin/activate").get_data(as_text=True)
    assert 'id="activate-form"' not in body and "master teacher" in body
    _as(client, _master())
    body = client.get("/admin/activate").get_data(as_text=True)
    assert 'id="activate-form"' in body and 'id="activate-confirm"' in body
    assert "starter" in body.lower() and "/static/js/activate.js" in body


@pytest.mark.parametrize("who,code", [(None, 401), ("student", 403), ("teacher", 403)])
def test_only_the_master_teacher_can_activate(client, app_ctx, vault, helper, who, code):
    _master()
    uid = {None: None, "student": _mk("sg_student"), "teacher": _mk("sg_teacher", "admin", TEACHER_PW)}[who]
    _as(client, uid)
    assert _activate(client).status_code == code
    assert helper.calls == []


def test_csrf_is_required(client, app_ctx, vault, helper):
    _as(client, _master())
    r = client.post("/api/admin/activate", json={"passphrase": NEW, "passphrase2": NEW, "confirmed": True})
    assert r.status_code == 403 and helper.calls == []


@pytest.mark.parametrize("over,needle", [
    ({"passphrase2": NEW + "x"}, "match"),
    ({"confirmed": False}, "recorded"),
    ({"confirmed": "yes"}, "recorded"),
    ({"passphrase": "short1", "passphrase2": "short1"}, "characters"),
    ({"passphrase": "abcdefghijklmnop", "passphrase2": "abcdefghijklmnop"}, "easy to guess"),
    ({"passphrase": "password1234", "passphrase2": "password1234"}, "common"),
    ({"passphrase": 12345678901234, "passphrase2": 12345678901234}, "passphrase"),
])
def test_bad_input_is_refused_before_the_vault_is_asked(client, app_ctx, vault, helper, over, needle):
    _as(client, _master())
    r = _activate(client, **over)
    assert r.status_code == 400 and needle in r.get_json()["error"].lower(), r.get_json()
    assert helper.calls == []
    assert SG.starter_key_active()


def test_success_shows_the_key_once_audits_without_secrets_and_opens_the_box(client, app_ctx, vault, helper):
    helper.on_call = lambda d: vault["state"].unlink() if "new" in d else None   # the vault removes its state file
    uid = _master()
    _as(client, uid)
    r = _activate(client)
    j = r.get_json()
    assert r.status_code == 200 and j["ok"] is True and j["recovery_key"] == KEY, j
    assert "no-store" in r.headers.get("Cache-Control", "")
    assert helper.calls == [{"new": NEW}], "the web layer sends only the new passphrase, never a starter value"
    row = _audit_rows("vault.activate_starter")[0]
    assert row["actor_id"] == uid and "outcome=ok" in (row["details_json"] or "")
    flat = json.dumps({k: row[k] for k in row.keys()})
    assert NEW not in flat and KEY not in flat and KEY.replace("-", "") not in flat
    # the key is not shown again
    assert KEY not in client.get("/admin/activate").get_data(as_text=True)
    # 6: banner gone, console and chat open
    body = client.get("/admin").get_data(as_text=True)
    assert "okae-starter-banner" not in body and 'id="activate-form"' not in body
    assert client.get("/api/admin/overview").status_code == 200
    _as(client, _mk("sg_student"))
    assert client.get("/").status_code == 200


def test_ack_sends_only_four_characters_and_audits(client, app_ctx, vault, helper):
    uid = _master()
    _as(client, uid)
    vault["state"].unlink()
    helper.reply = b'{"ok": true, "acknowledged": true}\n'
    r = client.post("/api/admin/activate/ack", json={"last4": " wx-yz "}, headers=CSRF)
    assert r.status_code == 200 and r.get_json()["ok"] is True
    assert helper.calls == [{"ack": "WXYZ"}]
    assert "outcome=ok" in (_audit_rows("vault.recovery_ack")[0]["details_json"] or "")
    helper.reply = b'{"ok": false, "error": "not_confirmed"}\n'
    r = client.post("/api/admin/activate/ack", json={"last4": "AAAA"}, headers=CSRF)
    assert r.status_code == 400 and "last four" in r.get_json()["error"]
    for bad in ("ABC", "ABCDE", "AB1!", 1234):
        r = client.post("/api/admin/activate/ack", json={"last4": bad}, headers=CSRF)
        assert r.status_code == 400
    assert len(helper.calls) == 2


@pytest.mark.parametrize("reply,exc", [
    (b"", None),
    (b"Traceback (most recent call last):\n", None),
    (b'{"ok": true, "activated": true, "recovery_key": "not-a-key"}\n', None),
    (b'{"ok": true, "activated": true, "recovery_key": "' + KEY.encode() + b'", "extra": 1}\n', None),
    (b'{"ok": true}\n{"ok": true}\n', None),
    (b'{"ok": "true", "activated": true}\n', None),
    (None, TimeoutError()),
    (None, ConnectionRefusedError()),
    (None, FileNotFoundError()),
])
def test_helper_failure_keeps_the_lock_and_says_so(client, app_ctx, vault, helper, reply, exc):
    helper.reply, helper.exc = reply, exc
    _as(client, _master())
    r = _activate(client)
    j = r.get_json()
    assert r.status_code in (502, 503, 504) and j["ok"] is False
    assert "recovery_key" not in j
    assert "still active" in j["error"] and "locked" in j["error"]
    assert SG.starter_key_active()
    assert client.get("/api/admin/overview").status_code == 423
    assert "outcome=error" in (_audit_rows("vault.activate_starter")[0]["details_json"] or "")


def test_refusal_from_the_vault_is_shown_and_the_lock_stays(client, app_ctx, vault, helper):
    helper.reply = b'{"ok": false, "error": "refused", "message": "choose a passphrase that is not the factory starter key"}\n'
    _as(client, _master())
    r = _activate(client)
    assert r.status_code == 400 and "not the factory starter key" in r.get_json()["error"]
    assert SG.starter_key_active() and "outcome=refused" in _audit_rows("vault.activate_starter")[0]["details_json"]


def test_helper_answered_badly_but_starter_gone_tells_the_truth(client, app_ctx, vault, helper):
    helper.reply = b"garbage\n"
    helper.on_call = lambda d: vault["state"].unlink()
    _as(client, _master())
    j = _activate(client).get_json()
    assert j["ok"] is False and "was replaced" in j["error"] and "restart" in j["error"].lower()


def test_activation_when_already_activated_is_409(client, app_ctx, vault, helper):
    vault["state"].unlink()
    _as(client, _master())
    assert _activate(client).status_code == 409 and helper.calls == []


def test_web_layer_never_starts_a_process():
    src = (ROOT / "app" / "services" / "starter_gate.py").read_text(encoding="utf-8")
    assert "subprocess" not in src and "os.system" not in src and "sudo" not in src.replace("cannot use sudo", "")
    main = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
    block = main[main.index("# ---- factory starter key gate"):main.index("# ---- end factory starter key gate")]
    assert "subprocess" not in block and "starter.key" not in block


# ---- 5. the journey over a real Unix socket, the real vault contract, a model of cryptsetup ------------------------

def test_journey_through_a_real_socket_and_the_vault_contract(client, app_ctx, vault, monkeypatch):
    from okae_vault import cli
    from okae_vault import commands as C
    from okae_vault import ops
    from okae_vault.config import VaultConfig
    from okae_vault.wordlist import WORDS
    from tests.vault_fakes import FakeSystem

    d = vault["dir"]
    cfg = VaultConfig(container=str(d / "var" / "vault.img"), mountpoint=str(d / "srv"), state_dir=str(d / "st"),
                      book_path=str(d / "etc" / "vault.json"), run_dir=str(d / "run"), repo_dir=str(d / "repo"),
                      size_mib=8, etc_dir=str(d / "etc"), env_file=str(d / "etc" / "vault.env"),
                      flag_file=str(vault["flag"]), starter_file=str(d / "etc" / "starter.key"),
                      starter_state=str(vault["state"]))
    os.makedirs(cfg.etc_dir, exist_ok=True)
    starter = " ".join(secrets.choice(WORDS) for _ in range(6)) + " 417"
    Path(cfg.starter_file).write_text(starter + "\n")
    vault["state"].unlink()
    fs = FakeSystem(d)
    run = C.Runner(exec_fn=fs)
    ops.provision_starter(cfg, run)
    assert vault["state"].exists(), "first boot wrote the state the app reads"

    sockdir = tempfile.mkdtemp(prefix="okae")            # AF_UNIX paths are short on macOS
    path = os.path.join(sockdir, "a.sock")
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(path)
    srv.listen(1)
    stop = threading.Event()

    def serve():                                         # stands in for systemd Accept=yes: one call per connection
        srv.settimeout(0.2)
        while not stop.is_set():
            try:
                conn, _ = srv.accept()
            except OSError:
                continue
            with conn:
                raw = b""
                while True:
                    b = conn.recv(4096)
                    if not b:
                        break
                    raw += b
                _code, out = cli.stdin_json_call(cfg, run, raw)
                conn.sendall((json.dumps(out) + "\n").encode())
    t = threading.Thread(target=serve, daemon=True)
    t.start()
    monkeypatch.setenv("OKAE_VAULT_ACTIVATE_SOCKET", path)
    monkeypatch.setattr(SG, "_transport", SG._socket_transport)
    try:
        _as(client, _master())
        assert client.get("/api/admin/overview").status_code == 423
        r = _activate(client, passphrase=starter, passphrase2=starter)
        assert r.status_code == 400 and "starter" in r.get_json()["error"], "the vault refuses the starter itself"
        assert SG.starter_key_active()
        r = _activate(client)
        j = r.get_json()
        assert r.status_code == 200 and SG.RECOVERY_RE.fullmatch(j["recovery_key"]), j
        assert not SG.starter_key_active() and not os.path.exists(cfg.starter_file)
        r = client.post("/api/admin/activate/ack", json={"last4": j["recovery_key"][-4:]}, headers=CSRF)
        assert r.status_code == 200 and r.get_json()["ok"] is True
        assert client.get("/api/admin/overview").status_code == 200
        assert "okae-starter-banner" not in client.get("/admin").get_data(as_text=True)
        ops.close_all(cfg, run)
        assert ops.unlock_with_secret(cfg, run, starter) is False
        assert ops.unlock_with_secret(cfg, run, NEW) is True
    finally:
        stop.set()
        t.join(2)
        srv.close()
        os.unlink(path)
        os.rmdir(sockdir)
        for root, dirs, _f in os.walk(d):
            for x in dirs:
                try:
                    os.chmod(os.path.join(root, x), 0o700)
                except OSError:
                    pass
