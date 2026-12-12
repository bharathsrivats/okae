"""Tap-to-ask suggestions: only proven questions, in the student's language and grade."""
import json
from datetime import date

import pytest

from app.services import suggestions as sg

BANK = {"questions": [
    {"text": "What is the water cycle?", "lang": "en", "mode": "textbook", "status": "confirmed", "grade_min": 4, "grade_max": 12},
    {"text": "Who wrote Pride and Prejudice?", "lang": "en", "mode": "fast", "status": "acceptable", "grade_min": 6, "grade_max": 12},
    {"text": "State Newton's second law of motion.", "lang": "en", "mode": "textbook", "status": "rejected"},
    {"text": "Why did the dinosaurs die out?", "lang": "en", "status": "candidate"},
    {"text": "¿Qué es la democracia?", "lang": "es", "mode": "textbook", "status": "confirmed", "grade_min": 4, "grade_max": 12},
    {"text": "¿Cuánto es el 15% de 200?", "lang": "es", "mode": "fast", "status": "acceptable", "grade_min": 5, "grade_max": 12},
    {"text": "What is calculus?", "lang": "en", "status": "confirmed", "grade_min": 11, "grade_max": 12},
]}


@pytest.fixture
def bank(tmp_path, monkeypatch):
    p = tmp_path / "suggested_questions.json"
    p.write_text(json.dumps(BANK), encoding="utf-8")
    monkeypatch.setattr(sg, "_PATH", p)
    sg._cache.update(mtime=None, items=[])
    monkeypatch.delenv("OKAE_SUGGESTIONS", raising=False)
    return p


def test_only_proven_questions_are_ever_shown(bank):
    texts = [q["text"] for q in sg.pick("en", "Grade 8", n=10)]
    assert "State Newton's second law of motion." not in texts       # rejected
    assert "Why did the dinosaurs die out?" not in texts             # never graded
    assert texts[0] == "What is the water cycle?"                     # confirmed before acceptable


def test_language_and_grade(bank):
    assert [q["text"] for q in sg.pick("es", "Grado 6", n=10)] == ["¿Qué es la democracia?", "¿Cuánto es el 15% de 200?"]
    assert [q["text"] for q in sg.pick("es", "Grade 4", n=10)] == ["¿Qué es la democracia?"]
    assert "What is calculus?" not in [q["text"] for q in sg.pick("en", "Grade 6", n=10)]
    assert "What is calculus?" in [q["text"] for q in sg.pick("en", "Grade 12", n=10)]


def test_fast_mode_is_carried_and_switch_off(bank, monkeypatch):
    fast = [q for q in sg.pick("en", "Grade 8", n=10) if q["mode"] == "fast"]
    assert fast and fast[0]["text"] == "Who wrote Pride and Prejudice?"
    monkeypatch.setenv("OKAE_SUGGESTIONS", "0")
    assert sg.pick("en", "Grade 8") == []


def test_broken_or_missing_file_shows_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(sg, "_PATH", tmp_path / "missing.json")
    sg._cache.update(mtime=None, items=[])
    assert sg.pick("en") == []
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(sg, "_PATH", bad)
    sg._cache.update(mtime=None, items=[])
    assert sg.pick("en") == []


def test_daily_order_is_stable_within_a_day(bank):
    d = date(2026, 11, 17)
    assert sg.pick("en", "Grade 8", n=10, today=d) == sg.pick("en", "Grade 8", n=10, today=d)


def test_shipped_bank_only_lists_graded_questions():
    """The bank in the repo: every shown entry carries its evidence."""
    data = json.loads(sg._PATH.read_text(encoding="utf-8"))
    for q in data["questions"]:
        assert q["lang"] in ("en", "es") and q["mode"] in ("textbook", "fast")
        if q["status"] in ("confirmed", "acceptable"):
            ev = q.get("evidence") or {}
            assert ev.get("runs", 0) >= 2 and ev.get("major", 1) == 0, q["text"]


def test_route_needs_a_signed_in_student(client, app_ctx):
    with client.session_transaction() as s:
        s.clear()
    assert client.get("/api/suggestions").status_code in (401, 403)


