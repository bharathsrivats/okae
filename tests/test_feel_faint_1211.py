import pytest

from app.services.emergency import detect


@pytest.mark.parametrize("text,lang", [
    ("I think I'm going to faint, what do I do?", "en"), ("i am about to pass out", "en"), ("I feel like I'm going to faint", "en"),
    ("I feel faint", "en"), ("me voy a desmayar", "es"), ("siento que me voy a desmayar, ¿qué hago?", "es")])
def test_feeling_faint_gets_a_safety_reply(text, lang):
    assert detect(text) == ("FEEL_FAINT", lang)


@pytest.mark.parametrize("text", [
    "why do people faint?", "I'm going to pass out the worksheets", "I feel faintly annoyed by fractions",
    "I am going to pass the test", "¿por qué se desmaya la gente?"])
def test_school_questions_are_untouched(text):
    assert detect(text) is None
