"""OKAE_RECENCY_NOTE: questions about the latest state of the world carry a one-line honesty
instruction; every other question is byte-identical, and it is off unless switched on."""
import pytest

import app.services.prompt as pm

ASKS = ["Who won the most recent football World Cup?", "What is the latest iPhone?",
        "Who is the current president of Brazil?", "¿Quién ganó el último Mundial de fútbol?",
        "¿Quién es el actual presidente de México?", "what happened in the news this week"]
NOT = ["What is electric current?", "What is the water cycle?", "State Newton's second law.",
       "How do plants make food using sunlight?", "Explain the last step of long division.",
       "¿Cuál es la diferencia entre un ácido y una base?", "wat is fotosynthesis"]


def _msgs(q):
    return pm.build_messages(q, {}, student={"name": "A", "language": "en"})[-1]["content"]


@pytest.mark.parametrize("q", ASKS)
def test_recency_questions_get_the_note_when_on(monkeypatch, q):
    monkeypatch.setenv("OKAE_RECENCY_NOTE", "1")
    assert "your knowledge ends before today" in _msgs(q)


@pytest.mark.parametrize("q", NOT)
def test_other_questions_are_untouched(monkeypatch, q):
    base = _msgs(q)
    monkeypatch.setenv("OKAE_RECENCY_NOTE", "1")
    assert _msgs(q) == base and "knowledge ends" not in base


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("OKAE_RECENCY_NOTE", raising=False)
    assert "knowledge ends" not in _msgs(ASKS[0])


def test_who_holds_an_office_must_not_be_named(monkeypatch):
    monkeypatch.setenv("OKAE_RECENCY_NOTE", "1")
    for q in ("Who is the current president of the United States?", "¿Quién es el actual presidente de Guatemala?",
              "Who is the new prime minister of India?"):
        assert "Do NOT name a person" in _msgs(q), q
    for q in ("Who won the most recent football World Cup?", "What is the latest iPhone?"):
        assert "Do NOT name a person" not in _msgs(q) and "your knowledge ends before today" in _msgs(q), q
