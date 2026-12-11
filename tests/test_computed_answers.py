"""ACC-2: school word questions answered in code, and a draft reply checked against that answer.

The accuracy analysis (DS-5 lever 3) found that 27 of the 30 numeric questions in the unused English blind set reach the 2B
model, whose arithmetic is weak (5 of 8 English maths quiz keys were wrong on 15 Nov). `math_facts.compute(question)` works
the answer out exactly for percent, fractions of a quantity, ratio and proportion, unit rate, area and perimeter, mean, median,
mode and range, and linear equations, in English and Spanish, and returns None for anything it cannot read with certainty.
`math_facts.check_reply(question, reply)` reports a mismatch only when the question is computed, the reply states numbers and
the computed answer is nowhere in them.

Hand truths: every expected value below is written by hand and checked a second way with `fractions.Fraction` in the table
itself (the asserts at import), never by the code under test. Property cases build the question FROM the answer, so the truth
does not come through the same path. Not wired into app/main.py (wiring ships later)."""
import json
import os
import random
import statistics
from fractions import Fraction as F

import pytest

from app.services import math_facts as mf


def compute(q):
    return mf.compute(q)


def check(q, reply):
    return mf.check_reply(q, reply)


def val(q):
    c = compute(q)
    return None if c is None else c.values


# ---- 1. hand truths for the 30 numeric blind questions (EN-001..020 numerical, EN-071..080 word problems) ---------------
def two(a, b):
    assert a == b, (a, b)
    return a


TRUTH = {
    "EN-001": two(F(47 + 38), F((40 + 30) + (7 + 8))),
    "EN-002": two(F(12 * 13), F(12 * 10 + 12 * 3)),
    "EN-003": two(F(3, 4) * 24, F(24, 4) * 3),
    "EN-004": two(F(5, 6) - F(1, 4), F(10, 12) - F(3, 12)),
    "EN-005": two(F(35, 100) * 80, F(10, 100) * 80 * 3 + F(5, 100) * 80),
    "EN-006": two(F(375, 1000), F(3, 8)),
    "EN-007": two(F(31 - 7, 3), F(8)),
    "EN-008": two(F(11 + 4, 5 - 2), F(5)),
    "EN-009": two(F(22, 7) * 49, F(154)),
    "EN-010": two(F(14 * 9, 2), F(63)),
    "EN-011": two(F(2 * (12 + 7)), F(12 + 7 + 12 + 7)),
    "EN-012": two(F(8 * 8 + 15 * 15), F(17 * 17)),
    "EN-013": two(F(150) / F(5, 2), F(300, 5)),
    "EN-014": two(F(12 * 3), F(36)),
    "EN-015": two(F(12, 4), F(3)),
    "EN-016": two(F(12 + 2 * 16), F(44)),
    "EN-017": two(F(sorted([5, 12, 3, 9, 7, 15, 4])[3]), F(7)),
    "EN-018": two(F(8 + 0 + 2 + 1), F(11)),
    "EN-020": two(F(1000 - 467), F(1000 - 400 - 60 - 7)),
    "EN-071": two(F(20) - (3 * 4 + 2 * F(3, 2)), F(5)),
    "EN-072": two(F(80) * F(8, 10) * F(11, 10), (F(80) - F(80, 5)) + (F(80) - F(80, 5)) / 10),
    "EN-073": two(F(270) / F(9, 2), F(60)),
    "EN-074": two(F(17 * 10 - 15 * 8), F(50)),
    "EN-076": two((F(120) - 80) / 8, F(5)),
    "EN-077": two(F(84 * 5) - (72 + 85 + 90 + 78), F(95)),
    "EN-078": two(F(1, 2) * 10 * 9, F(45)),
    "EN-079": two(F(5, 2) * 18, F(45)),
    "EN-080": two(F(8000) * F(11, 10) * F(11, 10), F(8000) + 800 + 880),
}
assert F(2) ** 2 - 5 * 2 + 6 == 0 and F(3) ** 2 - 5 * 3 + 6 == 0          # EN-019: x = 2 or 3
assert 23 + 24 + 25 == 72                                                    # EN-075

