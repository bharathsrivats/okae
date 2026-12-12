"""Worksheet blanks like `12 + 15 = ____` are answered by code, and the tutor explains.

Found by the camera walk on Box 2 (2026-11-08): the tutor said "12 + 15 equals 17" on a worksheet (the
sum is 27; the same model had it right in the previous run). A small model slips on plain arithmetic
now and then, and a worksheet helper that is wrong on 12 + 15 is a failure. The quiz code already lets
arithmetic be checked by code (app/services/arith_check.py); the camera path now does the same: plain
number chains followed by `=` and a blank are computed, and the results are given to the tutor as facts."""
import pytest

from app.services import arith_check, vision

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


@pytest.mark.parametrize("text,expected", [
    ("1. Add the fractions: 3/4 + 1/8 = ____", ["3/4 + 1/8 = 7/8"]),
    ("4. Simplify 6/8 = ____", ["6/8 = 3/4"]),
    ("1. 12 + 15 = ____\n2. 20 + 30 = ____", ["12 + 15 = 27", "20 + 30 = 50"]),
    ("12 x 7 = ___", ["12 x 7 = 84"]),
    ("12 × 7 = ___", ["12 × 7 = 84"]),
    ("45 ÷ 9 = ___", ["45 ÷ 9 = 5"]),
    ("7 ÷ 2 = ___", ["7 ÷ 2 = 3.5"]),
    ("10 - 4 = ___", ["10 - 4 = 6"]),
    ("2 + 3 × 4 = ___", ["2 + 3 × 4 = 14"]),
    ("1/2 + 1/3 = ...", ["1/2 + 1/3 = 5/6"]),
    ("1/2 + 1/3 = ?", ["1/2 + 1/3 = 5/6"]),
    ("1/3 + 1/3 = ___", ["1/3 + 1/3 = 2/3"]),
    ("1/2 + 1/2 = ___", ["1/2 + 1/2 = 1"]),
])
def test_blanks_are_computed(text, expected):
    assert arith_check.solve_blanks(text) == expected


@pytest.mark.parametrize("text", [
    "12 + 15 = 27",                      # already answered: the tutor checks it, the guard is for blanks
    "12 + 15 = 17",                      # a wrong written answer is for the tutor to check, not for us to hide
    "x + 3 = ____",                      # an unknown
    "3 + y = ___",
    "15% of 80 = ____",                  # percentages are not computed here
    "5 ÷ 0 = ____",                      # never divide by zero
    "Name: Aanya   Date: 12/05/2026",    # a date is not a sum
    "Page 4 of 12 = ____",
    "",
])
def test_things_that_are_not_plain_blank_sums_are_left_alone(text):
    assert arith_check.solve_blanks(text) == []


def test_at_most_eight_lines():
    text = "\n".join(f"{i} + {i} = ____" for i in range(1, 15))
    assert len(arith_check.solve_blanks(text)) == 8


def _tsv(text, conf=95):
    """One Tesseract line per text line, as on a real worksheet."""
    rows = [HEADER]
    for li, line in enumerate(text.split("\n"), 1):
        for wi, w in enumerate(line.split(), 1):
            rows.append(f"5\t1\t1\t1\t{li}\t{wi}\t0\t0\t10\t10\t{conf}\t{w}")
    return "\n".join(rows) + "\n"


def test_the_results_reach_the_tutor_as_given_facts(monkeypatch, app_ctx):
    seen = {}
    text = "Worksheet 5: Addition Name: Aanya\n12 + 15 = ____\n20 + 30 = ____\nPlease show every single step"
    monkeypatch.setattr(vision, "read_photo", lambda b, lang="eng": vision._parse_tsv(_tsv(text)))
    monkeypatch.setattr("app.services.llm.chat", lambda msgs, **k: seen.update(msgs=msgs) or "Done.")
    vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    user = seen["msgs"][-1]["content"]
    assert "computed by a calculator" in user
    assert "12 + 15 = 27" in user and "20 + 30 = 50" in user


def test_no_calculator_line_when_there_is_nothing_to_compute(monkeypatch, app_ctx):
    seen = {}
    text = "Worksheet 4: Fractions Name: Aanya\nWhich is bigger? Check your work\nand show every step please"
    monkeypatch.setattr(vision, "read_photo", lambda b, lang="eng": vision._parse_tsv(_tsv(text)))
    monkeypatch.setattr("app.services.llm.chat", lambda msgs, **k: seen.update(msgs=msgs) or "Done.")
    vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    assert "calculator" not in seen["msgs"][-1]["content"]


def test_not_used_when_the_reading_was_shaky(monkeypatch, app_ctx):
    """A misread digit would become a confidently wrong 'fact'; below 70 average confidence we do not compute."""
    seen = {}
    text = "Worksheet 5: Addition Name: Aanya\n12 + 15 = ____\n20 + 30 = ____\nPlease show every single step"
    monkeypatch.setattr(vision, "read_photo", lambda b, lang="eng": vision._parse_tsv(_tsv(text, conf=62)))
    monkeypatch.setattr(vision, "photo_is_readable", lambda r: True)
    monkeypatch.setattr("app.services.llm.chat", lambda msgs, **k: seen.update(msgs=msgs) or "Done.")
    vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    assert "calculator" not in seen["msgs"][-1]["content"]


