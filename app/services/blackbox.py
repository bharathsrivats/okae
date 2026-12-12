"""Flight recorder for the device: a few numbers every 15 s, kept across restarts, so a reset
that logs nothing (the development box, 2026-11-06: twice in one day, mid-answer, journal ends mid-token)
can be told apart afterwards: supply voltage dip, heat, memory exhaustion, or power removed.

One JSON line per sample in data/telemetry/blackbox.log (rotated at 1 MB, two files kept,
about 5 days of history). Only device numbers: no student, chat or request data, ever.
At start the app reads the last samples of the previous run and logs ONE line,
`blackbox_previous_run`, with the host-reboot verdict and the worst numbers before it ended.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

INTERVAL_S = int(os.environ.get("OKAE_BLACKBOX_INTERVAL_S", "15") or 15)
MAX_BYTES = 1_000_000
_RING = 40                      # samples summarised at start (10 minutes)
_STOP = threading.Event()       # tests set it so the loop ends after one sample


def _under_test() -> bool:
    import sys
    return "pytest" in sys.modules


def _path() -> Path:
    from app.config import DATA_DIR
    d = Path(DATA_DIR) / "telemetry"
    d.mkdir(parents=True, exist_ok=True)
    return d / "blackbox.log"


def _vcgencmd(*args: str) -> str:
    try:
        return subprocess.run(["vcgencmd", *args], capture_output=True, text=True, timeout=3).stdout
    except Exception:  # noqa: BLE001 - not a Pi, or the tool is missing
        return ""


def _uptime_s() -> float | None:
    try:
        return float(Path("/proc/uptime").read_text().split()[0])
    except Exception:  # noqa: BLE001
        return None


def _mem_available_mb() -> int | None:
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    except Exception:  # noqa: BLE001
        pass
    return None


def _undervoltage_alarm() -> int | None:
    """1 while the firmware reports under-voltage (kernel hwmon rpi_volt; readable inside the
    service sandbox, where PrivateDevices hides /dev/vcio and so vcgencmd)."""
    try:
        for d in Path("/sys/class/hwmon").glob("hwmon*"):
            if (d / "name").read_text().strip() == "rpi_volt":
                return int((d / "in0_lcrit_alarm").read_text().strip())
    except Exception:  # noqa: BLE001
        pass
    return None


def take_sample(now: float | None = None) -> dict:
    s: dict = {"t": round(now if now is not None else time.time(), 1), "up": _uptime_s()}
    try:
        from app.services import thermal
        s["temp"] = thermal.read_temp_c()
    except Exception:  # noqa: BLE001
        s["temp"] = None
    m = re.search(r"EXT5V_V volt\(\d+\)=([\d.]+)V", _vcgencmd("pmic_read_adc", "EXT5V_V"))
    s["v5"] = round(float(m.group(1)), 3) if m else None
    m = re.search(r"throttled=(0x[0-9a-fA-F]+)", _vcgencmd("get_throttled"))
    s["thr"] = m.group(1) if m else None
    try:
        s["load"] = round(os.getloadavg()[0], 2)
    except Exception:  # noqa: BLE001
        s["load"] = None
    s["mem"] = _mem_available_mb()
    s["uv"] = _undervoltage_alarm()
    return s


def _append(path: Path, sample: dict) -> None:
    try:
        if path.exists() and path.stat().st_size > MAX_BYTES:
            os.replace(path, path.with_suffix(".log.1"))
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(sample, separators=(",", ":")) + "\n")
            fh.flush()
            os.fsync(fh.fileno())     # the point is to survive a reset a second later
    except Exception:  # noqa: BLE001 - a recorder must never hurt the tutor
        pass


def read_tail(path: Path, n: int = _RING) -> list[dict]:
    rows: list[dict] = []
    for p in (path.with_suffix(".log.1"), path):
        try:
            for line in p.read_text(encoding="utf-8").splitlines()[-n:]:
                try:
                    rows.append(json.loads(line))
                except Exception:  # noqa: BLE001 - a torn last line after a reset
                    continue
        except Exception:  # noqa: BLE001
            continue
    return rows[-n:]


def summarise_previous(rows: list[dict], now: float | None = None, uptime_now: float | None = None) -> dict | None:
    """What the last samples of the previous run say. None when there was no previous run."""
    if not rows:
        return None
    now = now if now is not None else time.time()
    last = rows[-1]
    volts = [r["v5"] for r in rows if isinstance(r.get("v5"), (int, float))]
    temps = [r["temp"] for r in rows if isinstance(r.get("temp"), (int, float))]
    mems = [r["mem"] for r in rows if isinstance(r.get("mem"), (int, float))]
    # The host booted after the last sample if its uptime now is smaller than the uptime it
    # had then (an app-only restart keeps the host uptime climbing).
    rebooted = None
    if uptime_now is not None and isinstance(last.get("up"), (int, float)):
        rebooted = uptime_now < last["up"] + (now - last["t"]) - 30
    return {
        "host_rebooted": rebooted,
        "gap_s": round(now - last["t"]),
        "samples": len(rows),
        "min_v5": min(volts) if volts else None,
        "max_temp": max(temps) if temps else None,
        "min_mem_mb": min(mems) if mems else None,
        "last_v5": last.get("v5"), "last_temp": last.get("temp"),
        "last_throttled": last.get("thr"), "last_load": last.get("load"),
        "undervolt_seen": any(r.get("uv") == 1 or (isinstance(r.get("thr"), str) and (int(r["thr"], 16) & 0x50005))
                              for r in rows),
    }


def start(log=None) -> threading.Thread | None:
    """Log the previous run's last numbers, then record every INTERVAL_S seconds."""
    if os.environ.get("OKAE_BLACKBOX", "1") == "0" or _under_test():
        return None
    try:
        path = _path()
    except Exception:  # noqa: BLE001
        return None
    prev = summarise_previous(read_tail(path), uptime_now=_uptime_s())
    if prev and log is not None:
        try:
            log.info("blackbox_previous_run", **prev)
        except Exception:  # noqa: BLE001
            pass

    def _loop():
        _append(path, take_sample())
        while not _STOP.wait(INTERVAL_S):
            _append(path, take_sample())

    t = threading.Thread(target=_loop, daemon=True, name="okae-blackbox")
    t.start()
    return t