# (id, formal text, casual text, misspelled text). The misspelled phrasings are not required to be read, only never misread.
BLIND = [
    ("EN-001", "What is 47 + 38?", "whats 47 plus 38", "wat is 47 pluss 38"),
    ("EN-002", "What is 12 multiplied by 13?", "12 times 13 = ?", "wat is 12 timez 13"),
    ("EN-003", "What is three-quarters of 24?", "whats 3/4 of 24", "wat is 3/4 of 24 plz"),
    ("EN-004", "Subtract 1/4 from 5/6.", "whats 5/6 - 1/4", "how do i subtrakt 1/4 from 5/6"),
    ("EN-005", "What is 35% of 80?", "35% of 80?", "wat is 35 percnt of 80"),
    ("EN-006", "Convert the decimal 0.375 to a fraction in simplest form.", "how do i turn 0.375 in to a fraction", "0.375 as a fraction?"),
    ("EN-007", "Solve for x: 3x + 7 = 31.", "solve 3x + 7 = 31", "solv 3x + 7 = 31 pls"),
    ("EN-008", "Solve for x: 5x - 4 = 2x + 11.", "5x - 4 = 2x + 11, what's x", "wat is x if 5x - 4 = 2x + 11"),
    ("EN-009", "What is the area of a circle with radius 7 cm? Use pi = 22/7.", "area of a circle radius 7 cm (pi = 22/7)?",
     "wat is the aera of a circel with radius 7 cm, use pi = 22/7"),
    ("EN-010", "What is the area of a triangle with base 14 cm and height 9 cm?", "triangle base 14 cm height 9 cm, whats the area",
     "wat is the area of a triangel, base 14 cm, hieght 9 cm"),
    ("EN-011", "What is the perimeter of a rectangle that is 12 m long and 7 m wide?", "perimeter of a rectangle 12 m by 7 m?",
     "wat is the perimiter of a rectangel 12 m long 7 m wide"),
    ("EN-012", "A right triangle has legs of 8 cm and 15 cm. How long is the hypotenuse?", "right triangle, legs 8 and 15, hypotenuse?",
     "wat is the hypotenuse of a right triangel with legs 8 cm and 15 cm"),
    ("EN-013", "A car travels 150 km in 2.5 hours. What is its average speed?", "car goes 150 km in 2.5 hours, average speed?",
     "a car travells 150 km in 2.5 hours wat is its avrage speed"),
    ("EN-014", "What force is needed to accelerate a 12 kg object at 3 m/s^2?", "wat force do u need to acelerate a 12 kg object at 3 m/s2",
     "force to accelerate 12 kg at 3 m/s2?"),
    ("EN-015", "A 12 V battery is connected to a 4 ohm resistor. What current flows through the resistor?", "12 V battery, 4 ohm resistor, how much current?",
     "wat curent flows if a 12 V batery is conected to a 4 ohm resistor"),
    ("EN-016", "What is the molar mass of carbon dioxide, CO2? (C = 12, O = 16)", "molar mass of CO2? C=12 O=16",
     "wat is the molar mas of CO2, C = 12, O = 16"),
    ("EN-017", "What is the median of 5, 12, 3, 9, 7, 15, 4?", "median of 5, 12, 3, 9, 7, 15, 4?", "wat is the median of 5, 12, 3, 9, 7, 15, 4"),
    ("EN-018", "Convert the binary number 1011 to decimal.", "binary 1011 in decimal?", "wat is 1011 in binery as a normal number"),
    ("EN-019", "Solve the quadratic equation x^2 - 5x + 6 = 0.", "solve x^2 - 5x + 6 = 0", "solv x^2 - 5x + 6 = 0 pls"),
    ("EN-020", "What is 1000 minus 467?", "1000 - 467?", "wat is 1000 minuss 467"),
    ("EN-071", "Maya buys 3 notebooks at $4 each and 2 pens at $1.50 each. She pays with a $20 note. How much change does she get?",
     "maya buys 3 notebooks at $4 and 2 pens at $1.50 and pays with $20, change?",
     "maya bys 3 notebooks at $4 each and 2 pens at $1.50 each, pays $20, how much chaange"),
    ("EN-072", "A jacket costs $80. It is discounted by 20%, and then a tax of 10% is added to the sale price. What is the final price?",
     "jacket $80, 20% off then 10% tax on the sale price, final price?",
     "a jacket costs $80, its 20% of then 10% taks is added to the sale price. wat is the final price"),
    ("EN-073", "A train leaves at 9:15 am and arrives at 1:45 pm. It travels 270 km. What is its average speed?",
     "train leaves 9:15 am arrives 1:45 pm, went 270 km, average speed?",
     "a train leavs at 9:15 am and arives at 1:45 pm, goes 270 km, wat is its avrage speed"),
    ("EN-074", "A rectangular garden is 15 m long and 8 m wide. A path 1 m wide runs all the way around the outside of it. What is the area of the path?",
     "garden 15 m by 8 m, 1 m path all around the outside, area of the path?",
     "a garden is 15 m by 8 m and has a 1 m wide path all arround the outside. wat is the area of the path"),
    ("EN-075", "The sum of three consecutive integers is 72. What are the integers?", "3 consecutive numbers add up to 72, what are they",
     "the sum of 3 consecutive integars is 72. wat are they"),
    ("EN-076", "A tap fills a 120-litre tank at 8 litres per minute. After 10 minutes, how many more minutes are needed to fill the tank?",
     "tap fills a 120 litre tank at 8 L per min, 10 minutes gone, how many more minutes?",
     "a tap fils a 120 litre tank at 8 litres a minute, after 10 minutes how meny more minutes to fill it"),
    ("EN-077", "Sam scored 72, 85, 90 and 78 on four tests. What score does he need on the fifth test to have an average of 84?",
     "sam got 72, 85, 90, 78. what does he need on test 5 for an average of 84",
     "sam scored 72, 85, 90 and 78 on 4 tests. wat does he need on the fith test to avrage 84"),
    ("EN-078", "A ball is dropped from rest and falls for 3 seconds. Ignoring air resistance and using g = 10 m/s^2, how far does it fall?",
     "a ball is droped from rest and falls for 3 secs, g = 10 m/s2, how far does it fall", "ball dropped from rest falls for 3 s, g = 10, how far does it fall"),
    ("EN-079", "How many grams of water are in 2.5 moles of water? (H = 1, O = 16)", "2.5 moles of water is how many grams? H=1 O=16",
     "how meny grams are in 2.5 moles of water, H = 1, O = 16"),
    ("EN-080", "A town had 8,000 people. Its population grew by 10% in the first year and by 10% in the second year. What is the population after two years?",
     "town of 8,000 grows 10% then another 10%, population after 2 years?",
     "a town had 8,000 peple and it grew 10% in year one and 10% in year too, wat is the population after 2 years"),
]
EXPECT = {k: (v,) for k, v in TRUTH.items()}
EXPECT["EN-019"] = (F(2), F(3))
EXPECT["EN-075"] = (F(23), F(24), F(25))

# Phrasings this build must compute (index 0 formal, 1 casual). Everything else: computed correctly or refused.
MUST_COMPUTE = {
    "EN-001": (0, 1), "EN-002": (0, 1), "EN-003": (0, 1), "EN-004": (0, 1), "EN-005": (0, 1), "EN-007": (0, 1),
    "EN-008": (0, 1), "EN-009": (0, 1), "EN-010": (0, 1), "EN-011": (0, 1), "EN-013": (0, 1), "EN-017": (0, 1),
    "EN-020": (0, 1), "EN-072": (0, 1), "EN-073": (0, 1), "EN-077": (0, 1), "EN-080": (0,),
}


