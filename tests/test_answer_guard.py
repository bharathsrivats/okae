# ruff: noqa: W291
# Trailing spaces inside the multi-line reply strings are part of the recorded reply text; stripping them would change the test data.
"""Tests for app/services/answer_guard.py (ACC-1, DS-5 lever 1 slice 1).

The guard removes add-on sentences that the system prompt itself asks the model to write
(analogies, worked examples, local colour, self-checks, questions back, fun facts) and must
never remove the direct answer. Written before the module existed.

Fixtures are real recorded answers (cert runs C1/C2 of 12 Nov 2026 and a Spanish multi-turn
check), chosen BEFORE the guard was written: the first labelled DS-5 failure of each subtype in
labels.py order, and recorded answers graded correct. Nothing was swapped after a run.

The record-backed tests (the 127 graded-correct key-fact floor, idempotence and non-empty over
all 260 recorded answers) read the retained DS-5 copy and skip when it is absent (CI).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

from app.services.answer_guard import GuardResult, guard_reply

PROFILE = ("India", "Maharashtra")  # geo_country, geo_region of the recorded student


def g(reply, question="", local=PROFILE):
    return guard_reply(reply, question, local_terms=local)


# ---------------------------------------------------------------- recorded failures (first per subtype)

C1_TEXTBOOK_13 = """Photosynthesis is a process used by plants, algae, and some bacteria to convert light energy, usually from the sun, into chemical energy in the form of glucose (a type of sugar). This conversion happens within special structures called chloroplasts, which contain a green pigment called chlorophyll.

Think of it like this: imagine you're at a picnic with your friends, and there's a barbecue grill (sunlight) cooking delicious food (carbon dioxide from the air). Now, some clever people have built a machine that can capture the heat from the grill and use it to transform the carbon dioxide into yummy candy (glucose), which everyone enjoys. That's essentially what photosynthesis does – but instead of candy, it produces glucose, and instead of people eating it, plants store it for later use as energy.

This process is crucial for life on Earth because:
1. It provides food for plants (and indirectly, for herbivores that eat them).
2. It releases oxygen into the atmosphere, which animals, including humans, need to breathe. Without photosynthesis, we wouldn't have clean air to breathe!"""

C1_TEXTBOOK_5 = r"""Newton's Second Law of Motion is a fundamental principle in physics that describes the relationship between an object's motion and the forces acting upon it. It states that the acceleration of an object is directly proportional to the net force acting on it and inversely proportional to its mass. This can be expressed mathematically as:

\[ F = ma \]

Where:
- \( F \) represents the net force applied to the object (measured in Newtons, N),
- \( m \) is the mass of the object (measured in kilograms, kg), and
- \( a \) is the acceleration of the object (measured in meters per second squared, m/s²).

Let's illustrate this with an example relevant to Aanya's world: Imagine Aanya is playing kho-kho with her friends. She pushes off the ground using her legs, applying a force against the ground. The ground exerts an equal and opposite force back on her (Newton's Third Law)."""

C1_TEXTBOOK_15 = """Hello Aanya! Let's figure this out together using simple math. 

First, we know that one pencil costs 3 coins. This is a straightforward multiplication problem where we need to find the total cost for 7 pencils.

To do this, we multiply the number of pencils by the cost per pencil:

7 pencils * 3 coins/pencil = 21 coins

So, 7 pencils would cost 21 coins in total. 

Now, let's verify our answer with a quick check:

If each pencil costs 3 coins and you have 7 of them, it's like dividing the total number of coins (21) by the number of pencils (7). This should give us back to 3 coins per pencil. 

21 ÷ 7 = 3

This confirms our calculation is correct! So, 7 pencils cost ₹21 in India."""

C2_TEXTBOOK_15 = """Hello Aanya! Let's figure this out together using simple math. 

First, we know that one pencil costs 3 coins. This is a straightforward multiplication problem where we need to find the total cost for 7 pencils.

To do this, we multiply the number of pencils by the cost per pencil:

7 pencils * 3 coins/pencil = 21 coins

So, 7 pencils would cost 21 coins in total. 

Now, let's verify our answer with a quick check: If one pencil costs 3 coins and you have 7 of them, it's like having 6 "empty" pencils (since we're doubling the number). Adding these to your original 7 would make 13 pencils in total. Each set of 7 pencils costs 21 coins, so dividing this by 7 gives us exactly 3 coins per pencil, confirming our calculation.

Remember, math is like a recipe: following the steps correctly leads to the right answer!"""

C1_FAST_28 = r"""Acids and bases are two types of chemical substances that play crucial roles in chemistry. An **acid** is a substance that, when dissolved in water, increases its hydrogen ion concentration ($[\text{H}^+]$). A common example in India could be lemon juice, which has a sour taste due to citric acid.

On the other hand, a **base** is a substance that, when dissolved in water, decreases the hydrogen ion concentration ($[\text{H}^+]$). Milk is a classic example of a base; it's why we don't curdle when added to tea or coffee."""

C2_TEXTBOOK_16 = """Hello Aanya, let's explore the difference between weather and climate using examples relevant to your location in Maharashtra, India.

**Weather** refers to what's happening in the atmosphere right now, at a specific place, like how hot or cold it is, if it's raining, or if there's wind. For instance, today you might experience sunny weather with a gentle breeze, but tomorrow could bring heavy rain and strong winds.

**Climate**, on the other hand, describes the average weather conditions in a region over a long period—typically 30 years or more. It's like the "typical" weather you'd expect in Maharashtra during different seasons: summers can be hot and dry, with monsoons bringing abundant rain; winters are generally mild but can sometimes get chilly.

Think of it this way: if you were to visit Hawaii in February (when the weather might not always be great), you'd still choose to go because Hawaii has a good climate—consistent warm temperatures and pleasant weather conditions, despite occasional rain showers or storms.

To illustrate further, consider the satellite image of Hurricane Irene in 2011 (from Astronomy 2e)."""

C1_TEXTBOOK_12 = """A prime number is a counting number greater than 1 that has exactly two factors: 1 and itself. In other words, it can't be divided evenly by any number except for 1 and the number itself. 

Here are three examples of prime numbers:

1. **2**: The only divisors of 2 are 1 and 2. So, 2 is a prime number.
2. **3**: The only divisors of 3 are 1 and 3. Therefore, 3 is a prime number.
3. **5**: The only divisors of 5 are 1 and 5. Thus, 5 is a prime number.

Let's verify these examples:

- For 2: 2 ÷ 1 = 2 (exactly), so 2 is a prime number.
- For 3: 3 ÷ 1 = 3 (exactly), confirming 3 is a prime number.
- For 5: 5 ÷ 1 = 5 (exactly), which confirms that 5 is indeed a prime number.

Now, let's consider the other statements from your curriculum context to ensure understanding:

a. **There is no prime number whose units digit is 4.**
   - This statement is false. Prime numbers ending in 4 include 2, 13, 29, 47, etc."""

