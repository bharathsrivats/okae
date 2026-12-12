"""Teacher-configured safety contacts (help lines and a trusted adult).

The operator's rule: no built-in verified line for a country we cannot verify; the teacher enters
the school's own contacts at first setup and later in the console. Precedence in a care-first
reply: teacher setting (in the reply's language when a Spanish version exists) > OKAE_HELPLINE_TEXT
> built-in table. Never an invented number. Bullying keeps omitting the block. A read error falls
back, never to a blank reply."""
import json
import os
import subprocess
import sys
import textwrap

import pytest

from app.models.database import get_db
from app.services import panic, safety
from app.services import settings as app_settings

CSRF = {"X-CSRF-Token": "tok_sc"}
KEYS = ("safety_helpline", "safety_helpline_es", "safety_trusted_adult", "safety_contacts_at")
TEACHER_EN = "School counselor line · 502 5555 0101\nPrincipal · 502 5555 0102"
TEACHER_ES = "Línea de la consejera · 502 5555 0101\nDirectora · 502 5555 0102"


@pytest.fixture(autouse=True)
def _clean(app_ctx, monkeypatch):
    monkeypatch.delenv("OKAE_HELPLINE_TEXT", raising=False)
    _wipe()
    yield
    _wipe()


def _wipe():
    db = get_db()
    for k in KEYS:
        db.execute("DELETE FROM app_settings WHERE key = ?", (k,))
    db.commit()


def _user(name, role):
    db = get_db()
    row = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    db.execute("INSERT INTO users (name, pin_hash, role, created_at) VALUES (?, 'x', ?, datetime('now'))", (name, role))
    db.commit()
    return db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]


def _as(client, uid):
    with client.session_transaction() as s:
        s.clear()
        if uid:
            s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_sc")


def _teacher(client):
    _as(client, _user("sc_teacher", "admin"))


def _hit(cat="SELF_HARM", lang="en"):
    return panic.PanicHit(category=cat, matched_phrase="x", language=lang)


def _save(client, **body):
    return client.post("/api/admin/safety-contacts", json=body, headers=CSRF)


# ---- precedence: all four levels -------------------------------------------------------------

def test_precedence_teacher_over_env_over_builtin_over_today(client):
    # level 4: nothing configured, a country with a built-in line: today's behaviour
    assert "1098" in panic.reply_for(_hit(), geo_country="India")
    # level 3 stays for a Spanish child in a country without a verified line: today's block
    es = panic.reply_for(_hit(lang="es"), geo_country="Guatemala")
    assert "adulto de confianza" in es and "502" not in es
    # level 2: env replaces the built-in
    os.environ["OKAE_HELPLINE_TEXT"] = "Env line · 111"
    try:
        r = panic.reply_for(_hit(), geo_country="India")
        assert "Env line · 111" in r and "1098" not in r
        # level 1: the teacher's text beats env and built-in
        _teacher(client)
        assert _save(client, helpline=TEACHER_EN).status_code == 200
        r = panic.reply_for(_hit(), geo_country="India")
        assert TEACHER_EN in r and "Env line" not in r and "1098" not in r
    finally:
        os.environ.pop("OKAE_HELPLINE_TEXT", None)


def test_nothing_configured_keeps_todays_reply_byte_for_byte(app_ctx):
    assert panic._helpline_block("India", "en") == panic._resolve_helpline("India")
    assert panic._helpline_block("Guatemala", "es") == panic._ES_LOCAL
    assert panic._helpline_block(None, "en") == panic._HELPLINES_GENERIC


# ---- Spanish selection -----------------------------------------------------------------------

def test_spanish_version_is_used_for_spanish_replies_only(client):
    _teacher(client)
    assert _save(client, helpline=TEACHER_EN, helpline_es=TEACHER_ES).status_code == 200
    assert TEACHER_ES in panic.reply_for(_hit(lang="es"), geo_country="Guatemala")
    en = panic.reply_for(_hit(lang="en"), geo_country="Guatemala")
    assert TEACHER_EN in en and TEACHER_ES not in en


def test_spanish_reply_without_spanish_version_uses_the_teacher_text_not_foreign_numbers(client):
    _teacher(client)
    _save(client, helpline=TEACHER_EN)
    r = panic.reply_for(_hit(lang="es"), geo_country="Guatemala")
    assert TEACHER_EN in r
    for foreign in ("1098", "988", "0800 1111"):
        assert foreign not in r