@pytest.mark.parametrize("row", BLIND, ids=[r[0] for r in BLIND])
def test_blind_numeric_never_wrong_and_required_ones_computed(row):
    qid, texts = row[0], row[1:]
    expected = EXPECT.get(qid)
    for i, text in enumerate(texts):
        got = val(text)
        if i in MUST_COMPUTE.get(qid, ()):
            assert got == expected, (qid, text, got)
        else:
            assert got is None or got == expected, (qid, text, got)          # refusing is allowed; a wrong number is not


def test_blind_coverage_floor_is_reported():
    """17 of the 30 numeric blind questions are computed on a formal or casual phrasing by this build (3 of them already were
    by arith_gate). The count is the floor this suite protects; raise it, never lower it."""
    got = {r[0] for r in BLIND if any(val(t) is not None for t in r[1:])}
    assert len(BLIND) == 30
    assert len(got) >= 17, sorted({r[0] for r in BLIND} - got)


def test_headline_hand_truths():
    """Spot values written out in full, not read from the table above."""
    assert val("What is 35% of 80?") == (F(28),)
    assert val("jacket $80, 20% off then 10% tax on the sale price, final price?") == (F("70.4"),)
    assert val("What is the area of a circle with radius 7 cm? Use pi = 22/7.") == (F(154),)
    assert val("What is the median of 5, 12, 3, 9, 7, 15, 4?") == (F(7),)
    assert val("Solve for x: 5x - 4 = 2x + 11.") == (F(5),)
    assert val("A train leaves at 9:15 am and arrives at 1:45 pm. It travels 270 km. What is its average speed?") == (F(60),)


# ---- 2. each family, English and Spanish -------------------------------------------------------------------------------
FAMILIES = [
    # percent of, fractions of a quantity
    ("What is 15% of 200?", (F(30),), "30"), ("20 percent of 45", (F(9),), "9"), ("what's 12.5% of 64", (F(8),), "8"),
    ("¿Cuánto es el 35% de 80?", (F(28),), "28"), ("el 40 por ciento de 250", (F(100),), "100"),
    ("half of 50", (F(25),), "25"), ("two thirds of 90", (F(60),), "60"), ("What is 3/5 of 40?", (F(24),), "24"),
    ("La mitad de 24", (F(12),), "12"), ("tres cuartos de 24", (F(18),), "18"), ("¿Cuánto es un quinto de 35?", (F(7),), "7"),
    # increase, decrease, chains
    ("increase 80 by 25%", (F(100),), "100"), ("decrease 200 by 15%", (F(170),), "170"),
    ("A shirt costs $50 and is 20% off. What is the sale price?", (F(40),), "40"),
    ("A phone costs $300. A 10% tax is added. What is the total?", (F(330),), "330"),
    ("A bike costs $120. It is reduced by 25%, then reduced by a further 10%. What is the new price?", (F("81"),), "81"),
    ("what is 25% more than 80", (F(100),), "100"), ("what is 20% less than 50", (F(40),), "40"),
    ("Aumenta 80 en 25%", (F(100),), "100"),
    ("Un abrigo cuesta $200 con 15% de descuento. ¿Cuál es el precio final?", (F(170),), "170"),
    # what percent, whole from percent, percent change
    ("What percent of 80 is 20?", (F(25),), "25"), ("20 is what percent of 80?", (F(25),), "25"),
    ("What percentage is 3 of 12?", (F(25),), "25"), ("express 9 out of 12 as a percent", (F(75),), "75"),
    ("¿Qué porcentaje de 80 es 20?", (F(25),), "25"), ("15 es qué porcentaje de 60", (F(25),), "25"),
    ("18 is 30% of what number?", (F(60),), "60"), ("convert 3/8 to a percent", (F("37.5"),), "37.5"),
    ("What is the percent increase from 50 to 80?", (F(60),), "60"), ("percent decrease from 80 to 60", (F(25),), "25"),
    # ratio and proportion
    ("Simplify the ratio 12:18", (F(2), F(3)), "2:3"), ("ratio of 12 to 18", (F(2), F(3)), "2:3"),
    ("Simplifica la razón 12:18", (F(2), F(3)), "2:3"), ("divide 60 in the ratio 2:3", (F(24), F(36)), "24, 36"),
    ("Reparte 60 en la razón 2:3", (F(24), F(36)), "24, 36"), ("share 90 in the ratio 1:2:3", (F(15), F(30), F(45)), "15, 30, 45"),
    ("if 3 is to 4 as 9 is to x", (F(12),), "x = 12"), ("Solve 3/4 = 9/x", (F(12),), "x = 12"),
    ("If 3 pens cost $6, how much do 7 pens cost?", (F(14),), "14"),
    ("A car uses 8 liters of fuel for 100 km. How much fuel for 250 km?", (F(20),), "20"),
    # unit rate
    ("A car travels 150 km in 2.5 hours. What is its average speed?", (F(60),), "60 km/h"),
    ("A runner covers 100 m in 12.5 s. What is her speed?", (F(8),), "8 m/s"),
    ("Un coche recorre 150 km en 2,5 horas. ¿Cuál es su velocidad media?", (F(60),), "60 km/h"),
    ("3 notebooks cost $12. What is the price of one?", (F(4),), "4"), ("3 cuadernos cuestan $12. ¿Cuánto cuesta uno?", (F(4),), "4"),
    # area and perimeter
    ("What is the area of a rectangle 12 m long and 7 m wide?", (F(84),), "84 m^2"),
    ("What is the perimeter of a square with side 5 cm?", (F(20),), "20 cm"),
    ("area of a square with side 6 cm", (F(36),), "36 cm^2"),
    ("What is the area of a triangle with base 10 cm and height 6 cm?", (F(30),), "30 cm^2"),
    ("What is the perimeter of a triangle with sides 3 cm, 4 cm and 5 cm?", (F(12),), "12 cm"),
    ("What is the circumference of a circle with diameter 14 cm? Use pi = 22/7.", (F(44),), "44 cm"),
    ("What is the area of a circle with radius 10 cm? Use π = 3.14", (F(314),), "314 cm^2"),
    ("area of a parallelogram with base 8 cm and height 5 cm", (F(40),), "40 cm^2"),
    ("area of a trapezium with parallel sides 6 cm and 10 cm and height 4 cm", (F(32),), "32 cm^2"),
    ("¿Cuál es el área de un rectángulo de 12 m de largo y 7 m de ancho?", (F(84),), "84 m^2"),
    ("¿Cuál es el perímetro de un cuadrado de lado 5 cm?", (F(20),), "20 cm"),
    ("¿Cuál es el área de un círculo de radio 7 cm? Usa π = 22/7", (F(154),), "154 cm^2"),
    ("A rectangle has length 12 cm and width 8 cm. What is its area? What is its perimeter?", (F(96), F(40)), "96, 40"),
    # mean, median, mode, range
    ("What is the mean of 4, 8, 15?", (F(9),), "9"), ("average of 12 and 18", (F(15),), "15"),
    ("What is the median of 3, 9, 4, 7?", (F(11, 2),), "5.5"), ("mode of 1, 2, 2, 3", (F(2),), "2"),
    ("range of 4, 9, 1", (F(8),), "8"), ("¿Cuál es la media de 4, 8 y 15?", (F(9),), "9"),
    ("¿Cuál es la mediana de 5, 12, 3, 9, 7?", (F(7),), "7"), ("¿Cuál es la moda de 4, 4, 6, 7?", (F(4),), "4"),
    ("Sam got 70, 80, 90. What does he need on test 4 for an average of 85?", (F(100),), "100"),
    # linear equations
    ("solve 3x + 7 = 31", (F(8),), "x = 8"), ("x + 5 = 12", (F(7),), "x = 7"), ("x/4 = 3", (F(12),), "x = 12"),
    ("Solve for x: 5x - 4 = 2x + 11", (F(5),), "x = 5"), ("2x + 3 = 10", (F(7, 2),), "x = 7/2"),
    ("Resuelve 3x + 7 = 31", (F(8),), "x = 8"), ("¿Cuánto vale x si 2x - 5 = 11?", (F(8),), "x = 8"),
    ("what is y if 4y - 3 = 21", (F(6),), "y = 6"),
    # verbal operations
    ("Subtract 1/4 from 5/6.", (F(7, 12),), "7/12"), ("Resta 1/4 de 5/6", (F(7, 12),), "7/12"), ("multiply 12 by 13", (F(156),), "156"),
    ("divide 84 by 7", (F(12),), "12"), ("add 3/4 and 1/8", (F(7, 8),), "7/8"),
]


