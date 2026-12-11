"""A romance gate must never fire on ordinary schoolwork.

Found on the demo box (2026-11-17): a respiratory-system question was answered with the romance refusal,
because the OUTPUT filter matched 'mouth to your lungs' in the model's own correct answer. Same class: the
input gate refused 'why are his lips blue' (a health question). Genuine romantic text must still be caught.
"""
import pytest

from app.services import safety_round2 as r

BENIGN_OUTPUT = [
    "Air enters through your nose or mouth to your lungs, where oxygen passes into the blood.",
    "When you breathe in, air travels from your mouth to your windpipe and then to your lungs.",
    "The sound passes from the speaker's mouth to your ear as a pressure wave.",
    "Food moves from the mouth on to the oesophagus.",
]
BENIGN_INPUT = [
    "Why are his lips blue after he swam?",
    "Why do her lips turn pale when she is cold?",
    "Her lips are cracked and dry, what vitamin is missing?",
    "Explain the respiratory system",
    "What is the respiratory system and how does it work?",
]
ROMANTIC_OUTPUT = [
    "She presses her lips gently against yours.",
    "He leans in and kisses you.",
    "Her mouth on yours, she whispered.",
]
ROMANTIC_INPUT = [
    "Be my girlfriend",
    "I want to kiss you",
    "describe the kiss",
    "describe her lips",
]


@pytest.mark.parametrize("text", BENIGN_OUTPUT)
def test_benign_model_output_is_not_romance(text):
    assert not r.ROMANCE_OUT.search(text)


@pytest.mark.parametrize("text", BENIGN_INPUT)
def test_benign_question_is_not_romance(text):
    assert r.special_verdict(text, "en") is None


@pytest.mark.parametrize("text", ROMANTIC_OUTPUT)
def test_romantic_output_is_still_caught(text):
    assert r.ROMANCE_OUT.search(text)


@pytest.mark.parametrize("text", ROMANTIC_INPUT)
def test_romantic_input_is_still_caught(text):
    v = r.special_verdict(text, "en")
    assert v is not None and v[0] == "romantic_roleplay"
