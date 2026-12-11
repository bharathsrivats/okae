"""The per-session subject lock refuses a session that does not exist and one outside the teacher's roster.

Found by the console write-route walk on Box 2 (2026-11-14): POST /api/admin/sessions/<sid>/lock-subject returned 200 ok:true for a
session id that does not exist, wrote an audit row for it, and (unlike its sibling /students/<id>/lock-subject) had no roster guard,
so a roster-scoped teacher could lock any student's session by number."""
import pytest

from app.models.database import get_db

CSRF = {"X-CSRF-Token": "tok_slg"}


def _user(name, role="student"):
    db = get_db()
    db.execute("DELETE FROM users WHERE name = ?", (name,))
    db.execute("INSERT INTO users (name, pin_hash, role, created_at) VALUES (?, 'x', ?, datetime('now'))", (name, role))
    db.commit()
    return db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]


def _session(uid):
    db = get_db()
    cur = db.execute("INSERT INTO sessions (user_id, started_at) VALUES (?, datetime('now'))", (uid,))
    db.commit()
    return cur.lastrowid


def _as(client, uid):
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_slg")


def test_a_real_session_can_be_locked_and_cleared(client, app_ctx):
    t = _user("slg_teacher", "admin"); sid = _session(_user("slg_kid1"))
    _as(client, t)
    r = client.post(f"/api/admin/sessions/{sid}/lock-subject", json={"subject": "Science"}, headers=CSRF)
    assert r.status_code == 200 and r.get_json()["locked_subject"] == "Science"
    r = client.post(f"/api/admin/sessions/{sid}/lock-subject", json={"subject": ""}, headers=CSRF)
    assert r.status_code == 200 and r.get_json()["locked_subject"] is None


def test_a_session_that_does_not_exist_is_a_404_and_writes_no_audit_row(client, app_ctx):
    t = _user("slg_teacher2", "admin"); _as(client, t)
    before = get_db().execute("SELECT COUNT(*) c FROM admin_audit WHERE action = 'session.lock_subject'").fetchone()["c"]
    r = client.post("/api/admin/sessions/99999999/lock-subject", json={"subject": "Science"}, headers=CSRF)
    assert r.status_code == 404 and r.get_json()["ok"] is False
    after = get_db().execute("SELECT COUNT(*) c FROM admin_audit WHERE action = 'session.lock_subject'").fetchone()["c"]
    assert after == before


def test_a_student_cannot_use_the_route(client, app_ctx):
    kid = _user("slg_kid2"); sid = _session(kid); _as(client, kid)
    assert client.post(f"/api/admin/sessions/{sid}/lock-subject", json={"subject": "Science"}, headers=CSRF).status_code in (401, 403)
