"""Simulated sessions seeded for the teacher dashboard (scripts/simulate_term.py, tagged '[sim]') are not shown in a student's own history.

His hand test of 2026-11-15: guests would see the '[sim] ...' chats in each student's sidebar. They stay in the database and in the teacher's
dashboard (nothing is deleted); only the student's list hides them."""
import re
from pathlib import Path

from app.models.database import get_db
from app.services import history


def _user(name):
    db = get_db()
    db.execute("DELETE FROM users WHERE name = ?", (name,))
    db.execute("INSERT INTO users (name, pin_hash, role, language, created_at) VALUES (?, 'x', 'student', 'en', datetime('now'))", (name,))
    db.commit()
    return db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]


def _session(uid, first_user_text, ended=True):
    db = get_db()
    cur = db.execute("INSERT INTO sessions (user_id, started_at, ended_at) VALUES (?, datetime('now'), ?)", (uid, "2026-01-01 00:00:00" if ended else None))
    sid = cur.lastrowid
    db.execute("INSERT INTO messages (session_id, user_id, role, content, created_at) VALUES (?, ?, 'user', ?, datetime('now'))", (sid, uid, first_user_text))
    db.execute("INSERT INTO messages (session_id, user_id, role, content, created_at) VALUES (?, ?, 'assistant', 'an answer', datetime('now'))", (sid, uid))
    db.commit()
    return sid


def test_simulated_sessions_are_not_listed_for_the_student(app_ctx):
    uid = _user("sim_kid")
    real = _session(uid, "What is the water cycle?")
    sim = _session(uid, "[sim] Explain volcanoes")
    listed = [s["id"] for s in history.list_sessions(uid)]
    assert real in listed and sim not in listed


def test_nothing_is_deleted_and_the_teacher_can_still_read_them(app_ctx):
    uid = _user("sim_kid2")
    sim = _session(uid, "[sim] Explain volcanoes")
    history.list_sessions(uid)
    db = get_db()
    assert db.execute("SELECT COUNT(*) AS n FROM messages WHERE session_id = ?", (sim,)).fetchone()["n"] == 2
    assert db.execute("SELECT COUNT(*) AS n FROM sessions WHERE id = ?", (sim,)).fetchone()["n"] == 1


def test_the_tag_matches_the_simulator_script():
    script = Path("scripts/simulate_term.py").read_text(encoding="utf-8")
    assert re.search(r'^TAG = "(\[sim\])"', script, re.M).group(1) == history.SIM_TAG


def test_an_ordinary_chat_that_merely_mentions_sim_is_listed(app_ctx):
    uid = _user("sim_kid3")
    sid = _session(uid, "What does [sim] mean in my code?")
    assert sid in [s["id"] for s in history.list_sessions(uid)]
