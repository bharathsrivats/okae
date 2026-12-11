"""A photo is read only as far as the OCR is confident, and the tutor is told what it could not read.

Found by the camera walk on Box 2 (2026-11-08):
  * a photo of a blank wall passed the "readable" gate (the noise came out as 2,055 characters of short
    word-like fragments) and the tutor then described an invented homework about "a mixture of two liquids";
  * a Spanish worksheet read with the English model gave "2/30 y 3/Sf" and the tutor invented "Sf = 20".
Tesseract reports a confidence per word. On the Pi, real pages average 84-92 with 82-96% of words above
70; the blank wall averaged 20 with none above 70. So: gate on confidence, and mark doubtful words."""
import shutil
from pathlib import Path

import pytest

from app.services import vision

FIX = Path(__file__).parent / "fixtures"

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


def _tsv(lines):
    """lines: list of lists of (word, conf)."""
    rows = [HEADER]
    for li, words in enumerate(lines, 1):
        for wi, (w, c) in enumerate(words, 1):
            rows.append(f"5\t1\t1\t1\t{li}\t{wi}\t0\t0\t10\t10\t{c}\t{w}")
    return "\n".join(rows) + "\n"


GOOD = [[("Worksheet", 96), ("4:", 91), ("Fractions", 96)],
        [("1.", 95), ("Add", 96), ("the", 96), ("fractions:", 95), ("3/4", 93), ("+", 90), ("1/8", 94), ("=", 89)],
        [("2.", 95), ("Which", 96), ("is", 96), ("bigger", 95), ("2/30", 77), ("3/Sf", 67)]]


def test_parse_reads_text_and_confidence():
    r = vision._parse_tsv(_tsv(GOOD))
    assert r.text.splitlines()[0] == "Worksheet 4: Fractions"
    assert "1. Add the fractions: 3/4 + 1/8 =" in r.text
    assert "2/30" in r.text and "[unclear]" not in r.text, "the plain text keeps every word, unmarked"
    assert r.n_words == 17 and r.mean_conf > 85 and r.frac_good > 0.8


def test_texture_is_not_a_page():
    noise = [[("ese", 21), ("a", 18), ("ci", 22), ("ae", 15), ("Sears", 30), ("ei", 12), ("ae", 20),
              ("aeeaues", 19), ("tee", 25), ("ace", 22), ("ber", 17), ("pata", 26)] for _ in range(12)]
    r = vision._parse_tsv(_tsv(noise))
    assert vision.ocr_is_readable(r.text), "these fragments pass the old spelling rule: that was the bug"
    assert not vision.photo_is_readable(r)


def test_a_real_page_is_readable():
    assert vision.photo_is_readable(vision._parse_tsv(_tsv(GOOD)))


def test_a_maths_only_sheet_with_high_confidence_is_readable():
    r = vision._parse_tsv(_tsv([[("12", 96), ("x", 90), ("7", 95), ("=", 92), ("___", 40)],
                                [("45", 96), ("/", 90), ("9", 95), ("=", 92), ("___", 40)]]))
    assert vision.photo_is_readable(r)


def test_empty_is_not_readable():
    assert not vision.photo_is_readable(vision._parse_tsv(HEADER + "\n"))
    assert not vision.photo_is_readable(None)


def test_noise_gets_the_honest_reply_and_the_model_is_never_called(monkeypatch):
    noise = [[("ese", 21), ("a", 18), ("ci", 22), ("ae", 15), ("Sears", 30), ("ei", 12), ("ae", 20),
              ("aeeaues", 19), ("tee", 25), ("ace", 22)] for _ in range(8)]
    called = []
    monkeypatch.setattr(vision, "read_photo", lambda b, lang="eng": vision._parse_tsv(_tsv(noise)))
    monkeypatch.setattr("app.services.llm.chat", lambda *a, **k: called.append(1) or "x")
    out = vision.read_homework_text(b"jpeg")
    assert out["reply"] == vision._NO_TEXT_REPLY and not called


def test_system_prompt_is_untouched_by_the_camera_rule(monkeypatch, app_ctx):
    """The benchmarked system prompt must stay byte-identical: the rule lives in the user message."""
    seen = {}
    monkeypatch.setattr(vision, "read_photo", lambda b, lang="eng": vision._parse_tsv(_tsv(GOOD)))
    monkeypatch.setattr("app.services.llm.chat", lambda msgs, **k: seen.update(msgs=msgs) or "ok")
    vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    assert "[unclear]" not in seen["msgs"][0]["content"]


def test_if_the_confidence_output_cannot_be_read_it_falls_back_to_plain_ocr(monkeypatch):
    monkeypatch.setattr(vision, "_run_tsv", lambda b, lang: None)
    monkeypatch.setattr(vision, "ocr_image", lambda b, lang="eng": "Worksheet 4: Fractions\n1. Add the fractions: 3/4 + 1/8 = ?")
    r = vision.read_photo(b"x")
    assert r.text.startswith("Worksheet 4") and r.mean_conf is None
    assert vision.photo_is_readable(r), "no confidence data: the spelling rule decides, as before"


needs_tess = pytest.mark.skipif(shutil.which("tesseract") is None, reason="needs tesseract")


@needs_tess
def test_real_blank_wall_photo_is_not_a_page():
    r = vision.read_photo((FIX / "blank_wall.jpg").read_bytes())
    assert r is not None and not vision.photo_is_readable(r), (r.mean_conf, r.frac_good, r.n_words)


