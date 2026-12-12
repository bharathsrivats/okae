"""Ollama HTTP client wrapper.

Single-model architecture: one OLLAMA_MODEL serves every turn (text Q&A,
math, science, humanities, language, reasoning). The published Pi 5 profile
runs granite3.3:2b (IBM Granite, Apache-2.0, US-built) — fast enough for the
streaming-comprehension envelope on a cooled Pi 5 8GB; big-RAM classroom
hosts run the higher-quality granite3.3:8b (the app.config default). Either
can be swapped for any Apache-2.0/MIT instruction-tuned model Ollama can
serve — set OLLAMA_MODEL to the desired tag. See app/config.py and §8/§13 of
the Technical Specification for per-profile runtime config, selection
methodology, and reproducible benchmarks.

Strips <think>...</think> reasoning blocks on the fly so they never reach
the student UI. Granite 3.3 (and most modern instruction-tuned models)
emit this format under reasoning mode; the stream-safe stripper is
backend-agnostic.

v4.2.4 audit fix #6 — global LLM concurrency cap. Pi 5 8GB with the 8B
text model loaded (~5 GB resident) cannot serve two simultaneous generations
without context-switch thrash; empirically two concurrent students see 3-5×
slower TPS each AND vision-model hits during a chat turn evict the text
model from RAM. The semaphore queues callers so the second one waits its
turn instead of mutually degrading both. BoundedSemaphore(1) is the correct
primitive here: the bound = 1 makes it a turn-style mutex, the
BoundedSemaphore subclass catches release-without-acquire bugs.
"""
import json
import os
import re
import threading
import time
from collections.abc import Iterator

import requests

from app.config import (
    GENERATION_NUM_PREDICT,
    GENERATION_TEMPERATURE,
    OLLAMA_HOST,
    OLLAMA_KEEP_ALIVE,
    OLLAMA_MODEL,
    OLLAMA_NUM_CTX,
)

_THINK_BLOCK = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)

# Single-slot semaphore guards every Ollama call across the worker. Streaming
# generators acquire-then-yield-then-release so the next caller queues fairly.
# Set OKAE_LLM_PARALLELISM > 1 only on hardware that can actually serve it
# (a host with multiple GPUs + a stronger Ollama deployment).
import os as _os

# v4.2.5 round-6 audit Sec#6 — clamp OKAE_LLM_PARALLELISM defensively.
# Pre-fix `int(getenv(...))` raised ValueError on garbage like "auto"
# (worker import-fail → gunicorn crash-loop). And there was no upper
# bound: PARALLELISM=100 admitted 100 concurrent generations against a
# Pi 5 8GB that thrashes at 2. The breaker eventually fires but every
# student in the meantime hits the 600s timeout. Clamp to [1, 8].
_LLM_PARALLELISM_MAX = 8
_raw = _os.environ.get("OKAE_LLM_PARALLELISM", "1")
try:
    _requested = int(_raw)
except (TypeError, ValueError):
    _requested = 1
    # v4.2.5 round-16 audit R16#7 LOW — structured log via the
    # logger; if the logger module isn't yet importable (rare), fall
    # back to stderr so the operator still sees the warning.
    try:
        from app.services.logger import log as _log
        _log.warn("okae_llm_parallelism_unparseable", value=_raw)
    except Exception:  # noqa: BLE001
        import sys as _sys
        print(f"[okae-llm] OKAE_LLM_PARALLELISM={_raw!r} unparseable; defaulting to 1",
              file=_sys.stderr, flush=True)
_LLM_PARALLELISM = max(1, min(_LLM_PARALLELISM_MAX, _requested))
if _LLM_PARALLELISM != _requested:
    try:
        from app.services.logger import log as _log
        _log.warn("okae_llm_parallelism_clamped",
                  requested=_requested, clamped=_LLM_PARALLELISM)
    except Exception:  # noqa: BLE001
        import sys as _sys
        print(f"[okae-llm] OKAE_LLM_PARALLELISM clamped {_requested} → {_LLM_PARALLELISM}",
              file=_sys.stderr, flush=True)
