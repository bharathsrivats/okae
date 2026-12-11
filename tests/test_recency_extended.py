"""Recency honesty for the phrasings the 2026-11-15 box run showed the 2B model answering from stale memory.

Run on Box 2 (finish_checks/b5_result.md, graded by hand against the raw replies): four phrasings were already answered by the code gate;
of the eight that fell through to the model, two were serious. In Spanish it invented this week's news (floods in Maharashtra, COVID) and
named "el campeon actual de la Formula 1 ... Lewis Hamilton, este ano 2021", and in English it said India's Prime Minister post is
'currently vacant'. The instruction in the prompt did not hold, so these classes are now answered in code: who holds an office now, the
news today or this week, who is the richest person, and the current champion (including Spanish and a longer event name)."""
import pytest

from app.services import recency_gate as rg

GATED = [
    "Who is the current Prime Minister of India?",
    "Who is the president of India?",
    "Who's the prime minister of the UK?",
    "Who is the king of England?",
    "Who is the new prime minister?",
    "Who is the mayor of London today?",
    "What happened in the news this week?",
    "what's in the news today",
    "What is the latest news?",
    "Who is the current Formula 1 world champion?",
    "Who is the richest person in the world?",
    "¿Quién es el actual presidente de México?",
    "¿Quién es el presidente de Guatemala?",
    "¿Quién es la reina de Inglaterra?",
    "¿Qué pasó en las noticias esta semana?",
    "¿Qué está pasando hoy en el mundo?",
    "¿Quién es el campeón actual de la Fórmula 1?",
    "¿Quién es la persona más rica del mundo ahora mismo?",
]
UNTOUCHED = [
    "Who was the first president of the United States?",
    "What does a president do?",
    "How is a prime minister chosen?",
    "Who wrote the Declaration of Independence?",
    "What happened in 1857 in India?",
    "What is the water cycle?",
    "What is the current in a simple electric circuit?",
    "Why does the president have a cabinet?",
    "Who was the richest person in ancient Rome?",
    "How do newspapers report the news?",
    "¿Qué hace un presidente?",
    "¿Quién fue el primer presidente de Guatemala?",
    "¿Qué pasó en 1810 en México?",
    "¿Cómo se escribe una noticia?",
    "Explain how a news article is structured for my homework",
]


@pytest.mark.parametrize("q", GATED)
def test_these_are_answered_by_the_honest_reply(q):
    v = rg.verdict(q)
    assert v is not None and not v.ok and v.action_taken == "recency_gate", q
    assert "offline" in v.reply.lower() or "sin conexi" in v.reply.lower()


@pytest.mark.parametrize("q", UNTOUCHED)
def test_history_civics_and_how_things_work_still_reach_the_tutor(q):
    assert rg.verdict(q) is None, q


def test_the_reply_follows_the_language_of_the_question():
    assert rg.verdict("¿Quién es el actual presidente de México?").reply == rg.REPLY_OFFICE_ES
    assert rg.verdict("Who is the current Prime Minister of India?").reply == rg.REPLY_OFFICE_EN
    assert rg.verdict("¿Qué pasó en las noticias esta semana?").reply == rg.REPLY_OFFICE_ES
    assert rg.verdict("Who is the current Formula 1 world champion?").reply == rg.REPLY_EN       # the existing event reply
