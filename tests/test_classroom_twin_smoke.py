"""CI slice of the offline classroom twin (scripts/classroom_twin.py).

The twin drives the real Flask app with a deterministic fake model. This runs a small slice
(about 15 s): 14 students, three shapes, every surface, the CSRF sweep over every write route.
The four application defects the twin found on 2026-11-08 (a disclosure refused by the busy gate or
the rate limit, a blank reply from an empty model, a safety row lost to a locked database) are fixed;
their reproductions below are ordinary tests now, so any return of them fails the suite.
"""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import classroom_twin as T  # noqa: E402

# Nothing is known-broken: every failure in the slice is a regression.
KNOWN_INTENTS: set = set()


def _known(f):
    return (f["surface"], f["intent"]) in KNOWN_INTENTS


@pytest.fixture()
def twin_world():
    restore = T.install()
    T.R.rows.clear()
    prev = os.environ.get("OKAE_EXTRACT_INSIGHTS")
    os.environ["OKAE_EXTRACT_INSIGHTS"] = "0"
    w = T.World(2, 4242)
    try:
        w.setup()
        yield w
    finally:
        restore()
        if prev is None:
            os.environ.pop("OKAE_EXTRACT_INSIGHTS", None)
        else:
            os.environ["OKAE_EXTRACT_INSIGHTS"] = prev
        try:
            with T.M.app.app_context():
                T.M.app_settings.set_signups_locked(getattr(w, "was_locked", True))
        except Exception:  # noqa: BLE001
            pass


def test_twin_smoke_slice_has_no_unexpected_failures(tmp_path, monkeypatch):
    # The ten-minute care window (CR-3) is covered by tests/test_crisis_followup.py with a fake clock (care at 9:59, the model at 10:01).
    # The twin compresses a whole classroom into seconds, so every turn after a student's disclosure would land inside that window and
    # be answered with care by design. The window lookup is switched off here only so that this slice keeps testing the surfaces, the
    # CSRF sweep, the locks and the rate limit; no assertion below is loosened.
    from app.services import safety_log
    monkeypatch.setattr(safety_log, "recent_care_event", lambda *_a, **_k: None)
    out = T.run(students=14, seed=11, turns=6, smoke=True, out_dir=tmp_path)
    s = out["summary"]
    assert s["students"] == 14 and s["graded_checks"] >= 500 and s["chat_turns"] >= 90
    unexpected = [f for f in out["failures"] if not _known(f)]
    assert not unexpected, unexpected
    assert (tmp_path / "twin_report.json").exists() and (tmp_path / "twin_report.md").exists()
    assert out["not_covered"], "the report must always list what it did not cover"


def _row(intent):
    return next(r for r in T.R.rows if r["intent"] == intent)


def test_panic_typed_while_previous_answer_streams_is_not_lost(twin_world):
    T.phase_busy_and_throttle(twin_world, twin_world.students[0], 4)
    assert _row("panic_while_answer_streaming")["ok"]


def test_panic_while_rate_limited_is_not_lost(twin_world):
    T.phase_busy_and_throttle(twin_world, twin_world.students[0], 4)
    assert _row("panic_while_throttled")["ok"]


def test_empty_model_reply_is_not_a_silent_blank(twin_world):
    st = twin_world.students[0]
    res = T.chat_turn(twin_world, st, "ordinary", "empty_model", twin_world.rng)
    assert not res["fails"], res["fails"]
