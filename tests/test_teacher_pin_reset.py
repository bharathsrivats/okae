"""A teacher can reset a student's PIN.

Found by the threat model (2026-11-10): there was no way to reset a student's PIN anywhere in the code, and
the only reset tool (`scripts.create_admin --reset-password`) run on a student's name promoted that student to
teacher. A child who forgets a four-digit PIN is the most ordinary classroom event there is. The route is
teacher-only, students only, validates the PIN, clears a lockout, writes an audit row that never contains the
PIN, and can generate a random PIN that is shown to the teacher once."""
import re

import pytest

from app.models.database import get_db

CSRF = {"X-CSRF-Token": "tok_pin"}


def _mk(name, role="student", pin_hash="x"):
    db = get_db()
    row = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    db.execute("INSERT INTO users (name, pin_hash, role, created_at) VALUES (?, ?, ?, datetime('now'))",
               (name, pin_hash, role))
    db.commit()
    return db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]


def _as(client, uid):
    with client.session_transaction() as s:
        s.clear()
        if uid:
            s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_pin")


def _teacher(client):
    _as(client, _mk("pin_teacher", "admin"))


def _login_ok(client, name, pin):
    _as(client, None)
    r = client.post("/api/auth/login", json={"name": name, "pin": pin}, headers=CSRF)
    return r.status_code == 200 and (r.get_json() or {}).get("ok", True)


def _reset(client, uid, body=None, headers=CSRF):
    return client.post(f"/api/admin/students/{uid}/reset-pin", json=body or {}, headers=headers)


def test_the_teacher_sets_a_pin_and_the_student_can_sign_in_with_it(client, app_ctx):
    uid = _mk("pin_kid1")
    _teacher(client)
    r = _reset(client, uid, {"pin": "4821"})
    assert r.status_code == 200 and r.get_json()["ok"] is True
    assert "pin" not in r.get_json() or r.get_json()["pin"] in (None, ""), "a PIN the teacher typed is not echoed"
    assert _login_ok(client, "pin_kid1", "4821")
    assert not _login_ok(client, "pin_kid1", "0000")


def test_without_a_pin_a_random_one_is_generated_and_shown_once(client, app_ctx):
    uid = _mk("pin_kid2")
    _teacher(client)
    r = _reset(client, uid, {})
    pin = r.get_json().get("pin")
    assert r.status_code == 200 and re.fullmatch(r"\d{4}", pin or ""), r.get_json()
    assert _login_ok(client, "pin_kid2", pin)


@pytest.mark.parametrize("bad", ["12", "abcd", "12345", "12 4", "١٢٣٤", "", None, 1234])
def test_a_bad_pin_is_refused_and_changes_nothing(client, app_ctx, bad):
    uid = _mk("pin_kid3")
    before = get_db().execute("SELECT pin_hash FROM users WHERE id = ?", (uid,)).fetchone()["pin_hash"]
    _teacher(client)
    body = {} if bad is None else {"pin": bad}
    r = _reset(client, uid, body)
    if bad in (None, ""):
        assert r.status_code == 200           # no PIN given means generate one
        return
    assert r.status_code == 400, (bad, r.get_json())
    assert get_db().execute("SELECT pin_hash FROM users WHERE id = ?", (uid,)).fetchone()["pin_hash"] == before


def test_a_reset_clears_a_lockout(client, app_ctx):
    uid = _mk("pin_kid4")
    db = get_db()
    db.execute("UPDATE users SET failed_login_count = 5, lockout_until_ms = 99999999999999 WHERE id = ?", (uid,))
    db.commit()
    _teacher(client)
    assert _reset(client, uid, {"pin": "5930"}).status_code == 200
    assert _login_ok(client, "pin_kid4", "5930")
    row = db.execute("SELECT failed_login_count, lockout_until_ms FROM users WHERE id = ?", (uid,)).fetchone()
    assert row["failed_login_count"] == 0 and row["lockout_until_ms"] == 0


def test_only_a_teacher_can_reset(client, app_ctx):
    uid = _mk("pin_kid5")
    other = _mk("pin_kid5b")
    _as(client, other)
    assert _reset(client, uid, {"pin": "1111"}).status_code in (401, 403)
    _as(client, None)
    assert _reset(client, uid, {"pin": "1111"}).status_code in (401, 403)


def test_a_missing_csrf_token_is_refused(client, app_ctx):
    uid = _mk("pin_kid6")
    _teacher(client)
    assert _reset(client, uid, {"pin": "2222"}, headers={}).status_code in (400, 403)


def test_a_teacher_account_cannot_be_reset_this_way(client, app_ctx):
    """The route is for students. It must never turn into a way to take over a teacher account."""
    tid = _mk("pin_teacher2", "admin")
    _teacher(client)
    r = _reset(client, tid, {"pin": "3333"})
    assert r.status_code in (403, 404)
    assert get_db().execute("SELECT pin_hash FROM users WHERE id = ?", (tid,)).fetchone()["pin_hash"] == "x"


def test_get_does_not_reset(client, app_ctx):
    uid = _mk("pin_kid7")
    _teacher(client)
    assert client.get(f"/api/admin/students/{uid}/reset-pin").status_code == 405


def test_the_audit_row_exists_and_never_holds_the_pin(client, app_ctx):
    uid = _mk("pin_kid8")
    _teacher(client)
    assert _reset(client, uid, {"pin": "7391"}).status_code == 200
    rows = get_db().execute("SELECT * FROM admin_audit ORDER BY id DESC LIMIT 5").fetchall()
    mine = [dict(r) for r in rows if "reset_pin" in str(dict(r))]
    assert mine, [dict(r) for r in rows]
    assert "7391" not in str(mine), "the PIN must never be written to the audit log"


def test_the_console_has_a_reset_button_wired_to_the_route():
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent / "app" / "static" / "js" / "admin.js").read_text(encoding="utf-8")
    assert "data-reset-pin-id" in js and "/reset-pin" in js
