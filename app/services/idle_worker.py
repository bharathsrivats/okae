"""Idle-time LLM worker — run the nice-to-have model calls when nobody is waiting.

WHY THIS EXISTS
---------------
Three genuinely useful features were switched OFF on the Pi profile, not
because they are bad but because of WHEN they ran:

  * "Today's Path"  — composed on EVERY page load
  * session bridge  — composed INLINE inside logout
  * insight extract — after roughly every fifth turn

This device has ONE inference slot and is designed to be SHARED in rotation,
so each of those put housekeeping in front of a child who was waiting for an
answer. Disabling them was the correct emergency fix and the wrong permanent
one: a tutor that never remembers yesterday is a worse tutor.

The fix is scheduling, not deletion. Queue the work, and only run it when the
device is genuinely idle — no student turn in flight, nothing waiting, and the
SoC cool enough that we are not stealing thermal headroom from the next
question.

THE HONEST CONSTRAINT
---------------------
You cannot portably ask a `threading.BoundedSemaphore` whether anyone is
waiting on it, and under gevent a "free" gate is only free until the next
greenlet runs. So this worker does NOT try to detect an empty queue by
inspecting the semaphore. Instead it uses two signals it CAN trust:

  1. `note_activity()` — the request path stamps a monotonic timestamp on
     every student turn. The worker refuses to start until that stamp is
     `IDLE_AFTER_S` seconds old. This is the load-bearing check.
  2. A NON-BLOCKING gate acquire. If the slot is busy right now we skip this
     tick entirely rather than queueing behind a student.

That combination cannot pre-empt a turn that starts a microsecond after we
commit — nothing can, short of cancelling our own request. What it does
guarantee is that we never *join a queue* in front of anyone, and that the
window in which we could collide is a few milliseconds rather than the whole
duration of a page load.
"""
from __future__ import annotations

import os
import threading
import time
from collections import OrderedDict

from app.services.logger import log

# Seconds of no student activity before idle work may start. Deliberately
# longer than a student's typical think-then-type gap so we do not fire in the
# pause between a child reading an answer and asking the follow-up.
IDLE_AFTER_S = float(os.environ.get("OKAE_IDLE_AFTER_S", "90"))

# Refuse to run idle work above this SoC temperature. Sits BELOW the thermal
# governor's stagger threshold on purpose: the governor exists to protect
# STUDENT turns, so optional work should stand down well before the point
# where a real turn would start being delayed.
# Fresh-eyes audit — 58, not 62. A background LLM job raises the SoC ~15 C
# over its run; starting one at 62 C could carry the die past the 68 C
# chat-stagger gate, so the idle work itself made the next student wait.
# 58 + 15 = 73 worst-case brushes the gate instead of blowing through it.
IDLE_MAX_TEMP_C = float(os.environ.get("OKAE_IDLE_MAX_TEMP_C", "58"))

# How often to look for work. Cheap: a clock read and a dict check.
_TICK_S = 15.0

# Bounded, deduplicated queue. Key collapses repeats — a student who logs in
# five times should not queue five identical lesson plans.
_MAX_QUEUE = 64
_queue: OrderedDict[str, dict] = OrderedDict()
_queue_lock = threading.Lock()

_last_activity = time.monotonic()
_activity_lock = threading.Lock()

_HANDLERS: dict = {}


def note_activity() -> None:
    """Call on every student-facing LLM request. Pushes idle work back."""
    global _last_activity
    with _activity_lock:
        _last_activity = time.monotonic()


def seconds_idle() -> float:
    with _activity_lock:
        return time.monotonic() - _last_activity


def register(kind: str, fn) -> None:
    """Register a handler. `fn(payload: dict) -> None`, runs in the worker."""
    _HANDLERS[kind] = fn


def submit(kind: str, key: str, payload: dict) -> bool:
    """Queue idle work. Returns False if dropped (unknown kind / queue full).

    Dedup key collapses repeats. Newest payload wins for the same key, because
    a later request reflects more recent state (e.g. one more finished turn).
    """
    if os.environ.get("OKAE_IDLE_WORKER", "1") != "1":
        return False
    with _queue_lock:
        if key in _queue:
            _queue[key] = {"kind": kind, "payload": payload, "at": time.time()}
            return True
        if len(_queue) >= _MAX_QUEUE:
            # Drop the OLDEST rather than the newest: stale idle work is worth
            # less than fresh, and silently discarding the caller's request
            # would be the more surprising behaviour.
            _queue.popitem(last=False)
            log.warn("idle_queue_full", dropped="oldest", size=len(_queue))
        _queue[key] = {"kind": kind, "payload": payload, "at": time.time()}
    return True


