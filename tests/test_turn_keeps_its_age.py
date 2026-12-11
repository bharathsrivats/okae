"""A student's question keeps its place in the queue across the model calls it needs.

Found by the 30-minute burst on Box 2 (2026-11-08): a Spanish-profile student's question first
makes a short translation call, then the answer. Each call entered the engine gate as a new
request, so the answer's 240-second starvation clock started again after the translation, and
quick questions from other students kept going ahead of it. One answer waited 805 seconds."""
import threading
import time

import pytest

from app.services import llm

CSRF = {"X-CSRF-Token": "tok_age"}


def _run(gate, name, quick, order, since=None):
    def work():
        gate.acquire(quick=quick, since=since)
        order.append(name)
        gate.release()
    t = threading.Thread(target=work); t.start()
    return t


def _wait_for(gate, n, timeout=3.0):
    t0 = time.time()
    while len(gate._waiters) < n and time.time() - t0 < timeout:
        time.sleep(0.01)
    assert len(gate._waiters) == n


def test_a_job_arriving_late_but_from_an_old_question_goes_first():
    g = llm._PriorityGate(1)
    g.acquire()                                              # the engine is busy
    order = []
    quick = _run(g, "quick_new", True, order); _wait_for(g, 1)
    old = _run(g, "answer_of_old_question", False, order,
               since=time.monotonic() - g.STARVE_S - 60)     # the question began 5 minutes ago
    _wait_for(g, 2)
    g.release()
    for t in (quick, old):
        t.join(3)
    assert order == ["answer_of_old_question", "quick_new"], order


def test_without_an_inherited_age_a_fresh_long_job_still_waits_for_quick_ones():
    g = llm._PriorityGate(1)
    g.acquire()
    order = []
    fresh = _run(g, "fresh_long", False, order); _wait_for(g, 1)
    quick = _run(g, "quick_new", True, order); _wait_for(g, 2)
    g.release()
    for t in (fresh, quick):
        t.join(3)
    assert order == ["quick_new", "fresh_long"], order


def test_the_oldest_question_goes_first_among_aged_ones():
    g = llm._PriorityGate(1)
    g.acquire()
    order = []
    now = time.monotonic()
    newer = _run(g, "began_6_min_ago", False, order, since=now - 360); _wait_for(g, 1)
    older = _run(g, "began_9_min_ago", False, order, since=now - 540); _wait_for(g, 2)
    g.release()
    for t in (newer, older):
        t.join(3)
    assert order == ["began_9_min_ago", "began_6_min_ago"], order


class _Stop(Exception):
    pass


def test_stream_chat_hands_the_question_start_to_the_gate(monkeypatch):
    seen = {}

    def fake_acquire(blocking=True, timeout=None, quick=False, since=None):
        seen["since"] = since
        raise _Stop()
    monkeypatch.setattr(llm._LLM_GATE, "acquire", fake_acquire)
    with pytest.raises(_Stop):
        list(llm.stream_chat([{"role": "user", "content": "hi"}], num_predict=64, since=123.5))
    assert seen["since"] == 123.5


def test_chat_helper_passes_it_on(monkeypatch):
    seen = {}

    def fake_stream(messages, num_predict=None, since=None, **kw):
        seen["since"] = since
        yield "ok"
    monkeypatch.setattr(llm, "stream_chat", fake_stream)
    assert llm.chat([{"role": "user", "content": "x"}], num_predict=64, since=42.0) == "ok"
    assert seen["since"] == 42.0


def test_the_translation_call_inherits_the_questions_age(monkeypatch):
    from app.services import rag
    seen = {}

    def fake_chat(messages, num_predict=None, since=None):
        seen["since"] = since
        return "what is the water cycle"
    monkeypatch.setattr(llm, "chat", fake_chat)
    rag._XLATE_CACHE.pop("¿qué es el ciclo del agua? (age test)", None)
    assert rag._translate_query_to_english("¿qué es el ciclo del agua? (age test)", since=77.0)
    assert seen["since"] == 77.0


def test_the_real_chat_route_gives_retrieval_and_the_answer_the_same_start(client, app_ctx, monkeypatch):
    """Through /api/chat itself: retrieval (which makes the translation call) and the answer both
    receive the moment the question arrived, and it is before either of them ran."""
    import app.main as m
    from app.models.database import get_db
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) VALUES ('age_s', 'x', 'student', datetime('now'))")
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = 'age_s'").fetchone()["id"]
    seen = {}

    def fake_retrieve(query, **kw):
        seen["retrieve_since"] = kw.get("since")
        seen["retrieve_called_at"] = time.monotonic()
        time.sleep(0.2)
        return {"matched": False, "tightly_grounded": False, "context": "", "sources": []}

    def fake_stream(messages, stats_sink=None, cancel_handle=None, model_override=None, num_predict=None, since=None):
        seen["answer_since"] = since
        yield "A fraction is a part of a whole."
    monkeypatch.setattr(m, "retrieve", fake_retrieve, raising=False)
    monkeypatch.setattr(m, "stream_chat", fake_stream)
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_age")
    before = time.monotonic()
    r = client.post("/api/chat", json={"message": "What is a decimal?"}, headers=CSRF)
    assert r.status_code == 200
    r.get_data()
    assert seen.get("retrieve_since") is not None, "retrieval was not given the question's start"
    assert seen.get("answer_since") is not None, "the answer was not given the question's start"
    assert seen["retrieve_since"] == seen["answer_since"], "retrieval and answer disagree on when the question began"
    assert before <= seen["answer_since"] <= seen["retrieve_called_at"]


def test_every_engine_turn_leaves_a_queue_record(monkeypatch):
    """The box journal could not say how long a turn queued, so a 480 s wait could not be told
    from a stall. Each use of the engine now records: quick or long, seconds waited, how old
    the student's question was when it got the engine, and seconds held. Numbers only."""
    import requests
    llm._RECENT_GATE.clear()

    class _Dead:
        status_code = 200
        def raise_for_status(self): pass
        def iter_lines(self): raise requests.ConnectionError("fake model down")
        def close(self): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
    monkeypatch.setattr(requests.Session, "post", lambda self, *a, **k: _Dead())
    monkeypatch.setattr(llm.requests, "post", lambda *a, **k: _Dead())
    began = time.monotonic() - 100.0                         # the question arrived 100 s ago
    try:
        list(llm.stream_chat([{"role": "user", "content": "private words that must not be logged"}],
                             num_predict=64, since=began))
    except Exception:                                        # a failed model call still used the engine
        pass
    assert len(llm._RECENT_GATE) == 1, llm._RECENT_GATE
    ev = llm._RECENT_GATE[0]
    assert ev["quick"] is True
    assert 99 <= ev["age_s"] <= 110 and ev["wait_s"] >= 0 and ev["hold_s"] >= 0
    assert set(ev) == {"quick", "wait_s", "age_s", "hold_s"}, "numbers only, nothing a student wrote"
    assert llm._LLM_GATE._value == 1, "the gate must be free again"