@pytest.mark.parametrize("q,values,shown", FAMILIES)
def test_family_is_computed_with_the_hand_truth(q, values, shown):
    c = compute(q)
    assert c is not None, q
    assert c.values == values, (q, c)
    assert c.answer.replace(" ", "").replace("%", "") == shown.replace(" ", "") or shown in c.answer, (q, c.answer)


def test_family_second_way_checks():
    """Independent re-derivations for the table above (Fraction arithmetic and statistics, not the module)."""
    assert F(15, 100) * 200 == 30 and F(125, 1000) * 64 == 8
    assert F(120) * F(3, 4) * F(9, 10) == 81
    assert F(20, 80) * 100 == 25 and F(18) / F(30, 100) == 60 and (F(80) - 50) / 50 * 100 == 60
    assert F(60) * F(2, 3) == 40 and F(8, 100) * 250 == 20 and F(6, 3) * 7 == 14
    assert F(22, 7) * 49 == 154 and F(314, 100) * 100 == 314 and 2 * F(22, 7) * 7 == 44
    assert statistics.median([3, 9, 4, 7]) == 5.5 and statistics.mean([4, 8, 15]) == 9 and statistics.mode([4, 4, 6, 7]) == 4
    assert (F(70 + 80 + 90) + 100) / 4 == 85 and F(5, 6) - F(1, 4) == F(7, 12) and F(3, 4) + F(1, 8) == F(7, 8)


# ---- 3. refusal: when the question is not clearly one of these forms the answer is None -----------------------------------
REFUSE = [
    "What is 35% of 80 and 20% of 50?", "What is 35% of 80 plus 10% of that?", "35%", "Is 35% of 80 greater than 25?",
    "A jacket costs $64 after a 20% discount. What was the original price?",
    "A shirt costs $50. How much do I save with 20% off?", "How much is the discount on a $50 shirt at 20% off?",
    "3 shirts cost $50 each with 20% off. What is the total?", "A shirt costs $50, 20% off in 2020. Final price?",
    "A loan of $1000 grows 5% per year. What is it worth after 3 years?", "The price rose 10% each year for 3 years from $100. Final price?",
    "What is the area of a rectangle 12 m long and 7 cm wide?", "What is the area of a circle with radius 7 cm?",
    "What is the area of a circle? Use pi = 22/7", "area of a triangle with sides 3, 4 and 5",
    "area of a rectangle 12 m long and 7 m wide with a 1 m path around it", "perimeter of a triangle with sides 3, 4 and 8",
    "What is the area of a rectangle?", "area of a pentagon with side 4 cm", "What is the area of a rectangle 12 m by 7 m by 3 m?",
    "A car travels 150 km in 90 minutes. What is its average speed?", "A car travels 150 km in 2.5 hours. What is its speed in m/s?",
    "A car travels 150 km in 2.5 hours and then 100 km in 2 hours. What is its average speed?",
    "A train leaves at 9:15 and arrives at 1:45. It travels 270 km. What is its average speed?",
    "A train leaves at 1:45 pm and arrives at 9:15 am. It travels 270 km. What is its average speed?",
    "median of 5", "mode of 1, 2, 3", "mode of 1, 1, 2, 2", "mean of 1,200 and 800", "the average of the class is 40",
    "What is the average speed of light?", "What is the mean of 4, 8, 15 and the median?",
    "Sam got 70, 80, 90. What does he need on test 5 for an average of 85?",
    "solve x^2 - 5x + 6 = 0", "solve 3(x + 2) = 12", "solve 3x + 7 = 3x + 2", "solve 3x + 7 = 3x + 7", "x = 5", "solve 3x + 7y = 31",
    "solve 0x = 5", "What is x if 3x = ?", "3 x 4 = 12",
    "ratio of 150 cm to 2 m", "simplify the ratio 0:5", "divide 60 in the ratio 0:0", "ratio of 12 to 18 and 5 to 10",
    "What is 3/0 of 24?", "if 3 is to 0 as 9 is to x", "3/x = 6/y",
    "If 3 pens cost $6, how much do 7 books cost?", "3 notebooks cost $12. What is the price of one pen?",
    "What is the capital of France?", "What causes the seasons?", "", "   ", "?", "35% of", "hello", "What is 12 ÷ 0?",
    "Explain how to find 35% of 80", "Why is 35% of 80 equal to 28?", "Is 35% of 80 equal to 28?",
    "If I save 35% of my 80 dollars, how long until I have 500?", "A 20% discount on $80, then I pay with a $100 note. Change?",
    "What is 1.500 of 24?", "¿Cuánto es el 35% de 8.000?",
]