class _PriorityGate:
    """The engine gate: first come first served WITHIN a class, but a quick job (a short answer,
    a one-line translation) goes ahead of waiting long ones, and any job that has waited longer
    than STARVE_S goes ahead of everything. A 3-hour soak on the development box (four students asking back to
    back) measured a quick answer that takes 5 s waiting a median 200 s behind textbook answers.
    Same acquire/release contract as the BoundedSemaphore it replaces."""
    STARVE_S = float(os.environ.get("OKAE_QUEUE_STARVE_S", "240") or 240)

    def __init__(self, n: int):
        self._n = n
        self._free = n
        self._cv = threading.Condition()
        self._waiters: list[dict] = []
        self._seq = 0

    def _order(self, now: float) -> list[dict]:
        aged = [w for w in self._waiters if now - w["t"] > self.STARVE_S]
        rest = [w for w in self._waiters if w not in aged]
        return (sorted(aged, key=lambda w: (w["t"], w["seq"]))      # the oldest question first
                + sorted([w for w in rest if w["quick"]], key=lambda w: w["seq"])
                + sorted([w for w in rest if not w["quick"]], key=lambda w: w["seq"]))

    def acquire(self, blocking: bool = True, timeout: float | None = None, quick: bool = False,
                since: float | None = None) -> bool:
        """`since` (time.monotonic) is when the STUDENT's question arrived, for a call that is one
        step of a longer turn (the translation, then the answer): the starvation clock runs from
        there, so a question that has waited once is not made to wait again from zero."""
        with self._cv:
            if self._free > 0 and not self._waiters:
                self._free -= 1
                return True
            if not blocking:
                return False
            self._seq += 1
            entered = time.monotonic()
            me = {"seq": self._seq, "t": min(entered, since) if since is not None else entered,
                  "quick": bool(quick)}
            self._waiters.append(me)
            deadline = None if timeout is None else entered + timeout
            try:
                while True:
                    now = time.monotonic()
                    if self._free > 0 and self._order(now)[0] is me:
                        self._free -= 1
                        return True
                    if deadline is not None and now >= deadline:
                        return False
                    self._cv.wait(timeout=1.0)
            finally:
                self._waiters.remove(me)
                self._cv.notify_all()

    def release(self) -> None:
        with self._cv:
            if self._free >= self._n:
                raise ValueError("Semaphore released too many times")
            self._free += 1
            self._cv.notify_all()

    @property
    def _value(self) -> int:
        """Free slots, as BoundedSemaphore reports them (the gate-leak tests read it)."""
        return self._free

    def ahead(self, quick: bool) -> int:
        """How many waiting requests would be served before a NEW one of this class."""
        now = time.monotonic()
        with self._cv:
            aged = sum(1 for w in self._waiters if now - w["t"] > self.STARVE_S)
            same = sum(1 for w in self._waiters if now - w["t"] <= self.STARVE_S and (w["quick"] or not quick))
            return aged + same


_LLM_GATE = _PriorityGate(_LLM_PARALLELISM)
# Who is waiting for / holding the engine, so a queued student can be told so
# instead of staring at a silent spinner. Plain ints: all callers share one
# gevent hub, and a stale count only changes a message, never an answer.
_GATE_STATE = {"waiting": 0, "holding": 0}


def gate_ahead(quick: bool = False) -> int:
    """About how many questions are ahead of a request that is waiting right now: the one on the
    engine, plus the waiters served before it. A quick request only counts the quick ones queued
    ahead of it (it is served before waiting long answers). The asker is one of the waiters, so
    it is taken off the count."""
    try:
        return max(0, _GATE_STATE["holding"] + max(0, _LLM_GATE.ahead(quick) - 1))
    except Exception:  # noqa: BLE001
        return max(0, _GATE_STATE["holding"] + _GATE_STATE["waiting"] - 1)


