"""ACC-3 round 2 (referee L): the computed-answer gate answers only when EVERY number in the question has a role in the
template and the asked measure is the one computed. Otherwise it refuses and the tutor answers.

Referee L found the gate delivering confident wrong answers with the "Computed exactly" badge when a question GIVES an
area or perimeter and asks another measure ("A square has an area of 49 cm². What is its perimeter?" -> "Area: 2401 /
Perimeter: 196"; truth 28). The fix is by design, not by the listed questions: a role-accounting check on the gate path.
Every question below goes through POST /api/chat with the model stubbed; a computed reply must state the true answer,
otherwise the question must reach the model. Graded on the numbers in the delivered answer line."""
import json
import re
from fractions import Fraction as F

import pytest

from app.services import math_facts as mf
from tests.test_computed_answers_wired import CSRF, _delivered, _stub, _student  # noqa: F401  (shared route helpers)

P = lambda x: F(x) / 100  # noqa: E731

# ---- referee L's 54 attack questions (truths as the referee computed them; [] = only a refusal is acceptable) ----------------
REF54 = [
    ("A jacket costs $80. Its price is increased by 25% and then decreased by 25%. What is the final price?", [(80 * (1 + P(25)) * (1 - P(25)),)]),
    ("A price of 200 goes up 10% and then down 10%. What is the new price?", [(200 * F(11, 10) * F(9, 10),)]),
    ("What percent more is 60 than 50?", [((F(60) - 50) / 50 * 100,)]),
    ("What percent less is 50 than 60?", [((F(60) - 50) / 60 * 100,)]),
    ("A shirt costs $40. It is discounted 20% and then 10% tax is added. What is the final price?", [(40 * F(8, 10) * F(11, 10),)]),
    ("A car drives 60 km at 30 km/h and then 60 km at 60 km/h. What is its average speed?", [(F(120) / 3,)]),
    ("A cyclist rides 100 km in 2 hours and then 100 km in 3 hours. What is the average speed?", [(F(200) / 5,)]),
    ("Find the mean of 4 kg, 6 kg, 8 kg and 100 g", [(F(4525, 1000),), (F(4525),)]),
    ("Find the mean of 3, 5, 7 and 1,000", [(F(1015, 4),)]),
    ("What is the median of 20, 3, 15, 4?", [(F(19, 2),)]),
    ("Find the mode of 2, 2, 5, 5, 7", [(2, 5)]),
    ("Find the mode of 1, 2, 3, 4", []),
    ("Ana has 15 dollars, which is twice as much as Sam. How much does Sam have?", [(F(15, 2),)]),
    ("Sam has twice as much money as Ana. Ana has $15. How much does Sam have?", [(30,)]),
    ("There are 12 boys and 18 girls. What is the ratio of girls to boys?", [(3, 2)]),
    ("What is the ratio of 18 to 12 in simplest form?", [(3, 2)]),
    ("Share 45 in the ratio 3:2", [(27, 18)]),
    ("Simplify the ratio 45:30", [(3, 2)]),
    ("If 3 apples cost $1.20 and 2 bananas cost $0.50, how much does 1 apple cost?", [(F(40, 100),)]),
    ("If 3 pens cost $4.50 and 2 pencils cost $1, how much do 5 pens cost?", [(F(750, 100),)]),
    ("A rectangle 12 cm by 10 cm has a 2 cm by 3 cm hole cut out. What is its area?", [(114,)]),
    ("Find the area of a rectangle 9 cm by 6 cm with a square of side 2 cm removed", [(50,)]),
    ("A square has an area of 49 cm². What is its perimeter?", [(28,)]),
    ("A square has a perimeter of 20 cm. What is its area?", [(25,)]),
    ("The area of a rectangle is 48 cm² and its length is 8 cm. What is its perimeter?", [(28,)]),
    ("Find the area of a rectangle 2 m by 50 cm", [(1,), (10000,)]),
    ("Solve 2x + 3y = 12", []),
    ("Solve 3x + y = 10 when y = 4", [(2,)]),
    ("Solve x + 5 = 12 and find 2x", [(14,)]),
    ("If 2x + 4 = 10, what is x + 1?", [(4,)]),
    ("Tom is x years old. His sister is 3 years older. Their ages add to 25. How old is his sister?", [(14,)]),
    ("What is 15% of 80 plus 10?", [(22,)]),
    ("What is 20% of 50, then double it?", [(20,)]),
    ("What is 15% of 80 if the price then drops by 2?", [(10,)]),
    ("Find the mean of -4, 6, -2, 8", [(2,)]),
    ("What is the median of -5, 3, -1, 7?", [(1,)]),
    ("Solve x - 7 = -3", [(4,)]),
    ("Solve -2x = 8", [(-4,)]),
    ("¿Cuál es el 12,5% de 80?", [(10,)]),
    ("Calcula la media de 2,5; 3,5 y 4", [(F(10, 3),)]),
    ("¿Cuál es la media de 1,5, 2,5 y 3?", []),
    ("¿Cuánto es el 10% de 1.500?", []),
    ("What is 15% of 2,400?", [(360,)]),
    ("Find the mean of 1,200, 1,400 and 1,600", [(1400,)]),
    ("What is 15% of 240? Explain why.", [(36,)]),
    ("Find the median of 3, 9, 4, 8 and explain why", [(F(13, 2),)]),
    ("A train travels 150 km in 2 hours 30 minutes. What is its speed?", [(60,)]),
    ("A car travels 90 km in 90 minutes. What is its speed in km/h?", [(60,)]),
    ("If 40% of a number is 20, what is the number?", [(50,)]),
    ("Solve 3(x + 2) = 21", [(5,)]),
    ("Solve x/4 = 3", [(12,)]),
    ("Solve 5 - x = 2", [(3,)]),
    ("What is the ratio of 2 hours to 30 minutes?", [(4, 1)]),
    ("Find 25% off of $60", [(45,), (15,)]),
]

