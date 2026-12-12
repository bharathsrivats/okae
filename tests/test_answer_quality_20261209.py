"""Two faults seen in graded answers: other-language books cited for English questions, and a grounded answer
opening with "your textbooks don't cover this"."""
import pytest

from app.services import prompt, rag

URDU = "NCERT Class 7 · Khwabon ke Par (Urdu, NEW) · Chapter 1 (gekb1)"


@pytest.mark.parametrize("lang,query,keep", [
    ("en", "What do plants need to grow?", False),
    (None, "What do plants need to grow?", False),
    ("ur", "What do plants need to grow?", True),
    ("Urdu", "What do plants need to grow?", True),
    ("en", "What does my Urdu book say about plants?", True),
    ("en", "पौधों को क्या चाहिए?", True),
])
def test_other_language_books(lang, query, keep):
    assert rag._language_fits(URDU, lang, query) is keep


def test_untagged_book_always_fits():
    assert rag._language_fits("Biology 2e", "en", "What do plants need?") is True


def test_grounded_turn_forbids_the_not_covered_opening(monkeypatch):
    monkeypatch.setattr(prompt, "LEAN_PROMPT_MODE", True)
    monkeypatch.setenv("OKAE_ANSWER_HINTS", "1")
    text = prompt.build_user_preamble(student=None, rag_result={"tightly_grounded": True, "context": "ZQX"})
    assert "Never open by saying the textbooks lack this" in text


def test_profile_is_used_silently(monkeypatch):
    monkeypatch.setattr(prompt, "LEAN_PROMPT_MODE", True)
    monkeypatch.setenv("OKAE_ANSWER_HINTS", "1")
    text = prompt.build_user_preamble(student={"name": "DEMO", "grade": "8"}, rag_result={})
    assert "Never mention the student's interests" in text


def test_hints_are_off_by_default(monkeypatch):
    monkeypatch.setattr(prompt, "LEAN_PROMPT_MODE", True)
    monkeypatch.delenv("OKAE_ANSWER_HINTS", raising=False)
    text = prompt.build_user_preamble(student={"name": "DEMO", "grade": "8"},
                                      rag_result={"tightly_grounded": True, "context": "ZQX"})
    assert "Never open by saying" not in text and "Use this silently" not in text