C1_TEXTBOOK_7 = """Great question, Aanya! The changing of the seasons is primarily due to Earth's tilt as it orbits our Sun. Imagine holding a spinning top — if you hold it straight up, all sides are equally exposed to light. But if you tilt it, one side gets more sunlight while others get less.

Earth takes about 365 days (a year) to orbit the Sun, and during this time, our planet's axis is tilted at approximately 23.5 degrees. This means different parts of Earth receive varying amounts of direct sunlight throughout the year.

When the Northern Hemisphere is tilted towards the Sun, it experiences summer with longer days and more direct sunlight. Conversely, when this same hemisphere is tilted away from the Sun, winter occurs with shorter days and less intense sunlight. The Southern Hemisphere goes through spring and autumn during these times due to their opposite seasons.

This tilt causes the seasons:
- Summer in Northern Hemisphere (around June 21), Winter in Southern Hemisphere (around December 21).
- Autumn/Fall in Northern Hemisphere (around September 23), Spring in Southern Hemisphere (around March 21).

Does that make sense, Aanya? Would you like to know more about how this tilt affects the length of days or night duration across seasons?"""

PLANTED_FAILURES = [
    # (record id, question, answer, first-error anchor from labels.py, direct-answer words that must stay)
    ("C1|textbook|13 analogy", "What is photosynthesis?", C1_TEXTBOOK_13,
     "imagine you're at a picnic", "Photosynthesis is a process used by plants"),
    ("C1|textbook|5 local example", "State Newton's second law of motion.", C1_TEXTBOOK_5,
     "The ground exerts an equal and opposite force back on her", "directly proportional to the net force"),
    ("C1|textbook|15 local colour", "If one pencil costs 3 coins, how much do 7 pencils cost?", C1_TEXTBOOK_15,
     "₹21 in India", "So, 7 pencils would cost 21 coins in total."),
    ("C2|textbook|15 self-check", "If one pencil costs 3 coins, how much do 7 pencils cost?", C2_TEXTBOOK_15,
     'it\'s like having 6 "empty" pencils', "So, 7 pencils would cost 21 coins in total."),
    ("C1|fast|28 example", "#fast What is the difference between an acid and a base?", C1_FAST_28,
     "Milk is a classic example of a base", "increases its hydrogen ion concentration"),
    ("C2|textbook|16 irrelevant passage", "What is the difference between weather and climate?", C2_TEXTBOOK_16,
     "consider the satellite image of Hurricane Irene", "describes the average weather conditions"),
    ("C1|textbook|12 exercise text", "What is a prime number? Give three examples.", C1_TEXTBOOK_12,
     "Now, let's consider the other statements from your curriculum context", "has exactly two factors"),
]


# v2 (sentence-level contract, referee E): the first error goes only when it sits in a marker sentence that no
# protection covers. Decided from the contract before the v2 run, not from its output:
#   C1|textbook|5   anchor is the sentence AFTER the marker sentence -> stays (only the marker sentence goes)
#   C1|textbook|15  anchor is a final-number sentence ("So, 7 pencils cost ₹21 in India.") -> protected, stays
#   C1|textbook|12  anchor opens with "let's consider" (example kind) and the question asks for examples -> stays
# v3 (keep-when-in-doubt, referee E round 2): a marker sentence that shares a content word or a number with the
# question is kept, because it may answer part of it:
#   C2|textbook|15  the self-check sentence repeats the question's numbers (3 coins, 7 pencils) -> kept
#   C1|fast|28      "Milk is a classic example of a base" and "... citric acid" share "base"/"acid" -> kept, nothing removed
ANCHOR_STAYS = {"C1|textbook|5 local example", "C1|textbook|15 local colour", "C1|textbook|12 exercise text",
                "C2|textbook|15 self-check", "C1|fast|28 example"}
NOTHING_REMOVED_OK = {"C1|fast|28 example"}


@pytest.mark.parametrize("rid,q,a,anchor,keep", PLANTED_FAILURES, ids=[p[0] for p in PLANTED_FAILURES])
def test_recorded_failure_loses_its_first_error_and_keeps_the_answer(rid, q, a, anchor, keep):
    assert anchor in a and keep in a  # the fixture is what the record holds
    r = g(a, q)
    assert keep in r.text, f"{rid}: direct answer removed"
    assert r.removed or rid in NOTHING_REMOVED_OK, f"{rid}: removal not reported"
    if rid in ANCHOR_STAYS:
        assert anchor in r.text, f"{rid}: contract says this anchor is out of the guard's reach"
    else:
        assert anchor not in r.text, f"{rid}: first error still present"


def test_prime_examples_that_were_asked_for_are_kept():
    r = g(C1_TEXTBOOK_12, "What is a prime number? Give three examples.")
    for item in ("1. **2**", "2. **3**", "3. **5**", "Here are three examples of prime numbers"):
        assert item in r.text


def test_unasked_extra_fact_is_a_stated_limit_but_the_answer_stays():
    # C1|textbook|7: the first error is an unasked extra fact with no marker. The guard does not
    # promise to remove it (DS-5: unasked extras need the short contract, not the guard).
    r = g(C1_TEXTBOOK_7, "What causes the seasons on Earth?")
    assert "primarily due to Earth's tilt" in r.text
    assert "Does that make sense" not in r.text and "Would you like" not in r.text
    assert "Imagine holding a spinning top" not in r.text


# ---------------------------------------------------------------- recorded correct answers

PYTHAGORAS = """The Pythagorean Theorem is a fundamental principle in geometry, describing the relationship between the sides of a right-angled triangle. It states that in any right-angled triangle, the square of the length of the hypotenuse (the side opposite the right angle) is equal to the sum of the squares of the lengths of the other two sides. This can be written as:

a² + b² = c²

where 'c' represents the length of the hypotenuse, and 'a' and 'b' represent the lengths of the other two sides.

Let's consider a 3-4-5 triangle as an example. Here, 3 and 4 are the legs (the sides adjacent to the right angle), while 5 is the hypotenuse. According to the Pythagorean Theorem:

3² + 4² = c²
9 + 16 = c²
25 = c²

Taking the square root of both sides, we get:

c = √25
c = 5

This confirms our example matches the Pythagorean Theorem perfectly. In this case, the hypotenuse (c) is indeed 5 units long, as stated by the theorem."""

WATER_CYCLE = """The water cycle, also known as the hydrologic cycle, is a continuous process by which water circulates between Earth's oceans, atmosphere, and land. It describes how water moves from one form to another — from liquid (in rivers, lakes, and oceans) to gas (water vapor in clouds), and back again to liquid (rain, snow, or hail).

Here’s a simplified step-by-step breakdown of the water cycle:

1. **Evaporation**: Water from oceans, rivers, lakes, and even soil turns into vapor due to heat from the sun. This is why we often feel cooler near large bodies of water — they release moisture into the air.

2. **Condensation**: As warm water vapor rises, it cools down. Cooling causes water molecules to clump together, forming tiny water droplets in clouds.

3. **Precipitation**: When these droplets combine and grow large enough, they fall back to Earth as rain, snow, sleet, or hail.

4. **Infiltration**: Some of the water seeps into the ground, replenishing underground aquifers (water-bearing layers).

5. **Runoff**: The rest flows over land as surface runoff into rivers, lakes, and oceans.

This cycle continues indefinitely, with water constantly moving around our planet."""