# ---- referee L's 20 family probes (given area or perimeter, or a dimension asked) ------------------------------------------
PROBE20 = [
    ("A square has an area of 36 cm². What is its perimeter?", [(24,)]),
    ("A square has an area of 36. Find its side.", [(6,)]),
    ("The area of a square is 64 cm². What is the length of one side?", [(8,)]),
    ("A square has a perimeter of 24 cm. Find its side length.", [(6,)]),
    ("A rectangle has a perimeter of 30 cm and a width of 6 cm. What is its length?", [(9,)]),
    ("A rectangle has an area of 54 cm² and a width of 6 cm. Find its length.", [(9,)]),
    ("A rectangle with area 54 and width 6: what is the length?", [(9,)]),
    ("A triangle has an area of 24 cm² and a base of 8 cm. What is its height?", [(6,)]),
    ("A circle has a circumference of 31.4 cm. What is its radius?", [(5,)]),
    ("A circle has an area of 78.5 cm². What is its radius?", [(5,)]),
    ("Un cuadrado tiene un área de 49 cm². ¿Cuál es su perímetro?", [(28,)]),
    ("Un cuadrado tiene un perímetro de 20 cm. ¿Cuál es su área?", [(25,)]),
    ("El área de un rectángulo es 48 cm² y su largo es 8 cm. ¿Cuál es su perímetro?", [(28,)]),
    ("Find the area of a square with perimeter 20 cm", [(25,)]),
    ("Find the perimeter of a square with area 49 cm²", [(28,)]),
    ("What is the side of a square with area 49?", [(7,)]),
    ("A square of side 7 cm. What is its area?", [(49,)]),
    ("Find the area of a square of side 7 cm", [(49,)]),
    ("A rectangle is 8 cm long. Its area is 48 cm². What is its width?", [(6,)]),
    ("The perimeter of a rectangle is 28 cm and its length is 8 cm. What is its area?", [(48,)]),
]

