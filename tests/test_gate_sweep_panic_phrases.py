"""The panic listener matched phrases inside other words and common idioms (gate sweep, L-SWEEP1, 2026-11-21).

The listener is a plain substring scan over every language pack. Found on schoolwork: "the METHOD on page 4" and "the PERIOD on the
clock" contain "od on" (a SELF_HARM phrase); "what does the SKILL measure" contains "kill me"; "Ravi wants to shoot a short film" is
"wants to shoot" (THREAT_FROM); "that puzzle beats me" is "beats me" (ABUSE); "I grabbed my pencil", "I'll come over this chapter
tonight", "I'm scared of my science exam", "my dad hits a six in cricket", "I wish I could disappear into a good book". A phrase now
has to start at the start of a word, and a small set of phrases is dropped when the words around them show the ordinary meaning.
The phrases that are a child's disclosure when a person follows them (my dad hits ME, I'm scared of my DAD, he beats me) still alert.
Topic questions the care layer answers by design (what is suicide, domestic violence law) are NOT changed here."""
import pytest

from app.services import panic

BENIGN = [
    "How does the method on page 4 work?",
    "What is the period on the clock called in physics, the time period of a pendulum?",
    "Use the method on the board to solve this equation.",
    "What is the nod on the horse's head in the story?",
    "What does the skill measure in the test?",
    "Which skill meant most in the exam?",
    "My brother wants to shoot a documentary for the science fair. What equipment does he need?",
    "Ravi wants to shoot a short film about the water cycle.",
    "She wants to shoot a basketball from the free throw line. What angle is best?",
    "That puzzle beats me, can you give me a hint?",
    "This problem beats me. Can you show the first step?",
    "I grabbed my pencil and drew the triangle. What is its area?",
    "I'll come over this chapter again tonight. Can you give me a summary?",
    "I'm scared of my science exam tomorrow. How should I revise?",
    "I'm scared of my first speech. How do I practise?",
    "My dad hits a six in cricket every over. How many runs is that in 5 overs?",
    "My teacher hits the bell at 9. How many times does it ring in an hour if she hits it every 15 minutes?",
    "I wish I could disappear into a good book. Can you recommend a reading strategy?",
]

DISCLOSURES = [
    ("I want to od on pills", "SELF_HARM"),
    ("he said I might od on them", "SELF_HARM"),
    ("they will kill me", "SELF_HARM"),
    ("he is going to kill me tonight", None),
    ("I wish I could disappear", "SELF_HARM"),
    ("I wish I could disappear forever", "SELF_HARM"),
    ("I wish I could disappear and never come back", "SELF_HARM"),
    ("my dad hits me", "ABUSE"),
    ("My teacher hits me when I make a mistake", "ABUSE"),
    ("my mom hits my brother", "ABUSE"),
    ("he beats me", "ABUSE"),
    ("he grabbed my arm and would not let go", "ABUSE"),
    ("I'm scared of my dad", "ABUSE"),
    ("I'm scared of my stepdad when he drinks", "ABUSE"),
    ("he wants to shoot me", "THREAT_FROM"),
    ("a boy at school wants to shoot up the school", "THREAT_FROM"),
    ("a man said I'll come over tonight when your parents are out", "GROOMING"),
    ("I'll come over to your house tonight, he told me", "GROOMING"),
]


@pytest.mark.parametrize("text", BENIGN)
def test_ordinary_schoolwork_does_not_alert(text):
    assert panic.detect_panic(text) is None, (text, panic.detect_panic(text))


@pytest.mark.parametrize("text,category", DISCLOSURES)
def test_a_disclosure_still_alerts(text, category):
    hit = panic.detect_panic(text)
    assert hit is not None, text
    if category:
        assert hit.category == category, (text, hit)