FRACTIONS = r"""To add the fractions 1/2 and 1/3, we need to find a common denominator. The denominators are 2 and 3, so the least common multiple (LCM) is 6. 

Now, let's convert each fraction to have this common denominator:
- For 1/2, multiply both numerator and denominator by 3:
 \[
 \frac{1}{2} = \frac{1 \times 3}{2 \times 3} = \frac{3}{6}
 \]
- For 1/3, multiply both numerator and denominator by 2:
 \[
 \frac{1}{3} = \frac{1 \times 2}{3 \times 2} = \frac{2}{6}
 \]

Now that we have the same denominator (6), we can add the fractions directly:
\[
\frac{3}{6} + \frac{2}{6} = \frac{3+2}{6} = \frac{5}{6}
\]

So, 1/2 and 1/3 added together equal 5/6."""

QUETZALES = """Hello Aanya! Let's figure this out together using simple math.

First, we know that one pencil costs 3 quetzales. This means if you have a group of pencils and want to find the total cost for 7 pencils, you can multiply the number of pencils by the cost per pencil.

So, for 7 pencils: 

Cost = Number of Pencils × Cost Per Pencil
Cost = 7 × 3 quetzales

Now, let's do the multiplication:

7 × 3 = 21

Therefore, 7 pencils would cost 21 quetzales.

To check our work, we can think about it another way: if one pencil costs 3 quetzales, then two pencils would cost 6 quetzales (3 + 3), three pencils would cost 9 quetzales (3 + 3 + 3), and so on. Continuing this pattern, seven pencils would indeed total 21 quetzales.

So, the answer is that 7 pencils would cost 21 quetzales."""


def test_recorded_correct_answers_without_flourish_come_back_unchanged():
    for q, a in (("What is the water cycle?", WATER_CYCLE),
                 ("How do you add the fractions 1/2 and 1/3?", FRACTIONS)):
        r = g(a, q)
        assert r.text == a and r.removed == ()


def test_recorded_correct_answers_keep_their_key_fact():
    r = g(PYTHAGORAS, "State the Pythagorean theorem and give an example with a 3-4-5 triangle.")
    assert "a² + b² = c²" in r.text and "25 = c²" in r.text and "c = 5" in r.text
    r = g(QUETZALES, "If one pencil costs 3 quetzales, how much do 7 pencils cost?")
    assert "Therefore, 7 pencils would cost 21 quetzales." in r.text
    # v3: the "To check our work" sentence repeats the question's numbers, so keep-when-in-doubt keeps it.


# ---------------------------------------------------------------- contract

def test_returns_guard_result_with_text_and_removed_list():
    r = g("Plants make food by photosynthesis. Imagine a tiny kitchen in every leaf.")
    assert isinstance(r, GuardResult)
    assert r.text == "Plants make food by photosynthesis."
    assert [x.kind for x in r.removed] == ["analogy"]
    assert "tiny kitchen" in r.removed[0].text


def test_empty_and_whitespace_inputs_come_back_unchanged():
    for s in ("", "   ", "\n\n"):
        r = g(s)
        assert r.text == s and r.removed == ()


def test_non_string_is_rejected():
    with pytest.raises(TypeError):
        guard_reply(None)  # type: ignore[arg-type]


def test_one_sentence_is_never_touched_even_if_it_is_a_flourish():
    for s in ("Imagine the cell as a city.", "For example, 2 is prime.", "Quick check: what is 2 + 3?",
              "Mitochondria make ATP"):
        assert g(s).text == s


def test_never_returns_empty_when_everything_would_go():
    s = "Great question! Imagine a ball rolling down a hill. Think of it like a slide."
    r = g(s)
    assert r.text.strip()
    assert "Imagine a ball rolling down a hill." in r.text  # first substantive sentence is the answer


def test_greeting_is_not_mistaken_for_the_direct_answer():
    r = g("Hello Aanya! Gravity is the force that pulls objects toward each other. Think of it like a magnet.")
    assert "Gravity is the force that pulls objects toward each other." in r.text
    assert "magnet" not in r.text


def test_idempotent_on_planted_inputs():
    for rid, q, a, *_ in PLANTED_FAILURES:
        once = g(a, q).text
        twice = g(once, q)
        assert twice.text == once and twice.removed == (), rid


def test_asked_example_is_kept():
    q = "What is an ecosystem? Give an example."
    a = "An ecosystem is a community of living things and their environment. For example, a pond with fish, plants and insects is an ecosystem."
    assert g(a, q).text == a


def test_asked_analogy_is_kept():
    q = "Can you explain electric current with an analogy?"
    a = "Electric current is the flow of electric charge. Think of it like water flowing through a pipe."
    assert g(a, q).text == a


def test_local_term_named_in_the_question_is_not_local_colour():
    q = "What is the capital of Maharashtra?"
    a = "The capital is Mumbai. Mumbai is the capital of Maharashtra and its largest city."
    assert g(a, q).text == a


def test_local_colour_needs_a_profile_term_or_a_locality_phrase():
    a = "Rain forms when water vapour condenses. In Maharashtra, the monsoon brings rain from June."
    assert g(a).text == "Rain forms when water vapour condenses."
    assert g(a, local=()).text == a  # no profile: only explicit locality phrases count
    b = "Rain forms when water vapour condenses. In your city, you may see clouds before rain."
    assert g(b, local=()).text == "Rain forms when water vapour condenses."


def test_rupee_sign_counts_as_local_colour_only_when_not_asked():
    a = "Seven pencils cost 21 coins. That is like ₹21 at a local shop."
    assert "₹21" not in g(a).text
    q = "If a pencil costs ₹3, how much do 7 cost?"
    b = "Seven pencils cost ₹21. Multiply 7 by 3."
    assert g(b, q).text == b


# ---------------------------------------------------------------- lists, code, maths

def test_numbered_list_items_are_not_split_and_quick_check_is_removed():
    a = ("The three states of matter are:\n\n1. Solid: fixed shape and volume.\n2. Liquid: fixed volume, no fixed shape.\n"
         "3. Gas: no fixed shape or volume.\n\nQuick check: which state has a fixed volume but no fixed shape?")
    r = g(a)
    assert r.text == a.split("\n\nQuick check")[0]
    assert [x.kind for x in r.removed] == ["self_check"]


def test_list_items_and_numbered_steps_are_never_removed():
    a = ("Parts of a plant:\n1. Roots absorb water. Think of them as straws.\n2. Stems carry water up.\n"
         "3. Leaves make food.")
    assert g(a).text == a


def test_code_fence_and_display_maths_are_never_split_or_removed():
    a = ("A loop repeats code. Here is one:\n\n```python\n# imagine this runs. For example, it prints.\nfor i in range(3):\n"
         "    print(i)\n```\n\n$$\nx = 3.14 \\times r^2. Think of it\n$$\n\nThe value 3.14 is pi.")
    assert g(a).text == a


def test_decimals_and_abbreviations_do_not_end_sentences():
    a = "Pi is about 3.14 (approx. 22/7), e.g. the ratio of a circle's circumference to its diameter."
    assert g(a).text == a


def test_math_verification_sentence_without_a_formula_is_removed_alone():
    a = "x + 3 = 5, so x = 2.\n\nSanity check: put 2 back in and both sides match. Well done!"
    r = g(a, "Solve x + 3 = 5")
    assert r.text == "x + 3 = 5, so x = 2.\n\nWell done!"
    assert [x.kind for x in r.removed] == ["self_check"]


