"""The person who activates a box can create, list and disable teacher accounts from the browser.

Gap (2026-12-11): at school activation the activator sets the master teacher passphrase in /setup, but extra
teachers could only be added from the command line (scripts/create_admin.py). The browser path must hold the
same rules: master teacher only (an ordinary teacher, a student and a stranger are refused), the same
passphrase rules the setup wizard and the CLI enforce, no duplicate sign-in names, CSRF on every write, an
audit row for every action that never holds the passphrase, and fail closed: if the audit row cannot be
written, nothing is created or disabled. A disabled teacher cannot sign in, and a session they already hold
loses the teacher console at once."""
import re

import pytest

import app.main as m
from app.models.database import get_db
from werkzeug.security import generate_password_hash

CSRF = {"X-CSRF-Token": "tok_teach"}
MASTER_PW = "MasterPass2026x"
GOOD_PW = "Classroom7Blue9"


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
    uid = _mk("ta_master", "admin", MASTER_PW)
    db = get_db()
    db.execute("INSERT INTO app_settings (key, value) VALUES ('master_admin_id', ?) "
               "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (str(uid),))
    db.commit()
    return uid


def _as(client, uid):
    m._RATE_LIMIT_BUCKETS.clear()
    m._UNAUTH_IP_BUCKETS.clear()
    with client.session_transaction() as s:
        s.clear()
        if uid:
            s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_teach")


def _create(client, body, headers=CSRF):
    return client.post("/api/admin/teachers", json=body, headers=headers)


def _row(name):
    return get_db().execute("SELECT * FROM users WHERE name = ? COLLATE NOCASE", (name,)).fetchone()


def _audit(action, target_id):
    return get_db().execute("SELECT * FROM admin_audit WHERE action = ? AND target_id = ? ORDER BY id DESC",
                            (action, target_id)).fetchall()


def _teacher_login(client, name, pw):
    _as(client, None)
    return client.post("/api/admin/login", json={"name": name, "pin": pw}, headers=CSRF)


def test_master_creates_a_teacher_who_can_then_sign_in(client, app_ctx):
    _as(client, _master())
    r = _create(client, {"name": "Ms Rivera", "password": GOOD_PW})
    j = r.get_json()
    assert r.status_code == 200 and j["ok"] is True, j
    assert "password" not in j, "a passphrase the activator typed is never echoed back"
    row = _row("Ms Rivera")
    assert row["role"] == "admin" and row["is_locked"] == 0
    assert row["must_change_password"] == 1, "the new teacher chooses their own passphrase at first sign-in"
    lr = _teacher_login(client, "Ms Rivera", GOOD_PW)
    assert lr.status_code == 200 and lr.get_json()["ok"] is True, lr.get_json()


def test_without_a_passphrase_one_is_generated_meets_the_rules_and_is_shown_once(client, app_ctx):
    _as(client, _master())
    r = _create(client, {"name": "Mr Okafor"})
    j = r.get_json()
    assert r.status_code == 200 and j["ok"] is True, j
    pw = j.get("password") or ""
    assert len(pw) >= 12 and re.search(r"[A-Za-z]", pw) and re.search(r"\d", pw), pw
    assert _teacher_login(client, "Mr Okafor", pw).status_code == 200
    # Shown once: the list never carries it.
    _as(client, _master())
    assert pw not in client.get("/api/admin/teachers").get_data(as_text=True)


def test_master_lists_teachers_and_never_sees_a_hash_or_students(client, app_ctx):
    _mk("ta_listed_teacher", "admin", GOOD_PW)
    _mk("ta_some_student")
    _as(client, _master())
    r = client.get("/api/admin/teachers")
    j = r.get_json()
    assert r.status_code == 200 and j["ok"] is True
    names = {t["name"]: t for t in j["teachers"]}
    assert "ta_listed_teacher" in names and "ta_master" in names
    assert "ta_some_student" not in names
    assert names["ta_master"]["is_master"] is True and names["ta_listed_teacher"]["is_master"] is False
    assert names["ta_listed_teacher"]["disabled"] is False
    body = r.get_data(as_text=True)
    assert "pin_hash" not in body and "pbkdf2" not in body and "scrypt" not in body


def test_master_disables_a_teacher_who_then_cannot_sign_in_and_loses_a_live_session(client, app_ctx):
    tid = _mk("ta_to_disable", "admin", GOOD_PW)
    _as(client, _master())
    r = client.post(f"/api/admin/teachers/{tid}/disable", json={}, headers=CSRF)
    assert r.status_code == 200 and r.get_json()["ok"] is True, r.get_json()
    assert _row("ta_to_disable")["is_locked"] == 1
    lr = _teacher_login(client, "ta_to_disable", GOOD_PW)
    assert lr.status_code in (400, 403) and lr.get_json()["ok"] is False
    # A session opened before the disable no longer reaches the console.
    _as(client, tid)
    assert client.get("/api/admin/overview").status_code == 403
    listed = {t["name"]: t for t in (_as(client, _master()) or client.get("/api/admin/teachers").get_json()["teachers"])}
    assert listed["ta_to_disable"]["disabled"] is True


@pytest.mark.parametrize("who", ["teacher", "student", "nobody"])
def test_an_ordinary_teacher_a_student_and_a_stranger_are_refused(client, app_ctx, who):
    _master()
    target = _mk("ta_refusal_target", "admin", GOOD_PW)
    uid = {"teacher": _mk("ta_plain_teacher", "admin", GOOD_PW), "student": _mk("ta_plain_student"),
           "nobody": None}[who]
    _as(client, uid)
    expect = (403,) if who != "nobody" else (401, 403)
    assert client.get("/api/admin/teachers").status_code in expect
    assert _create(client, {"name": f"ta made by {who}", "password": GOOD_PW}).status_code in expect
    assert _row(f"ta made by {who}") is None
    assert client.post(f"/api/admin/teachers/{target}/disable", json={}, headers=CSRF).status_code in expect
    assert _row("ta_refusal_target")["is_locked"] == 0


@pytest.mark.parametrize("bad", ["short1A", "nodigitsatallhere", "123456789012345", "password1234",
                                 "Password1234", "x" * 129 + "1", "tab\there12345", "ñandú12345678", "", None])
def test_a_weak_passphrase_is_refused_and_creates_nothing(client, app_ctx, bad):
    _as(client, _master())
    name = "ta weak " + str(abs(hash(str(bad))) % 100000)
    body = {"name": name, "password": bad} if bad is not None else {"name": name, "password": 12345678901234}
    if bad == "":
        return  # empty means "generate one", covered above
    r = _create(client, body)
    assert r.status_code == 400 and r.get_json()["ok"] is False, (bad, r.get_json())
    assert _row(name) is None


@pytest.mark.parametrize("dup", ["ta dup teacher", "TA DUP TEACHER", " ta dup student "])
def test_a_duplicate_sign_in_name_is_refused(client, app_ctx, dup):
    _mk("ta dup teacher", "admin", GOOD_PW)
    _mk("ta dup student")
    before = get_db().execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
    _as(client, _master())
    r = _create(client, {"name": dup, "password": GOOD_PW})
    assert r.status_code == 409 and r.get_json()["ok"] is False, r.get_json()
    assert get_db().execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"] == before
    assert _row("ta dup student")["role"] == "student", "a student is never turned into a teacher"


def test_a_bad_name_is_refused(client, app_ctx):
    _as(client, _master())
    for bad in ["", "<script>", "Bhаrath", "x" * 41]:
        assert _create(client, {"name": bad, "password": GOOD_PW}).status_code == 400, bad


def test_every_action_writes_an_audit_row_without_the_passphrase(client, app_ctx):
    master = _master()
    _as(client, master)
    assert _create(client, {"name": "ta audited", "password": GOOD_PW}).status_code == 200
    tid = _row("ta audited")["id"]
    rows = _audit("teacher.create", tid)
    assert len(rows) == 1 and rows[0]["actor_id"] == master and rows[0]["target_name"] == "ta audited"
    assert client.post(f"/api/admin/teachers/{tid}/disable", json={}, headers=CSRF).status_code == 200
    drows = _audit("teacher.disable", tid)
    assert len(drows) == 1 and drows[0]["actor_id"] == master
    everything = " ".join(str(dict(r)) for r in get_db().execute("SELECT * FROM admin_audit").fetchall())
    assert GOOD_PW not in everything


def test_a_missing_csrf_token_is_refused(client, app_ctx):
    _as(client, _master())
    assert _create(client, {"name": "ta no csrf", "password": GOOD_PW}, headers={}).status_code in (400, 403)
    assert _row("ta no csrf") is None
    tid = _mk("ta_csrf_target", "admin", GOOD_PW)
    assert client.post(f"/api/admin/teachers/{tid}/disable", json={}).status_code in (400, 403)
    assert _row("ta_csrf_target")["is_locked"] == 0


def test_the_master_cannot_be_disabled_and_students_are_not_targets(client, app_ctx):
    master = _master()
    sid = _mk("ta_student_target")
    _as(client, master)
    assert client.post(f"/api/admin/teachers/{master}/disable", json={}, headers=CSRF).status_code in (400, 403)
    assert _row("ta_master")["is_locked"] == 0
    assert client.post(f"/api/admin/teachers/{sid}/disable", json={}, headers=CSRF).status_code == 404
    assert _row("ta_student_target")["is_locked"] == 0
    assert client.post("/api/admin/teachers/99999999/disable", json={}, headers=CSRF).status_code == 404


def test_fail_closed_when_the_audit_row_cannot_be_written(client, app_ctx, monkeypatch):
    _as(client, _master())
    from app.services import audit as audit_svc
    monkeypatch.setattr(audit_svc, "record", lambda *a, **k: None)
    r = _create(client, {"name": "ta unaudited", "password": GOOD_PW})
    assert r.status_code == 503 and r.get_json()["ok"] is False
    assert _row("ta unaudited") is None
    tid = _mk("ta_unaudited_disable", "admin", GOOD_PW)
    r = client.post(f"/api/admin/teachers/{tid}/disable", json={}, headers=CSRF)
    assert r.status_code == 503
    assert _row("ta_unaudited_disable")["is_locked"] == 0


def test_get_changes_nothing(client, app_ctx):
    _as(client, _master())
    assert client.get("/api/admin/teachers/1/disable").status_code in (404, 405)


def test_the_console_page_carries_the_section_and_spanish_strings(client, app_ctx):
    import json
    from pathlib import Path
    _as(client, _master())
    html = client.get("/admin").get_data(as_text=True)
    assert 'id="teacher-accounts-card"' in html
    es = json.loads(Path("app/static/i18n/es.json").read_text(encoding="utf-8"))["strings"]
    for s in ["Teacher accounts", "Add teacher", "Disable", "Disabled", "Active",
              "Write this passphrase down now. It will not be shown again.",
              "Leave blank to generate one", "Sign-in name"]:
        assert s in es, s
