"""A teacher's console stays signed in through a school day; students keep the short idle time.

Found 2026-11-12: Box 2 runs OKAE_IDLE_TIMEOUT_MIN=10 (right for a shared student screen), so the teacher
console signed itself out after ten quiet minutes and the 30-second alert watch stopped. The teacher gets
OKAE_TEACHER_IDLE_TIMEOUT_MIN (default 480). Quiet time still counts: a background poll never extends a
session, so an abandoned console is still signed out when the longer time runs out."""
import time

import app.main as m
from app.models.database import get_db

POLL = "/api/admin/safety/unreviewed-count"
CSRF = {"X-CSRF-Token": "tok_ti"}


def _mk(name, role):
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) VALUES (?, 'x', ?, datetime('now'))", (name, role))
    db.commit()
    return db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]


def _as(client, uid, minutes_ago):
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid; s["last_seen_ms"] = int(time.time() * 1000) - int(minutes_ago * 60 * 1000)
    client.set_cookie("okae_csrf", "tok_ti")


def test_a_teacher_idle_longer_than_the_student_limit_stays_signed_in(client, app_ctx, monkeypatch):
    monkeypatch.setattr(m, "IDLE_TIMEOUT_MIN", 10)
    monkeypatch.setattr(m, "TEACHER_IDLE_TIMEOUT_MIN", 480)
    _as(client, _mk("ti_teacher", "admin"), 60)
    assert client.get(POLL).status_code == 200


def test_a_student_with_the_same_idle_time_is_still_signed_out(client, app_ctx, monkeypatch):
    monkeypatch.setattr(m, "IDLE_TIMEOUT_MIN", 10)
    monkeypatch.setattr(m, "TEACHER_IDLE_TIMEOUT_MIN", 480)
    _as(client, _mk("ti_student", "student"), 60)
    assert client.get("/api/chats").status_code == 401


def test_a_teacher_idle_past_the_teacher_limit_is_signed_out(client, app_ctx, monkeypatch):
    monkeypatch.setattr(m, "IDLE_TIMEOUT_MIN", 10)
    monkeypatch.setattr(m, "TEACHER_IDLE_TIMEOUT_MIN", 480)
    _as(client, _mk("ti_teacher2", "admin"), 481)
    assert client.get(POLL).status_code in (401, 403)


def test_the_alert_poll_does_not_extend_a_teacher_session(client, app_ctx, monkeypatch):
    monkeypatch.setattr(m, "IDLE_TIMEOUT_MIN", 10)
    monkeypatch.setattr(m, "TEACHER_IDLE_TIMEOUT_MIN", 480)
    _as(client, _mk("ti_teacher3", "admin"), 60)
    with client.session_transaction() as s:
        stamp = s["last_seen_ms"]
    for _ in range(3):
        assert client.get(POLL).status_code == 200
    with client.session_transaction() as s:
        assert s["last_seen_ms"] == stamp, "a background poll must not count as activity"


def test_a_teacher_limit_shorter_than_the_student_limit_never_shortens_a_teacher(client, app_ctx, monkeypatch):
    monkeypatch.setattr(m, "IDLE_TIMEOUT_MIN", 30)
    monkeypatch.setattr(m, "TEACHER_IDLE_TIMEOUT_MIN", 5)
    _as(client, _mk("ti_teacher4", "admin"), 20)
    assert client.get(POLL).status_code == 200


def test_zero_for_the_teacher_means_the_same_limit_as_students_not_never(client, app_ctx, monkeypatch):
    monkeypatch.setattr(m, "IDLE_TIMEOUT_MIN", 10)
    monkeypatch.setattr(m, "TEACHER_IDLE_TIMEOUT_MIN", 0)
    _as(client, _mk("ti_teacher5", "admin"), 60)
    assert client.get(POLL).status_code in (401, 403)


def test_turning_the_idle_timeout_off_still_turns_it_off_for_everyone(client, app_ctx, monkeypatch):
    monkeypatch.setattr(m, "IDLE_TIMEOUT_MIN", 0)
    _as(client, _mk("ti_teacher6", "admin"), 5000)
    assert client.get(POLL).status_code == 200


def test_the_setting_is_documented_in_the_template_with_the_default():
    from pathlib import Path
    t = (Path(__file__).resolve().parent.parent / "deploy" / "pi" / "tutor.env.example").read_text(encoding="utf-8")
    assert "OKAE_TEACHER_IDLE_TIMEOUT_MIN" in t and "480" in t
