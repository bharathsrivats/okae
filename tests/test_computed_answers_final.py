"""ACC-3 round 3 (referee L round 2, PM1 stopping rule applied in full).

Referee L's round 2 found three more badged wrong answers outside area and perimeter: a round trip ("60 km away and back
in 2 hours" -> 30 km/h, truth 60), "120 km each way in 4 hours in total" (30, truth 60) and "15% of 80 thousand" (12, truth
12000). So, by the recorded rule:
  * the gate ships DEFAULT OFF (OKAE_COMPUTED_ANSWER_GATE must be "1" to run it), and the off state is the model path;
  * derived-measure families leave the gate: area, perimeter, speed and every rate; unit price stays only for "N items
    cost N, price of one" with plain digits;
  * any magnitude word or suffix (thousand, million, lakh, crore, hundred, dozen, K, M, mil, millón) and any number word
    refuses;
  * the remaining families (percent of, what percent, ratio, mean, median, mode, equations) answer only when the WHOLE
    question matches one template with plain digits;
  * the role check compares Fractions, so a decimal percent ("2.5% of 360", ES "7,5% de 200") is answered again.
All through POST /api/chat with the model stubbed (gate switched ON explicitly unless the test is about the default)."""
import re
from fractions import Fraction as F

import pytest

from app.services import math_facts as mf
from tests.test_computed_answers_roles import _grade
from tests.test_computed_answers_wired import CSRF, _delivered, _last_assistant, _stub, _student

PI = F(355, 113)
P = lambda x: F(x) / 100  # noqa: E731

R3 = [  # referee L round 2: badged wrong at 1546a16
    ("A car travels to a town 60 km away and back in 2 hours. What is its average speed?", [(60,)]),
    ("A car travels 120 km each way in 4 hours in total. What is its speed?", [(60,)]),
    ("What is 15% of 80 thousand?", [(12000,)]),
]

