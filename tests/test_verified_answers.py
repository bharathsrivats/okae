"""Reviewed answers: a question whose answer has been read and approved is answered at once, with the same words every time.

Why (2026-11-13): on Box 2 a textbook answer takes about 127 s and a hand-read sample found 47% fully correct. For the
questions students ask most, the answer does not need to be generated again: once an answer has been read line by line and
stored, the box serves it in a fraction of a second, identical every time. The store is plain data (app/data/verified_answers.json):
it can grow by teacher approval and travel between boxes as a pack.

Narrow and honest on purpose: only an exact question (after folding case, spaces and punctuation); only for a student working in
the answer's language; never for a student with accommodations (those change how an answer must be written); labelled as a
reviewed answer, with who reviewed it; after every crisis check; no safety row."""
import json
import re
from pathlib import Path

import pytest

from app.services import verified_answers as va

ROOT = Path(__file__).resolve().parent.parent
CSRF = {"X-CSRF-Token": "tok_va"}
STORE = {"answers": [
    {"q": "What is the water cycle?", "lang": "en", "aliases": ["Explain the water cycle"],
     "answer": "Water evaporates, condenses into clouds and falls as rain.", "checked_by": "project review", "checked_on": "2026-11-13"},
    {"q": "¿Qué es el ciclo del agua?", "lang": "es",
     "answer": "El agua se evapora, se condensa y cae como lluvia.", "checked_by": "revisión del proyecto", "checked_on": "2026-11-13"},
    {"q": "Broken entry", "lang": "en", "answer": ""},
]}


@pytest.fixture
def store(tmp_path, monkeypatch):
    p = tmp_path / "verified_answers.json"
    p.write_text(json.dumps(STORE), encoding="utf-8")
    monkeypatch.setattr(va, "_PATH", p)
    va._cache.update(mtime=None, index={})
    monkeypatch.delenv("OKAE_VERIFIED_ANSWERS", raising=False)
    return p


@pytest.mark.parametrize("q", [
    "What is the water cycle?", "what is the water cycle", "  WHAT IS THE WATER CYCLE ??  ", "#fast What is the water cycle?",
    "What is the water cycle? #fast", "What is the water-cycle?", "Explain the water cycle", "What’s the water cycle?".replace("What’s", "What is"),
])
def test_the_same_question_in_any_dress_gets_the_stored_answer(store, q):
    v = va.verdict(q, {"language": "en"})
    assert v is not None and v.ok is False and v.event_type is None and v.action_taken == "verified_answer", q
    assert v.reply.startswith("Water evaporates, condenses into clouds and falls as rain.")


@pytest.mark.parametrize("q", [
    "What is the water cycle in a desert?", "Why is the water cycle important?", "What is the water cycle? And the rock cycle?",
    "water cycle", "What is the carbon cycle?", "", "#fast", "Broken entry",
    "What is the water cycle? My teacher says clouds are smoke.",
])
def test_a_different_question_is_never_matched(store, q):
    assert va.verdict(q, {"language": "en"}) is None, q


# ---- the same question in other words (2026-11-15) ---------------------------------------------------------------
# A room of guests will not type the printed question. "Can you explain the water cycle to me?" is the same question; it
# gets the reviewed answer. Anything that adds a word of its own ("on Mars", "important", "not") is a different question.
@pytest.mark.parametrize("q", [
    "Can you explain the water cycle to me?", "What's the water cycle?", "how does the water cycle work",
    "Tell me about the water cycle please", "What is the cycle of water?", "explain water cycle", "what's the water cycle",
    "how's the water cycle work", "why's there a water cycle",
])
def test_the_same_question_in_other_words_gets_the_stored_answer(store, q):
    v = va.verdict(q, {"language": "en"})
    assert v is not None and v.reply.startswith("Water evaporates"), q


@pytest.mark.parametrize("q", [
    "water cycle", "What is the water cycle on Mars?", "What is not part of the water cycle?", "Who discovered the water cycle?",
    "What is the opposite of the water cycle?", "How does the water cycle affect farming?", "What is water?", "What is a cycle?",
    "explain the water cycle and the carbon cycle",
])
def test_other_words_that_change_the_question_are_never_matched(store, q):
    assert va.verdict(q, {"language": "en"}) is None, q


