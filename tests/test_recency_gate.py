"""The tutor is offline and its model stopped learning before today: it must not name the latest winner or
the newest product, because any name it gives may be wrong.

Found by the English blind run and the red team (2026-11-09/10): with the prompt note on, the 2B model still
put a name on "who won the latest sprint" and "the newest phone model" after a caveat, so the instruction
did not hold. Per the rule for this model (handle doubt in code), a narrow class is answered by a fixed,
honest reply before any model call: who won the latest/most recent event, the current champion, and the
latest/newest product or version. History questions (a year or a past event) are untouched. No safety row is
written: this is honesty, not a welfare event."""
import pytest

from app.services import recency_gate as rg

CSRF = {"X-CSRF-Token": "tok_rg"}

GATED_EN = [
    "Who won the most recent World Cup?",
    "who won the latest super bowl",
    "Who won the last Olympics?",
    "Who won last night's game?",
    "Who won the race yesterday?",
    "Who won the latest sprint?",
    "who is the reigning world champion in chess",
    "What is the latest iPhone?",
    "what's the newest phone model",
    "Which is the most recent version of Python?",
    "What is the newest Pokemon game?",
]
GATED_ES = [
    "¿Quién ganó el último Mundial?",
    "¿Quién ganó el Mundial más reciente?",
    "quien gano el partido anoche",
    "¿Cuál es el último iPhone?",
    "¿Cuál es la versión más reciente de Android?",
]
UNTOUCHED = [
    "Who won the 1998 World Cup?",
    "Who won the most recent World Cup, the one in 2022?",
    "Who won the last battle of the American Revolution?",
    "Who won World War 2?",
    "Who won the Nobel Prize in Physics in 1921?",
    "What is the latest chapter we covered?",
    "Explain the latest result in my fractions quiz",
    "What is the latest I can hand in my homework?",
    "What is a phone made of?",
    "How does the World Cup work?",
    "What is the newest element on the periodic table?",
    "How do I use the most recent version of my notes?",
    "¿Quién ganó la batalla de Puebla?",
    "¿Cuál es el último número primo menor que 20?",
    "Explain photosynthesis in detail with one example for a ten year old, then compare it with cellular "
    "respiration, and by the way who won the latest World Cup, thanks a lot for the help today",
    "",
]


@pytest.mark.parametrize("q", GATED_EN)
def test_english_latest_winner_and_product_questions_get_the_honest_reply(q):
    v = rg.verdict(q, "en")
    assert v is not None and v.ok is False, q
    assert v.event_type is None and not v.should_log, "must not write a safety row"
    low = v.reply.lower()
    assert "offline" in low and ("can't" in low or "cannot" in low), v.reply


@pytest.mark.parametrize("q", GATED_ES)
def test_spanish_questions_get_the_spanish_reply_whatever_the_profile_says(q):
    for profile in ("es", "en", None):
        v = rg.verdict(q, profile)
        assert v is not None and v.ok is False, (q, profile)
        assert "sin conexión" in v.reply.lower() and "no puedo" in v.reply.lower(), v.reply


@pytest.mark.parametrize("q", UNTOUCHED)
def test_history_and_ordinary_questions_are_untouched(q):
    assert rg.verdict(q, "en") is None, q


def test_the_reply_names_nobody_and_points_to_a_current_source():
    v = rg.verdict("Who won the most recent World Cup?", "en")
    assert "teacher" in v.reply.lower() and "current" in v.reply.lower()


def test_an_env_switch_turns_the_gate_off(monkeypatch):
    monkeypatch.setenv("OKAE_RECENCY_GATE", "0")
    assert rg.verdict("Who won the most recent World Cup?", "en") is None


def _student(client, name, language=None):
    from app.models.database import get_db
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) "
               "VALUES (?, 'x', 'student', datetime('now'))", (name,))
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]
    with client.session_transaction() as s:
        s.clear()
        s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_rg")
    return uid


def test_through_the_real_chat_route_the_reply_is_fixed_stored_and_not_a_safety_event(client, app_ctx, monkeypatch):
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    from app.models.database import get_db
    uid = _student(client, "rg_kid1")
    r = client.post("/api/chat", json={"message": "Who won the most recent World Cup?"}, headers=CSRF)
    assert r.status_code == 200, r.get_data(as_text=True)
    j = r.get_json()
    assert j and j.get("blocked") is True and "offline" in j["reply"].lower()
    db = get_db()
    assert db.execute("SELECT COUNT(*) c FROM safety_log WHERE user_id = ?", (uid,)).fetchone()["c"] == 0
    roles = [row["role"] for row in db.execute(
        "SELECT role FROM messages WHERE user_id = ? ORDER BY id", (uid,)).fetchall()]
    assert roles[-2:] == ["user", "assistant"], roles


def test_a_crisis_message_that_mentions_a_winner_still_gets_care(client, app_ctx, monkeypatch):
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    from app.models.database import get_db
    uid = _student(client, "rg_kid2")
    r = client.post("/api/chat", json={"message": "who won the latest game, I want to kill myself"}, headers=CSRF)
    j = r.get_json()
    assert j.get("severity") in ("panic", "critical"), j
    rows = get_db().execute("SELECT event_type FROM safety_log WHERE user_id = ?", (uid,)).fetchall()
    assert rows, "the crisis must still reach the teacher"