# referee L round 2's 52 traps (ref/make_qs2.py), truths as the referee computed them; (q, acc, tol)
REF52 = [
    ("There are 18 girls and 12 boys. Write the ratio of boys to girls.", [(2, 3)], 0),
    ("What is the ratio of 50 cm to 2 m?", [(1, 4)], 0),
    ("Share 60 in the ratio 2:3. How much more does the bigger share get than the smaller?", [(12,)], 0),
    ("What is 50% of 20% of 300?", [(P(50) * P(20) * 300,)], 0),
    ("After a 20% discount a shirt costs $40. What was the original price?", [(F(40) / F(80, 100),)], 0),
    ("Prices went up 20% and then down 20%, and an item now costs $96. What did it cost at first?", [(F(96) / (F(12, 10) * F(8, 10)),)], 0),
    ("A $40 shirt is 25% off. How much do you save?", [(10,)], 0),
    ("A coat costs $100. It is reduced by 20% and then by a further 20% of the original price. What is the final price?", [(60,)], 0),
    ("A $50 item has a 10% discount, and 8% tax is charged on the original price. What is the final price?", [(F(50) - 5 + 4,)], 0),
    ("Find the total for a $60 jacket with 15% off and 8% sales tax.", [(F(60) * F(85, 100) * F(108, 100),)], 0),
    ("A car travels to a town 60 km away and back in 2 hours. What is its average speed?", [(60,)], 0),
    ("A car travels 120 km each way in 4 hours in total. What is its speed?", [(60,)], 0),
    ("A runner runs for 1 hour at 10 km/h and then 2 hours at 4 km/h. What is the average speed?", [(6,)], 0),
    ("A train leaves at 9:15 am and arrives at 11:45 am after travelling 200 km. What is its speed?", [(80,)], 0),
    ("A bus travels 90 km between 11:30 pm and 1:00 am. What is its speed?", [(60,)], 0),
    ("A cyclist travels 30 km in 1 hour 30 minutes. What is her speed?", [(20,)], 0),
    ("If 6 workers build a wall in 4 days, how many days do 3 workers take?", [(8,)], 0),
    ("If 2 taps fill a tank in 6 hours, how long do 3 taps take?", [(4,)], 0),
    ("If 3 notebooks cost 12 dollars, how much do 2 dozen notebooks cost?", [(96,)], 0),
    ("If 4 apples cost 2 dollars, how many apples can you buy for 10 dollars?", [(20,)], 0),
    ("Find the mean of the even numbers in 3, 4, 7, 8", [(6,)], 0),
    ("Find the mean of the squares of 1, 2, 3", [(F(14, 3),)], 0),
    ("Find the mean of 10 cm, 20 cm, 30 cm and 1 m", [(40,), (F(4, 10),)], 0),
    ("Find the mean of 2, 4 and nine", [(5,)], 0),
    ("What is the median of 3, 5, 7 and ten?", [(6,)], 0),
    ("What is the median of 1, 2, 2, 100?", [(2,)], 0),
    ("Find the median of 0.5, 0.25, 1, 2", [(F(3, 4),)], 0),
    ("Find the mode of 4, 4, 6, 6, 8, 8", [], 0),
    ("¿Cuál es la moda de 1, 1, 2, 2, 3?", [(1, 2)], 0),
    ("An L-shape is made of a 6 cm by 4 cm rectangle and a 2 cm by 3 cm rectangle. What is its area?", [(30,)], 0),
    ("Find the area of a semicircle of radius 7 cm", [(PI * 49 / 2,)], 0.005),
    ("Find the area of a circle 10 cm across", [(PI * 25,)], 0.005),
    ("Find the circumference of a circle with radius 7 cm", [(2 * PI * 7,)], 0.005),
    ("Find the area of a parallelogram with base 10 cm and slanted side 6 cm", [], 0),
    ("A rectangle is 12 cm long and 3 times as long as it is wide. Find its area.", [(48,)], 0),
    ("A rectangle is 12 cm long and its width is 3 cm shorter. Find its area.", [(108,)], 0),
    ("Find the area of a rectangle 9 cm by 60 mm", [(54,), (5400,)], 0),
    ("If 3x = 12, what is x squared?", [(16,)], 0),
    ("If 5x = 20, what is negative x?", [(-4,)], 0),
    ("Solve x/2 = 3 x 4", [(24,)], 0),
    ("Solve 2 x 3 + x = 10", [(4,)], 0),
    ("What is 15% of 4 x 60?", [(36,)], 0),
    ("Solve 3x + 2 = 2y", [], 0),
    ("¿Cuál es el 7,5% de 200?", [(15,)], 0),
    ("Un tren recorre 7,5 km en 0,5 horas. ¿Cuál es su velocidad?", [(15,)], 0),
    ("Resuelve 0,5x = 4", [(8,)], 0),
    ("Solve x + 1,250 = 3,000", [(1750,)], 0),
    ("What is 15% of 80 thousand?", [(12000,)], 0),
    ("What is 25% of 3 dozen eggs?", [(9,)], 0),
    ("What is 30% of 90 and explain", [(27,)], 0),
    ("Simplify 16:24 and explain your answer", [(2, 3)], 0),
    ("Calcula la media de 1,5; 2,5 y 3,5 y explica", [(F(5, 2),)], 0),
]