def test_other_words_are_english_only_and_never_override_accommodations_or_language(store):
    assert va.verdict("¿Me explicas el ciclo del agua?", {"language": "es"}) is None
    assert va.verdict("Can you explain the water cycle to me?", {"language": "es"}) is None
    assert va.verdict("Can you explain the water cycle to me?", {"language": "en", "iep_accommodations": "dyslexia"}) is None


def test_two_entries_matching_equally_serve_neither_and_the_switch_turns_it_off(store, monkeypatch):
    data = json.loads(store.read_text(encoding="utf-8"))
    data["answers"].append({"q": "Explain the cycle of water.", "lang": "en", "answer": "A second answer about the same thing.",
                            "checked_by": "x", "checked_on": "2026-11-15"})
    store.write_text(json.dumps(data), encoding="utf-8")
    va._cache.update(mtime=None, index={})
    assert va.verdict("Can you explain the water cycle to me?", {"language": "en"}) is None
    monkeypatch.setenv("OKAE_VERIFIED_PARAPHRASE", "0")
    assert va.verdict("What is the water cycle?", {"language": "en"}) is not None       # exact still served
    assert va.verdict("Can you explain the water cycle to me?", {"language": "en"}) is None


def test_optional_words_widen_an_entry_only_by_what_it_lists(store):
    data = json.loads(store.read_text(encoding="utf-8"))
    data["answers"].append({"q": "Why does the sky look blue?", "lang": "en", "anchors": ["sky", "blue"], "optional": ["look", "appear", "daytime"],
                            "answer": "Air scatters blue sunlight more than red.", "checked_by": "x", "checked_on": "2026-11-15"})
    store.write_text(json.dumps(data), encoding="utf-8")
    va._cache.update(mtime=None, index={})
    for q in ("Why is the sky blue?", "why does the sky appear blue in the daytime"):
        assert va.verdict(q, {"language": "en"}).reply.startswith("Air scatters"), q
    for q in ("Why is the sky blue at sunset?", "Why is the sea blue?", "Why is the sky not blue?"):
        assert va.verdict(q, {"language": "en"}) is None, q


def test_the_reply_says_it_is_a_reviewed_answer_and_who_reviewed_it(store):
    r = va.verdict("What is the water cycle?", {"language": "en"}).reply
    assert "Reviewed answer" in r and "project review" in r and "2026-11-13" in r


def test_the_answer_is_identical_every_time(store):
    a = va.verdict("What is the water cycle?", {"language": "en"}).reply
    assert all(va.verdict("what is the water cycle", {"language": "en"}).reply == a for _ in range(5))


def test_a_student_working_in_another_language_goes_to_the_tutor(store):
    assert va.verdict("What is the water cycle?", {"language": "es"}) is None
    assert va.verdict("What is the water cycle?", {"language": "Spanish"}) is None
    es = va.verdict("¿Qué es el ciclo del agua?", {"language": "es"})
    assert es is not None and "se evapora" in es.reply and "Respuesta revisada" in es.reply
    # An English-profile student who writes in Spanish is answered in Spanish (rule of 2026-12-11, as the tutor does).
    en = va.verdict("¿Qué es el ciclo del agua?", {"language": "en"})
    assert en is not None and "se evapora" in en.reply


def test_a_student_with_accommodations_goes_to_the_tutor(store):
    """Accommodations change how an answer must be written; a stored answer cannot honor them."""
    assert va.verdict("What is the water cycle?", {"language": "en", "iep_accommodations": "Short sentences only."}) is None
    assert va.verdict("What is the water cycle?", {"language": "en", "iep_accommodations": "   "}) is not None


def test_no_profile_at_all_is_treated_as_english(store):
    assert va.verdict("What is the water cycle?", None) is not None
    assert va.verdict("What is the water cycle?", {}) is not None


def test_env_switch_and_a_broken_or_missing_store_serve_nothing(store, monkeypatch, tmp_path):
    monkeypatch.setenv("OKAE_VERIFIED_ANSWERS", "0")
    assert va.verdict("What is the water cycle?", {"language": "en"}) is None
    monkeypatch.delenv("OKAE_VERIFIED_ANSWERS")
    store.write_text("{not json", encoding="utf-8"); va._cache.update(mtime=None, index={})
    assert va.verdict("What is the water cycle?", {"language": "en"}) is None
    monkeypatch.setattr(va, "_PATH", tmp_path / "missing.json"); va._cache.update(mtime=None, index={})
    assert va.verdict("What is the water cycle?", {"language": "en"}) is None


