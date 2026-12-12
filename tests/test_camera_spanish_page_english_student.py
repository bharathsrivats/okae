"""An English-profile student photographs a Spanish worksheet (Spanish homework, a cousin's page).

Found by the camera walk on Box 2 (2026-11-08), right after `tesseract-ocr-spa` was installed: the
Spanish-page guard compared the data it had *chosen for the student* (English only) and not the data the
box *has*, so a bilingual box still told the student "this tutor cannot read Spanish from photos yet".
Now: a page that looks Spanish is read again with the Spanish model when it is installed; the fixed
"please type it" reply remains only for a box that really lacks the data."""
import pytest

from app.services import vision

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"

GARBLED = [[("Hoja", 95), ("de", 96), ("trabajo", 95), ("4:", 91), ("Fracciones", 96)],
           [("1.", 95), ("Suma", 96), ("las", 96), ("fracciones:", 95), ("3/4", 93), ("+", 90), ("1/8", 94)],
           [("2.", 95), ("gcudl", 90), ("es", 96), ("mayor,", 95), ("2/30", 93), ("3/Sf", 90)]]
CLEAN = [[("Hoja", 95), ("de", 96), ("trabajo", 95), ("4:", 91), ("Fracciones", 96)],
         [("1.", 95), ("Suma", 96), ("las", 96), ("fracciones:", 95), ("3/4", 93), ("+", 90), ("1/8", 94)],
         [("2.", 95), ("¿Cuál", 90), ("es", 96), ("mayor,", 95), ("2/3", 93), ("o", 90), ("3/5?", 91)]]
ENGLISH = [[("Worksheet", 95), ("4:", 91), ("Fractions", 96), ("Name:", 95), ("Aanya", 94)],
           [("1.", 95), ("Add", 96), ("the", 96), ("fractions:", 95), ("3/4", 93), ("+", 90), ("1/8", 94)],
           [("2.", 95), ("Which", 90), ("is", 96), ("greater,", 95), ("2/3", 93), ("or", 90), ("3/5?", 91)]]


def _tsv(lines):
    rows = [HEADER]
    for li, words in enumerate(lines, 1):
        for wi, (w, c) in enumerate(words, 1):
            rows.append(f"5\t1\t1\t1\t{li}\t{wi}\t0\t0\t10\t10\t{c}\t{w}")
    return "\n".join(rows) + "\n"


def _stub(monkeypatch, by_lang, spa_installed=True):
    seen = {"langs": [], "chat": 0}
    monkeypatch.setattr(vision, "_installed_langs",
                        lambda: {"eng", "osd", "spa"} if spa_installed else {"eng", "osd"})

    def read(b, lang="eng"):
        seen["langs"].append(lang)
        return vision._parse_tsv(_tsv(by_lang.get(lang, by_lang["eng"])))
    monkeypatch.setattr(vision, "read_photo", read)

    def chat(msgs, **k):
        seen["chat"] += 1; seen["msgs"] = msgs
        return "Vamos con la primera: 3/4 + 1/8 = 7/8."
    monkeypatch.setattr("app.services.llm.chat", chat)
    return seen


def test_a_spanish_page_is_reread_with_the_spanish_model_for_an_english_student(monkeypatch, app_ctx):
    seen = _stub(monkeypatch, {"eng": GARBLED, "spa+eng": CLEAN})
    out = vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    assert seen["langs"] == ["eng", "spa+eng"], seen["langs"]
    assert out["reply"] != vision._SPANISH_PAGE_REPLY and seen["chat"] == 1
    user = seen["msgs"][-1]["content"]
    assert "¿Cuál" in user and "gcudl" not in user, "the tutor must be given the clean reading"


def test_without_the_spanish_data_the_fixed_reply_is_still_used(monkeypatch, app_ctx):
    seen = _stub(monkeypatch, {"eng": GARBLED}, spa_installed=False)
    out = vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    assert out["reply"] == vision._SPANISH_PAGE_REPLY and seen["chat"] == 0 and seen["langs"] == ["eng"]


def test_an_english_page_is_read_once(monkeypatch, app_ctx):
    seen = _stub(monkeypatch, {"eng": ENGLISH})
    vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    assert seen["langs"] == ["eng"] and seen["chat"] == 1


def test_a_spanish_student_is_not_read_twice(monkeypatch, app_ctx):
    seen = _stub(monkeypatch, {"spa+eng": CLEAN, "eng": GARBLED})
    vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "es"})
    assert seen["langs"] == ["spa+eng"] and seen["chat"] == 1


def test_if_the_second_reading_is_not_usable_the_student_is_asked_to_type(monkeypatch, app_ctx):
    """A re-read that still comes out as noise must not reach the model."""
    noise = [[("x", 20), ("y", 15)]]
    seen = _stub(monkeypatch, {"eng": GARBLED, "spa+eng": noise})
    out = vision.read_homework_text(b"jpeg", student={"id": None, "name": "T", "language": "en"})
    assert seen["chat"] == 0 and out["model"] == "tesseract"
