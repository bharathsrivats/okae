"""A queued student is told roughly how long, from the box's own recent answer times."""
from app.services import llm


def test_estimate_uses_recent_answers_and_rounds_to_30s(monkeypatch):
    monkeypatch.setattr(llm, "_RECENT_HOLD_S", [])
    assert llm.estimated_wait_s(0) == 0
    assert llm.estimated_wait_s(3) == 330                       # default 110 s each
    for sec in (40, 60, 70, 80, 90):                             # a box answering in about 70 s
        llm._note_hold(sec)
    assert llm.estimated_wait_s(3) == 210
    assert llm.estimated_wait_s(1) == 60                         # one ahead: ~70 s, rounded to the nearest 30
    llm._RECENT_HOLD_S[:] = [5.0]
    assert llm.estimated_wait_s(1) == 30                         # never promises under 30 s


def test_history_is_bounded(monkeypatch):
    monkeypatch.setattr(llm, "_RECENT_HOLD_S", [])
    for i in range(50):
        llm._note_hold(i)
    assert len(llm._RECENT_HOLD_S) == 12


def test_spanish_pattern_reads_the_estimate():
    import json
    import re
    from pathlib import Path
    d = json.loads((Path(__file__).resolve().parents[1] / "app" / "static" / "i18n" / "es.json").read_text(encoding="utf-8"))
    text = "Waiting for your turn — 3 questions ahead of yours (about 5 minutes)."
    for pat, rep in d["patterns"]:
        if re.search(pat, text):
            out = re.sub(pat, rep.replace("$1", r"\1").replace("$2", r"\2"), text)
            assert out == "Espera tu turno: hay 3 preguntas antes que la tuya (unos 5 minutos)."
            break
    else:
        raise AssertionError("no Spanish pattern matched the new wording")