def queue_depth() -> int:
    with _queue_lock:
        return len(_queue)


def _too_hot() -> bool:
    try:
        from app.services import thermal
        cur, _ = thermal.sample(force=True)
        return cur is not None and cur >= IDLE_MAX_TEMP_C
    except Exception:  # noqa: BLE001 — never let a probe failure block work
        return False


def _slot_is_free() -> bool:
    """Non-blocking check that we can take the inference slot RIGHT NOW.

    Acquires and immediately releases. This is a probe, not a reservation —
    the handler below takes the gate itself through the normal chat path. The
    point is to skip a tick cheaply when a turn is already running instead of
    blocking behind it.
    """
    try:
        from app.services.llm import _LLM_GATE
        if _LLM_GATE.acquire(blocking=False):
            _LLM_GATE.release()
            return True
        return False
    except Exception:  # noqa: BLE001
        return True


def _restore_prefix_cache() -> None:
    """Re-seat the universal system prefix in Ollama's KV cache.

    THE reason an idle worker can be net-NEGATIVE if written naively. Every
    job we run sends its own prompt, which displaces the byte-stable ~1,900
    token universal prefix that makes student turns fast. Without this, the
    next child to ask a question pays a full cold prefix evaluation —
    measured at ~250 s versus ~20 s warm. That is a far bigger loss than any
    of these optional features are worth, so the LAST thing every idle job
    does is put the prefix back, still inside the idle window while nobody
    is waiting.
    """
    try:
        from app.services import prompt as _prompt
        res = _prompt.prewarm_universal_prefix()
        log.info("idle_prefix_restored", ok=bool(res.get("prewarmed")))
    except Exception as exc:  # noqa: BLE001
        log.warn("idle_prefix_restore_failed", exc=str(exc))


def _run_one(item: dict) -> bool:
    """Run one job. Returns True if the job (even a failed one) sent a
    prompt, i.e. the universal prefix may have been displaced."""
    fn = _HANDLERS.get(item.get("kind"))
    if not fn:
        log.warn("idle_no_handler", kind=item.get("kind"))
        return False
    t0 = time.monotonic()
    try:
        fn(item.get("payload") or {})
        log.info("idle_work_done", kind=item["kind"],
                 secs=round(time.monotonic() - t0, 1))
    except Exception as exc:  # noqa: BLE001
        log.warn("idle_work_failed", kind=item.get("kind"), exc=str(exc))
    return True


def loop(shutdown_flag, app_obj) -> None:
    """Daemon loop. Mirrors the other _*_loop daemons in app/main.py."""
    if os.environ.get("OKAE_IDLE_WORKER", "1") != "1":
        log.info("idle_worker_disabled")
        return
    log.info("idle_worker_started", idle_after_s=IDLE_AFTER_S,
             max_temp_c=IDLE_MAX_TEMP_C)
    while not shutdown_flag.wait(_TICK_S):
        try:
            if not _queue:
                continue
            if seconds_idle() < IDLE_AFTER_S:
                continue
            if not _slot_is_free():
                continue
            if _too_hot():
                continue
            with _queue_lock:
                if not _queue:
                    continue
                _key, item = _queue.popitem(last=False)   # FIFO
            with app_obj.app_context():
                displaced = _run_one(item)
            # Audit P0 — the prefix restore is ITSELF a full prompt
            # evaluation holding the only inference slot (measured
            # 34-276 s). It used to run unconditionally in _run_one's
            # `finally`, which meant: student asks a question the moment a
            # job finishes -> the restore fires anyway -> the student
            # waits behind a cache-warming call that exists purely to make
            # students faster. Restore now runs under the SAME
            # preconditions as job start: only while still idle, slot
            # free, and cool. If a student arrived mid-job, we skip it —
            # their turn evaluates the prefix as part of normal serving,
            # which warms the cache anyway at no extra cost.
            if displaced:
                if (seconds_idle() >= IDLE_AFTER_S and _slot_is_free()
                        and not _too_hot()):
                    with app_obj.app_context():
                        _restore_prefix_cache()
                else:
                    log.info("idle_prefix_restore_skipped",
                             reason="student_active_or_hot")
            # One item per tick. Re-checking idleness between items means a
            # student who arrives mid-backlog waits for at most ONE unit of
            # optional work, not the whole queue.
        except Exception as exc:  # noqa: BLE001
            log.warn("idle_worker_tick_failed", exc=str(exc))
