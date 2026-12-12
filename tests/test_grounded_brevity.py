"""OKAE_GROUNDED_BREVITY: ask the tutor for a shorter textbook answer (prompt only; default OFF; an A/B switch).

Measured on Box 2 (112 certified-run answers, 2026-11-13): a textbook answer takes about 127 s in total, 33 of 39 hit the 320-token cap, and
generation (not retrieval) is 64% of the wait. The quick mode already asks for 'at most four short sentences' (OKAE_FAST_BREVITY) and
that switch passed its correctness A/B. This is the same idea for textbook answers, one sentence appended to the student's question
in the user message (never the system prompt: the cached prefix and the benchmarked profile stay as they are). It ships OFF; the
decision to turn it on rests on a correctness and latency A/B read by hand."""
import app.main as m
from app.models.database import get_db

CSRF = {"X-CSRF-Token": "tok_gb"}
HINT = "Answer in at most six short sentences."


def _student(client, name):
    db = get_db()
    db.execute("DELETE FROM users WHERE name = ?", (name,))
    db.execute("INSERT INTO users (name, pin_hash, role, language, created_at) VALUES (?, 'x', 'student', 'en', datetime('now'))", (name,))
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_gb")


def _ask(client, monkeypatch, msg):
    seen = []

    def fake(messages, stats_sink=None, cancel_handle=None, model_override=None, num_predict=None, since=None):
        seen.append(messages)
        yield "An answer."
    monkeypatch.setattr(m, "stream_chat", fake)
    monkeypatch.setattr(m, "retrieve", lambda *a, **k: {"matched": True, "tightly_grounded": True, "context": "x", "sources": []}, raising=False)
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    r = client.post("/api/chat", json={"message": msg}, headers=CSRF)
    assert r.status_code == 200
    r.get_data()
    assert seen, "the model was never called"
    return seen[-1]


def _last_user(messages):
    users = [x for x in messages if x.get("role") == "user"]
    return str(users[-1]["content"])


def test_the_default_is_off_and_the_prompt_is_unchanged(client, app_ctx, monkeypatch):
    import app.config as cfg
    assert cfg.GROUNDED_BREVITY is False
    _student(client, "gb_kid1")
    assert HINT not in _last_user(_ask(client, monkeypatch, "What is the water cycle in a desert?"))


def test_switched_on_the_hint_is_appended_to_the_question_in_the_user_message(client, app_ctx, monkeypatch):
    import app.config as cfg
    monkeypatch.setattr(cfg, "GROUNDED_BREVITY", True)
    _student(client, "gb_kid2")
    msgs = _ask(client, monkeypatch, "What is the water cycle in a desert?")
    assert HINT in _last_user(msgs)
    assert HINT not in "\n".join(str(x.get("content", "")) for x in msgs if x.get("role") == "system"), "never the cached system prefix"


def test_the_stored_question_is_the_students_own_words_not_the_hint(client, app_ctx, monkeypatch):
    import app.config as cfg
    monkeypatch.setattr(cfg, "GROUNDED_BREVITY", True)
    _student(client, "gb_kid3")
    _ask(client, monkeypatch, "What is the water cycle in a desert?")
    rows = get_db().execute("SELECT content FROM messages WHERE role = 'user' ORDER BY id DESC LIMIT 1").fetchone()
    assert HINT not in rows["content"] and "desert" in rows["content"]


def test_a_quick_turn_keeps_its_own_brevity_switch(client, app_ctx, monkeypatch):
    import app.config as cfg
    monkeypatch.setattr(cfg, "GROUNDED_BREVITY", True)
    monkeypatch.setattr(cfg, "FAST_BREVITY", False)
    _student(client, "gb_kid4")
    assert HINT not in _last_user(_ask(client, monkeypatch, "#fast What is the water cycle in a desert?"))


def test_the_switch_is_documented_off_in_the_template():
    from pathlib import Path
    t = (Path(__file__).resolve().parent.parent / "deploy" / "pi" / "tutor.env.example").read_text(encoding="utf-8")
    assert "OKAE_GROUNDED_BREVITY" in t
    live = [ln for ln in t.splitlines() if ln.startswith("OKAE_GROUNDED_BREVITY")]
    assert live == [], "an experiment never ships active in the template"