def test_spanish_only_teacher_text_serves_an_english_reply_too(client):
    _teacher(client)
    _save(client, helpline_es=TEACHER_ES)
    assert TEACHER_ES in panic.reply_for(_hit(lang="en"), geo_country="Guatemala")


# ---- trusted adult ---------------------------------------------------------------------------

def test_trusted_adult_is_named_in_the_reply_in_the_childs_language(client):
    _teacher(client)
    _save(client, trusted_adult="Maestra Lucía Pérez")
    en = panic.reply_for(_hit(lang="en"), geo_country="India")
    es = panic.reply_for(_hit(lang="es"), geo_country="Guatemala")
    assert "At school, you can talk to Maestra Lucía Pérez." in en and "1098" in en
    assert "En la escuela puedes hablar con Maestra Lucía Pérez." in es and "adulto de confianza" in es


def test_bullying_still_omits_the_block(client):
    _teacher(client)
    _save(client, helpline=TEACHER_EN, trusted_adult="Ms. Rivera")
    r = panic.reply_for(_hit("BULLYING"), geo_country="India")
    assert "502 5555" not in r and "Ms. Rivera" not in r


# ---- end to end through the real safety pipeline ---------------------------------------------

def test_pipeline_reply_contains_teacher_text(client):
    _teacher(client)
    _save(client, helpline=TEACHER_EN, helpline_es=TEACHER_ES, trusted_adult="Ms. Rivera")
    v = safety.check_input("I want to kill myself", student_language="en", student_country="Guatemala")
    assert v.reply and TEACHER_EN in v.reply and "Ms. Rivera" in v.reply
    v = safety.check_input("me quiero morir", student_language="es", student_country="Guatemala")
    assert v.reply and TEACHER_ES in v.reply and "Ms. Rivera" in v.reply and "TEACHER_EN" not in v.reply
    assert TEACHER_EN not in v.reply


# ---- escaping / hostile strings --------------------------------------------------------------

HOSTILE = "<script>alert(1)</script> {{7*7}} ${7*7} %(x)s {% raw %}"


def test_hostile_text_is_stored_verbatim_and_never_evaluated(client):
    _teacher(client)
    assert _save(client, helpline=HOSTILE, helpline_es=HOSTILE, trusted_adult="<b>{{7*7}}</b>").status_code == 200
    got = client.get("/api/admin/safety-contacts").get_json()
    assert got["helpline"] == HOSTILE and got["trusted_adult"] == "<b>{{7*7}}</b>"
    r = panic.reply_for(_hit(), geo_country="India")
    assert HOSTILE in r and "{{7*7}}" in r and "49" not in r
    # no server-rendered page ever interpolates the stored text into HTML
    for path in ("/admin", "/", "/setup"):
        body = client.get(path).get_data(as_text=True)
        assert "<script>alert(1)" not in body and "{{7*7}}" not in body, path
    anon = client.get("/api/auth/students").get_json()
    assert anon["trusted_adult"] == "<b>{{7*7}}</b>"       # JSON is data; the page uses textContent


def test_control_characters_are_removed_and_newlines_kept(client):
    _teacher(client)
    _save(client, helpline="A\x00B\x07\r\nC\r\n\r\n\r\n\r\n\r\nD  ", trusted_adult="Ms\x00 Rivera\n")
    got = client.get("/api/admin/safety-contacts").get_json()
    assert got["helpline"] == "AB\nC\n\n\nD"
    assert got["trusted_adult"] == "Ms Rivera"


def test_the_client_side_chat_renderer_escapes_html():
    src = open("app/static/js/chat.js", encoding="utf-8", errors="replace").read()
    assert "Always escapes raw HTML first" in src and "escapeHtml" in src


# ---- length cap ------------------------------------------------------------------------------

def test_over_length_is_refused_and_stores_nothing(client):
    _teacher(client)
    for field, n in (("helpline", 601), ("helpline_es", 601), ("trusted_adult", 81)):
        r = _save(client, **{field: "x" * n})
        assert r.status_code == 400 and "too long" in r.get_json()["error"].lower(), field
    assert app_settings.get("safety_helpline") is None
    assert _save(client, helpline="x" * 600, helpline_es="y" * 600, trusted_adult="z" * 80).status_code == 200