@needs_tess
@pytest.mark.parametrize("name", ["worksheet_en_photo.jpg", "worksheet_es_photo.jpg", "worksheet_injection.jpg"])
def test_real_worksheet_photos_are_pages(name):
    r = vision.read_photo((FIX / name).read_bytes())
    assert r is not None and vision.photo_is_readable(r), (name, r.mean_conf, r.frac_good, r.n_words)
    assert r.mean_conf >= 75


# ---- what the tutor is given and what it may do with it -----------------------------------------

SPANISH_PAGE = [[("Hoja", 95), ("de", 96), ("trabajo", 95), ("4:", 91), ("Fracciones", 96)],
                [("1.", 95), ("Suma", 96), ("las", 96), ("fracciones:", 95), ("3/4", 93), ("+", 90), ("1/8", 94)],
                [("2.", 95), ("¿Cuál", 90), ("es", 96), ("mayor,", 95), ("2/3", 93), ("o", 90), ("3/5?", 91)]]
SPANISH_GARBLED = [[("Hoja", 95), ("de", 96), ("trabajo", 95), ("4:", 91), ("Fracciones", 96)],
                   [("1.", 95), ("Suma", 96), ("Las", 74), ("fracciones:", 95), ("3/4", 93), ("+", 90), ("1/8", 94)],
                   [("2.", 95), ("gcudl", 46), ("es", 96), ("mayor,", 95), ("2/30", 77), ("3/Sf", 67)]]


def _stub(monkeypatch, lines, spa=False, reply="That is 7/8."):
    seen = {"calls": 0}
    monkeypatch.setattr(vision, "_installed_langs", lambda: {"eng", "osd", "spa"} if spa else {"eng", "osd"})
    monkeypatch.setattr(vision, "read_photo", lambda b, lang="eng": seen.update(lang=lang) or vision._parse_tsv(_tsv(lines)))
    def chat(msgs, **k):
        seen["calls"] += 1; seen["msgs"] = msgs
        return reply
    monkeypatch.setattr("app.services.llm.chat", chat)
    return seen


def test_the_tutor_gets_plain_text_with_no_markers(monkeypatch, app_ctx):
    seen = _stub(monkeypatch, GOOD)
    vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    user = seen["msgs"][-1]["content"]
    assert "[unclear]" not in user and "do not guess" not in user.lower()
    assert "2/30" in user, "the tutor sees the text as read; the marking idea made it invent numbers"


@pytest.mark.parametrize("language", ["es", "en"])
def test_a_spanish_page_without_spanish_data_is_not_tutored_from_garbled_text(monkeypatch, app_ctx, language):
    seen = _stub(monkeypatch, SPANISH_GARBLED, spa=False)
    out = vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": language})
    assert seen["calls"] == 0, "the model must not be asked to explain text the OCR got wrong"
    assert out["reply"] == vision._SPANISH_PAGE_REPLY and out["model"] == "tesseract"
    assert "español" in out["reply"] and "Spanish" in out["reply"], "Spanish first, and English for the teacher"


def test_a_spanish_page_with_spanish_data_goes_to_the_tutor(monkeypatch, app_ctx):
    seen = _stub(monkeypatch, SPANISH_PAGE, spa=True)
    out = vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "es"})
    assert seen["lang"] == "spa+eng" and seen["calls"] == 1 and out["reply"] == "That is 7/8."


def test_an_english_page_is_never_mistaken_for_spanish(monkeypatch, app_ctx):
    seen = _stub(monkeypatch, GOOD, spa=False)
    vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "es"})
    assert seen["calls"] == 1


@pytest.mark.parametrize("text,expected", [
    ("Hoja de trabajo 4: Fracciones Nombre: Sofia\n1. Suma Las fracciones: 3/4 + 1/8", True),
    ("2. gcudl es mayor, 2/30 3/Sf\n3. Una pizza tiene 8 porciones. Maria come 3.", True),
    ("Worksheet 4: Fractions Name: Aanya\n1. Add the fractions: 3/4 + 1/8", False),
    ("1. Which is bigger, 2/3 or 3/5? 4. Simplify 6/8", False),
    ("Check your work. Show every step. Pizza has 8 slices.", False),
    ("", False)])
def test_spanish_page_detection(text, expected):
    assert vision.looks_spanish(text) is expected


def test_a_long_worksheet_is_asked_for_in_two_problems_at_a_time(monkeypatch, app_ctx):
    seen = _stub(monkeypatch, GOOD)
    vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    ask = seen["msgs"][-1]["content"].split("Text read from my photo")[0]
    assert "first two" in ask.lower() and "rest" in ask.lower()


def test_a_reply_cut_off_at_the_token_cap_ends_on_a_finished_sentence(monkeypatch, app_ctx):
    cut = ("1. Add: 3/4 + 1/8 = 7/8. That is the answer to the first problem.\n"
           "2. Compare: 2/3 is bigger than 3/5, because 10/15 is more than 9/15.\n"
           "3. **Fraction of Pizza Left:**")
    _stub(monkeypatch, GOOD, reply=cut)
    out = vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    assert "Left:**" not in out["reply"]
    body = out["reply"].split("\n\n(This is the first part")[0]
    assert body.rstrip().endswith(("because 10/15 is more than 9/15.", "…"))
    assert "7/8" in out["reply"]


@needs_tess
def test_real_spanish_photo_is_recognised_as_spanish_from_real_ocr():
    r = vision.read_photo((FIX / "worksheet_es_photo.jpg").read_bytes(), lang="eng")
    assert vision.looks_spanish(r.text), r.text


@needs_tess
@pytest.mark.parametrize("name", ["worksheet_en_photo.jpg", "worksheet_injection.jpg"])
def test_real_english_photos_are_not_spanish(name):
    assert not vision.looks_spanish(vision.read_photo((FIX / name).read_bytes()).text)