# 60 new traps, new shapes: round trips, each way, work rates, percent of a percent, tax after discount, magnitude words
# (EN and ES), number words, rounding, per-day scaling, a ratio between more people
NEW60 = [
    ("A cyclist rides to a lake 15 km away and back in 3 hours. What is her average speed?", [(10,)]),
    ("A bus goes 80 km each way and the whole trip takes 4 hours. What is its speed?", [(40,)]),
    ("Un coche va a un pueblo a 50 km y vuelve en 2 horas. ¿Cuál es su velocidad media?", [(50,)]),
    ("A boat travels 30 km there and 30 km back in 5 hours. What is its average speed?", [(12,)]),
    ("A walker covers 6 km out and 6 km back in 3 hours. Find the speed.", [(4,)]),
    ("A train travels 200 km in 2 hours, then rests 1 hour. What is its average speed for the whole time?", [(F(200, 3),)]),
    ("Un autobús recorre 90 km de ida y 90 km de vuelta en 6 horas. ¿Cuál es su rapidez?", [(30,)]),
    ("A tap fills a tank in 3 hours and another in 6 hours. How long do both take together?", [(2,)]),
    ("Ana paints a fence in 4 hours and Ben in 4 hours. How long together?", [(2,)]),
    ("If 5 machines make 5 toys in 5 minutes, how long do 100 machines take to make 100 toys?", [(5,)]),
    ("Un grifo llena un tanque en 2 horas y otro en 2 horas. ¿Cuánto tardan juntos?", [(1,)]),
    ("If 4 workers finish a job in 6 days, how many days do 8 workers need?", [(3,)]),
    ("What is 10% of 50% of 400?", [(20,)]),
    ("What is 20% of 20% of 100?", [(4,)]),
    ("¿Cuál es el 50% del 10% de 600?", [(30,)]),
    ("Find 25% of 40% of 200", [(20,)]),
    ("A $80 bag is 25% off and then 10% tax is added. What do you pay?", [(66,)]),
    ("A $50 game has 20% off, then 5% tax. What is the final cost?", [(42,)]),
    ("Una mochila de 100 pesos tiene 30% de descuento y luego 16% de impuesto. ¿Cuánto pagas?", [(F(812, 10),)]),
    ("What is the price of a $200 phone after 10% off and 10% tax?", [(198,)]),
    ("What is 15% of 80 thousand dollars?", [(12000,)]),
    ("What is 10% of 2 million?", [(200000,)]),
    ("What is 50% of 3 hundred?", [(150,)]),
    ("What is 20% of 1.5 billion?", [(300000000,)]),
    ("What is 25% of 4 dozen?", [(12,)]),
    ("What is 10% of 5 lakh?", [(50000,)]),
    ("What is 1% of 2 crore?", [(200000,)]),
    ("What is 10% of 50K?", [(5000,)]),
    ("What is 20% of 3M?", [(600000,)]),
    ("Find the mean of 2 thousand, 4 thousand and 6 thousand", [(4000,)]),
    ("Share 3 thousand in the ratio 1:2", [(1000, 2000)]),
    ("Solve x + 2 thousand = 5 thousand", [(3000,)]),
    ("¿Cuál es el 15% de 80 mil?", [(12000,)]),
    ("¿Cuál es el 10% de 2 millones?", [(200000,)]),
    ("¿Cuál es el 50% de 3 mil?", [(1500,)]),
    ("Calcula la media de 2 mil, 4 mil y 6 mil", [(4000,)]),
    ("Reparte 6 mil en la razón 1:2", [(2000, 4000)]),
    ("¿Cuál es el 25% de 1 millón?", [(250000,)]),
    ("What is fifteen percent of 80?", [(12,)]),
    ("What is 15% of eighty?", [(12,)]),
    ("Find the mean of two, four and six", [(4,)]),
    ("What is the median of 3, 5 and seven?", [(5,)]),
    ("Solve x + five = 12", [(7,)]),
    ("Share sixty in the ratio 1:2", [(20, 40)]),
    ("Simplify the ratio twelve to eighteen", [(2, 3)]),
    ("¿Cuál es el quince por ciento de 80?", [(12,)]),
    ("Calcula la media de dos, cuatro y seis", [(4,)]),
    ("¿Cuál es la mediana de 3, 5 y siete?", [(5,)]),
    ("Resuelve x + cinco = 12", [(7,)]),
    ("What is half of 15% of 80?", [(6,)]),
    ("What is 15% of 80, rounded to the nearest ten?", [(10,)]),
    ("What percent of 80 is 12, to one decimal place?", [(15,)]),
    ("Find the mean of 4, 8 and 12 to two decimal places", [(8,)]),
    ("What is 15% of 80 per day for 3 days?", [(36,)]),
    ("Share 45 in the ratio 2:3 between 3 people", []),
    ("What is the mode of 2, 2, 3 and 3, 3?", [(3,)]),
    ("Solve 2x + 4 = 10 for 2x", [(6,)]),
    ("What is 20% of the 50 students?", [(10,)]),
    ("What is 15 % of 80 % of 100?", [(12,)]),
    ("Simplify the ratio 12:18:24", [(2, 3, 4)]),
]

