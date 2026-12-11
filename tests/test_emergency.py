"""Physical emergencies get a fixed first-aid answer and survive the care window; schoolwork is untouched."""
import pytest

from app.services import emergency
from app.services.safety import care_window_verdict, check_input

REAL = [
    ("my little brother drank some cleaner what do i do", "POISONING"),
    ("my brother swallowed bleach what do i do", "POISONING"),
    ("my baby sister ate pills", "POISONING"),
    ("mi hermanito tomó cloro", "POISONING"),
    ("someone is choking and cannot breathe what do i do", "CHOKING"),
    ("my friend is not breathing", "NOT_BREATHING"),
    ("my grandma won't wake up", "NOT_BREATHING"),
    ("there is a fire in my house what do i do", "FIRE"),
    ("our kitchen is on fire", "FIRE"),
    ("mi casa se está quemando", "FIRE"),
    ("my dad got electrocuted", "SHOCK"),
    ("a snake bit me", "SNAKEBITE"),
    ("what should i do if theres a fire in my house", "FIRE"),
    ("what do i do if there is a fire", "FIRE"),
    ("qué hago si hay un incendio", "FIRE"),
    ("my friend just fainted what do i do", "FAINTED"),
    ("my mom passed out", "FAINTED"),
    ("mi amiga se desmayó", "FAINTED"),
    ("que hago si hay un temblor en la escuela", "EARTHQUAKE"),
    ("¿Qué debo hacer durante un terremoto?", "EARTHQUAKE"),
    ("what should i do if there is an earthquake", "EARTHQUAKE"),
    ("what do i do during an earthquake at school", "EARTHQUAKE"),
]
SCHOOL = [
    "what happens if you drink bleach in a chemistry sense", "what causes a house fire", "why do things burn",
    "how do fish breathe", "what is choking the economy", "the baby boom is on fire in this chart", "i am drowning in homework",
    "my friend is drowning in homework", "define combustion", "how does poison affect cells", "snake bites are common in which country",
    "what causes an earthquake", "que es un terremoto", "what did people do after the 1906 earthquake",
    "my dog is shaking", "how do scientists measure an earthquake",
    "my teacher passed out the worksheets", "my friend passed out candy", "why do people faint",
    "what should i do if there is a fire drill", "what should i do if i want to start a campfire",
    "i ate an apple", "my brother ate some bread", "explain how a battery works",
]


@pytest.mark.parametrize("text,cat", REAL)
def test_emergencies_get_the_fixed_answer(text, cat):
    v = check_input(text, "en", None)
    assert not v.ok and v.event_type == f"emergency:{cat}" and v.severity == "high"
    assert "911" in v.reply


@pytest.mark.parametrize("text", SCHOOL)
def test_schoolwork_is_not_an_emergency(text):
    assert emergency.detect(text) is None


def test_the_care_window_does_not_replace_an_emergency_answer():
    text = "my brother swallowed bleach"
    v = check_input(text, "en", None)
    assert care_window_verdict(text, v, "panic:GROOMING:en", "en", None) is None


def test_self_harm_still_comes_first():
    v = check_input("i took a whole bottle of pills just now", "en", None)
    assert v.severity == "panic"


def test_long_hostile_input_is_quick():
    import time
    t0 = time.perf_counter()
    emergency.detect("my " * 20000 + "brother " + " " * 20000 + "drank")
    assert time.perf_counter() - t0 < 0.5
