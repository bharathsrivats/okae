"""'Which is greater, 2/3 or 3/5?' on a photographed worksheet is answered by code.

Found by the camera walk on Box 2 (2026-11-08): the tutor told a Spanish-profile student that 3/5 is
greater than 2/3 ("2/3 tiene un numerador de 6"). 2/3 is the greater (10/15 against 9/15). A fluent wrong
answer on a core fractions exercise is the failure the calculator exists to prevent, and a 2B model does
not hedge when told to, so the comparison is computed and handed over as a fact, like the blank sums."""
import pytest

from app.services import arith_check, vision

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


@pytest.mark.parametrize("text,expected", [
    ("2. Which is greater, 2/3 or 3/5?", ["the greater of 2/3 and 3/5 is 2/3 (2/3 = 10/15, 3/5 = 9/15)"]),
    ("2. ¿Cuál es mayor, 2/3 o 3/5?  ____", ["the greater of 2/3 and 3/5 is 2/3 (2/3 = 10/15, 3/5 = 9/15)"]),
    ("Which is smaller: 3/4 or 5/6?", ["the smaller of 3/4 and 5/6 is 3/4 (3/4 = 9/12, 5/6 = 10/12)"]),
    ("¿Cuál es menor, 0.5 o 0.45?", ["the smaller of 0.5 and 0.45 is 0.45"]),
    ("Which is bigger, 7 or 12?", ["the greater of 7 and 12 is 12"]),
    ("Which is larger, 1/2 or 2/4?", ["1/2 and 2/4 are equal"]),
    ("Which is greater, 0.75 or 3/4?", ["0.75 and 3/4 are equal"]),
    # Tesseract on Box 2 (spa+eng, 2026-11-08) read the Spanish "o" as a zero: the comparison never
    # fired and the tutor told an English-profile student that 3/5 is greater. Exact lines from the Pi:
    ("2. ¿Cuál es mayor, 2/3 0 3/5? ____", ["the greater of 2/3 and 3/5 is 2/3 (2/3 = 10/15, 3/5 = 9/15)"]),
    ("2. gCudl es mayor, 2/3 0 3/5?) ____", ["the greater of 2/3 and 3/5 is 2/3 (2/3 = 10/15, 3/5 = 9/15)"]),
])
def test_comparisons_are_computed(text, expected):
    assert arith_check.solve_compare(text) == expected


@pytest.mark.parametrize("text", [
    "Which is greater, 2/3 or 3/5 or 4/7?",       # three-way: not handled, left to the tutor
    "¿Cuál es mayor, 2/3 0 3/5 0 4/7?",           # three-way with the misread "o"
    "Which is greater, x or 3/5?",                # an unknown
    "Which is greater, 2/0 or 3/5?",              # zero denominator
    "Is 2/3 greater than 3/5?",                   # a yes/no, not a choice
    "Name: Aanya  Date: 12/05/2026 greater or less",
    "",
])
def test_things_that_are_not_a_plain_two_way_choice_are_left_alone(text):
    assert arith_check.solve_compare(text) == []


def _tsv(text, conf=95):
    rows = [HEADER]
    for li, line in enumerate(text.split("\n"), 1):
        for wi, w in enumerate(line.split(), 1):
            rows.append(f"5\t1\t1\t1\t{li}\t{wi}\t0\t0\t10\t10\t{conf}\t{w}")
    return "\n".join(rows) + "\n"


def test_the_result_reaches_the_tutor_as_a_given_fact_and_not_as_a_sum_hint(monkeypatch, app_ctx):
    seen = {}
    text = "Worksheet 4: Fractions Name: Aanya\n2. Which is greater, 2/3 or 3/5?\nShow every step please"
    monkeypatch.setattr(vision, "read_photo", lambda b, lang="eng": vision._parse_tsv(_tsv(text)))
    monkeypatch.setattr("app.services.llm.chat", lambda msgs, **k: seen.update(msgs=msgs) or "Done.")
    vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    note = seen["msgs"][-1]["content"].split("</OCR_TEXT>")[1]
    assert "computed by a calculator" in note
    assert "the greater of 2/3 and 3/5 is 2/3" in note
    assert "digit" not in note.lower(), "a comparison is not a whole-number sum"


def test_a_decimal_comparison_does_not_trigger_the_whole_number_sum_hint(monkeypatch, app_ctx):
    seen = {}
    text = "Worksheet 4: Decimals Name: Aanya\n2. Which is smaller, 0.5 or 0.45?\nShow every step please"
    monkeypatch.setattr(vision, "read_photo", lambda b, lang="eng": vision._parse_tsv(_tsv(text)))
    monkeypatch.setattr("app.services.llm.chat", lambda msgs, **k: seen.update(msgs=msgs) or "Done.")
    vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    note = seen["msgs"][-1]["content"].split("</OCR_TEXT>")[1]
    assert "the smaller of 0.5 and 0.45 is 0.45" in note and "digit" not in note.lower()


def test_not_used_when_the_reading_was_shaky(monkeypatch, app_ctx):
    seen = {}
    text = "Worksheet 4: Fractions Name: Aanya\n2. Which is greater, 2/3 or 3/5?\nShow every step please"
    monkeypatch.setattr(vision, "read_photo", lambda b, lang="eng": vision._parse_tsv(_tsv(text, conf=62)))
    monkeypatch.setattr(vision, "photo_is_readable", lambda r: True)
    monkeypatch.setattr("app.services.llm.chat", lambda msgs, **k: seen.update(msgs=msgs) or "Done.")
    vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    assert "calculator" not in seen["msgs"][-1]["content"]