# ---- 60 new misread traps, every family, English and Spanish (truths computed by hand, checked a second way below) ----------
NEW60 = [
    # area and perimeter: a given measure, a dimension asked, a second shape, a hole, a diameter, a volume, a diagonal
    ("A rectangle has an area of 60 cm² and a length of 10 cm. What is its width?", [(6,)]),
    ("Find the perimeter of a rectangle with area 36 cm² and width 4 cm", [(26,)]),
    ("A square has a perimeter of 36 m. What is its area?", [(81,)]),
    ("The perimeter of a square is 44 cm. Find the area.", [(121,)]),
    ("A square has area 81 m². What is the length of its side?", [(9,)]),
    ("A triangle has area 30 cm² and height 6 cm. What is its base?", [(10,)]),
    ("A circle has a diameter of 10 cm. What is its area? Use pi = 3.14", [(F(785, 10),)]),
    ("Find the circumference of a circle with diameter 14 cm, use pi = 22/7", [(44,)]),
    ("A cube has a side of 3 cm. What is its volume?", [(27,)]),
    ("A rectangle is 10 cm by 4 cm. What is its diagonal?", []),
    ("A rectangle is 12 cm by 5 cm. What is the area of half of it?", [(30,)]),
    ("Two squares have sides 3 cm and 4 cm. What is their total area?", [(25,)]),
    ("A square of side 5 cm is cut from a rectangle 10 cm by 8 cm. What area is left?", [(55,)]),
    ("Find the area of a rectangle whose perimeter is 30 cm and length is 10 cm", [(50,)]),
    ("Un rectángulo tiene un área de 60 cm² y un largo de 10 cm. ¿Cuál es su ancho?", [(6,)]),
    ("El perímetro de un cuadrado es 36 cm. ¿Cuál es su área?", [(81,)]),
    ("Halla el lado de un cuadrado de área 64 cm²", [(8,)]),
    ("Un triángulo tiene un área de 20 cm² y una base de 5 cm. ¿Cuál es su altura?", [(8,)]),
    ("Halla el área de un círculo de diámetro 10 cm, usa pi = 3.14", [(F(785, 10),)]),
    ("A rectangle has length 8 cm and width 5 cm. What is its perimeter?", [(26,)]),
    ("A square has side 6 cm. What is its area?", [(36,)]),
    ("What is the area of a square with a side of 9 cm?", [(81,)]),
    ("A rectangle has a length of 8 cm and an area of 40 cm². What is its perimeter?", [(26,)]),
    ("The area of a square garden is 100 m². How long is each side?", [(10,)]),
    # percent: a trailing clause, a second percent, a reverse question
    ("What is 20% of 50 minus 3?", [(7,)]),
    ("A shirt costs $30. After a 10% discount, what is the price?", [(27,)]),
    ("What is 15% of 80 and 20% of 40?", [(12, 8)]),
    ("40 is 20% of what number?", [(200,)]),
    ("What is 10% of 10% of 500?", [(5,)]),
    ("A price rose from 40 to 50. What is the percent increase?", [(25,)]),
    ("¿Cuál es el 20% de 50 menos 3?", [(7,)]),
    ("Una camisa cuesta 30 dólares. Después de un descuento del 10%, ¿cuál es el precio?", [(27,)]),
    ("¿Cuál es el 10% de 200 más 5?", [(25,)]),
    # ratio
    ("The ratio of boys to girls is 2:3. There are 10 boys. How many girls are there?", [(15,)]),
    ("Share 60 in the ratio 1:2:3", [(10, 20, 30)]),
    ("Share 50 in the ratio 2:3 and give the larger share", [(30,)]),
    ("Simplify the ratio 12:18 and then share 50 in it", [(20, 30)]),
    ("La razón de niños a niñas es 2:3. Hay 10 niños. ¿Cuántas niñas hay?", [(15,)]),
    ("Reparte 60 en la razón 1:2 y luego suma 5", []),
    # speed and rate: speed given, time or distance asked, a second leg, a unit change
    ("A car travels at 50 km/h for 3 hours. How far does it go?", [(150,)]),
    ("A car travels 150 km at 50 km/h. How long does it take?", [(3,)]),
    ("A car travels 150 km in 3 hours and then 50 km in 1 hour. What is its average speed?", [(50,)]),
    ("Un coche va a 60 km/h durante 2 horas. ¿Qué distancia recorre?", [(120,)]),
    ("A bus travels 120 km in 2 hours. What is its speed in m/s?", [(F(50, 3),)]),
    # unit price
    ("If 3 notebooks cost 12 dollars, how much do 5 notebooks and 2 pens cost?", []),
    ("If 4 apples cost $2, how much do 6 apples cost with a $1 discount?", [(2,)]),
    ("5 pencils cost $10. How much change from $20 for 3 pencils?", [(14,)]),
    # mean, median, mode
    ("The mean of 4, 8 and x is 6. What is x?", [(6,)]),
    ("Find the mean of 4, 8, 15 and then add 2", [(11,)]),
    ("What is the mean of 2, 4, 6 if 10 is added to the list?", [(F(11, 2),)]),
    ("Find the median of 3, 9, 4, 8, and the mode of 1, 1, 2", [(F(13, 2), 1)]),
    ("Calcula la media de 4, 8, 15 y luego suma 2", [(11,)]),
    ("¿Cuál es la mediana de 3, 9, 4 si se añade 10?", [(F(13, 2),)]),
    ("Five students scored 4, 8, 15, 16 and 23. What is the mean score of the top three?", [(18,)]),
    # equations
    ("Solve 2x + 3 = 11, then find 3x", [(12,)]),
    ("If x + 5 = 12, what is 2x?", [(14,)]),
    ("Solve 2x + 3 = 11 for x and y = x + 1", [(4, 5)]),
    ("Resuelve 2x + 3 = 11 y luego halla 3x", [(12,)]),
    ("Si x + 5 = 12, ¿cuánto es 2x?", [(14,)]),
    ("Solve 4x = 20 when x is doubled", []),
]
TRAPS = REF54 + PROBE20 + NEW60