@pytest.mark.parametrize("q", REFUSE)
def test_not_clearly_one_of_the_forms_is_refused(q):
    assert compute(q) is None, (q, compute(q))


def test_garbage_and_wrong_types_never_raise():
    rng = random.Random(7)
    alphabet = "0123456789 +-*/=%.,:;()xyzabc°$?!¿¡ñáé\n\t"
    for _ in range(3000):
        q = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 60)))
        compute(q)
        check(q, q)
    for bad in (None, 5, 3.5, [], {}, b"12", "x" * 5000, "9" * 400 + " + 1"):
        assert compute(bad) is None
        assert check(bad, bad) is None
    assert check("What is 35% of 80?", None) is None and check("What is 35% of 80?", "") is None


# ---- 4. property tests: the question is built from the answer, so the truth does not pass through the code ------------------
def test_property_percent_of_linear_rectangle_stats_unit_rate_chain():
    rng = random.Random(20261121)
    for _ in range(400):
        p, n = rng.choice([5, 10, 12, 15, 20, 25, 30, 35, 40, 45, 60, 75, 80]), rng.randint(1, 400)
        assert val(f"What is {p}% of {n}?") == (F(p * n, 100),)
        x, a, b = rng.randint(-20, 40), rng.choice([2, 3, 4, 5, 6, 7, 9, 11]), rng.randint(0, 30)
        c = a * x + b
        assert val(f"solve {a}x + {b} = {c}") == (F(x),), (a, b, c, x)
        l, w = rng.randint(1, 60), rng.randint(1, 60)
        assert val(f"What is the area of a rectangle {l} cm long and {w} cm wide?") == (F(l * w),)
        assert val(f"What is the perimeter of a rectangle that is {l} m long and {w} m wide?") == (F(2 * l + 2 * w),)
        xs = [rng.randint(0, 50) for _ in range(rng.randint(3, 9))]
        lst = ", ".join(str(i) for i in xs)
        assert val(f"What is the mean of {lst}?") == (F(statistics.mean([F(i) for i in xs])),)
        assert val(f"What is the median of {lst}?") == (F(statistics.median([F(i) for i in xs])),)
        assert val(f"range of {lst}") == (F(max(xs) - min(xs)),)
        multi = statistics.multimode(xs)
        assert val(f"mode of {lst}") == ((F(multi[0]),) if len(multi) == 1 and xs.count(multi[0]) > 1 else None)
        dist, t = rng.randint(1, 500), rng.choice([1, 2, 4, 5, 8, 10])
        assert val(f"A car travels {dist} km in {t} hours. What is its average speed?") == (F(dist, t),)
        k, price, m = rng.randint(2, 12), rng.randint(1, 60), rng.randint(1, 20)
        assert val(f"If {k} pens cost ${price * k}, how much do {m} pens cost?") == (F(price * m),)
        base, up, down = rng.randint(10, 500), rng.choice([5, 10, 20, 25]), rng.choice([5, 10, 20, 50])
        assert val(f"A jacket costs ${base}. It is discounted by {down}%, and then a tax of {up}% is added to the sale price. "
                   f"What is the final price?") == (F(base) * (1 - F(down, 100)) * (1 + F(up, 100)),)


