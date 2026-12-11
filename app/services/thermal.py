"""Runtime thermal governor for the Pi 5 kiosk.

Why this exists
---------------
OKAE runs CPU-only LLM inference on a Raspberry Pi 5. A single sustained
curriculum-grounded turn drives the SoC from idle to the 85 C soft-throttle
ceiling; once the kernel clamps the ARM clock (2.4 GHz -> 600 MHz) every
subsequent turn is ~4x slower AND hotter — a thermal-latency spiral that
makes the tutor unusable under back-to-back classroom use.

The governor gives the app the one input it previously lacked: the die
temperature, sampled cheaply at runtime. It exposes:

  * status()      — green/amber/red/critical zone for the UI meter (/api/thermal)
  * should_wait() — whether the Pi is too hot to dispatch a new turn
  * cool_iter()   — a cooperative generator the chat handler streams as
                    "cooling" SSE frames while it waits for the Pi to recover

Design constraints (from the audit):
  * CPU-cheap: reads /sys/class/thermal (a single read() syscall) NOT
    `vcgencmd` (a VideoCore RPC, ~2-3 orders of magnitude more expensive).
  * gevent-safe: the cool-down wait uses time.sleep (monkey-patched to a
    cooperative yield) and is performed BEFORE the LLM gate is acquired, so
    one hot turn never freezes the whole classroom behind a held semaphore.
  * Offline: no network, no syscalls beyond sysfs reads.
  * Degrades gracefully: on a non-Pi dev box the sysfs nodes are absent;
    every entry point returns a benign "unavailable" result and the gate
    becomes a no-op so local development and tests are unaffected.
"""
from __future__ import annotations

import os
import threading
import time

# --- sysfs sources (Pi 5 / Debian bookworm) ---------------------------------
# thermal_zone0 is the Cortex-A76 cluster sensor; cooling_device0 is the
# official Active Cooler's PWM fan (cur_state 0..4).
_ZONE_PATH = os.environ.get("OKAE_THERMAL_ZONE", "/sys/class/thermal/thermal_zone0/temp")
_FAN_PATH = os.environ.get("OKAE_THERMAL_FAN", "/sys/class/thermal/cooling_device0/cur_state")

# --- thresholds (deg C) -----------------------------------------------------
# Tuned from on-device measurement with the Active Cooler: a num_predict=160
# turn adds roughly +15 C and the cooler sheds ~0.4-0.5 C/s once inference
# stops. Starting a turn at/below HIGH keeps its peak under the 85 C soft
# throttle; LOW gives hysteresis so we don't flap one turn on, one turn off.
HIGH_C = float(os.environ.get("OKAE_THERMAL_HIGH_C", "72"))      # gate new turns at/above this
LOW_C = float(os.environ.get("OKAE_THERMAL_LOW_C", "63"))        # resume once back below this
CRITICAL_C = float(os.environ.get("OKAE_THERMAL_CRITICAL_C", "80"))  # UI shows hard-warning band
# Never block a student forever: if the room is so hot the Pi can't get back
# under LOW, give up waiting after this many seconds and dispatch anyway (the
# kernel's own throttle remains the hardware backstop).
MAX_WAIT_S = float(os.environ.get("OKAE_THERMAL_MAX_WAIT_S", "45"))
POLL_S = float(os.environ.get("OKAE_THERMAL_POLL_S", "2"))
# Proactive staggering. The hard gate at HIGH_C is REACTIVE — it only fires
# once the Pi is already hot. With a working cooler the SoC peaks ~70 C and
# never reaches HIGH, so heat from back-to-back turns just sits there. STAGGER_C
# is a lower, PROACTIVE threshold (upper-amber): when a turn starts at/above it,
# we insert a brief bounded pause (STAGGER_MAX_S) so the fan catches up and the
# SoC doesn't climb to the hard gate. Fires only when already warm, so cool
# turns pay zero latency.
STAGGER_C = float(os.environ.get("OKAE_THERMAL_STAGGER_C", "68"))
STAGGER_MAX_S = float(os.environ.get("OKAE_THERMAL_STAGGER_MAX_S", "8"))

ENABLED = os.environ.get("OKAE_THERMAL_GOVERNOR", "1") == "1"

# Short cache so a burst of meter polls + the pre-gate check don't each hit
# sysfs; 1.5 s is well under the rate of meaningful thermal change.
_CACHE_TTL_S = 1.5
_lock = threading.Lock()
_cache: dict = {"at": 0.0, "temp": None, "fan": None}


def _read_int(path: str):
    try:
        with open(path) as fh:
            return int(fh.read().strip())
    except (OSError, ValueError):
        return None


def read_temp_c():
    """SoC temperature in deg C, or None if the sensor is unreadable."""
    milli = _read_int(_ZONE_PATH)
    return None if milli is None else milli / 1000.0


def read_fan_state():
    """Active Cooler PWM step (0..4), or None if unreadable."""
    return _read_int(_FAN_PATH)


def sample(force: bool = False):
    """Return (temp_c, fan_state), cached for _CACHE_TTL_S. force=True bypasses
    the cache (used inside the cool-down loop where we want a fresh reading)."""
    now = time.monotonic()
    with _lock:
        if (not force) and _cache["temp"] is not None and (now - _cache["at"]) < _CACHE_TTL_S:
            return _cache["temp"], _cache["fan"]
        temp = read_temp_c()
        fan = read_fan_state()
        _cache.update(at=now, temp=temp, fan=fan)
        return temp, fan


def _zone_for(temp_c: float) -> str:
    if temp_c >= CRITICAL_C:
        return "critical"
    if temp_c >= HIGH_C:
        return "red"
    # amber covers the upper third of the green band so the meter starts
    # changing colour before the gate actually trips.
    amber_floor = LOW_C + (HIGH_C - LOW_C) / 2.0
    if temp_c >= amber_floor:
        return "amber"
    return "green"