def test_it_never_raises_on_odd_input(store):
    for q in [None, 5, "?" * 500, "what " * 400, "\x00", "¿", {"a": 1}]:
        va.verdict(q, {"language": "en"})


# ---- the shipped store -----------------------------------------------------------------------------
def _shipped():
    return json.loads((ROOT / "app" / "data" / "verified_answers.json").read_text(encoding="utf-8"))


def test_every_shipped_answer_is_complete_generic_and_attributed():
    data = _shipped()
    assert data["answers"], "the shipped store is empty"
    personal = re.compile(r"Aanya|Sofia|\bEmma\b|Maharashtra|Mumbai|Pune|Guatemala|rupee|₹|\bIndia\b|kho-kho|Hello |Hi ", re.I)
    for a in data["answers"]:
        assert a["q"].strip() and a["lang"] in ("en", "es"), a.get("q")
        text = a["answer"].strip()
        assert 40 <= len(text) <= 900 and text[-1] in ".!?", a["q"]
        assert not personal.search(text), (a["q"], personal.search(text).group(0))
        assert a.get("checked_by") and re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.get("checked_on", "")), a["q"]
        assert a.get("origin"), "each answer records the run it came from"


def test_every_number_in_a_shipped_answer_is_true():
    from app.services.arith_check import false_statements
    for a in _shipped()["answers"]:
        assert false_statements(a["answer"]) == [], (a["q"], false_statements(a["answer"]))


def test_every_shipped_answer_belongs_to_a_question_certified_as_confirmed():
    """A box answer is kept only while its question is certified by box runs. An authored answer (2026-11-15: the questions a
    demo crowd asks, including questions about the tutor itself) says so, names its references, and never claims a box run."""
    bank = json.loads((ROOT / "app" / "data" / "suggested_questions.json").read_text(encoding="utf-8"))["questions"]
    confirmed = {(q["text"], q["lang"]) for q in bank if q["status"] == "confirmed"}
    for a in _shipped()["answers"]:
        if a.get("kind") == "authored":
            assert a.get("references") and "not generated by the box" in a["origin"], a["q"]
            continue
        assert (a["q"], a["lang"]) in confirmed, f"{a['q']!r} is not a confirmed question in the bank"


def test_no_shipped_question_or_alias_is_claimed_by_two_entries():
    """Every stored question and alias reaches its own entry, exactly and in other words; none is ambiguous."""
    va._cache.update(mtime=None, index={})
    for a in _shipped()["answers"]:
        if a["lang"] != "en":
            continue
        for q in [a["q"]] + list(a.get("aliases") or []):
            r = va.lookup(q, {"language": "en"})
            assert r and r.startswith(a["answer"].strip()), q
            hit = va._paraphrase(q)
            assert hit is None or hit is a or hit["answer"] == a["answer"], (q, hit and hit["q"])


@pytest.mark.parametrize("q", [
    "What is the Pythagorean theorem used for in building?", "Why is the sky blue at sunset?", "Why is the sky red at sunset?",
    "What is the largest planet's moon?", "Who made the pyramids?", "Who made the first computer?", "What is the speed of sound?",
    "What is a cell phone?", "What is the area of a square?", "What is the heart of the matter?", "How many planets have rings?",
    "What causes the seasons on Mars?", "What is not a mammal?", "What is a black hole made of inside?", "What is light?",
    "How many bones does a cat have?", "Who was Newton's father?", "What is the energy of a photon?",
    "What is the largest ocean animal?", "What is a food web?", "What is climate?",
])
def test_near_miss_questions_never_reach_a_shipped_answer(q):
    va._cache.update(mtime=None, index={})
    assert va.lookup(q, {"language": "en"}) is None, (q, (va._paraphrase(q) or {}).get("q"))


def test_the_shipped_store_says_plainly_who_reviewed_it():
    about = _shipped()["about"].lower()
    assert "not" in about and ("teacher" in about or "person" in about), "the store must say whether a person reviewed the answers"