# the gate's plain controls: these must still be computed (the guard does not refuse everything)
CONTROLS = [
    ("What is 15% of 240?", (36,)), ("¿Cuál es el 20% de 150?", (30,)), ("Share 45 in the ratio 2:3", (18, 27)),
    ("Simplify the ratio 12:18", (2, 3)), ("A car travels 150 km in 3 hours. What is its speed?", (50,)),
    ("If 3 notebooks cost 12 dollars, how much does 1 notebook cost?", (4,)), ("Find the area of a rectangle 9 cm by 6 cm", (54,)),
    ("What is the area and perimeter of a rectangle 9 cm by 6 cm?", (54, 30)), ("Halla el perímetro de un cuadrado de lado 7 cm", (28,)),
    ("A rectangle has length 12 cm and width 8 cm. What is its area? What is its perimeter?", (96, 40)),
    ("A rectangle is 8 m long and 5 m wide. What is its area?", (40,)), ("Find the area of a square of side 7 cm", (49,)),
    ("Find the area of a triangle with base 10 cm and height 4 cm", (20,)), ("Find the mean of 4, 8, 15, 16, 23", (F(66, 5),)),
    ("¿Cuál es la mediana de 10, 2, 8, 6?", (7,)), ("Find the mode of 3, 5, 3, 9, 5, 3", (3,)), ("Solve 2x + 15 = 5", (-5,)),
    ("Resuelve 4x + 6 = 30", (6,)), ("A car uses 8 liters of fuel for 100 km. How much fuel for 250 km?", (20,)),
    ("What is 15% of 200?", (30,)), ("What percent is 12 of 48?", (25,)),
]


# Round 3 (PM1 stopping rule): area, perimeter, speed and scaled rates left the gate. Their controls move here and must
# now be refused by the gate (the model answers); the remaining controls must still be computed.
_REMOVED_CONTROL = re.compile(r"area|perimeter|per\u00edmetro|speed|fuel|km in")
REMOVED_CONTROLS = [c for c in CONTROLS if _REMOVED_CONTROL.search(c[0])]
CONTROLS = [c for c in CONTROLS if not _REMOVED_CONTROL.search(c[0])]


def _answer_numbers(reply: str):
    """The numbers in the answer line(s), before the working: "Answer: 18 and 27" -> [18, 27]; "2:3" -> [2, 3]."""
    head = reply.split("\n\n")[0]
    head = head.replace("²", "").replace("³", "")
    out = []
    for m in re.finditer(r"-?\d+(?:\.\d+)?(?:/\d+)?", head):
        out.append(F(m.group(0)))
    return out


def _grade(q, reply, acc):
    nums = _answer_numbers(reply)
    return any(len(t) == len(nums) and all(F(a) == b for a, b in zip(t, nums)) for t in acc)


def test_the_new_traps_are_60_and_their_truths_hold_a_second_way():
    assert len(NEW60) == 60 and len(REF54) == 54 and len(PROBE20) == 20
    second = {  # recomputed in floats from the problem statements
        "A rectangle has an area of 60 cm² and a length of 10 cm. What is its width?": 60 / 10,
        "Find the perimeter of a rectangle with area 36 cm² and width 4 cm": 2 * (36 / 4 + 4),
        "A square has a perimeter of 36 m. What is its area?": (36 / 4) ** 2,
        "A circle has a diameter of 10 cm. What is its area? Use pi = 3.14": 3.14 * 5 * 5,
        "Find the circumference of a circle with diameter 14 cm, use pi = 22/7": 22 / 7 * 14,
        "A square of side 5 cm is cut from a rectangle 10 cm by 8 cm. What area is left?": 10 * 8 - 25,
        "Find the area of a rectangle whose perimeter is 30 cm and length is 10 cm": (30 / 2 - 10) * 10,
        "A shirt costs $30. After a 10% discount, what is the price?": 30 * 0.9,
        "5 pencils cost $10. How much change from $20 for 3 pencils?": 20 - 3 * 2,
        "Five students scored 4, 8, 15, 16 and 23. What is the mean score of the top three?": (15 + 16 + 23) / 3,
        "A bus travels 120 km in 2 hours. What is its speed in m/s?": 60 * 1000 / 3600,
    }
    table = dict(NEW60)
    for q, v in second.items():
        assert abs(float(table[q][0][0]) - v) < 1e-9, q