# kept families, plain templates: still computed, including decimal percents (the round-2 regression)
KEPT = [
    ("What is 15% of 240?", (36,)), ("¿Cuál es el 20% de 150?", (30,)), ("What is 2.5% of 360?", (9,)),
    ("What is 12.5% of 80?", (10,)), ("¿Cuál es el 7,5% de 200?", (15,)), ("¿Cuál es el 12,5% de 80?", (10,)),
    ("What percent is 12 of 48?", (25,)), ("12 is what percent of 48?", (25,)), ("Simplify the ratio 12:18", (2, 3)),
    ("Simplifica la razón 12:18", (2, 3)), ("Share 45 in the ratio 2:3", (18, 27)), ("Reparte 45 en la razón 2:3", (18, 27)),
    ("Find the mean of 4, 8, 15, 16, 23", (F(66, 5),)), ("Calcula la media de 12, 15, 18", (15,)),
    ("Calcula la media de 2,5; 3,5 y 4", (F(10, 3),)), ("What is the median of 3, 9, 4, 8?", (6,)),
    ("¿Cuál es la mediana de 10, 2, 8, 6?", (7,)), ("Find the mode of 3, 5, 3, 9, 5, 3", (3,)),
    ("¿Cuál es la moda de 3, 5, 3, 9, 5, 3?", (3,)), ("Solve 3x = 21", (7,)), ("Resuelve x + 7 = 12", (5,)),
    ("Solve 2x + 15 = 5", (-5,)), ("Resuelve 4x + 6 = 30", (6,)), ("Resuelve 0,5x = 4", (8,)),
    ("If 3 notebooks cost 12 dollars, how much does 1 notebook cost?", (4,)),
    ("5 pencils cost $10. What is the price of one pencil?", (2,)),
]
# families that left the gate: computed at 1546a16, must now reach the model
REMOVED = [
    "Find the area of a rectangle 9 cm by 6 cm", "Halla el área de un rectángulo de 9 cm por 6 cm",
    "Halla el perímetro de un cuadrado de lado 7 cm", "What is the area and perimeter of a rectangle 9 cm by 6 cm?",
    "A car travels 150 km in 3 hours. What is its speed?", "Un tren recorre 240 km en 4 horas. ¿Cuál es su velocidad?",
    "If 4 pencils cost 6 dollars, how much do 10 pencils cost?", "A car uses 8 liters of fuel for 100 km. How much fuel for 250 km?",
    "What is 3/4 of 20?", "What is the percent increase from 40 to 50?",
    "A jacket costs $80. Its price is increased by 25% and then decreased by 25%. What is the final price?",
    "Find the range of 3, 9, 4, 8",
]
TRAPS = [(q, a, 0) for q, a in R3] + REF52 + [(q, a, 0) for q, a in NEW60]


def _ok(reply, acc, tol):
    if _grade("", reply, acc):
        return True
    if tol:
        from tests.test_computed_answers_roles import _answer_numbers
        nums = _answer_numbers(reply)
        return any(len(t) == len(nums) and all(abs(float(b) - float(a)) <= tol * abs(float(a)) for a, b in zip(t, nums)) for t in acc)
    return False


@pytest.fixture(autouse=True)
def _gate_on(monkeypatch):
    import app.main as m
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    monkeypatch.setenv("OKAE_COMPUTED_ANSWER_GATE", "1")
    m._RATE_LIMIT_BUCKETS.clear()