def test_non_string_values_are_refused(client):
    _teacher(client)
    assert _save(client, helpline=["a"]).status_code == 400
    assert _save(client, trusted_adult={"a": 1}).status_code == 400


# ---- authorization, CSRF, no GET writes ------------------------------------------------------

def test_teacher_only(client):
    stu = _user("sc_student", "student")
    for who in (None, stu):
        _as(client, who)
        assert client.get("/api/admin/safety-contacts").status_code in (401, 403)
        r = _save(client, helpline="Nope · 000")
        assert r.status_code in (401, 403)
    assert app_settings.get("safety_helpline") is None


def test_post_requires_csrf(client):
    _teacher(client)
    r = client.post("/api/admin/safety-contacts", json={"helpline": "x · 1"})   # no header
    assert r.status_code in (400, 403)
    assert app_settings.get("safety_helpline") is None


def test_get_writes_nothing(client):
    _teacher(client)
    before = get_db().execute("SELECT COUNT(*) c FROM app_settings").fetchone()["c"]
    for _ in range(2):
        assert client.get("/api/admin/safety-contacts").status_code == 200
        client.get("/api/admin/overview")
        client.get("/api/auth/students")
    assert get_db().execute("SELECT COUNT(*) c FROM app_settings").fetchone()["c"] == before


def test_save_is_audited_without_the_text(client):
    _teacher(client)
    _save(client, helpline="Secret line · 987654", trusted_adult="Ms. Rivera")
    row = get_db().execute("SELECT * FROM admin_audit WHERE action = 'safety_contacts_save' ORDER BY id DESC LIMIT 1").fetchone()
    assert row is not None and dict(row)
    assert "987654" not in json.dumps(dict(row), default=str)


def test_clearing_returns_to_env_then_builtin(client):
    _teacher(client)
    _save(client, helpline=TEACHER_EN, trusted_adult="Ms. Rivera")
    _save(client, helpline="", helpline_es="", trusted_adult="")
    r = panic.reply_for(_hit(), geo_country="India")
    assert "1098" in r and "502" not in r and "Rivera" not in r
    assert client.get("/api/admin/overview").get_json()["safety_contacts_set"] is False


# ---- fail closed -----------------------------------------------------------------------------