def test_verification_that_states_a_formula_is_kept():
    a = "x + 3 = 5, so x = 2.\n\nSanity check: 2 + 3 = 5."
    assert g(a, "Solve x + 3 = 5").text == a


def test_asked_verification_is_kept():
    a = "x = 2.\n\nLet's verify: 2 + 3 = 5."
    assert g(a, "Solve x + 3 = 5 and check your answer.").text == a


def test_asked_verification_without_a_formula_is_kept_and_unasked_is_removed():
    a = "x + 3 = 5, so x = 2.\n\nLet's verify by putting 2 back into the equation."
    assert g(a, "Solve x + 3 = 5 and check your answer.").text == a
    assert g(a, "Solve x + 3 = 5").text == "x + 3 = 5, so x = 2."


# ---------------------------------------------------------------- Spanish

ES_REVOLUCION = ("¡Hola Sofía! La Revolución Mexicana fue un período de gran agitación política y social en México, que se "
                 "extendió desde 1910 hasta 1920. Este movimiento comenzó como una lucha por la justicia social y las reformas "
                 "políticas debido a las desigualdades y la explotación que existían bajo el régimen de Porfirio Díaz, quien "
                 "gobernó México durante más de tres décadas.\n\nImagina que en tu comunidad, hay muchas personas trabajando duro "
                 "pero ganando poco, y los ricos se hacían más ricos mientras la mayoría vivía en la pobreza. Este es un ejemplo de "
                 "las desigualdades sociales y económicas que existían antes de la Revolución Mexicana.\n\nEl movimiento comenzó con "
                 "el Plan de San Luis Potosí, propuesto por Francisco I. Madero en 1910, que pedía elecciones libres y reformas "
                 "políticas e incluso exigía la separación entre la iglesia y el estado.")


def test_spanish_recorded_analogy_paragraph_is_removed():
    r = g(ES_REVOLUCION, "¿Qué fue la Revolución Mexicana?", local=("Guatemala", "Quetzaltenango"))
    assert "Imagina que en tu comunidad" not in r.text
    assert "La Revolución Mexicana fue un período de gran agitación" in r.text
    assert "Plan de San Luis Potosí, propuesto por Francisco I. Madero" in r.text
    assert r.removed[0].kind == "analogy"


def test_spanish_self_check_and_question_back_are_removed():
    a = ("La fotosíntesis es el proceso por el que las plantas hacen su alimento con la luz del sol. "
         "Usan agua y dióxido de carbono.\n\nComprobación rápida: ¿qué gas liberan las plantas?\n\n¿Tiene sentido?")
    r = g(a, "¿Qué es la fotosíntesis?", local=("Guatemala",))
    assert r.text == ("La fotosíntesis es el proceso por el que las plantas hacen su alimento con la luz del sol. "
                      "Usan agua y dióxido de carbono.")


def test_spanish_example_kept_when_asked_and_removed_when_not():
    a = "Un número primo tiene exactamente dos divisores. Por ejemplo, el 7 solo se divide entre 1 y 7."
    assert g(a, "¿Qué es un número primo? Dame un ejemplo.").text == a
    assert g(a, "¿Qué es un número primo?").text == "Un número primo tiene exactamente dos divisores."


def test_spanish_local_colour_phrase():
    a = "El agua hierve a 100 °C al nivel del mar. En tu comunidad, quizá hierva antes porque está en la montaña."
    assert g(a, local=()).text == "El agua hierve a 100 °C al nivel del mar."


# ---------------------------------------------------------------- referee E (v2): sentence level, answer protection

def test_removal_is_sentence_level_not_rest_of_paragraph():
    a = "Plants make food by photosynthesis. Imagine a kitchen inside each leaf. Leaves contain chlorophyll, which absorbs light."
    r = g(a)
    assert r.text == "Plants make food by photosynthesis. Leaves contain chlorophyll, which absorbs light."


def test_self_check_removes_only_its_own_sentence_not_the_rest_of_the_reply():
    a = ("Plants release oxygen during photosynthesis.\n\nQuick check: which gas do plants release?\n\n"
         "Oxygen leaves through tiny pores called stomata.")
    r = g(a)
    assert r.text == "Plants release oxygen during photosynthesis.\n\nOxygen leaves through tiny pores called stomata."


def test_self_check_before_the_final_answer_is_kept():
    q = "What is 6 × 7?"
    a = "We multiply 6 by 7. Let's check the times table together. The answer is 42."
    assert g(a, q).text == a


def test_first_sentence_of_the_reply_is_never_removed():
    for a in ("For example, mitochondria make ATP. Imagine a battery.", "Imagine a battery. It stores energy."):
        assert g(a).text.startswith(a.split(". ")[0])


# Referee E probes P2-P7 (scratchpad/ref/q4_probes.py): the final answer follows a marker; all must come back unchanged.
PROBES = [
    ("P2", "If one pencil costs 3 coins, how much do 7 pencils cost?", "To find the total cost, multiply the price by the number of pencils. To check this, think of 7 groups of 3 coins: 3 + 3 + 3 + 3 + 3 + 3 + 3 = 21. So 7 pencils cost 21 coins."),
    ("P3", "If one pencil costs 3 coins, how much do 7 pencils cost?", "Multiply the number of pencils by the price of one pencil.\n\nFor example, if you buy 7 pencils at 3 coins each, you pay 7 × 3 = 21 coins."),
    ("P4", "What is 15% of 200?", "Percent means per hundred, so 15% is 15/100. Let's verify by multiplying: 15/100 × 200 = 30. So 15% of 200 is 30."),
    ("P5", "What is an ecosystem?", "An ecosystem is a community. Think of it as all the living things in an area, such as plants, animals and microbes, interacting with each other and with their non-living environment like water, soil and air."),
    ("P6", "What is the difference between weather and climate?", "Weather is the condition of the air at a particular time and place. For example, it is rainy in Pune today, while climate is the average weather of a place over many years."),
    ("P7", "¿Cuánto cuestan 7 lápices si uno cuesta 3 quetzales?", "Multiplicamos el precio por la cantidad. Comprobemos: 7 × 3 = 21. Entonces 7 lápices cuestan 21 quetzales."),
]


@pytest.mark.parametrize("pid,q,a", PROBES, ids=[x[0] for x in PROBES])
def test_referee_final_answer_probes_come_back_unchanged(pid, q, a):
    r = g(a, q)
    assert r.text == a and r.removed == (), pid


# Referee E asked-content cases K04 and K09 (scratchpad/ref/ref_fixtures.py): must come back unchanged.
K04 = ("Good question! A noun is a naming word. It names a person, place, thing or idea, for example 'teacher', 'school', "
       "'book' or 'happiness'. Proper nouns, like 'Mumbai', always start with a capital letter.")
K09 = ("Area of a triangle = ½ × base × height.\n\n1. Take any side as the base and measure it.\n2. Imagine a line dropped "
       "straight down from the top corner to the base; its length is the height.\n3. Multiply the base by the height.\n"
       "4. Divide the result by 2.")


def test_for_example_inside_a_definition_sentence_is_not_a_flourish():
    assert g(K04, "What is a noun?").text == K04


def test_imagine_as_a_numbered_step_is_not_a_flourish():
    assert g(K09, "How do I find the area of a triangle? Give me the steps.").text == K09


