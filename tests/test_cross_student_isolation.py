"""No student can read or change another student's records through any route that takes an id.

The matrix is every non-admin /api/ route with a numeric id (listed from the app's own URL map,
so a new route without a case here fails the coverage test). For each, student A owns the
record, student B tries it: the answer must be 403 or 404 AND A's record must be unchanged.
"""
import json

import pytest

from app.models.database import get_db

CSRF = {"X-CSRF-Token": "tok_iso"}


def _user(name):
    db = get_db()
    row = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    db.execute("INSERT INTO users (name, pin_hash, role, created_at) VALUES (?, 'x', 'student', datetime('now'))", (name,))
    db.commit()
    return db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]


@pytest.fixture
def world(app_ctx):
    db = get_db()
    a, b = _user("iso_owner"), _user("iso_other")
    sid = db.execute("INSERT INTO sessions (user_id, bridge_summary) VALUES (?, 'A title')", (a,)).lastrowid
    db.execute("INSERT INTO messages (session_id, user_id, role, content) VALUES (?, ?, 'user', 'my private question')", (sid, a))
    exam = db.execute("INSERT INTO mock_exams (title, duration_min, total_points, is_active) VALUES ('iso exam', 30, 10, 1)").lastrowid
    att = db.execute("INSERT INTO mock_exam_attempts (exam_id, user_id, status) VALUES (?, ?, 'in_progress')", (exam, a)).lastrowid
    pid = db.execute("INSERT INTO projects (user_id, title, stages_json, current_stage, status, notes) "
                     "VALUES (?, 'A project', ?, 0, 'active', 'A notes')", (a, json.dumps(["one", "two"]))).lastrowid
    wid = db.execute("INSERT INTO vocab (user_id, word, seen_count, correct_count) VALUES (?, 'photosynthesis', 1, 0)", (a,)).lastrowid
    db.commit()
    return {"a": a, "b": b, "sid": sid, "exam": exam, "att": att, "pid": pid, "wid": wid}


def _snapshot(w):
    db = get_db()
    return {
        "session": tuple(db.execute("SELECT user_id, bridge_summary, ended_at FROM sessions WHERE id = ?", (w["sid"],)).fetchone() or ()),
        "messages": db.execute("SELECT COUNT(*) FROM messages WHERE session_id = ?", (w["sid"],)).fetchone()[0],
        "attempt": tuple(db.execute("SELECT user_id, status, submitted_at FROM mock_exam_attempts WHERE id = ?", (w["att"],)).fetchone() or ()),
        "answers": db.execute("SELECT COUNT(*) FROM mock_exam_answers WHERE attempt_id = ?", (w["att"],)).fetchone()[0],
        "project": tuple(db.execute("SELECT user_id, current_stage, notes FROM projects WHERE id = ?", (w["pid"],)).fetchone() or ()),
        "vocab": tuple(db.execute("SELECT user_id, seen_count, correct_count, next_review_at FROM vocab WHERE id = ?", (w["wid"],)).fetchone() or ()),
    }


CASES = {
    ("DELETE", "/api/chats/<int:sid>"): lambda w: (f"/api/chats/{w['sid']}", None),
    ("POST", "/api/chats/<int:sid>/rename"): lambda w: (f"/api/chats/{w['sid']}/rename", {"title": "pwned"}),
    ("POST", "/api/chats/<int:sid>/resume"): lambda w: (f"/api/chats/{w['sid']}/resume", {}),
    ("POST", "/api/exam-attempts/<int:attempt_id>/answer"): lambda w: (f"/api/exam-attempts/{w['att']}/answer", {"question_id": 1, "answer": "x"}),
    ("GET", "/api/exam-attempts/<int:attempt_id>/result"): lambda w: (f"/api/exam-attempts/{w['att']}/result", None),
    ("POST", "/api/exam-attempts/<int:attempt_id>/submit"): lambda w: (f"/api/exam-attempts/{w['att']}/submit", {}),
    ("POST", "/api/projects/<int:pid>/advance"): lambda w: (f"/api/projects/{w['pid']}/advance", {}),
    ("POST", "/api/projects/<int:pid>/notes"): lambda w: (f"/api/projects/{w['pid']}/notes", {"note": "pwned"}),
    ("POST", "/api/vocab/<int:word_id>/review"): lambda w: (f"/api/vocab/{w['wid']}/review", {"correct": True}),
}
# Exams are class-wide (not owned by one student); starting one is governed by assignment rules,
# covered in the exam tests. Listed here so the coverage check below stays exhaustive.
NOT_OWNED = {("POST", "/api/exams/<int:exam_id>/start")}


def test_every_id_route_is_in_the_matrix(flask_app):
    seen = set()
    for r in flask_app.url_map.iter_rules():
        if "<int:" in r.rule and r.rule.startswith("/api/") and not r.rule.startswith("/api/admin/"):
            for m in r.methods - {"HEAD", "OPTIONS"}:
                seen.add((m, r.rule))
    missing = seen - set(CASES) - NOT_OWNED
    assert not missing, f"new id-taking routes need an isolation case: {sorted(missing)}"


@pytest.mark.parametrize("key", sorted(CASES))
def test_another_student_cannot_touch_it(client, world, key):
    method, _ = key
    before = _snapshot(world)
    with client.session_transaction() as s:
        s["user_id"] = world["b"]
    client.set_cookie("okae_csrf", "tok_iso")
    url, body = CASES[key](world)
    r = client.open(url, method=method, json=body, headers=CSRF)
    text = r.get_data(as_text=True)
    assert r.status_code in (403, 404), (key, r.status_code, text[:200])
    assert "my private question" not in text and "A notes" not in text and "A title" not in text
    assert _snapshot(world) == before, key


def test_every_teacher_route_refuses_a_student(client, world, flask_app):
    """Every /api/admin/ route (from the app's own route table) answers 401/403 to a signed-in
    student, for every method it accepts."""
    import re
    with client.session_transaction() as s:
        s["user_id"] = world["b"]
    client.set_cookie("okae_csrf", "tok_iso")
    allowed_for_anyone = {"/api/admin/login"}          # the teacher sign-in form itself
    bad = []
    for r in flask_app.url_map.iter_rules():
        if not r.rule.startswith("/api/admin/") or r.rule in allowed_for_anyone:
            continue
        url = re.sub(r"<int:[^>]+>", str(world["a"]), r.rule)
        url = re.sub(r"<[^>]+>", "x", url)
        for m in sorted(r.methods - {"HEAD", "OPTIONS"}):
            resp = client.open(url, method=m, json={}, headers=CSRF)
            if resp.status_code not in (401, 403):
                bad.append((m, r.rule, resp.status_code))
    assert not bad, bad
