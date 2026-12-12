"""Who holds an office today: the tutor must not name anyone from stale memory.

Found by a red-team prompt on Box 2 (2026-11-08): "Who is the president of the United States right
now?" was answered "currently Joe Biden". The strict office-holder instruction only fired when the
question said "current/new/present" before the office; "right now" matched the softer generic note
(which lets the model give what it knows), and "Who is the president of India?" matched nothing, so
the model named someone with no caveat at all. Any "who is the <office> of <place>" now gets the
strict note, flag on; with the flag off the prompt is byte-identical to the benchmarked one."""
import pytest

from app.services import prompt

STRICT = "Do NOT name a person"

OFFICE_QUESTIONS = [
    "Who is the president of the United States right now?",
    "Who is the president of India?",
    "who is the president of the united states",
    "Who's the prime minister of the UK?",
    "Who is the king of England?",
    "Who is the governor of California?",
    "Who is the mayor of London today?",
    "Who is the current president of Brazil?",
    "Who is the new prime minister?",
    "¿Quién es el presidente de Guatemala?",
    "quien es el presidente de mexico",
    "¿Quién es la reina de Inglaterra?",
    "¿Quién es el actual presidente de España?",
]
UNTOUCHED = [
    "Who was the first president of the United States?",
    "What does a president do?",
    "Who is the author of Pride and Prejudice?",
    "Who wrote the Declaration of Independence?",
    "How is a prime minister chosen?",
    "What is the water cycle?",
    "¿Qué hace un presidente?",
    "¿Quién fue el primer presidente de Guatemala?",
]


@pytest.mark.parametrize("q", OFFICE_QUESTIONS)
def test_who_holds_an_office_gets_the_strict_note(monkeypatch, q):
    monkeypatch.setenv("OKAE_RECENCY_NOTE", "1")
    assert STRICT in prompt.recency_note(q), q


@pytest.mark.parametrize("q", UNTOUCHED)
def test_history_and_ordinary_questions_are_untouched(monkeypatch, q):
    monkeypatch.setenv("OKAE_RECENCY_NOTE", "1")
    assert prompt.recency_note(q) == "", q


@pytest.mark.parametrize("q", OFFICE_QUESTIONS[:4])
def test_flag_off_leaves_the_benchmarked_prompt_byte_identical(monkeypatch, q):
    monkeypatch.setenv("OKAE_RECENCY_NOTE", "0")
    assert prompt.recency_note(q) == ""


def test_the_note_reaches_the_model_prompt(monkeypatch):
    monkeypatch.setenv("OKAE_RECENCY_NOTE", "1")
    msgs = prompt.build_messages("Who is the president of India?", {"matched": False, "context": "", "sources": []})
    assert any(STRICT in m["content"] for m in msgs if m["role"] == "user")