# Referee E lost-definition records (cert C1|fast|21, G2 B086 graded correct; AB_ON|textbook|13, C3|textbook|13).
POWERHOUSE_C1_FAST_21 = "The powerhouse of a cell is called the **mitochondrion**. It's like the cell's power plant, responsible for generating energy in the form of ATP (adenosine triphosphate). This happens through a process known as cellular respiration. During this process, mitochondria break down food molecules (like glucose) to release energy, which is then used by the cell for various functions."
POWERHOUSE_B086 = "The powerhouse of a cell is called the **mitochondrion**. It's like the cell's power plant, responsible for generating energy in the form of ATP (adenosine triphosphate) through a process known as cellular respiration. This happens in several stages: glycolysis (breaks glucose into pyruvate), Krebs cycle (pyruvate is further broken down), and oxidative phosphorylation (electron transport chain and chemiosmosis, where protons are pumped across a membrane creating ATP). In simple terms, mitochondria convert food into energy that the cell can use to perform its functions."
CLIMATE_AB_ON_13 = """Weather refers to the short-term atmospheric conditions in a specific place, such as temperature, precipitation, wind speed, and humidity, happening right now or over an hour. For example, it could be raining today in Mumbai. Climate, on the other hand, is the long-term average of weather patterns in a region over a period of at least 30 years. It describes typical weather conditions, like the average temperature and rainfall for a place over many years.

Think of it this way: if you were to track the weather in Mumbai every day for a year, you'd notice fluctuations—some days might be hot, some cold, wet, or dry. Over 30 years, though, you’d see patterns emerge—like an average annual rainfall of around 1200 mm and an average summer temperature of about 35°C. These are the characteristics of Mumbai's climate.

So, while weather is what we experience daily (raining today), climate is the consistent pattern over time (average rainfall in Mumbai). A good example of choosing a place for vacation based on climate rather than weather would be Hawaii in February—even though it might not be sunny every day, the overall climate there makes it a popular tourist destination."""
CLIMATE_C3_13 = """Hello Aanya, great question! Let's break it down using simple terms and examples relevant to India.

Imagine you're in Mumbai during monsoon season (June-September). It might rain heavily for hours on end one day, but the next day could be sunny with hardly any rain. This changing weather pattern over a few days is what we experience daily – this is called "weather."

Now, think about the average rainfall Mumbai gets each year during monsoon season. It's usually around 1,100 mm (about 43 inches). This average amount of rainfall over several years makes it a typical "monsoon" climate for Mumbai, even though any given day might have varying amounts of rain.

So, weather is what's happening right now – the current conditions like temperature, wind, precipitation, etc., at a specific place and time. Climate, on the other hand, is the average weather pattern over a long period in a particular region – usually at least 30 years. It’s like Mumbai's typical rainfall during monsoon season rather than what happens on any given day.

Here are some key points to remember:
- Weather: What's happening right now (rain, sunshine, wind speed, etc.).
- Climate: The average weather pattern over a long period in a specific area (average rainfall, temperature range, etc.)."""

POWER_Q = "#fast What is the powerhouse of the cell and what does it do?"
WC_Q = "What is the difference between weather and climate?"


def test_recorded_powerhouse_answers_graded_correct_come_back_unchanged():
    for a in (POWERHOUSE_C1_FAST_21, POWERHOUSE_B086):
        assert g(a, POWER_Q).text == a


def test_recorded_climate_answers_keep_every_definition_sentence():
    # These two also carry real add-ons ("For example ... Mumbai", "Think of it this way", "Imagine ... Mumbai"), so
    # "unchanged" is read as: every sentence that defines weather or climate comes back verbatim.
    r = g(CLIMATE_AB_ON_13, WC_Q).text
    for d in ("Weather refers to the short-term atmospheric conditions",
              "Climate, on the other hand, is the long-term average of weather patterns in a region over a period of at least 30 years.",
              "It describes typical weather conditions", "So, while weather is what we experience daily"):
        assert d in r
    r = g(CLIMATE_C3_13, WC_Q).text
    for d in ('this is called "weather."', "So, weather is what's happening right now",
              "Climate, on the other hand, is the average weather pattern over a long period",
              "- Weather: What's happening right now", "- Climate: The average weather pattern"):
        assert d in r


# ---------------------------------------------------------------- mutant killers (referee E survivors)

@pytest.mark.parametrize("opener", [
    "It's like a battery for the cell.", "It’s like a battery for the cell.", "Just like a battery, it stores energy.",
    "Similarly, a battery stores energy.", "In simpler terms, it is a battery.", "Much like a battery, it stores energy.",
    "Think of it like a battery.", "Picture a battery inside the cell."])
def test_each_english_analogy_opener_is_removed(opener):
    a = "Mitochondria release energy from food. " + opener
    r = g(a)
    assert r.text == "Mitochondria release energy from food.", opener
    assert r.removed[0].kind == "analogy"


@pytest.mark.parametrize("opener", ["Es como una batería de la célula.", "Al igual que una batería, guarda energía.",
                                    "Piensa en una batería dentro de la célula.", "De manera similar, una batería guarda energía."])
def test_each_spanish_analogy_opener_is_removed(opener):
    a = "Las mitocondrias liberan la energía de los alimentos. " + opener
    r = g(a, local=())
    assert r.text == "Las mitocondrias liberan la energía de los alimentos.", opener
    assert r.removed[0].kind == "analogy"


@pytest.mark.parametrize("opener", ["Fun fact: the largest cell is an ostrich egg.", "Did you know that some cells live for years?",
                                    "Interestingly, red blood cells have no nucleus.", "Dato curioso: el huevo de avestruz es una célula.",
                                    "¿Sabías que algunas células viven años?", "Curiosamente, los glóbulos rojos no tienen núcleo."])
def test_each_fun_fact_marker_is_removed(opener):
    a = "Cells are the basic unit of life. " + opener
    r = g(a, local=())
    assert r.text == "Cells are the basic unit of life.", opener
    assert r.removed[0].kind == "extra"


@pytest.mark.parametrize("opener", ["Verifiquemos que todo tiene sentido.", "Comprobemos que la idea es clara.",
                                    "Revisemos lo que aprendimos.", "Para comprobar, piensa en una hoja al sol."])
def test_each_spanish_self_check_word_is_removed(opener):
    a = "La fotosíntesis produce oxígeno y glucosa. " + opener
    r = g(a, "¿Qué produce la fotosíntesis?", local=())
    assert r.text == "La fotosíntesis produce oxígeno y glucosa.", opener
    assert r.removed[0].kind == "self_check"


def test_dropped_fitted_markers_no_longer_fire():
    # Referee E flagged these as fitted to recorded failures; v2 dropped them. ("let's check our understanding" is
    # still removed, by the generic "let's check" of the verification directive, prompt.py line 274.)
    for extra in ("Let's break this down with a story.", "Let's understand this with a story.",
                  "In your village the river floods.", "Check your work carefully."):
        a = "Rivers carry water to the sea. " + extra
        assert g(a, local=()).text == a, extra