def test_fractions_are_asked_for_in_plain_text(monkeypatch, app_ctx):
    """LaTeX \\frac{3}{4} costs about 25 tokens each; at the 320-token cap it cut answers off."""
    seen = {}
    text = "Worksheet 4: Fractions Name: Aanya\n1. Add the fractions: 3/4 + 1/8 = ____\nShow every step please"
    monkeypatch.setattr(vision, "read_photo", lambda b, lang="eng": vision._parse_tsv(_tsv(text)))
    monkeypatch.setattr("app.services.llm.chat", lambda msgs, **k: seen.update(msgs=msgs) or "Done.")
    vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    ask = seen["msgs"][-1]["content"].split("Text read from my photo")[0]
    assert "3/4" in ask and "latex" in ask.lower()


# ---- the wording the tutor is given, and a cut-off reply -------------------------------------------

def test_whole_number_sums_get_a_short_answer_not_made_up_digit_steps(monkeypatch, app_ctx):
    """On Box 2 the tutor wrote '2 + 5 = 7 ... 2 + 2 = 4 ... so 12 + 15 = 27': right answer, steps that
    contradict it. For whole-number sums it is asked for the answer and one short sentence."""
    seen = {}
    text = "Worksheet 5: Addition Name: Aanya\n12 + 15 = ____\n20 + 30 = ____\nPlease show every single step"
    monkeypatch.setattr(vision, "read_photo", lambda b, lang="eng": vision._parse_tsv(_tsv(text)))
    monkeypatch.setattr("app.services.llm.chat", lambda msgs, **k: seen.update(msgs=msgs) or "Done.")
    vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    note = seen["msgs"][-1]["content"].split("</OCR_TEXT>")[1]
    assert "one short sentence" in note and "digit" in note.lower()
    assert "do not mention the calculator" in note.lower()


def test_fraction_work_keeps_its_steps(monkeypatch, app_ctx):
    seen = {}
    text = "Worksheet 4: Fractions Name: Aanya\n1. Add the fractions: 3/4 + 1/8 = ____\nShow every step please"
    monkeypatch.setattr(vision, "read_photo", lambda b, lang="eng": vision._parse_tsv(_tsv(text)))
    monkeypatch.setattr("app.services.llm.chat", lambda msgs, **k: seen.update(msgs=msgs) or "Done.")
    vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    note = seen["msgs"][-1]["content"].split("</OCR_TEXT>")[1]
    assert "3/4 + 1/8 = 7/8" in note and "digit" not in note.lower()


CUT = ("1. Add: 3/4 + 1/8 = 7/8. That is the answer to the first problem.\n"
       "2. Compare: find a common denominator. The LCM of 3 and 5 is 15.\n"
       "3. **Fraction of Pizza Left:**")
FINISHED = "1. Add: 3/4 + 1/8 = 7/8.\n2. 2/3 is bigger than 3/5, because 10/15 is more than 9/15."


@pytest.mark.parametrize("language,phrase", [("en", "ask me to continue"), ("es", "pídeme que continúe")])
def test_a_cut_off_reply_tells_the_student_how_to_get_the_rest(monkeypatch, app_ctx, language, phrase):
    text = "Worksheet 4: Fractions Name: Aanya\n1. Add the fractions: 3/4 + 1/8 = ____\nShow every step please"
    monkeypatch.setattr(vision, "read_photo", lambda b, lang="eng": vision._parse_tsv(_tsv(text)))
    monkeypatch.setattr(vision, "looks_spanish", lambda t: False)
    monkeypatch.setattr("app.services.llm.chat", lambda msgs, **k: CUT)
    out = vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": language})
    assert phrase in out["reply"].lower()
    assert "7/8" in out["reply"]


def test_a_finished_reply_gets_no_hint(monkeypatch, app_ctx):
    text = "Worksheet 4: Fractions Name: Aanya\n1. Add the fractions: 3/4 + 1/8 = ____\nShow every step please"
    monkeypatch.setattr(vision, "read_photo", lambda b, lang="eng": vision._parse_tsv(_tsv(text)))
    monkeypatch.setattr("app.services.llm.chat", lambda msgs, **k: FINISHED)
    out = vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    assert out["reply"] == FINISHED


def _chat_reporting(reply, eval_count):
    def chat(msgs, stats_sink=None, **k):
        if stats_sink is not None:
            stats_sink["eval_count"] = eval_count
        return reply
    return chat


def test_a_finished_reply_ending_in_bold_is_not_cut_when_the_model_says_it_finished(monkeypatch, app_ctx):
    text = "Worksheet 4: Fractions Name: Aanya\n1. Add the fractions: 3/4 + 1/8 = ____\nShow every step please"
    reply = "First convert 3/4 to 6/8, then add 1/8, and you get **7/8**"          # no full stop
    monkeypatch.setattr(vision, "read_photo", lambda b, lang="eng": vision._parse_tsv(_tsv(text)))
    monkeypatch.setattr("app.services.llm.chat", _chat_reporting(reply, 41))
    out = vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    assert out["reply"] == reply


def test_a_reply_that_hit_the_cap_is_trimmed_and_flagged_even_if_it_looks_finished(monkeypatch, app_ctx):
    text = "Worksheet 4: Fractions Name: Aanya\n1. Add the fractions: 3/4 + 1/8 = ____\nShow every step please"
    reply = "1. Add: 3/4 + 1/8 = 7/8. Done with the first one.\n2. Compare: first find the LCM of 3 and 5 which is 15. Then"
    monkeypatch.setattr(vision, "read_photo", lambda b, lang="eng": vision._parse_tsv(_tsv(text)))
    monkeypatch.setattr("app.services.llm.chat", _chat_reporting(reply, 320))
    out = vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    assert "ask me to continue" in out["reply"].lower() and "Then" not in out["reply"].split("\n\n(")[0][-6:]