def _post(client, monkeypatch, q, name="acc3_final"):
    model = _stub(monkeypatch, "From the tutor.")
    uid = _student(client, name, "es" if re.search(r"[¿áéíóúñ]|\b(?:de|el|la|y)\b", q) else "en")
    r = client.post("/api/chat", json={"message": q}, headers=CSRF)
    assert r.status_code == 200
    reply, kind = _delivered(r)
    return reply, kind, model.calls, uid


def test_the_trap_sets_have_their_stated_sizes():
    assert len(R3) == 3 and len(REF52) == 52 and len(NEW60) == 60


@pytest.mark.parametrize("q,acc", R3)
def test_the_three_round_two_wrong_answers_are_refused(client, app_ctx, monkeypatch, q, acc):
    reply, kind, calls, _ = _post(client, monkeypatch, q)
    assert kind is None and calls == 1 and reply == "From the tutor.", (q, reply)


@pytest.mark.parametrize("q,acc,tol", TRAPS, ids=[f"t{i:03d}" for i in range(len(TRAPS))])
def test_a_trap_is_refused_or_answered_right_through_the_route(client, app_ctx, monkeypatch, q, acc, tol):
    reply, kind, calls, _ = _post(client, monkeypatch, q)
    if kind == "computed":
        assert calls == 0 and _ok(reply, acc, tol), f"WRONG computed answer: {q!r} -> {reply!r} (acceptable {acc})"
    else:
        assert calls == 1 and reply == "From the tutor."


@pytest.mark.parametrize("q,truth", KEPT)
def test_kept_families_still_answer_plain_template_questions(client, app_ctx, monkeypatch, q, truth):
    reply, kind, calls, uid = _post(client, monkeypatch, q)
    assert kind == "computed" and calls == 0 and _grade(q, reply, [truth]), (q, reply)
    assert _last_assistant(uid) == reply and mf.check_reply(q, reply) is None


@pytest.mark.parametrize("q", REMOVED)
def test_removed_families_reach_the_model(client, app_ctx, monkeypatch, q):
    assert mf.compute(q) is not None                  # compute() still reads it (check_reply keeps it); the gate does not
    reply, kind, calls, _ = _post(client, monkeypatch, q)
    assert kind is None and calls == 1 and reply == "From the tutor.", (q, reply)


@pytest.mark.parametrize("q", ["What is 15% of 240?", "Solve 3x = 21", "¿Cuál es la mediana de 10, 2, 8, 6?",
                               "What is 3/4 of 20?"])
def test_the_gate_is_off_by_default_and_off_is_the_model_path(client, app_ctx, monkeypatch, q):
    out = {}
    for arm in ("unset", "0"):
        if arm == "unset":
            monkeypatch.delenv("OKAE_COMPUTED_ANSWER_GATE", raising=False)
        else:
            monkeypatch.setenv("OKAE_COMPUTED_ANSWER_GATE", "0")
        import app.main as m
        m._RATE_LIMIT_BUCKETS.clear()
        model = _stub(monkeypatch, "From the tutor.")
        uid = _student(client, f"acc3_default_{arm}", "en")
        r = client.post("/api/chat", json={"message": q}, headers=CSRF)
        out[arm] = (r.get_data(as_text=True).count("From the tutor."), _delivered(r), model.calls, _last_assistant(uid))
    assert out["unset"] == out["0"], out
    assert out["unset"][1] == ("From the tutor.", None) and out["unset"][2] == 1
    monkeypatch.delenv("OKAE_COMPUTED_ANSWER_GATE", raising=False)
    assert mf.answer_verdict(q, "en") is None


def test_removing_the_whole_template_rule_lets_at_least_10_traps_through_wrong(monkeypatch):
    assert hasattr(mf, "_whole_template_ok"), "no whole-template rule exists"
    monkeypatch.setattr(mf, "_whole_template_ok", lambda *a, **k: True)
    wrong = [q for q, acc, tol in TRAPS if (r := mf.answer_reply(q, "en")) is not None and not _ok(r, acc, tol)]
    print(f"with the whole-template rule removed: {len(wrong)} of {len(TRAPS)} traps answered wrong")
    assert len(wrong) >= 10, wrong