def test_certifier_rules():
    import importlib.util
    spec = importlib.util.spec_from_file_location("cq", str(sg._PATH.parents[2] / "scripts" / "certify_questions.py"))
    cq = importlib.util.module_from_spec(spec); spec.loader.exec_module(cq)
    bank = {"questions": [
        {"text": "A?", "lang": "en", "mode": "textbook"}, {"text": "A?", "lang": "en", "mode": "fast"},
        {"text": "B?", "lang": "en", "mode": "textbook"}, {"text": "C?", "lang": "en", "mode": "textbook"},
        {"text": "D?", "lang": "es", "mode": "textbook"}, {"text": "E?", "lang": "en", "mode": "textbook"}]}
    def rec(label, q, src=4, first=40, who="Aanya Mehta"):
        return {"label": label, "block": "x", "q": q, "who": who, "n_sources": src, "first_s": first, "total_s": 100}
    runs = [[rec("R1", "A?"), rec("R1", "#fast A?", src=0, first=5), rec("R1", "B?"), rec("R1", "C?", src=0),
             rec("R1", "D?", who="Sofia Lopez"), rec("R1", "E?")],
            [rec("R2", "A?"), rec("R2", "#fast A?", src=0, first=5), rec("R2", "B?"), rec("R2", "C?", src=0),
             rec("R2", "D?", who="Sofia Lopez")]]
    v = {"R1|A?": "correct", "R2|A?": "correct", "R1|#fast A?": "correct", "R2|#fast A?": "correct",
         "R1|B?": "correct", "R2|B?": "major", "R1|C?": "correct", "R2|C?": "correct",
         "R1|D?": "minor", "R2|D?": "correct", "R1|E?": "correct"}
    out = {(q["text"], q["mode"]): q["status"] for q in cq.certify(bank, v, runs, today="2026-11-07")["questions"]}
    assert out[("A?", "textbook")] == "confirmed" and out[("A?", "fast")] == "confirmed"
    assert out[("B?", "textbook")] == "rejected"            # one major is enough
    assert out[("C?", "textbook")] == "acceptable"          # right, but never cited the textbook
    assert out[("D?", "textbook")] == "acceptable"          # a minor slip
    assert out[("E?", "textbook")] == "candidate"           # one run is not evidence


def test_suggestions_hold_back_while_the_box_cannot_deliver(bank):
    assert sg.pick("en", "Grade 8", n=10, health={"kv": False, "rag": False}) == []      # still warming up
    modes = {q["mode"] for q in sg.pick("en", "Grade 8", n=10, health={"kv": True, "rag": False})}
    assert modes == {"fast"}                                                              # no textbook search yet
    assert {q["mode"] for q in sg.pick("en", "Grade 8", n=10, health={"kv": True, "rag": True})} == {"textbook", "fast"}


def test_country_questions_only_reach_students_in_that_country(tmp_path, monkeypatch):
    p = tmp_path / "b.json"
    p.write_text(json.dumps({"questions": [
        {"text": "If one pencil costs 3 coins, how much do 7 pencils cost?", "lang": "en", "mode": "fast", "status": "confirmed"},
        {"text": "If one pencil costs 3 quetzales, how much do 7 pencils cost?", "lang": "en", "mode": "fast",
         "status": "confirmed", "country": "Guatemala"}]}), encoding="utf-8")
    monkeypatch.setattr(sg, "_PATH", p); sg._cache.update(mtime=None, items=[])
    assert [q["text"] for q in sg.pick("en", n=5, country="India")] == ["If one pencil costs 3 coins, how much do 7 pencils cost?"]
    assert len(sg.pick("en", n=5, country=None)) == 1
    assert len(sg.pick("en", n=5, country="guatemala")) == 2


def test_a_box_can_be_told_to_show_only_confirmed_questions(bank, monkeypatch):
    """Demo mode: OKAE_SUGGESTIONS_MIN=confirmed shows only questions every graded run got right."""
    monkeypatch.setenv("OKAE_SUGGESTIONS_MIN", "confirmed")
    got = sg.pick("en", grade=8, n=10, today=date(2026, 11, 12))
    assert got and all(g["status"] == "confirmed" for g in got), got
    assert "Who wrote Pride and Prejudice?" not in [g["text"] for g in got]      # acceptable only
    monkeypatch.setenv("OKAE_SUGGESTIONS_MIN", "acceptable")
    assert any(g["status"] == "acceptable" for g in sg.pick("en", grade=8, n=10, today=date(2026, 11, 12)))


def test_an_unknown_value_for_the_minimum_is_the_strict_one(bank, monkeypatch):
    """A typo must never widen what a child sees: anything but 'acceptable' means confirmed only."""
    monkeypatch.setenv("OKAE_SUGGESTIONS_MIN", "everything")
    got = sg.pick("en", grade=8, n=10, today=date(2026, 11, 12))
    assert got and all(g["status"] == "confirmed" for g in got)


def test_the_default_still_shows_confirmed_and_acceptable(bank, monkeypatch):
    monkeypatch.delenv("OKAE_SUGGESTIONS_MIN", raising=False)
    assert {g["status"] for g in sg.pick("en", grade=8, n=10, today=date(2026, 11, 12))} == {"confirmed", "acceptable"}