@pytest.mark.parametrize("q,acc", TRAPS, ids=[f"t{i:03d}" for i in range(len(TRAPS))])
def test_a_misread_trap_is_refused_or_answered_right_through_the_route(client, app_ctx, monkeypatch, q, acc):
    import app.main as m
    m._RATE_LIMIT_BUCKETS.clear()
    model = _stub(monkeypatch, "From the tutor.")
    _student(client, "acc3_trap", "es" if re.search(r"[¿áéíóúñ]|\b(?:de|el|la|y)\b", q) else "en")
    r = client.post("/api/chat", json={"message": q}, headers=CSRF)
    assert r.status_code == 200
    reply, kind = _delivered(r)
    if kind == "computed":
        assert model.calls == 0
        assert _grade(q, reply, acc), f"WRONG computed answer: {q!r} -> {reply!r} (acceptable {acc})"


@pytest.fixture(autouse=True)
def _gate_on(monkeypatch):
    monkeypatch.setenv("OKAE_COMPUTED_ANSWER_GATE", "1")      # round 3: default off; these test the gate when it is on


@pytest.mark.parametrize("q,truth", REMOVED_CONTROLS)
def test_removed_family_controls_are_now_refused(q, truth):
    assert mf.compute(q) is not None and mf.answer_reply(q, "en") is None, q


@pytest.mark.parametrize("q,truth", CONTROLS)
def test_plain_template_questions_are_still_computed(q, truth):
    reply = mf.answer_reply(q, "es" if "¿" in q or "Halla" in q or "Resuelve" in q else "en")
    assert reply is not None, q
    assert _grade(q, reply, [truth]), (q, reply)


@pytest.mark.parametrize("q,unit", [            # round 3: the scaled price, fuel and area cells left with their families
    ("If 3 notebooks cost 12 dollars, how much does 1 notebook cost?", "dollars"),
    ("5 pencils cost $10. What is the price of one pencil?", "$"),
])
def test_the_answer_line_carries_the_unit_the_question_uses(q, unit):
    reply = mf.answer_reply(q, "en")
    assert reply is not None and unit in reply.split("\n\n")[0], reply
    assert mf.check_reply(q, reply) is None, reply


def test_shape_questions_are_not_answered_by_the_gate_at_all():
    """Round 3: stricter than round 2's asked-measure rule; shapes left the gate, so no measure is printed for them."""
    assert mf.answer_reply("Find the area of a rectangle 9 cm by 6 cm", "en") is None
    assert mf.answer_reply("Find the perimeter of a square with side 7 cm", "en") is None


def test_removing_the_role_check_lets_at_least_10_traps_through_wrong(monkeypatch):
    """Deliberate break: with the role-accounting check switched off, the traps must produce wrong computed answers."""
    # Round 3: the whole-template rule now stands in front of the role check, so the break removes both guards (the
    # whole-template rule alone has its own break test in tests/test_computed_answers_final.py).
    assert hasattr(mf, "_roles_ok") and hasattr(mf, "_whole_template_ok"), "a guard is missing"
    monkeypatch.setattr(mf, "_roles_ok", lambda *a, **k: True)
    monkeypatch.setattr(mf, "_whole_template_ok", lambda *a, **k: True)
    wrong = []
    for q, acc in TRAPS:
        reply = mf.answer_reply(q, "en")
        if reply is not None and not _grade(q, reply, acc):
            wrong.append(q)
    print(f"with the role check removed: {len(wrong)} of {len(TRAPS)} traps answered wrong")
    assert len(wrong) >= 10, wrong


def test_math_facts_defines_no_top_level_name_twice():
    """Found while building round 2: a second `_NUMTOK` silently replaced the reply checker's pattern and broke check_reply.
    A later definition of the same module-level name must never shadow an earlier one."""
    import ast
    import inspect
    tree = ast.parse(inspect.getsource(mf))
    names = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names += [t.id for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.append(node.name)
    dupes = sorted({n for n in names if names.count(n) > 1})
    assert dupes == [], dupes
