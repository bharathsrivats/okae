"""The camera path with files a phone and a Mac really produce, not images drawn in code.

tests/fixtures holds artifacts made by the OS: a worksheet page photographed at an angle with uneven
light and noise (JPEG, English and Spanish), and a genuine HEIC (the iPhone's native format, produced
by macOS `sips`). Three things found on Box 2 (2026-11-08):
  * a raw HEIC upload got the generic "doesn't look like a JPEG/PNG/WEBP photo" and no way forward;
  * a Spanish worksheet was read with the English model only, which corrupted the maths itself
    ("¿Cuál es mayor, 2/3 o 3/5?" came out "gcudl es mayor, 2/30 3/Sf");
  * the one real-OCR test used an image drawn in code, so none of the above could show."""
import io
import shutil
from pathlib import Path

import pytest

from app.services import vision

FIX = Path(__file__).parent / "fixtures"
CSRF = {"X-CSRF-Token": "tok_cam"}


def _login(client, name="cam_student", lang="en"):
    from app.models.database import get_db
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) VALUES (?, 'x', 'student', datetime('now'))", (name,))
    db.execute("UPDATE users SET language = ? WHERE name = ?", (lang, name))
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_cam")
    return uid


def _upload(client, data: bytes, name: str):
    return client.post("/api/vision/grade", data={"image": (io.BytesIO(data), name)},
                       headers=CSRF, content_type="multipart/form-data")


def test_the_fixtures_are_what_they_claim():
    assert (FIX / "worksheet_en.heic").read_bytes()[4:12] == b"ftypheic"
    assert (FIX / "worksheet_en_photo.jpg").read_bytes()[:3] == b"\xff\xd8\xff"
    assert (FIX / "worksheet_es_photo.jpg").read_bytes()[:3] == b"\xff\xd8\xff"


def test_a_real_heic_is_recognised_and_told_what_to_do(client, app_ctx):
    _login(client)
    r = _upload(client, (FIX / "worksheet_en.heic").read_bytes(), "IMG_0001.HEIC")
    assert r.status_code == 400
    msg = r.get_json()["error"]
    assert "HEIC" in msg and "JPEG" in msg, msg
    assert "doesn't look like" not in msg


def test_a_spanish_student_gets_the_heic_message_in_spanish(client, app_ctx):
    _login(client, "cam_student_es", "es")
    r = _upload(client, (FIX / "worksheet_en.heic").read_bytes(), "IMG_0002.HEIC")
    msg = r.get_json()["error"]
    assert r.status_code == 400 and "HEIC" in msg and "JPEG" in msg and "foto" in msg.lower(), msg


@pytest.mark.parametrize("junk", [b"not an image at all", b"\x00" * 64, b"%PDF-1.4 hello", b"ftyp" + b"\x00" * 40])
def test_other_non_images_still_get_the_generic_refusal(client, app_ctx, junk):
    _login(client)
    r = _upload(client, junk, "x.bin")
    assert r.status_code == 400 and "HEIC" not in r.get_json()["error"]


def test_a_real_photo_passes_the_type_check(client, app_ctx, monkeypatch):
    monkeypatch.setattr(vision, "grade_homework", lambda raw, **k: {"reply": "ok", "model": "t"})
    _login(client)
    r = _upload(client, (FIX / "worksheet_en_photo.jpg").read_bytes(), "photo.jpg")
    assert r.status_code == 200, r.get_data()


# ---- OCR language ------------------------------------------------------------------------------

def test_spanish_student_reads_with_spanish_data_when_installed(monkeypatch):
    monkeypatch.setattr(vision, "_installed_langs", lambda: {"eng", "osd", "spa"})
    assert vision.ocr_language("es") == "spa+eng"
    assert vision.ocr_language("Spanish") == "spa+eng"
    assert vision.ocr_language("es-GT") == "spa+eng"


def test_it_falls_back_to_english_when_spanish_data_is_missing(monkeypatch):
    monkeypatch.setattr(vision, "_installed_langs", lambda: {"eng", "osd"})
    assert vision.ocr_language("es") == "eng"


@pytest.mark.parametrize("lang", ["en", "English", None, "", "hi", "fr"])
def test_everyone_else_keeps_the_english_model(monkeypatch, lang):
    monkeypatch.setattr(vision, "_installed_langs", lambda: {"eng", "osd", "spa"})
    assert vision.ocr_language(lang) == "eng"


def test_the_homework_reader_asks_for_the_students_language(monkeypatch):
    seen = {}
    monkeypatch.setattr(vision, "_installed_langs", lambda: {"eng", "osd", "spa"})
    monkeypatch.setattr(vision, "ocr_image", lambda b, lang="eng": seen.update(lang=lang) or "")
    vision.read_homework_text(b"x", student={"id": None, "name": "S", "language": "es"})
    assert seen["lang"] == "spa+eng"
    vision.read_homework_text(b"x", student={"id": None, "name": "S", "language": "en"})
    assert seen["lang"] == "eng"


# ---- the real OCR, on real artifacts (skipped where tesseract is not installed) ---------------

needs_tess = pytest.mark.skipif(shutil.which("tesseract") is None, reason="needs tesseract")


@needs_tess
def test_real_phone_style_photo_is_read():
    text = vision.ocr_image((FIX / "worksheet_en_photo.jpg").read_bytes())
    assert "Fractions" in text and "3/4" in text and vision.ocr_is_readable(text), text


@needs_tess
def test_real_spanish_photo_keeps_the_maths_when_spanish_data_is_present():
    if "spa" not in vision._installed_langs():
        pytest.skip("needs tesseract-ocr-spa")
    text = vision.ocr_image((FIX / "worksheet_es_photo.jpg").read_bytes(), lang="spa+eng")
    assert "2/3" in text and "3/5" in text and "Cuál" in text, text


@pytest.mark.parametrize("tag,iso", [("es-GT", "es"), ("es_419", "es"), ("ES-gt", "es"), ("pt-AO", "pt"),
                                     ("hi-IN", "hi"), ("en-ZA", "en"), ("xx-YY", None), ("spa", None), ("", None)])
def test_regional_language_tags_reduce_to_their_language(tag, iso):
    from app.services.panic import _normalize_lang
    assert _normalize_lang(tag) == iso
