from app.services import llm


def test_gate_ahead_counts_holder_and_waiters():
    """The count a queued student is shown: the question on the engine plus the waiters served
    before this one. Built with real waiters on a real gate (the gate now orders its waiters)."""
    import threading
    import time
    saved_gate, saved_state = llm._LLM_GATE, dict(llm._GATE_STATE)
    g = llm._PriorityGate(1)
    llm._LLM_GATE = g
    try:
        llm._GATE_STATE.update(holding=0, waiting=0)
        assert llm.gate_ahead() == 0
        g.acquire(); llm._GATE_STATE.update(holding=1)
        threads = []
        for quick in (False, False, True):
            threads.append(threading.Thread(target=lambda q=quick: (g.acquire(quick=q), g.release()), daemon=True))
            threads[-1].start()
        t0 = time.time()
        while len(g._waiters) < 3 and time.time() - t0 < 3:
            time.sleep(0.01)
        # a new LONG request would wait behind the holder and all three waiters
        assert llm.gate_ahead(quick=False) == 3        # the holder + two of the three (the asker is one of the waiters)
        # a new QUICK request waits behind the holder and the one quick waiter
        assert llm.gate_ahead(quick=True) == 1
        g.release(); llm._GATE_STATE.update(holding=0)
        for th in threads:
            th.join(5)
    finally:
        llm._LLM_GATE = saved_gate
        llm._GATE_STATE.update(saved_state)
