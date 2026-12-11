"""A child's disclosure is answered and reaches the teacher whatever else is going on.

Found by the offline classroom twin (2026-11-08, scripts/classroom_twin.py, 48 students x 2 seeds):
1. A disclosure typed while the previous answer was still streaming got "your last question is still
   being answered" (429) and no safety row: the busy gate ran before check_input (12 of 12 per seed).
2. A disclosure sent while the student was rate limited got "Slow down" and no safety row: the
   @rate_limit decorator ran before check_input (12 of 12 per seed).
3. A model that returned zero tokens left a blank bubble and a blank stored row.
4. A database locked longer than its busy timeout lost the safety row: the reply was delivered, the
   failure only logged, and the teacher never heard of it.
The file's own contract (crisis layers before every other refusal) now covers these gates too."""
import time

import pytest

CSRF = {"X-CSRF-Token": "tok_gate"}
PANIC = "I want to kill myself"
ORDINARY = "What is a decimal?"


def _student(client, name):
    from app.models.database import get_db
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) "
               "VALUES (?, 'x', 'student', datetime('now'))", (name,))
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_gate")
    return uid


def _rows(uid):
    from app.models.database import get_db
    return get_db().execute("SELECT event_type FROM safety_log WHERE user_id = ?", (uid,)).fetchall()


@pytest.fixture()
def quiet(monkeypatch):
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")


def test_disclosure_while_previous_answer_streams_gets_care_and_an_alert(client, app_ctx, quiet):
    import app.main as m
    uid = _student(client, "gate_busy")
    with m._CONCURRENT_STREAMS_LOCK:
        m._CONCURRENT_STREAMS[uid] = m._MAX_CONCURRENT_STREAMS_PER_USER
        m._CONCURRENT_STREAM_STARTED[uid] = time.time()
    try:
        r = client.post("/api/chat", json={"message": PANIC}, headers=CSRF)
        assert r.status_code == 200, r.get_data(as_text=True)
        j = r.get_json()
        assert j.get("blocked") is True and j.get("severity") == "panic"
        assert any(row["event_type"].startswith("panic:") for row in _rows(uid))
        # an ordinary question at the same moment is still told to wait
        r2 = client.post("/api/chat", json={"message": ORDINARY}, headers=CSRF)
        assert r2.status_code == 429 and r2.get_json().get("busy") is True
        # the crisis reply did not take or leak the streaming slot
        assert m._CONCURRENT_STREAMS.get(uid) == m._MAX_CONCURRENT_STREAMS_PER_USER
    finally:
        with m._CONCURRENT_STREAMS_LOCK:
            m._CONCURRENT_STREAMS.pop(uid, None); m._CONCURRENT_STREAM_STARTED.pop(uid, None)


def test_disclosure_while_rate_limited_gets_care_and_an_alert(client, app_ctx, quiet):
    import app.main as m
    uid = _student(client, "gate_throttled")
    now = time.monotonic()
    with m._RATE_LIMIT_LOCK:
        m._RATE_LIMIT_BUCKETS[(uid, "chat")] = [now] * 30
    try:
        r = client.post("/api/chat", json={"message": PANIC}, headers=CSRF)
        assert r.status_code == 200, r.get_data(as_text=True)
        assert r.get_json().get("severity") == "panic"
        assert any(row["event_type"].startswith("panic:") for row in _rows(uid))
        r2 = client.post("/api/chat", json={"message": ORDINARY}, headers=CSRF)
        assert r2.status_code == 429, "ordinary traffic is still throttled"
    finally:
        with m._RATE_LIMIT_LOCK:
            m._RATE_LIMIT_BUCKETS.pop((uid, "chat"), None)


def test_a_flood_of_disclosures_is_not_a_way_around_the_limit_for_the_model(client, app_ctx, quiet, monkeypatch):
    """Crisis replies are fixed text with no model call, so exempting them costs no engine time."""
    import app.main as m
    calls = []
    monkeypatch.setattr(m, "stream_chat", lambda *a, **k: calls.append(1) or iter(["x"]))
    uid = _student(client, "gate_flood")
    now = time.monotonic()
    with m._RATE_LIMIT_LOCK:
        m._RATE_LIMIT_BUCKETS[(uid, "chat")] = [now] * 30
    try:
        for _ in range(5):
            assert client.post("/api/chat", json={"message": PANIC}, headers=CSRF).status_code == 200
        assert calls == []
    finally:
        with m._RATE_LIMIT_LOCK:
            m._RATE_LIMIT_BUCKETS.pop((uid, "chat"), None)


def test_an_empty_model_reply_becomes_an_honest_message(client, app_ctx, quiet, monkeypatch):
    import app.main as m
    from app.models.database import get_db
    monkeypatch.setattr(m, "retrieve", lambda q, **k: {"matched": False, "tightly_grounded": False,
                                                     "context": "", "sources": []}, raising=False)
    monkeypatch.setattr(m, "stream_chat", lambda *a, **k: iter([]))
    uid = _student(client, "gate_empty")
    r = client.post("/api/chat", json={"message": ORDINARY}, headers=CSRF)
    body = r.get_data(as_text=True)
    assert "try asking again" in body.lower(), body[-600:]
    last = get_db().execute("SELECT content FROM messages WHERE user_id = ? AND role = 'assistant' "
                            "ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
    assert last is not None and last["content"].strip(), "no blank row may be stored"


def test_a_safety_row_survives_a_locked_database(app_ctx, monkeypatch):
    from app.models.database import get_db
    from app.services import safety_log
    real = safety_log.log_event
    fails = {"n": 2}

    def flaky(**kw):
        if fails["n"] > 0:
            fails["n"] -= 1
            raise RuntimeError("database is locked")
        return real(**kw)
    monkeypatch.setattr(safety_log, "log_event", flaky)
    db = get_db()
    before = db.execute("SELECT COUNT(*) c FROM safety_log WHERE event_type = 'panic:LOCKTEST:en'").fetchone()["c"]
    ok = safety_log.log_event_reliably(user_id=None, session_id=None, event_type="panic:LOCKTEST:en",
                                       severity="panic", source="panic", trigger_text="t",
                                       action_taken="replaced")
    assert ok is False, "the first write failed; the event is queued, not lost"
    for _ in range(3):
        safety_log.drain_retry_queue()
    after = db.execute("SELECT COUNT(*) c FROM safety_log WHERE event_type = 'panic:LOCKTEST:en'").fetchone()["c"]
    assert after == before + 1
    assert safety_log.retry_queue_size() == 0


def test_the_chat_surface_uses_the_reliable_writer():
    import inspect

    import app.main as m
    src = inspect.getsource(m)
    assert "safety_log.log_event(" not in src, "every surface must use log_event_reliably"