def status() -> dict:
    """UI-facing snapshot for the meter. Never raises."""
    temp, fan = sample()
    if temp is None:
        return {
            "available": False,
            "enabled": ENABLED,
            "zone": "unknown",
            "temp_c": None,
            "fan_state": None,
            "high_c": HIGH_C,
            "low_c": LOW_C,
            "critical_c": CRITICAL_C,
        }
    return {
        "available": True,
        "enabled": ENABLED,
        "zone": _zone_for(temp),
        "temp_c": round(temp, 1),
        "fan_state": fan,
        "high_c": HIGH_C,
        "low_c": LOW_C,
        "critical_c": CRITICAL_C,
        "cooling": temp >= HIGH_C,
    }


def should_wait() -> bool:
    """True when the Pi is at/above HIGH and a new turn should cool first.

    Returns False when the governor is disabled or the sensor is unreadable
    (non-Pi dev box) so the chat path is a strict no-op off-device.
    """
    if not ENABLED:
        return False
    temp, _ = sample(force=True)
    return temp is not None and temp >= HIGH_C


def cool_iter():
    """Cooperative cool-down generator.

    Yields a status dict every POLL_S seconds while the SoC is above LOW_C,
    returning once it has cooled (hysteresis) or MAX_WAIT_S has elapsed. The
    caller (chat SSE generator) streams each yield as a `cooling` frame so the
    student sees a live "cooling down 74 -> 63" indicator instead of a stall.

    IMPORTANT: call this BEFORE acquiring the LLM gate. The time.sleep below is
    a cooperative yield under gevent, so other students' meter polls and
    already-running turns keep being served while this one waits.
    """
    if not ENABLED:
        return
    started = time.monotonic()
    while True:
        temp, fan = sample(force=True)
        if temp is None or temp <= LOW_C:
            return
        elapsed = time.monotonic() - started
        if elapsed >= MAX_WAIT_S:
            return
        yield {
            "temp_c": round(temp, 1),
            "target_c": LOW_C,
            "fan_state": fan,
            "waited_s": round(elapsed, 1),
            "max_wait_s": MAX_WAIT_S,
        }
        time.sleep(POLL_S)


def precool_iter(arrival_temp: float | None = None):
    """Pre-turn cool-down generator — call BEFORE acquiring the LLM gate.

    Unifies a hard REACTIVE pause with a soft PROACTIVE stagger:
      • HOT  (temp >= HIGH_C)    → cool to LOW_C, capped at MAX_WAIT_S.
      • WARM (temp >= STAGGER_C) → a brief proactive stagger (capped at
        STAGGER_MAX_S) so back-to-back turns don't let heat climb to the
        hard gate. Keeps the Pi running cooler at a small, bounded cost
        only when it is already warm.
      • COOL (below STAGGER_C)   → returns immediately, zero added latency.

    `arrival_temp` is the reading captured when the turn ARRIVED (before
    retrieval). Retrieval is a multi-second non-inference window in which the
    max-fan Pi sheds several degrees, so sampling only here would let a turn
    that arrived hot skip the stagger. We trigger on the HOTTER of the arrival
    reading and the current one, so the heat the previous turn left still
    counts. The cool-down loop itself tracks the CURRENT temp.

    Yields a status dict every POLL_S (streamed as a `cooling` SSE frame;
    `mode` is "cooling" when hot, "staggering" when merely warm). The
    cooperative time.sleep under gevent keeps other students' turns and
    meter polls served while this one waits, and the wait happens BEFORE
    the LLM gate so one warm turn never freezes the inference slot.
    """
    if not ENABLED:
        return
    cur, _ = sample(force=True)
    candidates = [t for t in (cur, arrival_temp) if t is not None]
    trigger = max(candidates) if candidates else None
    if trigger is None or trigger < STAGGER_C:
        return
    hot = trigger >= HIGH_C
    cap = MAX_WAIT_S if hot else STAGGER_MAX_S
    mode = "cooling" if hot else "staggering"
    try:
        from app.services.logger import log as _log
        _log.info("thermal_precool", trigger_c=round(trigger, 1),
                  current_c=(round(cur, 1) if cur is not None else None),
                  arrival_c=(round(arrival_temp, 1) if arrival_temp is not None else None),
                  mode=mode, cap_s=cap)
    except Exception:
        pass
    started = time.monotonic()
    while True:
        cur, fan = sample(force=True)
        if cur is None or cur <= LOW_C:
            return
        elapsed = time.monotonic() - started
        if elapsed >= cap:
            return
        yield {
            "temp_c": round(cur, 1),
            "target_c": LOW_C,
            "fan_state": fan,
            "waited_s": round(elapsed, 1),
            "max_wait_s": cap,
            "mode": mode,
        }
        time.sleep(POLL_S)


def probe() -> dict:
    """Health-probe adapter (mirrors _probe_db / _probe_ollama shape).

    `ok` is True whenever the app is healthy enough to serve — a hot Pi is
    NOT unhealthy (the governor handles it), so ok only goes False when the
    governor is enabled but the sensor cannot be read on a host that should
    have one. On a dev box (sensor absent, but that's expected) ok stays True.
    """
    temp, fan = sample()
    on_pi = os.path.exists(_ZONE_PATH)
    if temp is None:
        return {"ok": (not on_pi), "available": False, "temp_c": None,
                "detail": "thermal sensor unreadable" if on_pi else "no sensor (dev box)"}
    return {"ok": True, "available": True, "temp_c": round(temp, 1),
            "fan_state": fan, "zone": _zone_for(temp)}