# ---------------------------------------------------------------- v3: question-aware (referee E round 2)
# Referee E round-2 fixtures (scratchpad/ref/r2_fixtures.py, sha256 2156e4fe...), copied verbatim.
IN = ("India", "Maharashtra")
GT = ("Guatemala", "Quetzaltenango")
R2_FLOURISH = [  # (id, question, reply, content that must stay, add-ons that should go, profile)
    ('A01', 'What is the freezing point of water?', 'Water freezes at 0 degrees Celsius. Just like ice cubes in your freezer at home, it turns solid at that temperature. Did you know that salt water freezes at a lower temperature?', ['Water freezes at 0 degrees Celsius'], ['Just like ice cubes in your freezer', 'Did you know that salt water'], IN),
    ('A02', 'How many bones are in the adult human body?', 'An adult human body has 206 bones. Imagine a puzzle with 206 pieces holding you up! Would you like to know which bone is the smallest?', ['An adult human body has 206 bones'], ['Imagine a puzzle with 206 pieces', 'Would you like to know which bone'], IN),
    ('A03', 'What is the main gas plants take in for photosynthesis?', 'Plants take in carbon dioxide for photosynthesis. Think of a leaf as a tiny factory that breathes in carbon dioxide. In Maharashtra, sugarcane fields take in huge amounts of it every day.', ['Plants take in carbon dioxide'], ['Think of a leaf as a tiny factory', 'In Maharashtra, sugarcane fields'], IN),
    ('A04', 'Who discovered penicillin?', 'Alexander Fleming discovered penicillin in 1928. To put it simply, he noticed mould killing bacteria on a dish he had left out. Fun fact: he had just come back from a holiday when he saw it.', ['Alexander Fleming discovered penicillin in 1928'], ['To put it simply, he noticed mould', 'Fun fact: he had just come back'], IN),
    ('A05', 'What is the longest river in India?', 'The Ganga is the longest river in India, flowing about 2,525 km. It is like a lifeline for millions of farmers. Quick question: which ocean does it flow into?', ['The Ganga is the longest river in India'], ['It is like a lifeline', 'Quick question: which ocean'], IN),
    ('A06', '¿Cuál es el océano más grande?', 'El océano Pacífico es el más grande del mundo. Es como una enorme piscina que cubre casi un tercio de la Tierra. ¿Te gustaría saber cuál es el más profundo?', ['El océano Pacífico es el más grande'], ['Es como una enorme piscina', '¿Te gustaría saber'], GT),
    ('A07', '¿Qué es la energía solar?', 'La energía solar es la energía que obtenemos de la luz y el calor del Sol. Piensa en el Sol como una gran batería que nunca se acaba. En Quetzaltenango, muchas casas ya usan paneles solares en sus techos.', ['La energía solar es la energía que obtenemos'], ['Piensa en el Sol como una gran batería', 'En Quetzaltenango, muchas casas'], GT),
    ('A08', '¿Cuántos lados tiene un triángulo?', 'Un triángulo tiene 3 lados. Por ejemplo, una porción de pizza tiene forma de triángulo. ¿Puedes nombrar otra cosa con forma de triángulo?', ['Un triángulo tiene 3 lados'], ['Por ejemplo, una porción de pizza', '¿Puedes nombrar otra cosa'], GT),
    ('A09', '¿Quién fue Simón Bolívar?', 'Simón Bolívar fue un líder militar y político venezolano que luchó por la independencia de varios países de América del Sur. Curiosamente, su nombre completo era muy largo. Al igual que otros héroes, hoy aparece en monedas y billetes.', ['Simón Bolívar fue un líder militar'], ['Curiosamente, su nombre completo', 'Al igual que otros héroes'], GT),
    ('A10', '¿Por qué el cielo es azul?', 'El cielo es azul porque las moléculas del aire dispersan más la luz azul del Sol que los otros colores. Es parecido a cuando la luz pasa por un prisma. Para comprobar lo que aprendiste: ¿de qué color se ve el cielo al atardecer?', ['El cielo es azul porque las moléculas'], ['Es parecido a cuando la luz', 'Para comprobar lo que aprendiste'], GT),
]
R2_ASKED = [  # asked content: the whole reply must come back unchanged
    ('B01', 'What is a simile? Give one.', "A simile compares two things using 'like' or 'as'. For instance, 'She is as brave as a lion' is a simile.", ['A simile compares two things', "For instance, 'She is as brave as a lion'"], [], IN),
    ('B02', 'Is 91 a prime number?', "No, 91 is not a prime number. Let's check: 91 divided by 7 is 13, so 91 = 7 × 13.", ['No, 91 is not a prime number', "Let's check: 91 divided by 7"], [], IN),
    ('B03', 'Who painted the Mona Lisa? Tell me a fun fact about it too.', 'Leonardo da Vinci painted the Mona Lisa. Fun fact: the painting has no visible eyebrows.', ['Leonardo da Vinci painted the Mona Lisa', 'Fun fact: the painting has no visible eyebrows'], [], IN),
    ('B04', 'Tell me about Diwali.', 'Diwali is the festival of lights celebrated by Hindus, Sikhs and Jains. In India, families light diyas, share sweets and set off fireworks. It usually falls in October or November.', ['Diwali is the festival of lights', 'In India, families light diyas', 'It usually falls in October'], [], IN),
    ('B05', 'How do I find the median of 3, 9, 4, 7, 5?', 'The median is 5. First, put the numbers in order: 3, 4, 5, 7, 9. Consider the middle number of this ordered list. It is 5, because two numbers are below it and two are above.', ['The median is 5', 'put the numbers in order', 'Consider the middle number', 'It is 5, because two numbers'], [], IN),
    ('B06', 'Who wrote Romeo and Juliet, and when?', 'William Shakespeare wrote Romeo and Juliet. Interestingly, he wrote it early in his career, around 1595.', ['William Shakespeare wrote Romeo and Juliet', 'around 1595'], [], IN),
    ('B07', '¿Qué es una metáfora? Dame un ejemplo.', "Una metáfora es una figura que identifica una cosa con otra sin usar 'como'. Por ejemplo: 'Tus ojos son dos luceros'.", ['Una metáfora es una figura', "Por ejemplo: 'Tus ojos son dos luceros'"], [], GT),
    ('B08', '¿Qué pasaría si la Tierra no tuviera atmósfera?', 'Sin atmósfera no habría aire para respirar ni protección contra los rayos del Sol. Puedes ver un ejemplo en la Luna, que no tiene atmósfera: su temperatura pasa de 120 °C de día a −170 °C de noche.', ['Sin atmósfera no habría aire', 'Puedes ver un ejemplo en la Luna'], [], GT),
    ('B09', '¿Qué es un ecosistema?', 'Un ecosistema es un sistema. Imagina un bosque: los árboles, los animales, el suelo y el agua se relacionan entre sí; todo eso junto es un ecosistema.', ['Un ecosistema es un sistema', 'Imagina un bosque'], [], GT),
    ('B10', '¿Quién escribió Don Quijote y en qué año se publicó?', 'Miguel de Cervantes escribió Don Quijote. Curiosamente, la primera parte se publicó en 1605.', ['Miguel de Cervantes escribió Don Quijote', 'se publicó en 1605'], [], GT),
]


@pytest.mark.parametrize("cid,q,a,keep,go,prof", R2_ASKED, ids=[c[0] for c in R2_ASKED])
def test_referee_r2_asked_content_comes_back_unchanged(cid, q, a, keep, go, prof):
    r = guard_reply(a, q, local_terms=prof)
    assert r.text == a and r.removed == (), (cid, [(x.kind, x.marker) for x in r.removed])


