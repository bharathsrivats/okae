"""A calculator fact is only built from numbers the OCR read confidently.

Measured on Box 2 (2026-11-08, Tesseract TSV on the Pi): correctly read numbers on real worksheet photos
score 76 to 97, while misreads and blurred digits score 19 to 38 ("3/5?" at 19.5 and 32, "1/8" at 38).
The camera walk then showed the tutor told to "use exactly" a fact built on a misread ("3/5" read as
"3/51"). A fact computed from a shaky number is now dropped; the rest of the page still gets its facts."""
from app.services import vision

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


def _tsv(lines):
    rows = [HEADER]
    for li, words in enumerate(lines, 1):
        for wi, (w, c) in enumerate(words, 1):
            rows.append(f"5\t1\t1\t1\t{li}\t{wi}\t0\t0\t10\t10\t{c}\t{w}")
    return "\n".join(rows) + "\n"


def _note(monkeypatch, lines):
    seen = {}
    monkeypatch.setattr(vision, "read_photo", lambda b, lang="eng": vision._parse_tsv(_tsv(lines)))
    monkeypatch.setattr(vision, "looks_spanish", lambda t: False)
    monkeypatch.setattr("app.services.llm.chat", lambda msgs, **k: seen.update(msgs=msgs) or "Done.")
    vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    content = seen["msgs"][-1]["content"]
    return content.split("</OCR_TEXT>")[1] if "</OCR_TEXT>" in content else ""


HEAD = [("Worksheet", 96), ("4:", 96), ("Fractions", 96), ("Name:", 95), ("Aanya", 95)]
TAIL = [("Show", 95), ("every", 96), ("step", 95), ("please", 96)]


def test_a_sum_with_a_shaky_number_gets_no_calculator_fact(monkeypatch, app_ctx):
    note = _note(monkeypatch, [HEAD, [("1.", 96), ("Add:", 95), ("3/4", 96), ("+", 90), ("1/8", 38), ("=", 90), ("____", 80)],
                               [("2.", 96), ("6/8", 95), ("=", 90), ("____", 80)], TAIL])
    assert "3/4 + 1/8" not in note, note
    assert "6/8 = 3/4" in note, "the confidently read line still gets its fact"


def test_a_comparison_with_a_shaky_number_gets_no_fact(monkeypatch, app_ctx):
    note = _note(monkeypatch, [HEAD, [("2.", 96), ("Which", 95), ("is", 96), ("greater,", 95), ("2/3", 96), ("or", 92), ("3/5?", 19.5)], TAIL])
    assert "greater of" not in note, note


def test_confident_numbers_still_get_their_facts(monkeypatch, app_ctx):
    note = _note(monkeypatch, [HEAD, [("1.", 96), ("Add:", 95), ("3/4", 96), ("+", 90), ("1/8", 96), ("=", 90), ("____", 80)],
                               [("2.", 96), ("Which", 95), ("is", 96), ("greater,", 95), ("2/3", 96), ("or", 92), ("3/5?", 94)], TAIL])
    assert "3/4 + 1/8 = 7/8" in note and "the greater of 2/3 and 3/5 is 2/3" in note


def test_the_shaky_set_is_numbers_only():
    r = vision._parse_tsv(_tsv([[("Aanya", 20), ("3/5?", 19.5), ("1/8", 96), ("7.", 40)]]))
    assert r.shaky_numbers == frozenset({"3/5", "7"})