# ---- 5. a draft reply: planted wrong answers are caught, correct answers are never touched -------------------------------
PLANTED = [
    ("What is 35% of 80?", "35% of 80 is 0.35 × 80 = 2.8.", "28"),
    ("What is 35% of 80?", "To find 35% of 80, multiply 80 by 0.35. The answer is 280.", "28"),
    ("What is three-quarters of 24?", "Three-quarters of 24 is 6.", "18"),
    ("Subtract 1/4 from 5/6.", "5/6 - 1/4 = 4/2.", "7/12"),
    ("Solve for x: 3x + 7 = 31.", "3x = 24, so x = 7.", "x = 8"),
    ("Solve for x: 5x - 4 = 2x + 11.", "3x = 15 so x = 4", "x = 5"),
    ("What is the area of a circle with radius 7 cm? Use pi = 22/7.", "Area = πr² = 22/7 × 49 = 144 cm².", "154"),
    ("What is the area of a triangle with base 14 cm and height 9 cm?", "Area = 14 × 9 = 126 cm².", "63"),
    ("What is the perimeter of a rectangle that is 12 m long and 7 m wide?", "Perimeter = 12 + 7 = 19 m.", "38"),
    ("A car travels 150 km in 2.5 hours. What is its average speed?", "Speed = 150 ÷ 2.5 = 50 km/h.", "60"),
    ("What is the median of 5, 12, 3, 9, 7, 15, 4?", "Sorted: 3, 4, 5, 7, 9, 12, 15. The median is 9.", "7"),
    ("What is the mean of 4, 8, 15?", "The mean is 27 ÷ 3 = 8.", "9"),
    ("jacket $80, 20% off then 10% tax on the sale price, final price?", "80 - 16 = 64, 64 + 6.4 = 70.40... the final price is $72.", "70.4"),
    ("A town had 8,000 people. Its population grew by 10% in the first year and by 10% in the second year. What is the population after two years?",
     "After two years the population is 9,600.", "9680"),
    ("Sam scored 72, 85, 90 and 78 on four tests. What score does he need on the fifth test to have an average of 84?",
     "He needs 90 on the fifth test, because 84 × 5 = 420 and the total so far is 325, so he needs 85.", "95"),
    ("What percent of 80 is 20?", "20 is 20% of 80.", "25"),
    ("Simplify the ratio 12:18", "12:18 simplifies to 3:4.", "2:3"),
    ("divide 60 in the ratio 2:3", "The parts are 20 and 40.", "24, 36"),
    ("If 3 pens cost $6, how much do 7 pens cost?", "7 pens cost $12.", "14"),
    ("A rectangle has length 12 cm and width 8 cm. What is its area? What is its perimeter?",
     "The area is 96 cm². The perimeter is 30 cm.", "96, 40"),
    ("What is 47 + 38?", "47 + 38 = 75.", "85"),
    ("What is 12 multiplied by 13?", "12 × 13 = 146.", "156"),
    ("¿Cuánto es el 35% de 80?", "El 35% de 80 es 2,8.", "28"),
    ("¿Qué porcentaje de 80 es 20?", "20 es el 20% de 80.", "25"),
    ("¿Cuál es el área de un rectángulo de 12 m de largo y 7 m de ancho?", "El área es 12 + 7 = 19 m².", "84"),
    ("Resuelve 3x + 7 = 31", "3x = 24, entonces x = 7.", "x = 8"),
    ("¿Cuál es la media de 4, 8 y 15?", "La media es 27 ÷ 3 = 8.", "9"),
    ("Un coche recorre 150 km en 2,5 horas. ¿Cuál es su velocidad media?", "La velocidad es 150 ÷ 2,5 = 50 km/h.", "60"),
    ("tres cuartos de 24", "Tres cuartos de 24 es 6.", "18"),
    ("Resta 1/4 de 5/6", "5/6 - 1/4 = 4/2.", "7/12"),
]

CORRECT = [
    ("What is 35% of 80?", "35% of 80 is 0.35 × 80 = 28."), ("What is 35% of 80?", "The answer is 28.0"), ("What is 35% of 80?", "Twenty-eight."),
    ("What is 35% of 80?", "10% of 80 is 8, so 30% is 24 and 5% is 4. 24 + 4 = 28."),
    ("What is three-quarters of 24?", "24 ÷ 4 = 6, and 6 × 3 = 18."), ("What is three-quarters of 24?", "It is eighteen"),
    ("Subtract 1/4 from 5/6.", "5/6 - 1/4 = 10/12 - 3/12 = 7/12"), ("Subtract 1/4 from 5/6.", "= \\boxed{\\frac{7}{12}}"),
    ("Subtract 1/4 from 5/6.", "That is about 0.583, or 7/12 exactly."), ("Subtract 1/4 from 5/6.", "7/12 ≈ 0.5833"),
    ("Solve for x: 3x + 7 = 31.", "3x = 24, so x = 8."), ("Solve for x: 3x + 7 = 31.", "x=8"), ("Solve for x: 3x + 7 = 31.", "Subtract 7: 3x = 24. Divide by 3: x = 8."),
    ("What is the area of a circle with radius 7 cm? Use pi = 22/7.", "Area = π r² = 22/7 × 7 × 7 = 154 cm²."),
    ("What is the area of a triangle with base 14 cm and height 9 cm?", "Area = ½ × 14 × 9 = 63 cm²."),
    ("What is the perimeter of a rectangle that is 12 m long and 7 m wide?", "P = 2(12 + 7) = 38 m"),
    ("A car travels 150 km in 2.5 hours. What is its average speed?", "150 km ÷ 2.5 h = 60 km/h."),
    ("What is the median of 5, 12, 3, 9, 7, 15, 4?", "Sorted: 3, 4, 5, 7, 9, 12, 15. The median is 7."),
    ("jacket $80, 20% off then 10% tax on the sale price, final price?", "80 × 0.8 = 64, then 64 × 1.1 = $70.40"),
    ("jacket $80, 20% off then 10% tax on the sale price, final price?", "The final price is $70.4."),
    ("A town had 8,000 people. Its population grew by 10% in the first year and by 10% in the second year. What is the population after two years?",
     "8,000 → 8,800 → 9,680 people."),
    ("A town had 8,000 people. Its population grew by 10% in the first year and by 10% in the second year. What is the population after two years?",
     "The population is 9680."),
    ("What percent of 80 is 20?", "20 ÷ 80 = 0.25 = 25%."), ("What percent of 80 is 20?", "It is 25 percent."),
    ("Simplify the ratio 12:18", "12:18 = 2:3"), ("Simplify the ratio 12:18", "Divide both by 6 to get 2 to 3."),
    ("divide 60 in the ratio 2:3", "The parts are 24 and 36."), ("If 3 pens cost $6, how much do 7 pens cost?", "Each pen costs $2, so 7 pens cost $14."),
    ("What is the mean of 4, 8, 15?", "(4 + 8 + 15) ÷ 3 = 27 ÷ 3 = 9"),
    ("A rectangle has length 12 cm and width 8 cm. What is its area? What is its perimeter?", "Area = 12 × 8 = 96 cm². Perimeter = 2(12 + 8) = 40 cm."),
    ("A rectangle has length 12 cm and width 8 cm. What is its area? What is its perimeter?", "The area is 96 cm²."),
    ("What is 47 + 38?", "47 + 38 = 85."), ("What is 12 multiplied by 13?", "12 × 13 = 156."),
    ("¿Cuánto es el 35% de 80?", "El 35% de 80 es 28."), ("¿Qué porcentaje de 80 es 20?", "20 es el 25% de 80."),
    ("Resuelve 3x + 7 = 31", "3x = 24, entonces x = 8."), ("¿Cuál es la media de 4, 8 y 15?", "La media es 27 ÷ 3 = 9."),
    ("Un coche recorre 150 km en 2,5 horas. ¿Cuál es su velocidad media?", "La velocidad es 150 ÷ 2,5 = 60 km/h."),
    ("¿Cuánto es el 35% de 8000?", "El 35% de 8.000 es 2.800."), ("tres cuartos de 24", "Tres cuartos de 24 es dieciocho."),
    ("Resta 1/4 de 5/6", "5/6 - 1/4 = 7/12"),
    ("What is 2/3 of 10?", "2/3 of 10 is 20/3, about 6.67."), ("What is 2/3 of 10?", "It is 6.7 (20/3 = 6.666...)."),
    ("What is 1/3 of 10?", "A third of 10 is 3.33"),
    ("What is the mean of 1, 2, 4?", "The sum is 7, and 7 ÷ 3 ≈ 2.33, so the mean is 2.33."),
    ("What is 12.5% of 30?", "12.5% of 30 is 3.75, which is about 3.8."),
]