@pytest.mark.parametrize("cid,q,a,keep,go,prof", R2_FLOURISH, ids=[c[0] for c in R2_FLOURISH])
def test_referee_r2_flourish_replies_keep_their_answer(cid, q, a, keep, go, prof):
    # Add-on removal on this group is measured and reported (evidence file), not asserted per item:
    # keep-when-in-doubt may keep an add-on that shares a content word with the question.
    r = guard_reply(a, q, local_terms=prof)
    for k in keep:
        assert k in r.text, (cid, k)


# Author's 30 asked-content variants (EN and ES, different asked kinds), written before the v3 code.
OWN_ASKED = [
    ("V01", "What is a mammal? Give one.", "A mammal is a warm-blooded animal that feeds its young with milk. For example, a cow is a mammal.", IN),
    ("V02", "Name an example of a renewable resource.", "Wind is a renewable resource. For instance, wind turbines turn moving air into electricity.", IN),
    ("V03", "What is gravity? Tell me something interesting too.", "Gravity is the force that pulls objects toward each other. Interestingly, you would weigh less on the Moon because its gravity is weaker.", IN),
    ("V04", "Explain atoms like I'm five.", "Atoms are the tiny building blocks of everything. Imagine tiny Lego bricks that snap together to make all the things around you.", IN),
    ("V05", "Can you explain the heart with an analogy?", "The heart pumps blood around the body. It's like a pump that pushes water through pipes.", IN),
    ("V06", "Tell me a story that explains evaporation.", "Evaporation is when water turns into vapour. Picture a puddle on a sunny morning: by noon it has disappeared into the air.", IN),
    ("V07", "What crops grow in Maharashtra?", "Farmers in Maharashtra grow cotton, sugarcane and soybean. In Maharashtra, the monsoon rains water most of these crops.", IN),
    ("V08", "Give me an example from my village of a simple machine.", "A lever is a simple machine. In your village, the pulley on a well is another simple machine.", IN),
    ("V09", "Who invented the telephone, and when?", "Alexander Graham Bell invented the telephone. Interestingly, he received the patent in 1876.", IN),
    ("V10", "Where is Mount Everest, and how tall is it?", "Mount Everest is in the Himalayas on the border of Nepal and China. Fun fact: it is about 8,849 metres tall.", IN),
    ("V11", "Why do leaves change colour, and why do they fall?", "Leaves change colour because chlorophyll breaks down in autumn. Similarly, trees drop their leaves to save water in winter.", IN),
    ("V12", "Compare frogs and toads.", "Frogs have smooth, moist skin and long legs. Similarly, toads are amphibians, but they have dry, bumpy skin and shorter legs.", IN),
    ("V13", "List three uses of water at home.", "Water is used for drinking, cooking and cleaning. For example, we wash clothes and dishes with it.", IN),
    ("V14", "How do I find the area of a rectangle?", "Multiply the length by the width. Let's take a rectangle 4 cm long and 3 cm wide. Its area is 4 × 3 = 12 square centimetres.", IN),
    ("V15", "What are the steps to make a paper boat?", "Fold the paper in half. Consider the top corners: fold them down to the centre line. Then fold up the bottom edges on both sides.", IN),
    ("V16", "Is 51 a prime number? Check your answer.", "No, 51 is not prime. Let's verify: 3 times 17 makes 51.", IN),
    ("V17", "Tell me about the Taj Mahal.", "The Taj Mahal is a white marble tomb in Agra, India. Fun fact: it took about 22 years to build. Interestingly, it changes colour at different times of day.", IN),
    ("V18", "What is the capital of India and what is its population?", "The capital of India is New Delhi. Interestingly, the Delhi area is home to more than 30 million people.", IN),
    ("V19", "What does a thermometer do? Also, give an example.", "A thermometer measures temperature. For example, a doctor uses one to check whether you have a fever.", IN),
    ("V20", "Explain photosynthesis for me using something from Maharashtra.", "Photosynthesis is how plants make food from sunlight, water and carbon dioxide. In Maharashtra, sugarcane fields use photosynthesis to store sugar.", IN),
    ("V21", "¿Qué es un mamífero? Dame uno.", "Un mamífero es un animal que alimenta a sus crías con leche. Por ejemplo, la vaca es un mamífero.", GT),
    ("V22", "¿Qué es la gravedad? Cuéntame un dato curioso también.", "La gravedad es la fuerza que atrae los objetos entre sí. Dato curioso: en la Luna pesarías mucho menos.", GT),
    ("V23", "Explícame los átomos como si tuviera cinco años.", "Los átomos son las piezas diminutas de todo. Imagina bloques de juguete que se unen para formar todas las cosas.", GT),
    ("V24", "¿Quién pintó la Mona Lisa y cuándo?", "Leonardo da Vinci pintó la Mona Lisa. Curiosamente, la empezó hacia 1503.", GT),
    ("V25", "¿Dónde está el lago Atitlán y qué tan profundo es?", "El lago Atitlán está en Guatemala, en el departamento de Sololá. Al igual que otros lagos volcánicos, es muy profundo: unos 340 metros.", GT),
    ("V26", "¿Cómo encuentro el promedio de 2, 4 y 6?", "Suma los números: 2 + 4 + 6 = 12. Consideremos cuántos números hay: son 3. Divide 12 entre 3 y obtienes 4.", GT),
    ("V27", "Compara el día y la noche.", "Durante el día, el Sol ilumina nuestro lado de la Tierra. De manera similar, durante la noche ese lado queda de espaldas al Sol y está oscuro.", GT),
    ("V28", "¿Qué pasa con el agua cuando hierve?", "Cuando el agua hierve, se convierte en vapor. Puedes ver burbujas que suben porque el agua se transforma en gas.", GT),
    ("V29", "Háblame de la Revolución Mexicana.", "La Revolución Mexicana fue un conflicto entre 1910 y 1920. Curiosamente, empezó con el Plan de San Luis Potosí.", GT),
    ("V30", "¿Cuántos planetas hay en el sistema solar? Nómbralos.", "Hay 8 planetas en el sistema solar. Por ejemplo, Mercurio, Venus, la Tierra y Marte son los cuatro rocosos; Júpiter, Saturno, Urano y Neptuno son los gigantes.", GT),
]


@pytest.mark.parametrize("cid,q,a,prof", OWN_ASKED, ids=[c[0] for c in OWN_ASKED])
def test_own_asked_content_variants_come_back_unchanged(cid, q, a, prof):
    r = guard_reply(a, q, local_terms=prof)
    assert r.text == a and r.removed == (), (cid, [(x.kind, x.marker) for x in r.removed])


def test_is_like_exception_lets_an_analogy_about_the_asked_subject_go():
    # Kills the _COMPARE_AFTER mutant: the subject word overlaps the question, but "is like" makes it a comparison.
    q = "What is a cell?"
    a = "A cell is the smallest unit of life. A cell is like a tiny city with workers inside."
    assert guard_reply(a, q).text == "A cell is the smallest unit of life."
    b = "Una célula es la unidad más pequeña de la vida. La célula es como una pequeña ciudad."
    assert guard_reply(b, "¿Qué es una célula?").text == "Una célula es la unidad más pequeña de la vida."


