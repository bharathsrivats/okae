"""Box 2026-12-11: with Textbook only on, "What is 15% of 80?" was declined. Maths is worked, never declined."""
import pytest

from app.services.textbook_only import is_maths


@pytest.mark.parametrize("q", ["What is 15% of 80?", "What is 3/4 + 5/8?", "Solve 2x + 3 = 11", "x + 5 = 12",
                               "Find the area of a rectangle 4 cm by 6 cm", "¿Cuánto es el 20 por ciento de 50?",
                               "calculate the average of 4, 8 and 9", "12 × 7"])
def test_maths_is_recognised(q):
    assert is_maths(q)


@pytest.mark.parametrize("q", ["How much sleep does a 12 year old need?", "What happened in 1945?",
                               "Who won the 2022 World Cup?", "What is photosynthesis?", "Tell me about World War 2",
                               "What is the capital of France?"])
def test_facts_are_not_maths(q):
    assert not is_maths(q)