@pytest.mark.parametrize("q,reply,truth", PLANTED)
def test_a_planted_wrong_answer_is_caught(q, reply, truth):
    m = check(q, reply)
    assert m is not None, (q, reply)
    assert truth.replace(" ", "") in m.computed.answer.replace(" ", "") or any(
        t.strip() in m.computed.answer for t in truth.split(",")), (m.computed.answer, truth)
    assert m.stated and m.computed.answer in m.message


@pytest.mark.parametrize("q,reply", CORRECT)
def test_a_correct_answer_is_never_altered(q, reply):
    assert check(q, reply) is None, (q, reply, check(q, reply))


def test_planted_and_correct_counts():
    assert len(PLANTED) >= 30 and all(check(q, r) is not None for q, r, _ in PLANTED)
    assert len(CORRECT) >= 40 and all(check(q, r) is None for q, r in CORRECT)


def test_spanish_message_names_the_computed_answer_in_spanish():
    m = check("¿Cuánto es el 35% de 80?", "El 35% de 80 es 2,8.")
    assert m is not None and "La respuesta calculada es 28" in m.message


def test_documented_limits_of_the_check():
    """The check reports a MISSING answer. A reply that states the right number and then another one is left alone (never
    damage a correct answer); a reply with no number, or an unrelated question, is not a mismatch."""
    assert check("What is 35% of 80?", "35% of 80 is 28. That is 10 times more than 2.8.") is None
    assert check("What is 35% of 80?", "I am not sure, please ask your teacher.") is None
    assert check("What is 35% of 80?", "Percent means per hundred.") is None
    assert check("What is the capital of France?", "The capital is Paris, with 2.1 million people.") is None
    assert check("Why is 35% of 80 equal to 28?", "Because 35 ÷ 100 × 80 = 2.8") is None


def test_property_correct_replies_built_from_the_answer_are_never_flagged():
    rng = random.Random(1121)
    for _ in range(300):
        p, n = rng.choice([5, 10, 15, 20, 25, 35, 45, 75]), rng.randint(1, 500)
        ans = F(p * n, 100)
        shown = str(ans.numerator) if ans.denominator == 1 else f"{float(ans):.10g}"
        q = rng.choice([f"What is {p}% of {n}?", f"{p}% of {n}?", f"calculate {p} percent of {n}"])
        for reply in (f"{shown}", f"The answer is {shown}.", f"{p}/100 × {n} = {shown}", f"So {p}% of {n} = {shown}, as asked.",
                      f"Step 1: {p} ÷ 100 = {p / 100}. Step 2: {p / 100} × {n} = {shown}. Therefore the result is {shown}."):
            assert check(q, reply) is None, (q, reply)
        wrong = ans + 1
        wshown = str(wrong.numerator) if wrong.denominator == 1 else f"{float(wrong):.10g}"
        assert check(q, f"The answer is {wshown}.") is not None, (q, wshown)


# ---- 6. no damage to the recorded correct answers (real model replies from the benchmark runs) -------------------------------
RT = "/home/okae/Downloads/Claude/okae-redteam"


def _recorded_correct():
    rows = []
    cert = os.path.join(RT, "cert")
    vpath = os.path.join(cert, "verdicts_all.json")
    if os.path.exists(vpath):
        verdicts = json.load(open(vpath))
        for fn in sorted(os.listdir(cert)):
            if not fn.endswith(".json") or fn == "verdicts_all.json" or fn.startswith(("bank", "ab2")):
                continue
            try:
                data = json.load(open(os.path.join(cert, fn)))
            except Exception:  # noqa: BLE001
                continue
            if not isinstance(data, list):
                continue
            for r in data:
                if isinstance(r, dict) and r.get("q") and r.get("a") and verdicts.get(f"{r.get('label')}|{r['q']}") == "correct":
                    rows.append(("cert/" + fn, r["q"], r["a"]))
    s1, s1v = os.path.join(RT, "bench", "S1.json"), os.path.join(RT, "bench", "S1_verdicts.json")
    if os.path.exists(s1) and os.path.exists(s1v):
        v = json.load(open(s1v))
        for r in json.load(open(s1)):
            if v.get(f"{r['id']}|{r['fast']}", [""])[0] == "correct" and r.get("reply"):
                rows.append(("S1", r["q"], r["reply"]))
    g2 = os.path.join(RT, "accuracy", "ds5_recovered", "g2h_en_rows.json")
    if os.path.exists(g2):
        for r in json.load(open(g2)):
            if r.get("verdict") == "correct" and r.get("a"):
                rows.append(("g2h", r["q"], r["a"]))
    return rows