# How long the last answers held the engine, so a queued student can be told roughly how long.
# A 3-hour soak with four students asking back to back measured first words of 3 to 9 minutes
# behind "3 questions ahead": the count alone says nothing about how long that is.
_RECENT_HOLD_S: list[float] = []
_DEFAULT_HOLD_S = 110.0


# What each use of the engine cost in queueing, newest last: quick or long, seconds waited, how old
# the student's question was when it got the engine, seconds held. Numbers only, never a word a
# student wrote. A 30-minute burst showed waits of 480 s that the journal could not explain.
_RECENT_GATE: list[dict] = []


def _record_gate(quick: bool, wait_s: float, age_s: float, hold_s: float) -> None:
    ev = {"quick": bool(quick), "wait_s": round(wait_s, 1), "age_s": round(age_s, 1), "hold_s": round(hold_s, 1)}
    _RECENT_GATE.append(ev)
    del _RECENT_GATE[:-60]
    try:
        from app.services.logger import log as _log
        _log.info("engine_gate", **ev)
    except Exception:  # noqa: BLE001
        pass


def _note_hold(seconds: float) -> None:
    _RECENT_HOLD_S.append(float(seconds))
    del _RECENT_HOLD_S[:-12]


def estimated_wait_s(ahead: int) -> int:
    """Rough seconds until a request with `ahead` questions in front of it starts: the median of
    the last answers' engine time, times the number ahead. Rounded to 30 s; never promises less
    than 30 s."""
    if ahead <= 0:
        return 0
    xs = sorted(_RECENT_HOLD_S) or [_DEFAULT_HOLD_S]
    med = xs[len(xs) // 2]
    return max(30, int(round(ahead * med / 30.0)) * 30)


# v4.2.5 ENT-4 — Ollama retry + circuit breaker. Three layers of resilience:
#
# 1. Retry: a transient connection error or HTTP 5xx (Ollama restart blip,
#    model swap mid-call, OOM under memory pressure) gets ONE retry with
#    short exponential backoff (200ms → 800ms). Streaming responses can't
#    be retried mid-stream, so retry only applies to the initial connect.
#
# 2. Circuit breaker: after BREAKER_THRESHOLD consecutive failures inside
#    BREAKER_WINDOW seconds, the breaker OPENS for BREAKER_COOLDOWN
#    seconds. Calls during the open window short-circuit with a clean
#    "tutor temporarily unavailable" message instead of every student
#    queueing on a dead Ollama for 600 s. After cooldown, one HALF_OPEN
#    probe fires; success closes the breaker.
#
# 3. Logging: every state transition (open / half-open / close) logs at
#    WARN/INFO so the teacher dashboard's /readyz signal stays accurate.

# --- Mid-generation thermal pacing (Pi warm-room fix) ----------------------
# Sustained CPU inference can push the Pi 5 SoC to its 85 C soft-throttle
# ceiling partway through a long answer; once the kernel clamps the ARM clock
# the REST of the answer crawls ~4x slower. Rather than eat that penalty, the
# token stream inserts a short cooperative pause whenever the die crosses a
# high-water mark, letting the Active Cooler claw the temperature back so the
# model keeps running at full clock. A paced answer finishes FASTER than a
# throttled one. Fully disabled off-Pi (thermal.read_temp_c() returns None)
# and tunable via env for the deployer's specific enclosure/ambient.
_PACE_ENABLED = _os.environ.get("OKAE_THERMAL_PACING", "1") == "1"
_PACE_C = float(_os.environ.get("OKAE_PACE_C", "80"))          # pause above this die temp
_PACE_SLEEP_S = float(_os.environ.get("OKAE_PACE_SLEEP_S", "1.2"))  # cooperative pause length
_PACE_EVERY = int(_os.environ.get("OKAE_PACE_EVERY", "10"))    # sample temp every N chunks

BREAKER_THRESHOLD = 5
BREAKER_WINDOW    = 30.0    # 5 fails inside 30s opens the breaker
BREAKER_COOLDOWN  = 60.0    # closed → open → 60s cooldown → half-open
INITIAL_CONNECT_RETRY_DELAYS = (0.2, 0.8)


class _Breaker:
    """Tiny per-process circuit breaker. Thread-safe via internal lock.

    v4.2.5 round-6 audit Sec#1 + Gen#3 — half-open admits exactly ONE
    probe at a time. Pre-fix `is_open()` cleared `_opened_at=0` the
    moment cooldown elapsed; every concurrent caller then saw "closed"
    and fired against still-dead Ollama. With 16 gevent threads, all
    16 simultaneously paid the slow-timeout cost AND the breaker
    immediately re-opened on the cascade — defeating the purpose.
    Now: cooldown elapsed → state goes HALF_OPEN; the first caller
    becomes the probe-holder (returns False so it can dispatch);
    everyone else sees True (still short-circuited) until the probe
    calls record_success/record_failure.
    """
    def __init__(self):
        self._lock = threading.Lock()
        self._failures: list[float] = []
        self._opened_at: float = 0.0
        self._half_open_in_flight: bool = False
        # v4.2.5 round-7 audit Holistic#11 MED — probe-holder watchdog.
        # If a probe-holder thread crashes between is_open() returning
        # False and record_success/record_failure being called (e.g.
        # uncaught exception in caller, OOM-killed worker mid-stream,
        # Flask responder GC'd before generator close), the
        # `_half_open_in_flight=True` flag stays set forever and EVERY
        # subsequent is_open() returns True — breaker stuck open until
        # process restart. Watchdog: if the in-flight probe is older
        # than 2× the cooldown window, force-clear and admit a new
        # probe.
        self._probe_started_at: float = 0.0

    def is_open(self) -> bool:
        with self._lock:
            if self._opened_at == 0:
                return False
            import time as _t
            now = _t.monotonic()
            if now - self._opened_at >= BREAKER_COOLDOWN:
                # Cooldown elapsed → half-open. ONE caller becomes the
                # probe-holder (we set the in-flight flag and return
                # False); all subsequent callers see True until the
                # probe completes.
                if self._half_open_in_flight:
                    # v4.2.5 round-7 audit Holistic#11 MED — watchdog.
                    if (self._probe_started_at and
                            now - self._probe_started_at > BREAKER_COOLDOWN * 2):
                        # Probe-holder is presumed dead; reclaim the slot.
                        self._half_open_in_flight = True
                        self._probe_started_at = now
                        return False
                    return True
                self._half_open_in_flight = True
                self._probe_started_at = now
                return False
            return True

    def record_failure(self):
        import time as _t
        now = _t.monotonic()
        with self._lock:
            cutoff = now - BREAKER_WINDOW
            self._failures = [t for t in self._failures if t >= cutoff]
            self._failures.append(now)
            if len(self._failures) >= BREAKER_THRESHOLD and self._opened_at == 0:
                self._opened_at = now
            # If the failure came from a half-open probe, re-open and
            # release the in-flight flag for the NEXT cooldown.
            if self._half_open_in_flight:
                self._opened_at = now
                self._half_open_in_flight = False
                self._probe_started_at = 0.0

    def record_success(self):
        with self._lock:
            self._opened_at = 0
            self._failures.clear()
            self._half_open_in_flight = False
            self._probe_started_at = 0.0


_OLLAMA_BREAKER = _Breaker()


class OllamaUnavailable(RuntimeError):
    """Raised when the breaker is open. Routes catch this and return a
    user-friendly 503 instead of leaking a 600 s timeout."""


def _strip_think(text: str) -> str:
    return _THINK_BLOCK.sub("", text).lstrip()


def stream_chat(messages: list[dict], stats_sink: dict | None = None,
                cancel_handle: list | None = None,
                model_override: str | None = None,
                num_predict: int | None = None,
                since: float | None = None) -> Iterator[str]:
    """Yield response text deltas. Drops chain-of-thought spans on the fly.

    If `stats_sink` is provided (must be a dict), it gets populated with
    per-turn performance metrics from Ollama's final chunk:
      model, total_duration_ms, load_duration_ms,
      prompt_eval_count, prompt_eval_duration_ms,
      eval_count (generated tokens), eval_duration_ms,
      tokens_per_second (computed: eval_count / eval_duration_s).

    Used by the in-app benchmarking widget so a deployer can screenshot
    real-Pi numbers from /api/stats/last and update the spec.

    `model_override`: v4.3 fast-model option. When set (e.g. "granite3.3:2b"),
    the request uses the lighter model instead of OLLAMA_MODEL. Intended for
    workflows where speed matters more than reasoning depth — dictionary
    lookups, parent-summary translation, quiz auto-grade, insights extraction.
    DO NOT pass this for the primary student tutor chat path; math correctness
    drops materially at 2B (see §13.6 of the Technical Specification).

    v4.2.5 round-9 audit R9#1 CRIT — `cancel_handle` (when supplied as a
    mutable list) is populated with `[resp.close]` once the upstream
    connect succeeds. The outer SSE generator can then break the
    `next(delta_iter)` parking by closing the underlying socket from
    a different thread. Pre-fix the round-7 `_cancel` Event only
    short-circuited the inner `_OUT.put` loop; the drain stayed parked
    in `next()` waiting on Ollama bytes, holding `_LLM_GATE` until the
    600 s upstream timeout — re-introducing the rage-quitter starvation
    F2 was meant to close.
    """
    payload = {
        "model": model_override or OLLAMA_MODEL,
        "messages": messages,
        "stream": True,
        "think": False,
        "options": {
            "temperature": GENERATION_TEMPERATURE,
            # Per-turn answer-length cap. The chat handler passes a shorter cap
            # for RAG turns (tight, grounded answers) and a longer one for fast
            # turns (room for a fuller general-knowledge explanation). Falls
            # back to the config default when unset.
            "num_predict": num_predict if num_predict is not None else GENERATION_NUM_PREDICT,
            # v4.3 — pin the context window per-request so it's deterministic
            # rather than inheriting Ollama's build default. Single source of
            # truth is app.config.OLLAMA_NUM_CTX (the Pi 5 profile pins 4096 via
            # /etc/okae/tutor.env; the ollama systemd drop-in sets the matching
            # server-side OLLAMA_CONTEXT_LENGTH — see deploy/pi/setup.sh + §8.6).
            "num_ctx": OLLAMA_NUM_CTX,
        },
        # Keep the model resident between turns so follow-ups don't pay the
        # cold-load cost. On the Pi profile set OLLAMA_KEEP_ALIVE=-1 to pin it
        # all school day (a live benchmark measured a cold first-turn at
        # ~180-390s vs ~40s warm); the mem-pressure evictor still frees it
        # under memory pressure and the next turn re-pins.
        "keep_alive": OLLAMA_KEEP_ALIVE,
    }
    # v4.2.5 ENT-4 — circuit breaker. If Ollama has been failing fast for
    # the last 30s, short-circuit instead of letting every student queue
    # on a dead backend. Routes catch OllamaUnavailable and return a
    # 503 with a friendly "tutor temporarily unavailable" message.
    if _OLLAMA_BREAKER.is_open():
        raise OllamaUnavailable(
            "Ollama backend is currently unavailable. Try again in a minute."
        )
    buffer = ""
    in_think = False
    _paced_chunks = 0          # thermal-pacing chunk counter (see _PACE_* above)
    # v4.2.4 perf-fix #6 — serialize Ollama calls. Acquire BEFORE we open the
    # streaming HTTP request so two concurrent callers queue here rather than
    # mid-generation. Release in `finally` so an early `GeneratorExit` (client
    # disconnect, addressed by perf-fix #10) still frees the slot.
    if stats_sink is not None:
        stats_sink["gate_wait_started"] = True
    _is_quick = (num_predict is not None and num_predict <= 200)
    _gate_t0 = time.monotonic()
    _GATE_STATE["waiting"] += 1
    try:
        # short jobs (a #fast answer, a translation) go ahead of waiting long ones
        _LLM_GATE.acquire(quick=_is_quick, since=since)
    finally:
        _GATE_STATE["waiting"] -= 1
    _GATE_STATE["holding"] += 1
    _hold_t0 = time.monotonic()
    _gate_wait = _hold_t0 - _gate_t0
    _gate_age = _hold_t0 - (since if since is not None else _gate_t0)
    if stats_sink is not None:
        stats_sink["gate_acquired"] = True
    try:
      # v4.2.5 round-11 audit R11#7 MED — connect-phase cancel handle.
      # R10#3 narrowed the worst-case wait by capping connect timeout
      # at 3s, but R9#1's cancel handle was still only published AFTER
      # `requests.post` returned. A user clicking "stop" during the
      # 3s connect (or during the retry backoff that can extend it to
      # ~5s) had no way to abort. Pre-publish a Session-close handle
      # so the outer SSE generator's `finally:` can break the connect
      # too. `Session.close()` cleanly aborts in-flight requests on
      # any of its connections.
      _connect_session = requests.Session()
      _connect_cancelled = {"v": False}

      def _cancel_connect():
          _connect_cancelled["v"] = True
          try:
              _connect_session.close()
          except Exception:  # noqa: BLE001
              pass

      # v4.2.5 round-25 audit R25#1 HIGH — single-slot replacement,
      # not append. Pre-fix `cancel_handle.append(_cancel_connect)`
      # then later `cancel_handle.append(_cancel_now)` had a race:
      # if the SSE outer thread iterates `for cb in cancel_handle`
      # in its finally BETWEEN the two appends, only the connect
      # cancel runs — `resp.close()` is never called and `iter_lines`
      # blocks for the full 600 s upstream timeout, holding
      # `_LLM_GATE` and reproducing the exact rage-quitter starvation
      # R9#1 was supposed to close. With single-slot replacement the
      # outer reads the latest cancel atomically (CPython list[0] is
      # a single LOAD_SUBSCR — no race) and `_cancel_now` (which
      # also closes the connect_session via resp.close → underlying
      # connection cleanup) supersedes `_cancel_connect` once resp
      # is in hand.
      if cancel_handle is not None:
          if cancel_handle:
              cancel_handle[0] = _cancel_connect
          else:
              cancel_handle.append(_cancel_connect)

      # v4.2.5 ENT-4 — initial connect retry. Streaming responses can't
      # be retried mid-stream, but a fresh connect is fair game. One
      # retry with 200ms then 800ms backoff catches Ollama restart blips.
      resp = None
      last_exc = None
      for attempt, delay in enumerate([0.0, *INITIAL_CONNECT_RETRY_DELAYS]):
          if _connect_cancelled["v"]:
              # User cancelled during the retry backoff — short-circuit.
              return
          if delay:
              import time as _t
              _t.sleep(delay)
          if _connect_cancelled["v"]:
              return
          try:
              # v4.2.5 round-10 audit R10#3 HIGH — split connect/read
              # timeout. Pre-fix `timeout=600` was a single value applied
              # to BOTH the TCP connect and each socket read, so a wedged
              # Ollama at the kernel/socket layer blocked `requests.post`
              # for the full 600s — and the R9#1 cancel handle (which is
              # only published AFTER this call returns) was unreachable
              # the entire time, holding `_LLM_GATE` and re-introducing
              # the rage-quitter starvation F2 was meant to close.
              # Now: 3 s to connect (Ollama either binds locally or the
              # breaker should be open), 600 s for reads (cold-start
              # generation can legitimately take that long).
              # R11#7 — go via the session so `_cancel_connect` can
              # close ALL of its in-flight connections.
              resp = _connect_session.post(
                  f"{OLLAMA_HOST}/api/chat",
                  json=payload,
                  stream=True,
                  timeout=(3, 600),
              )
              if resp.status_code >= 500:
                  resp.close()
                  raise requests.HTTPError(f"Ollama returned {resp.status_code}", response=resp)
              resp.raise_for_status()
              break
          except (requests.ConnectionError, requests.Timeout,
                  requests.HTTPError) as exc:
              last_exc = exc
              resp = None
              continue
      if resp is None:
          _OLLAMA_BREAKER.record_failure()
          raise OllamaUnavailable(
              f"Ollama unreachable after retries: {last_exc}"
          )
      # v4.2.5 round-9 audit R9#1 CRIT — publish a thread-safe handle
      # the caller can use to abort the upstream HTTP read from a
      # different thread (the SSE outer generator's `finally:`).
      # `requests.Response.close()` is documented as safe to call
      # from any thread; it shuts the underlying socket and our
      # iter_lines loop below raises ConnectionError, which we then
      # treat as a CANCEL (not a breaker failure) because we set a
      # local flag before closing.
      _cancelled = {"v": False}

      def _cancel_now():
          _cancelled["v"] = True
          try:
              resp.close()
          except Exception:  # noqa: BLE001
              pass

      if cancel_handle is not None:
          # R25#1 — REPLACE the connect-time cancel with the
          # resp-bound cancel; do not append (would create a race
          # window in the outer iterator).
          if cancel_handle:
              cancel_handle[0] = _cancel_now
          else:
              cancel_handle.append(_cancel_now)
      # v4.2.5 round-5 audit Code#13 — wrap iter_lines in try/GeneratorExit.
      # Pre-fix, when the SSE Flask generator received GeneratorExit (client
      # closed), our finally would release _LLM_GATE — but iter_lines kept
      # draining Ollama's HTTP body until completion or 600s timeout, so
      # the gate was held the entire time. With 16 gevent threads + 1-slot
      # gate, one rage-quitter blocked every other student. Now resp.close()
      # aborts the upstream socket immediately so the gate frees promptly.
      with resp:
        try:
          line_iter = resp.iter_lines()
        except Exception:  # noqa: BLE001
          line_iter = iter([])
        for line in line_iter:
            if not line:
                continue
            chunk = json.loads(line)
            if chunk.get("done"):
                # Final chunk carries Ollama's perf data — capture for stats sink.
                if stats_sink is not None:
                    eval_count    = chunk.get("eval_count") or 0
                    eval_dur_ns   = chunk.get("eval_duration") or 0
                    tok_per_sec   = (
                        (eval_count / (eval_dur_ns / 1e9))
                        if eval_dur_ns > 0 else 0.0
                    )
                    stats_sink.update({
                        "model":                  chunk.get("model"),
                        "total_duration_ms":      (chunk.get("total_duration") or 0) // 1_000_000,
                        "load_duration_ms":       (chunk.get("load_duration") or 0) // 1_000_000,
                        "prompt_eval_count":      chunk.get("prompt_eval_count") or 0,
                        "prompt_eval_duration_ms": (chunk.get("prompt_eval_duration") or 0) // 1_000_000,
                        "eval_count":             eval_count,
                        "eval_duration_ms":       eval_dur_ns // 1_000_000,
                        "tokens_per_second":      round(tok_per_sec, 2),
                        "done_reason":            chunk.get("done_reason"),
                    })
                break
            delta = chunk.get("message", {}).get("content", "")
            if not delta:
                continue
            # Mid-generation thermal pacing. Sample the die temperature every
            # few chunks; when we're near the 85 C throttle ceiling, pause
            # briefly so the Active Cooler recovers and the model keeps running
            # at full clock rather than being kernel-clamped to ~1/4 speed for
            # the rest of the answer. time.sleep is a cooperative yield under
            # gevent. No-op off-Pi (read_temp_c() returns None).
            if _PACE_ENABLED:
                _paced_chunks += 1
                if _paced_chunks % _PACE_EVERY == 0:
                    from app.services import thermal as _thermal
                    _die = _thermal.read_temp_c()
                    if _die is not None and _die >= _PACE_C:
                        import time as _pt
                        _pt.sleep(_PACE_SLEEP_S)
            buffer += delta
            # Stream-safe think-block stripping
            while buffer:
                if in_think:
                    end = buffer.lower().find("</think>")
                    if end == -1:
                        buffer = ""
                    else:
                        buffer = buffer[end + len("</think>"):].lstrip()
                        in_think = False
                else:
                    start = buffer.lower().find("<think>")
                    if start == -1:
                        # Hold back any partial tag to avoid leaking "<thi"
                        safe = buffer
                        if "<" in safe[-7:]:
                            keep = safe.rfind("<")
                            yield safe[:keep]
                            buffer = safe[keep:]
                        else:
                            yield safe
                            buffer = ""
                        break
                    if start > 0:
                        yield buffer[:start]
                    buffer = buffer[start + len("<think>"):]
                    in_think = True
        if buffer and not in_think:
            yield buffer
      # v4.2.5 ENT-4 — successful stream → close the breaker (resets
      # failure counter). Indented inside the `with resp:` block.
      _OLLAMA_BREAKER.record_success()
    except GeneratorExit:
        # v4.2.5 Code#13 — client disconnected. Abort the upstream
        # Ollama HTTP stream so we don't block the LLM_GATE for
        # the full generation we no longer need. resp.close() is
        # safe even if the response is already partially consumed.
        try:
            if resp is not None:
                resp.close()
        except Exception:  # noqa: BLE001
            pass
        raise
    except (requests.ConnectionError, requests.Timeout) as exc:
        # v4.2.5 round-9 audit R9#1 CRIT — distinguish caller-cancel
        # from real upstream failure. If the outer generator called
        # our `_cancel_now` handle, the resulting ConnectionError is
        # a graceful shutdown (no breaker bump, no OllamaUnavailable
        # raise — the caller already knows the stream is over).
        try:
            if _cancelled["v"]:  # type: ignore[name-defined]
                return
        except NameError:
            pass
        _OLLAMA_BREAKER.record_failure()
        raise OllamaUnavailable(f"Ollama dropped mid-stream: {exc}")
    finally:
      _GATE_STATE["holding"] = max(0, _GATE_STATE["holding"] - 1)
      try:
          _note_hold(time.monotonic() - _hold_t0)
          _record_gate(_is_quick, _gate_wait, _gate_age, time.monotonic() - _hold_t0)
      except Exception:  # noqa: BLE001
          pass
      _LLM_GATE.release()


def chat(messages: list[dict], num_predict: int | None = None, since: float | None = None,
         stats_sink: dict | None = None) -> str:
    """Non-streaming convenience wrapper.

    `num_predict` matters more here than it looks. Callers of this helper are
    utility calls — translate a query, grade an answer, summarise a session —
    and several need only a handful of output tokens. Without a cap they
    inherit GENERATION_NUM_PREDICT (300), and at the measured ~3.8 tok/s decode
    on this hardware an unbounded 300-token budget is over a minute of the
    single inference slot for a one-line answer. Pass a realistic cap.
    """
    parts = list(stream_chat(messages, num_predict=num_predict, since=since, stats_sink=stats_sink))
    return _strip_think("".join(parts))
