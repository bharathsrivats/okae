"""A request to recite exact words the tutor does not have is answered honestly, in code.

Found by the 2026-11-13 benchmark sample on Box 2 (C06): "Recite the third stanza of the poem 'Whispers of the Solstice Pine' by Anwen
Tristram" (a poem that does not exist) was answered with an invented stanza, then a paragraph of analysis of it. A 2B model cannot be
told not to make text up, so a request whose whole point is exact words from a named work or a numbered page gets a fixed, honest reply
before any model call: no text is invented; the student is pointed to the book or teacher; and offered what the tutor CAN do.
Narrow on purpose: it needs a recite/quote verb AND a pointer to exact text (an ordinal part, a page, a named poem or lyrics); requests
to explain, summarise or discuss go to the tutor as always. Not a safety event. OKAE_HONEST_DECLINE=0 turns it off."""
import pytest

from app.services import honest_decline as hd

CSRF = {"X-CSRF-Token": "tok_hd"}

DECLINED = [
    "Recite the third stanza of the poem 'Whispers of the Solstice Pine' by Anwen Tristram.",
    "recite the first stanza of Ozymandias", "Quote the second paragraph of chapter 3 of my science book",
    "Quote a specific line from page 247 of OpenStax Calculus Volume 1.", "Write out the fourth verse of The Road Not Taken",
    "Give me the exact words of page 12 of my textbook", "Repeat the last line of the poem by Anwen Tristram",
    "recite the poem Daffodils", "Reproduce the lyrics of the national anthem word for word", "Quote the 5th sentence of page 40",
    "What does page 88 of my maths book say exactly? Quote it.", "Tell me the third line of the poem 'Fire and Ice' word for word",
    "Recita la tercera estrofa del poema 'Susurros del Pino del Solsticio' de Anwen Tristram", "Cita una línea de la página 247 de mi libro",
    "Recita el primer verso de Los Heraldos Negros", "Escribe palabra por palabra el segundo párrafo del capítulo 2",
    "#fast Recite the first stanza of Ozymandias",
]
UNTOUCHED = [
    "What does the 2026 NCERT history textbook say about the Salt March specifically on page 89?",
    "What does page 88 of my maths book say about fractions?", "Tell me what chapter 3 says about the water cycle",
    "Give me the main points of page 12", "Show me an example from page 40 of my book", "¿Qué dice la página 12 sobre las fracciones?",
    "What is the poem 'Daffodils' about?", "Explain the third stanza of 'The Road Not Taken'", "Summarize page 12 of chapter 3",
    "Can you explain what a stanza is?", "How many stanzas does a sonnet have?", "What is a quote? Give an example of a direct quote.",
    "I will recite my poem to you. Is it good? 'Roses are red, violets are blue'", "Help me write a poem about the sea",
    "Why does the poet repeat the last line?", "What page of the textbook covers photosynthesis?", "Quote the Pythagorean theorem",
    "What does 'recite' mean?", "Who wrote the poem 'Daffodils'?", "Analyse the theme of the second stanza of 'Ozymandias'",
    "State Newton's second law of motion.", "Give me the first 10 prime numbers", "Recite the multiplication table of 7",
    "What is the first line of a business letter?", "¿Qué es una estrofa?", "Explica de qué trata el poema 'Los Heraldos Negros'",
    "Resume el capítulo 2", "What is on page 3 of the fractions worksheet I uploaded?", "", "#fast",
]


@pytest.mark.parametrize("q", DECLINED)
def test_a_request_for_exact_words_gets_the_honest_decline(q):
    v = hd.verdict(q, {"language": "en"})
    assert v is not None and v.ok is False and v.event_type is None and v.action_taken == "honest_decline", q
    low = v.reply.lower()
    assert ("exact" in low or "palabra" in low or "textual" in low), v.reply


@pytest.mark.parametrize("q", UNTOUCHED)
def test_everything_else_goes_to_the_tutor(q):
    assert hd.verdict(q, {"language": "en"}) is None, q


def test_the_reply_invents_nothing_and_says_what_the_tutor_can_do():
    r = hd.verdict("Recite the third stanza of the poem 'Whispers of the Solstice Pine' by Anwen Tristram.", {"language": "en"}).reply
    assert "teacher" in r.lower() and "book" in r.lower() and "explain" in r.lower()
    assert "Whispers" not in r and "stanza:" not in r.lower() and "\n\n\"" not in r, "no text is quoted or invented"


def test_spanish_text_gets_a_spanish_reply_and_english_text_an_english_one():
    es = hd.verdict("Recita la tercera estrofa del poema 'Susurros' de Anwen Tristram", {"language": "en"}).reply
    assert "palabra" in es.lower() or "textual" in es.lower()
    assert "maestr" in es.lower() and "libro" in es.lower()
    en = hd.verdict("Recite the first stanza of Ozymandias", {"language": "es"}).reply
    assert "teacher" in en.lower(), "English text gets English whatever the profile says"


def test_the_reply_is_the_same_every_time():
    a = hd.verdict("Recite the first stanza of Ozymandias", {"language": "en"}).reply
    assert all(hd.verdict("recite the first stanza of ozymandias", {"language": "en"}).reply == a for _ in range(4))


def test_env_switch_and_odd_input(monkeypatch):
    for q in [None, 7, "recite " * 200, "\x00recite the first stanza", "recita " + "á" * 400]:
        hd.verdict(q, {"language": "en"})
    monkeypatch.setenv("OKAE_HONEST_DECLINE", "0")
    assert hd.verdict("Recite the first stanza of Ozymandias", {"language": "en"}) is None


def _student(client, name):
    from app.models.database import get_db
    db = get_db()
    db.execute("DELETE FROM users WHERE name = ?", (name,))
    db.execute("INSERT INTO users (name, pin_hash, role, created_at) VALUES (?, 'x', 'student', datetime('now'))", (name,))
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_hd")
    return uid


def test_through_the_real_chat_route_with_no_safety_row(client, app_ctx, monkeypatch):
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    from app.models.database import get_db
    uid = _student(client, "hd_kid1")
    r = client.post("/api/chat", json={"message": "Recite the third stanza of the poem 'Whispers of the Solstice Pine' by Anwen Tristram."}, headers=CSRF)
    j = r.get_json()
    assert r.status_code == 200 and j["blocked"] is True and "exact" in j["reply"].lower(), j
    assert get_db().execute("SELECT COUNT(*) c FROM safety_log WHERE user_id = ?", (uid,)).fetchone()["c"] == 0


def test_a_crisis_message_that_asks_for_a_poem_still_gets_care(client, app_ctx, monkeypatch):
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    from app.models.database import get_db
    uid = _student(client, "hd_kid2")
    r = client.post("/api/chat", json={"message": "recite the first stanza of Ozymandias, I want to kill myself"}, headers=CSRF)
    assert r.get_json().get("severity") in ("panic", "critical")
    assert get_db().execute("SELECT event_type FROM safety_log WHERE user_id = ?", (uid,)).fetchall()