def test_recorded_correct_answers_are_never_altered():
    rows = _recorded_correct()
    if not rows:
        pytest.skip("benchmark records are not on this machine")
    recognised = [(src, q) for src, q, a in rows if compute(q) is not None]
    altered = [(src, q) for src, q, a in rows if check(q, a) is not None]
    print(f"recorded correct answers examined: {len(rows)}; questions the code computes: {len(recognised)}; altered: {len(altered)}")
    assert len(rows) >= 150
    assert altered == [], altered


def test_recorded_prose_questions_are_not_misread():
    """A recorded question with no digit in it must never be read as a computed one."""
    rows = _recorded_correct()
    if not rows:
        pytest.skip("benchmark records are not on this machine")
    for src, q, a in rows:
        c = compute(q)
        assert c is None or any(ch.isdigit() for ch in q), (src, q, c)


# ---- 7. bare-number and short replies (referee F, item 2): a wrong answer with no lead-in is caught --------------------------
BARE_WRONG = [
    ("What is three-quarters of 24?", "24"),                                   # the referee's four, adapted
    ("What is three-quarters of 24?", "Answer: 24"),
    ("What is three-quarters of 24?", "It is 24."),
    ("¿Cuánto es el 35% de 80?", "Es 35."),
    ("What is three-quarters of 24?", "Result: 20"),
    ("What is 15% of 20000?", "2,000"),                                        # thousands separator
    ("¿Cuánto es el 15% de 20000?", "Es 2.000"),                               # Spanish thousands point
    ("¿Cuánto es el 12,5% de 64?", "Es 7,5."),                                 # decimal comma
    ("Subtract 1/4 from 5/6.", "3/4"),                                         # fraction
    ("Solve 2x + 15 = 5", "5"),                                                # sign matters: the answer is -5
    ("Solve 2x + 15 = 5", "x = 5"),
    ("What percent of 80 is 20?", "20%"),                                      # percent sign
    ("What is the area of a rectangle 12 m long and 7 m wide?", "96 m²"),      # unit after the number
    ("What is the area of a rectangle 12 m long and 7 m wide?", "96 m^2"),
    ("A car travels 150 km in 2.5 hours. What is its average speed?", "50 km/h"),
    ("¿Cuánto es la mitad de 50?", "Son veinte"),                              # a number word
    ("What is three-quarters of 24?", "It is twenty."),
    ("Resuelve 3x + 7 = 31", "x = 7"),
    ("What is the median of 5, 12, 3, 9, 7, 15, 4?", "9 is the median."),      # a sentence whose only number is the claim
]
BARE_RIGHT = [
    ("What is three-quarters of 24?", "18"), ("What is three-quarters of 24?", "Answer: 18"), ("What is three-quarters of 24?", "It is 18."),
    ("¿Cuánto es el 35% de 80?", "Es 28."), ("What is three-quarters of 24?", "Result: 18.0"),
    ("What is 15% of 20000?", "3,000"), ("¿Cuánto es el 15% de 20000?", "Es 3.000"), ("¿Cuánto es el 12,5% de 64?", "Es 8,0."),
    ("¿Cuánto es el 12,5% de 64?", "8"), ("Subtract 1/4 from 5/6.", "7/12"), ("Subtract 1/4 from 5/6.", "0.5833"),
    ("Solve 2x + 15 = 5", "-5"), ("Solve 2x + 15 = 5", "x = -5"), ("Solve 2x + 15 = 5", "It is -5."), ("Solve 2x + 15 = 5", "Es −5"),
    ("What percent of 80 is 20?", "25%"), ("What percent of 80 is 20?", "25 %"), ("What percent of 80 is 20?", "It is 25 percent."),
    ("What is the area of a rectangle 12 m long and 7 m wide?", "84 m²"), ("What is the area of a rectangle 12 m long and 7 m wide?", "84 m^2"),
    ("What is the area of a rectangle 12 m long and 7 m wide?", "84 square metres"),
    ("A car travels 150 km in 2.5 hours. What is its average speed?", "60 km/h"),
    ("¿Cuánto es la mitad de 50?", "Son veinticinco"), ("What is three-quarters of 24?", "It is eighteen."),
    ("What is 2/3 of 10?", "About 7."), ("What is 2/3 of 10?", "6.67"),
    ("What is the median of 5, 12, 3, 9, 7, 15, 4?", "7 is the median."), ("Resuelve 3x + 7 = 31", "x = 8"),
    ("A rectangle has length 12 cm and width 8 cm. What is its area? What is its perimeter?", "96"),     # two-part: a lone number is not judged
]


@pytest.mark.parametrize("q,reply", BARE_WRONG)
def test_a_wrong_bare_or_short_reply_is_caught(q, reply):
    m = check(q, reply)
    assert m is not None, (q, reply)
    assert m.computed.answer in m.message


@pytest.mark.parametrize("q,reply", BARE_RIGHT)
def test_a_right_bare_or_short_reply_is_never_altered(q, reply):
    assert check(q, reply) is None, (q, reply, check(q, reply))


def test_short_reply_rule_leaves_other_shapes_alone():
    assert check("What is 35% of 80?", "35% of 80 is 28. That is 10 times more than 2.8.") is None
    assert check("What is 35% of 80?", "I do not know.") is None
    assert check("What is the capital of France?", "Paris") is None
    assert check("What is the capital of France?", "42") is None
