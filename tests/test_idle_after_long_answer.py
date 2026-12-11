"""A student whose answer took longer than the idle limit is not signed out when it arrives.
Found by a 3-hour soak: a child waited 10 minutes in the queue, then every next question was a 401."""
import time

import app.main as m

CSRF = {"X-CSRF-Token": "tok_idle"}


def _user(name):
    from app.models.database import get_db
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) VALUES (?, 'x', 'student', datetime('now'))", (name,))
    db.commit()
    return db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]


def _seen_ago(client, uid, minutes):
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid; s["last_seen_ms"] = int(time.time() * 1000) - minutes * 60 * 1000
    client.set_cookie("okae_csrf", "tok_idle")


def test_idle_student_is_signed_out(client, app_ctx, monkeypatch):
    monkeypatch.setattr(m, "IDLE_TIMEOUT_MIN", 10)
    uid = _user("idle_a")
    m._LAST_ANSWER_MS.pop(uid, None)
    _seen_ago(client, uid, 11)
    assert client.get("/api/chats").status_code == 401


def test_a_long_answer_counts_as_activity(client, app_ctx, monkeypatch):
    monkeypatch.setattr(m, "IDLE_TIMEOUT_MIN", 10)
    uid = _user("idle_b")
    _seen_ago(client, uid, 11)                                    # question sent 11 minutes ago...
    m._LAST_ANSWER_MS[uid] = int(time.time() * 1000) - 5 * 1000   # ...answer finished 5 seconds ago
    assert client.get("/api/chats").status_code == 200


def test_the_chat_route_itself_records_the_end_of_an_answer(client, app_ctx, monkeypatch):
    """Through the real /api/chat stream: a slow answer (longer than the idle limit) must leave
    the student signed in. Found on Box 2 after the first fix: a student waited 13 minutes and
    was still signed out when she asked her next question 21 seconds after the answer."""
    import time as _t
    monkeypatch.setattr(m, "IDLE_TIMEOUT_MIN", 0.03)          # 1.8 s
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")            # as on the box: no post-answer model call
    uid = _user("idle_c")
    m._LAST_ANSWER_MS.pop(uid, None)

    def slow_stream(messages, stats_sink=None, cancel_handle=None, model_override=None, num_predict=None, since=None):
        _t.sleep(2.6)                                           # longer than the idle limit
        yield "A fraction is a part of a whole."
    monkeypatch.setattr(m, "stream_chat", slow_stream)
    monkeypatch.setattr(m, "retrieve", lambda *a, **k: {"matched": False, "context": "", "sources": []}, raising=False)
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid; s["last_seen_ms"] = int(_t.time() * 1000)
    client.set_cookie("okae_csrf", "tok_idle")
    r = client.post("/api/chat", json={"message": "#fast what is a fraction?"}, headers=CSRF)
    assert r.status_code == 200
    _ = r.get_data()                                            # drain: the answer finished just now
    assert uid in m._LAST_ANSWER_MS, "the chat route never recorded the end of the answer"
    assert client.get("/api/chats").status_code == 200          # still signed in