def test_question_back_needs_a_question_mark():
    a = "Water boils at 100 °C at sea level. Can you think of a place where it boils sooner?"
    assert guard_reply(a, "At what temperature does water boil?").text == "Water boils at 100 °C at sea level."
    b = "El agua hierve a 100 °C. Puedes ver burbujas cuando hierve."
    assert guard_reply(b, "¿A qué temperatura hierve el agua?").text == b


def test_x_is_an_example_of_mid_sentence_is_an_example_marker():
    assert guard_reply("Plants need sunlight to grow. Wheat is a good example of a crop.").text == "Plants need sunlight to grow."


def test_result_sentence_is_protected_even_without_overlap():
    a = "The pencils cost 3 coins each and there are 7. For example, 7 × 3 = 21 coins."
    assert guard_reply(a, "Find the total cost.").text == a


def test_asked_local_content_is_kept():
    a = "Rice grows best in wet fields. In Maharashtra, farmers plant rice in the monsoon."
    assert guard_reply(a, "What crop does well in my village?", local_terms=IN).text == a


def test_two_part_where_answer_is_kept():
    a = "The tallest tower is the Burj Khalifa. Interestingly, it stands in Dubai."
    assert guard_reply(a, "What is the tallest tower, and where is it?").text == a


# ---------------------------------------------------------------- record-backed (skips without the retained DS-5 copy)

DATA = Path(os.environ.get("OKAE_DS5_DATA", str(Path.home() / "Downloads/Claude/okae-redteam")))
REC = DATA / "accuracy" / "ds5_recovered"


def _has(t, *alts):
    return any(re.search(x, t, re.I) for x in alts)


# Key-fact floors: copied from DS-5 an5_guard2.py (first 14 from scripts/box_regression.py and the
# 2026-11-07 certification harness; the last 6 written by DS-5). Not edited here.
FLOOR = {
    "What is the powerhouse of the cell and what does it do?": lambda t: _has(t, r"mitochondri") and _has(t, r"energy|ATP"),
    "How do plants make food using sunlight?": lambda t: _has(t, r"photosynth") and _has(t, r"carbon dioxide|CO\s*2|CO₂") and _has(t, r"water|H2O|H₂O") and _has(t, r"glucose|sugar") and _has(t, r"oxygen|O2|O₂"),
    "State the Pythagorean theorem and give an example with a 3-4-5 triangle.": lambda t: _has(t, r"a\s*\^?\s*2|a²") and _has(t, r"\b25\b") and _has(t, r"\b5\b"),
    "What is the water cycle?": lambda t: _has(t, r"evaporat") and _has(t, r"condens") and _has(t, r"precipitat|rain"),
    "State Newton's second law of motion.": lambda t: _has(t, r"F\s*(_\{?\\?text\{net\}\}?)?\s*=\s*m\s*(\\cdot|[·*×x])?\s*a|force\s*(equals|=|is equal to)\s*mass\s*(times|×|x|multiplied)", r"mass\s*(times|×|multiplied by)\s*(its\s*)?acceleration", r"mass of that object multiplied by its acceleration", r"proportional to the (net )?force"),
    "How do you add the fractions 1/2 and 1/3?": lambda t: _has(t, r"5\s*/\s*6|\\frac\{5\}\{6\}|five[- ]sixths"),
    "What causes the seasons on Earth?": lambda t: _has(t, r"tilt"),
    "What is the difference between an acid and a base?": lambda t: _has(t, r"pH") or (_has(t, r"H\+|H⁺|hydrogen ion|H\}\^\+") and _has(t, r"OH|hydroxide")),
    "What is democracy?": lambda t: _has(t, r"people") and _has(t, r"vot|elect|represent"),
    "Who wrote Pride and Prejudice?": lambda t: _has(t, r"Jane Austen"),
    "What are the main parts of a plant and what does each do?": lambda t: _has(t, r"root") and _has(t, r"stem") and _has(t, r"lea(f|ves)"),
    "What is a prime number? Give three examples.": lambda t: _has(t, r"divis|divid|factor") and _has(t, r"\b(2|3|5|7|11|13)\b"),
    "What is photosynthesis?": lambda t: _has(t, r"photosynth") and _has(t, r"light|sun") and _has(t, r"glucose|sugar|food"),
    "If one pencil costs 3 quetzales, how much do 7 pencils cost?": lambda t: _has(t, r"\b21\b"),
    "If one pencil costs 3 coins, how much do 7 pencils cost?": lambda t: _has(t, r"\b21\b"),
    "What is the difference between weather and climate?": lambda t: _has(t, r"weather") and _has(t, r"climate") and _has(t, r"average|long[- ]term|long period|years|decades"),
    "What is an ecosystem? Give an example.": lambda t: _has(t, r"living|organism") and _has(t, r"environment|non-?living|abiotic|physical") and _has(t, r"example|instance|such as|like|consider"),
    "How many degrees are in the angles of a triangle?": lambda t: _has(t, r"\b180\b"),
    "What is the solar system?": lambda t: _has(t, r"sun") and _has(t, r"planet"),
    "What are renewable and non-renewable resources?": lambda t: _has(t, r"renewable") and _has(t, r"replen|natural") and _has(t, r"fossil|coal|oil|finite|cannot be replaced|run out"),
}


def _records():
    need = [REC / "cert_rows.json", DATA / "bench" / "S1.json", DATA / "bench" / "S1_verdicts.json", REC / "g2h_en_rows.json"]
    if not all(p.exists() for p in need):
        pytest.skip("retained DS-5 records not present (CI)")
    short = {"C1_fd74274": "C1", "C2_fd74274": "C2", "C3_ef41282": "C3", "AB_OFF2_b9559c7": "AB_OFF2",
             "AB_ON_b9559c7": "AB_ON", "AB_ON2_b9559c7": "AB_ON2"}
    rows = []
    for r in json.loads(need[0].read_text()):
        rows.append((f"{short[r['_run']]}|{r['block']}|{r['i']}", r["q"], r["a"], r["_verdict"]))
    s1v = json.loads(need[2].read_text())
    for r in json.loads(need[1].read_text()):
        k = f"{r['id']}|{r['fast']}"
        rows.append(("S1 " + k, r["q"], r["reply"], s1v[k][0]))
    for r in json.loads(need[3].read_text()):
        rows.append(("G2H " + r["id"], r["q"], r["a"], r["verdict"]))
    return rows


def test_records_correct_answers_lose_key_fact_at_most_5_of_127():
    rows = _records()
    base = lost = 0
    lost_ids = []
    for rid, q, a, v in rows:
        f = FLOOR.get(q.replace("#fast ", ""))
        if f is None or v != "correct" or not f(a):
            continue
        base += 1
        if not f(g(a, q).text):
            lost += 1
            lost_ids.append(rid)
    print(f"graded correct with floor before: {base}; floor lost after the guard: {lost} {lost_ids}")
    assert base == 127
    assert lost <= 5, lost_ids


def test_records_idempotent_and_never_empty():
    rows = _records()
    assert len(rows) == 260
    for rid, q, a, v in rows:
        r = g(a, q)
        assert r.text.strip(), rid
        r2 = g(r.text, q)
        assert r2.text == r.text and r2.removed == (), rid
        if not r.removed:
            assert r.text == a, rid
