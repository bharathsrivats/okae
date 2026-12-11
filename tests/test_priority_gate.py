"""The engine gate: first come first served within a class; quick jobs go ahead of waiting long
ones; a job that has waited too long goes ahead of everything; same contract as a semaphore."""
import threading
import time

import pytest

from app.services import llm


def _run(gate, name, quick, order, hold=0.0):
    def work():
        gate.acquire(quick=quick)
        order.append(name)
        time.sleep(hold)
        gate.release()
    t = threading.Thread(target=work); t.start()
    return t


def _wait_for(gate, n, timeout=3.0):
    t0 = time.time()
    while len(gate._waiters) < n and time.time() - t0 < timeout:
        time.sleep(0.01)
    assert len(gate._waiters) == n


def test_quick_goes_before_waiting_long_but_fifo_inside_a_class():
    g = llm._PriorityGate(1)
    g.acquire()                                    # the engine is busy
    order = []
    ts = []
    for name, quick in (("long1", False), ("long2", False), ("quick1", True), ("quick2", True)):
        ts.append(_run(g, name, quick, order)); _wait_for(g, len(ts))
    g.release()
    for t in ts:
        t.join(5)
    assert order == ["quick1", "quick2", "long1", "long2"]


def test_a_long_job_that_waited_too_long_goes_first(monkeypatch):
    monkeypatch.setattr(llm._PriorityGate, "STARVE_S", 0.15)
    g = llm._PriorityGate(1)
    g.acquire()
    order, ts = [], []
    ts.append(_run(g, "long", False, order)); _wait_for(g, 1)
    time.sleep(0.3)                                # the long one is now "starved"
    ts.append(_run(g, "quick", True, order)); _wait_for(g, 2)
    g.release()
    for t in ts:
        t.join(5)
    assert order == ["long", "quick"]


def test_semaphore_contract():
    g = llm._PriorityGate(1)
    assert g.acquire(blocking=False) is True
    assert g.acquire(blocking=False) is False      # busy
    assert g.acquire(timeout=0.05) is False        # times out, leaves no ghost waiter
    assert g._waiters == []
    g.release()
    with pytest.raises(ValueError):
        g.release()                                # released too many times, like BoundedSemaphore
    g.acquire()
    ts = []; order = []
    ts.append(_run(g, "w", False, order)); _wait_for(g, 1)
    assert g.acquire(blocking=False) is False      # a free-looking engine with someone waiting is not free to the idle worker
    g.release()
    ts[0].join(5)
    assert order == ["w"]


def test_ahead_counts_by_class():
    g = llm._PriorityGate(1)
    g.acquire()
    order = []
    for name, quick in (("l1", False), ("q1", True), ("l2", False)):
        _run(g, name, quick, order)
    _wait_for(g, 3)
    assert g.ahead(quick=True) == 1                # a new quick request waits behind q1 only
    assert g.ahead(quick=False) == 3               # a new long one waits behind everyone
    g.release()
    time.sleep(0.3)
    for _ in range(3):
        try:
            g.release()
        except ValueError:
            break
