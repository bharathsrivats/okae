"""A deleted teacher upload is no longer served (2026-11-14 audit: the chunks were deleted but the file stayed, and with its
restriction row gone it reverted to class-visible: a teacher-only upload that was deleted became downloadable by name)."""
from pathlib import Path

from app.services import library, sources


class _Coll:
    def get(self, **k):
        return {"ids": ["a", "b"]}

    def delete(self, **k):
        self.deleted = True


def _setup(tmp_path, monkeypatch):
    cur = tmp_path / "curriculum"
    (cur / "uploads").mkdir(parents=True)
    (cur / "books").mkdir()
    (cur / "uploads" / "Secret Handout.pdf").write_bytes(b"%PDF-1.4 secret")
    (cur / "uploads" / "Secret Handout.attribution.json").write_text('{"title": "Secret Handout"}')
    (cur / "books" / "Textbook One.pdf").write_bytes(b"%PDF-1.4 book")
    monkeypatch.setattr(sources, "CURRICULUM_DIR", cur)
    monkeypatch.setattr(library, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(library, "get_collection", lambda: _Coll())
    return cur


def test_the_uploaded_file_is_held_and_no_longer_resolves(tmp_path, monkeypatch):
    cur = _setup(tmp_path, monkeypatch)
    assert sources.find_pdf("Secret Handout") is not None
    assert library.delete_source("Secret Handout") == 2
    assert not (cur / "uploads" / "Secret Handout.pdf").exists()
    assert not (cur / "uploads" / "Secret Handout.attribution.json").exists()
    assert sources.find_pdf("Secret Handout") is None                      # nothing serves it any more
    held = list((tmp_path / "data" / "deleted_uploads").rglob("*"))
    names = {h.name for h in held if h.is_file()}
    assert names == {"Secret Handout.pdf", "Secret Handout.attribution.json"}   # held, not destroyed
    assert next(h for h in held if h.name == "Secret Handout.pdf").read_bytes() == b"%PDF-1.4 secret"


def test_a_curriculum_textbook_is_never_moved(tmp_path, monkeypatch):
    cur = _setup(tmp_path, monkeypatch)
    library.delete_source("Textbook One")
    assert (cur / "books" / "Textbook One.pdf").exists()
    assert not (tmp_path / "data" / "deleted_uploads").exists()


def test_an_unknown_source_is_harmless(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    assert library.hold_uploaded_file("no such thing") is None
    assert library.hold_uploaded_file("") is None
    assert isinstance(Path(tmp_path), Path)
