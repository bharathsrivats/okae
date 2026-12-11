"""The teacher's private accommodations note never reaches the student's browser; the screen gets only a display flag.

Found 2026-11-15 while wiring 'large print': /api/auth/me returned the whole user row, which carries iep_accommodations (a teacher-only note that
can describe a disability; the papers say it is never shown to the student). The student-facing payloads now drop it and carry `display`, a short
list of screen flags derived in code (for example 'large-text'), so an accommodation such as large print finally changes the screen."""
import json

import pytest

import app.main as m
from app.models.database import get_db

NOTE = "Dyslexia: needs large print and extra time. Do not mention this to the student."


def _student(client, name, note=NOTE, role="student"):
    db = get_db()
    db.execute("DELETE FROM users WHERE name = ?", (name,))
    db.execute("INSERT INTO users (name, pin_hash, role, language, iep_accommodations, created_at) VALUES (?, 'x', ?, 'en', ?, datetime('now'))", (name, role, note))
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_pp")
    return uid


def test_me_does_not_carry_the_private_note(client, app_ctx):
    _student(client, "pp_kid1")
    r = client.get("/api/auth/me")
    body = r.get_data(as_text=True)
    assert r.status_code == 200
    assert "iep_accommodations" not in body and "Dyslexia" not in body and "Do not mention" not in body


def test_me_carries_the_display_flag_instead(client, app_ctx):
    _student(client, "pp_kid2")
    user = client.get("/api/auth/me").get_json()["user"]
    assert user["display"] == ["large-text"]


@pytest.mark.parametrize("note,flags", [
    ("", []), (None, []), ("extra time on quizzes", []),
    ("Large print please", ["large-text"]), ("low vision", ["large-text"]), ("LARGE TEXT", ["large-text"]),
    ("letra grande", ["large-text"]), ("baja visión", ["large-text"]), ("needs bigger text and short sentences", ["large-text"]),
    ("prefers a large breakfast", []),
])
def test_display_flags_are_derived_narrowly(note, flags):
    assert m._display_flags(note) == flags


def test_the_tutor_still_gets_the_note(client, app_ctx):
    """The prompt path reads the row server side; stripping the browser payload must not starve it."""
    uid = _student(client, "pp_kid3")
    from app.services import auth
    with m.app.test_request_context("/"):
        from flask import session
        session["user_id"] = uid
        assert auth.current_user()["iep_accommodations"] == NOTE


def test_no_student_route_returns_the_note(client, app_ctx):
    """Sweep: every GET a signed-in student can make without arguments must not contain the note."""
    _student(client, "pp_kid4")
    leaked = []
    for rule in m.app.url_map.iter_rules():
        if "GET" not in rule.methods or rule.arguments or rule.rule.startswith(("/api/admin", "/static", "/admin")):
            continue
        try:
            r = client.get(rule.rule)
        except Exception:  # noqa: BLE001
            continue
        if "Dyslexia" in r.get_data(as_text=True):
            leaked.append(rule.rule)
    assert not leaked, leaked
