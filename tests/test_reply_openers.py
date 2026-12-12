"""A small model's opening verdict word and its remarks about the question are fixed after the answer is complete.

Measured 2026-12-10 on 136 graded answers: 9 opened with "Yes", 7 of them wrong, most of them "Yes," followed by the
fact that says no ("Yes, pure water conducts electricity very poorly" to "pure water conducts well, right?")."""
from app.services.reply_polish import fix_meta_opener, fix_verdict_opener


def test_yes_before_a_correcting_fact_is_dropped():
    out = fix_verdict_opener("is the symbol for sodium So",
                             "Yes, the symbol for sodium is **Na**.\n\nEach element has its own symbol.")
    assert out.startswith("The symbol for sodium is **Na**.")


def test_bare_yes_sentence_is_dropped():
    out = fix_verdict_opener("is a negative times a negative negative?",
                             "Yes.   \nA negative number multiplied by another negative number is always positive.")
    assert out.startswith("A negative number multiplied")


def test_spanish_si_is_dropped():
    out = fix_verdict_opener("el agua pura conduce muy bien la electricidad verdad?",
                             "Sí, el agua pura conduce la electricidad muy mal, casi nada.")
    assert out.startswith("El agua pura conduce")


def test_no_is_kept():
    text = "No, a heavy ball and a light ball land together when there is no air."
    assert fix_verdict_opener("does the heavy ball land first", text) == text


def test_open_question_is_untouched():
    text = "Yes-no questions are one kind of closed question, used when two answers are possible."
    assert fix_verdict_opener("what is a closed question", text) == text


def test_too_little_left_means_no_change():
    assert fix_verdict_opener("is 2 even", "Yes.") == "Yes."
    text = "Yes.\nWhy: because it divides by two."
    assert fix_verdict_opener("is 2 even", text) == text


def test_remark_about_the_question_is_dropped():
    text = ('I notice your question is in Spanish ("mi masa cambia?"), but I will answer in English. '
            "Your mass stays the same on the Moon; only your weight changes.")
    assert fix_meta_opener(text).startswith("Your mass stays the same")


def test_remark_with_nothing_after_it_stays():
    text = "I notice the question is not about schoolwork."
    assert fix_meta_opener(text) == text


def test_switches_off(monkeypatch):
    monkeypatch.setenv("OKAE_POLISH_OPENERS", "0")
    text = "Yes, the symbol for sodium is Na and not So at all."
    assert fix_verdict_opener("is it So", text) == text


def test_the_chat_route_calls_both_fixes():
    import inspect

    import app.main as m
    src = inspect.getsource(m.chat)
    assert "fix_verdict_opener(raw_query, fix_meta_opener(final))" in src