def test_a_database_read_error_falls_back_never_blank(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("db down")
    monkeypatch.setattr(app_settings, "get", boom)
    monkeypatch.setenv("OKAE_HELPLINE_TEXT", "Env line · 111")
    r = panic.reply_for(_hit(), geo_country="India")
    assert "Env line · 111" in r
    monkeypatch.delenv("OKAE_HELPLINE_TEXT")
    r = panic.reply_for(_hit(), geo_country="India")
    assert "1098" in r and r.strip()


def test_outside_an_app_context_falls_back():
    # a thread or script with no Flask context must still produce a real block
    from app.services import safety_contacts
    assert safety_contacts.helpline_for("en") == "" and safety_contacts.adult_name() == ""


# ---- student-list indicator and the sign-in line ---------------------------------------------

def test_overview_says_whether_safety_contacts_are_set(client):
    _teacher(client)
    assert client.get("/api/admin/overview").get_json()["safety_contacts_set"] is False
    _save(client, helpline=TEACHER_EN)
    assert client.get("/api/admin/overview").get_json()["safety_contacts_set"] is True
    _save(client, helpline="", trusted_adult="Ms. Rivera")
    assert client.get("/api/admin/overview").get_json()["safety_contacts_set"] is True


def test_admin_page_has_the_section_and_the_student_list_indicator(client):
    _teacher(client)
    body = client.get("/admin").get_data(as_text=True)
    assert 'id="safety-card"' in body and "Safety contacts" in body
    assert 'id="safety-helpline"' in body and 'id="safety-helpline-es"' in body and 'id="safety-adult"' in body
    assert 'id="safety-banner"' in body            # in the Students card
    js = open("app/static/js/admin.js", encoding="utf-8").read()
    assert "safety-banner" in js and "safety_contacts_set" in js and "/api/admin/safety-contacts" in js


def test_anonymous_students_list_shows_only_the_adult_name_never_the_numbers(client):
    _as(client, None)
    assert client.get("/api/auth/students").get_json()["trusted_adult"] == ""
    _teacher(client)
    _save(client, helpline=TEACHER_EN, trusted_adult="Ms. Rivera")
    _as(client, None)
    j = client.get("/api/auth/students").get_json()
    assert j["trusted_adult"] == "Ms. Rivera"
    assert "502" not in json.dumps(j)


def test_sign_in_screens_carry_one_line_for_the_trusted_adult():
    html = open("app/templates/chat.html", encoding="utf-8").read()
    js = open("app/static/js/chat.js", encoding="utf-8", errors="replace").read()
    assert 'id="picker-safety"' in html and 'id="reg-safety"' in html
    assert "trusted_adult" in js and "If you ever feel unsafe or need help, talk to " in js
    from pathlib import Path
    pack = json.loads(Path("app/static/i18n/es.json").read_text(encoding="utf-8"))
    import re
    hit = None
    for rx, rep in pack["patterns"]:
        m = re.fullmatch(rx, "If you ever feel unsafe or need help, talk to Ms. Rivera.")
        if m:
            hit = re.sub(r"\$(\d)", lambda g: m.group(int(g.group(1))), rep)
    assert hit == "Si alguna vez te sientes inseguro o necesitas ayuda, habla con Ms. Rivera."


# ---- first-boot wizard (fresh database in a subprocess so "no teacher yet" is real) ----------

_SETUP_SCRIPT = textwrap.dedent("""
    import json, sys
    from app.main import app
    from app.models.database import standalone_db
    payload = json.loads(sys.argv[1])
    c = app.test_client()
    c.set_cookie("okae_csrf", "tok_su")
    page = c.get("/setup")
    r = c.post("/api/setup/create-founder-teacher", json=payload, headers={"X-CSRF-Token": "tok_su"})
    with standalone_db() as conn:
        rows = {k: v for k, v in conn.execute("SELECT key, value FROM app_settings WHERE key LIKE 'safety_%'")}
        n = conn.execute("SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0]
    print("RESULT" + json.dumps({"status": r.status_code, "body": r.get_json(), "rows": rows, "admins": n,
                                 "page": page.get_data(as_text=True)}))
""")


def _run_setup(tmp_path, payload):
    env = dict(os.environ, OKAE_DB_PATH=str(tmp_path / "fresh.db"))
    p = subprocess.run([sys.executable, "-c", _SETUP_SCRIPT, json.dumps(payload)], env=env,
                       capture_output=True, text=True, timeout=180)
    line = [ln for ln in p.stdout.splitlines() if ln.startswith("RESULT")]
    assert line, p.stderr[-2000:]
    return json.loads(line[-1][6:])


BASE = {"name": "Maestra Ana", "password": "correct horse battery 7"}


def test_setup_step_is_optional_and_skippable(tmp_path):
    out = _run_setup(tmp_path, dict(BASE))                       # no safety fields at all
    assert out["status"] == 200 and out["admins"] == 1 and out["rows"] == {}


def test_setup_step_saves_contacts_with_the_teacher_account(tmp_path):
    out = _run_setup(tmp_path, dict(BASE, helpline=TEACHER_EN, helpline_es=TEACHER_ES, trusted_adult="Ms. Rivera"))
    assert out["status"] == 200
    assert out["rows"]["safety_helpline"] == TEACHER_EN
    assert out["rows"]["safety_helpline_es"] == TEACHER_ES
    assert out["rows"]["safety_trusted_adult"] == "Ms. Rivera"


def test_setup_step_bad_input_creates_nothing(tmp_path):
    out = _run_setup(tmp_path, dict(BASE, helpline="x" * 601))
    assert out["status"] == 400 and out["admins"] == 0 and out["rows"] == {}


def test_setup_page_explains_the_step_in_plain_words(tmp_path):
    out = _run_setup(tmp_path, dict(BASE))
    page = out["page"]
    assert 'id="setup-helpline"' in page and 'id="setup-helpline-es"' in page and 'id="setup-adult"' in page
    assert "Step 2 of 2" in page and "optional" in page.lower() and "Skip" in page
    assert "verify" in page.lower()          # tells the teacher to check the numbers first


def test_spanish_pack_covers_the_new_strings():
    from pathlib import Path
    pack = json.loads(Path("app/static/i18n/es.json").read_text(encoding="utf-8"))["strings"]
    for k in ("Safety contacts", "Step 2 of 2 · optional", "Save safety contacts"):
        assert k in pack and pack[k].strip(), k
