"""The warm-up bar must not jump when the wall clock does. A Pi 5 has no battery clock: at
boot it restores the last saved time, then network time moves it forward by hours. Measured
on Box 2 (2026-11-06): /api/warmup said elapsed 19,874 s, 95%, 0 s left, while still warming."""
import time


def test_warmup_progress_ignores_a_wall_clock_jump(monkeypatch):
    import app.main as m
    monkeypatch.setitem(m._WARMUP, "library", False)
    monkeypatch.setitem(m._WARMUP, "rag", False)
    monkeypatch.setitem(m._WARMUP, "kv", False)
    monkeypatch.setitem(m._WARMUP, "started_at", time.monotonic())
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 5 * 3600)   # network time arrives
    snap = m._warmup_snapshot()
    assert snap["ready"] is False
    assert snap["elapsed_s"] < 60
    assert snap["remaining_s"] > 300
    assert snap["progress"] < 0.2