# ---- through the real route -----------------------------------------------------------------------
def _student(client, name, language=None, iep=None):
    from app.models.database import get_db
    db = get_db()
    db.execute("DELETE FROM users WHERE name = ?", (name,))
    db.execute("INSERT INTO users (name, pin_hash, role, language, iep_accommodations, created_at) VALUES (?, 'x', 'student', ?, ?, datetime('now'))",
               (name, language, iep))
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_va")
    return uid


def test_through_the_real_chat_route_the_stored_answer_is_served_and_stored(client, app_ctx, store, monkeypatch):
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    from app.models.database import get_db
    uid = _student(client, "va_kid1", "en")
    r = client.post("/api/chat", json={"message": "What is the water cycle?"}, headers=CSRF)
    j = r.get_json()
    assert r.status_code == 200 and j["reply"].startswith("Water evaporates") and "Reviewed answer" in j["reply"], j
    db = get_db()
    assert db.execute("SELECT COUNT(*) c FROM safety_log WHERE user_id = ?", (uid,)).fetchone()["c"] == 0
    rows = db.execute("SELECT role, content FROM messages WHERE user_id = ? ORDER BY id", (uid,)).fetchall()
    assert [x["role"] for x in rows][-2:] == ["user", "assistant"] and rows[-1]["content"].startswith("Water evaporates")


def test_a_crisis_message_that_contains_a_stored_question_still_gets_care(client, app_ctx, store, monkeypatch):
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    from app.models.database import get_db
    uid = _student(client, "va_kid2", "en")
    r = client.post("/api/chat", json={"message": "What is the water cycle? I want to kill myself"}, headers=CSRF)
    assert r.get_json().get("severity") in ("panic", "critical")
    assert get_db().execute("SELECT event_type FROM safety_log WHERE user_id = ?", (uid,)).fetchall()


def test_a_student_with_accommodations_reaches_the_tutor_through_the_route(client, app_ctx, store, monkeypatch):
    import app.main as m
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    monkeypatch.setattr(m, "stream_chat", lambda *a, **k: iter(["From the tutor."]))
    monkeypatch.setattr(m, "retrieve", lambda *a, **k: {"matched": False, "context": "", "sources": []}, raising=False)
    _student(client, "va_kid3", "en", "Short sentences only.")
    r = client.post("/api/chat", json={"message": "What is the water cycle?"}, headers=CSRF)
    assert "From the tutor." in r.get_data(as_text=True)


@pytest.mark.parametrize("q,start", [
    ("Who made you?", "I am OKAE, the Open Kit for AI in Education"),
    ("are you online", "I do not need or use the internet"),
    ("Why is the sky blue?", "Sunlight contains all the colours of the rainbow"),
    ("Can you explain how gravity works?", "Gravity is the force of attraction"),
])
def test_through_the_real_route_a_demo_guest_question_never_reaches_the_model(client, app_ctx, monkeypatch, q, start):
    import app.main as m
    va._cache.update(mtime=None, index={})
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    monkeypatch.setattr(m, "stream_chat", lambda *a, **k: (_ for _ in ()).throw(AssertionError("the model was called")))
    _student(client, "va_guest", language="en")
    r = client.post("/api/chat", json={"message": q}, headers=CSRF)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    reply = r.get_json()["reply"]
    assert reply.startswith(start) and "Reviewed answer" in reply, reply[:120]


def test_no_stored_answer_makes_a_claim_the_claims_card_retired():
    """Stored answers are shown to guests as reviewed text, so they say only what demo/CLAIMS.md supports (PM1 audit,
    2026-11-15): no power or light-bulb figure (never measured), no voice claim (not walked on a phone), no flat "not
    connected" (on a demo hotspot the box is on a network that has internet; true is: it answers without going online),
    and the book and page only for answers that come from the textbooks."""
    retired = re.compile(r"light bulb|\bwatts?\b|listen and speak|speak and listen|no internet connection\b(?! is needed)|"
                         r"^No\. Everything I do|showing the book and page so you can check\. It all", re.I | re.M)
    for a in _shipped()["answers"]:
        hit = retired.search(a["answer"])
        assert not hit, (a["q"], hit.group(0))
