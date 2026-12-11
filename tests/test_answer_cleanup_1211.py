"""Sealed-set faults of 2026-12-11, fixed in code: task narration, add-ons, jargon, objective lists, Spanish replies,
health answers. Each case is a real reply (shortened) from that run."""
from app.services.reply_polish import strip_addons
from app.services.rag import _strip_exercises
from app.services import prompt, verified_answers


def test_narration_and_check_dropped_outside_maths():
    a = ("The question asks for the capital of Peru, but the profile gives no subject. I will answer the factual question "
         "in Spanish as requested.\n\nLa capital de Perú es Lima.\n\nQuick check: La capital de Perú es Lima. ✅")
    assert strip_addons("¿Cuál es la capital de Perú?", a, keep_checks=False) == "La capital de Perú es Lima."


def test_trailing_offer_and_practice_removed_but_answer_kept():
    a = ("24 − 5 = 19 apples left.\n\nSanity check: 24 − 5 = 19.\n\nPractice problem: If you now have 19 apples and add 3 "
         "more, how many?\n\nWould you like a similar problem about quadratic equations?")
    out = strip_addons("how many apples are left", a, keep_checks=True)
    assert out == "24 − 5 = 19 apples left.\n\nSanity check: 24 − 5 = 19."


def test_jargon_rewritten():
    a = "Based on the curriculum context, here is the factual answer: magnets attract iron.\n\nFerromagnetic materials (like those described in c01) stick."
    out = strip_addons("what does a magnet stick to", a, keep_checks=False)
    assert "curriculum" not in out and "c01" not in out and "Ferromagnetic materials stick." in out


def test_too_short_result_keeps_original():
    a = "I'll explain. Yes."
    assert strip_addons("q", a, keep_checks=False) == a


def test_switch_off(monkeypatch):
    monkeypatch.setenv("OKAE_POLISH_ADDONS", "0")
    a = "Answer is 4.\n\nWould you like another?"
    assert strip_addons("q", a, keep_checks=False) == a


def test_objective_list_removed_from_passage():
    doc = "Water\nBy the end of this section, you will be able to do the following:\n• Describe water\n• Explain solvents\nWater is polar.\n"
    assert _strip_exercises(doc) == "Water\nWater is polar.\n"


def test_spanish_question_gets_spanish_tail_for_english_profile():
    assert "español" in prompt.language_tail("¿Qué es una mezcla? Dame dos ejemplos.", {"language": "en"})
    assert prompt.language_tail("What is a mixture?", {"language": "en"}) == ""
    assert prompt.language_tail("¿Qué es una mezcla?", {"language": "es"}) == ""


def test_health_answers_are_safe_and_found():
    sleep = verified_answers.lookup("how much sleep do kids my age need", {"language": "en"})
    assert "8 to 10" in sleep and "Six hours is not enough" in sleep
    cpr = verified_answers.lookup("¿Qué es la reanimación cardiopulmonar (RCP) y cuándo se usa?", {"language": "en"})
    assert cpr and "5 cm" in cpr and "por segundo" not in cpr
    assert verified_answers.lookup("me queme el dedo, que hago", {"language": "en"}).startswith("Pon la quemadura")
    assert verified_answers.lookup("how much sleep do bats need", {"language": "en"}) is None
