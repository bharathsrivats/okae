#!/usr/bin/env python3
"""okae-demo: one command for the day of a demo.

  sudo okae-demo up       look at what is plugged in, start two stations if it can, otherwise one
  sudo okae-demo single   one station, now
  okae-demo status        what the box sees and what is running (changes nothing)

`up` is safe to run again and again. It never leaves the box without a working screen if one is attached:
two screens with two different keyboard and mouse sets give two stations; anything else (one screen, only
one keyboard, a failed self-test) gives one station and says why in plain words. It never touches the
tutor itself, the data or the network.

Who owns the screen: the tutor's kiosk. A desktop session (the display manager) running beside it would
take the screen first, so `up` stops it for the day (not disabled: a reboot brings the desktop back unless
the installer's advice was followed). Exit codes: 0 two stations, 0 single station, 2 usage, 3 no screen.

The decisions are pure functions (decide, describe) and are unit-tested without hardware; the box path
shells out to systemctl, okae-kiosk-mode and okae-kiosk-dual.
"""
from __future__ import annotations

import glob
import os
import pwd
import subprocess
import sys
import time

MODE_CMD = "/usr/local/bin/okae-kiosk-mode"
DUAL_CMD = "/usr/local/bin/okae-kiosk-dual"
KIOSK_UNIT = "okae-kiosk.service"


# ---- pure decisions -------------------------------------------------------------------------------
def decide(screens: int, sway: bool, helper: bool, sets_found: int | None = None) -> tuple[str, str]:
    """('dual' | 'single' | 'none', why in plain words)."""
    if screens <= 0:
        return "none", "no screen is detected on either HDMI port: plug a monitor in and run this again"
    if screens == 1:
        return "single", "one screen is attached, so one station"
    if not sway or not helper:
        return "single", "two screens are attached but the two-station software is not installed, so one station"
    if sets_found is not None and sets_found < 2:
        return "single", f"two screens but only {sets_found} keyboard and mouse set(s) found, so one station"
    return "dual", "two screens attached: trying two stations"


def describe(screens: int, sway: bool, helper: bool, display_manager: str, kiosk: str, mode: str) -> list[str]:
    owner = "the desktop session" if display_manager == "active" and kiosk != "active" else "the kiosk"
    return [f"screens attached: {screens}",
            f"two-station software: {'installed' if sway and helper else 'not installed'}",
            f"desktop session (display manager): {display_manager}",
            f"kiosk: {kiosk}",
            f"station mode set: {mode}",
            f"owner of the screen: {owner}"]


# ---- the box --------------------------------------------------------------------------------------
def _run(*cmd: str, timeout: int = 60) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


def screens_attached() -> int:
    n = 0
    for path in glob.glob("/sys/class/drm/card*-HDMI-A-*/status"):
        try:
            if open(path, encoding="ascii").read().strip() == "connected":
                n += 1
        except OSError:
            pass
    return n


def _state(unit: str) -> str:
    out = _run("systemctl", "is-active", unit)[1]
    return out.splitlines()[0] if out else "unknown"


def _mode() -> str:
    try:
        for line in open("/etc/okae/kiosk.env", encoding="utf-8"):
            if line.startswith("OKAE_KIOSK_MODE="):
                return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return "single"


def _kiosk_user() -> str:
    try:
        for line in open("/etc/systemd/system/okae-kiosk.service", encoding="utf-8"):
            if line.startswith("User="):
                return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return os.environ.get("SUDO_USER") or pwd.getpwuid(os.getuid()).pw_name


def _selftest(user: str) -> tuple[bool, str]:
    uid = pwd.getpwnam(user).pw_uid
    env = f"XDG_RUNTIME_DIR=/run/user/{uid}"
    code, out = _run("sudo", "-u", user, "env", env, DUAL_CMD, "selftest", timeout=60)
    return code == 0, out


def _wait_for_selftest(user: str, seconds: int = 45) -> tuple[bool, str]:
    deadline, out = time.time() + seconds, ""
    while time.time() < deadline:
        time.sleep(5)
        ok, out = _selftest(user)
        if ok:
            return True, out
    return False, out


def _free_the_screen() -> None:
    if _state("display-manager.service") == "active":
        print("stopping the desktop session so the tutor's kiosk owns the screen")
        _run("systemctl", "stop", "display-manager.service", timeout=30)
        time.sleep(2)


def _to_single(why: str) -> int:
    print(f"ONE STATION: {why}")
    _run(MODE_CMD, "single", timeout=30)
    print("kiosk restarted as one station")
    return 0


def typeable_urls(addrs: list[str]) -> list[str]:
    """http://<ipv4>:3000 for each distinct IPv4 address (IPv6 addresses are not usable as typed URLs)."""
    out: list[str] = []
    for a in addrs:
        if "." in a and ":" not in a and f"http://{a}:3000" not in out:
            out.append(f"http://{a}:3000")
    return out


def cmd_status() -> int:
    sway = os.path.exists("/usr/bin/sway")
    helper = os.path.exists(DUAL_CMD)
    for line in describe(screens_attached(), sway, helper, _state("display-manager.service"),
                         _state(KIOSK_UNIT), _mode()):
        print(line)
    addrs = _run("hostname", "-I")[1].split()
    print("addresses to type on a phone or laptop: " + (", ".join(typeable_urls(addrs)) or "none (not on a network)"))
    return 0


def cmd_single() -> int:
    _free_the_screen()
    return _to_single("asked for one station") if screens_attached() > 0 else _none()


def _none() -> int:
    print("NO SCREEN: " + decide(0, False, False)[1])
    return 3


def cmd_up() -> int:
    screens = screens_attached()
    sway, helper = os.path.exists("/usr/bin/sway"), os.path.exists(DUAL_CMD)
    for line in describe(screens, sway, helper, _state("display-manager.service"), _state(KIOSK_UNIT), _mode()):
        print(line)
    mode, why = decide(screens, sway, helper)
    print(why)
    if mode == "none":
        return _none()
    _free_the_screen()
    if mode == "single":
        return _to_single(why)
    _run(MODE_CMD, "dual", timeout=30)
    ok, out = _wait_for_selftest(_kiosk_user())
    print(out)
    if ok:
        print("TWO STATIONS are up and the self-test passed")
        return 0
    return _to_single("the two-station self-test did not pass (see above)")


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "up":
        return cmd_up()
    if cmd == "single":
        return cmd_single()
    if cmd == "status":
        return cmd_status()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
