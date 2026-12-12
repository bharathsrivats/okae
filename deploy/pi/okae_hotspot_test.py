#!/usr/bin/env python3
"""okae-hotspot-test: rehearse the box joining a phone hotspot, with a timed way back to home Wi-Fi.

  sudo okae-hotspot-test start [minutes]   arm the way back FIRST, then join the hotspot (default 12 minutes)
  okae-hotspot-test status                 the address the box has now and the addresses to type
  sudo okae-hotspot-test back              return to home Wi-Fi now and cancel the timer

The box never becomes an access point here, and nothing is changed on it except which saved Wi-Fi it uses.
The way back is a separate systemd timer started before the switch, so it still fires if this command, the SSH
session or the Mac is gone. Joining the hotspot ends the SSH session you started from home Wi-Fi: reach the box
again from a machine on the same hotspot (the Mac, with its internet through the phone).

Names (override with environment variables): OKAE_HOTSPOT_PROFILE (default okae-hotspot), OKAE_HOME_WIFI
(default: the Wi-Fi profile that is active when `start` runs). Pure helpers (plan, parse_active) are unit-tested;
the join itself can only be proven with the phone present.
"""
from __future__ import annotations

import os
import subprocess
import sys

TIMER_UNIT = "okae-hotspot-fallback"
SWITCH_UNIT = "okae-hotspot-switch"
DEFAULT_MINUTES = 12
MAX_MINUTES = 60


def parse_active(nmcli_active: str) -> list[tuple[str, str]]:
    """[(profile name, device)] for the active Wi-Fi connections from `nmcli -t -f NAME,TYPE,DEVICE con show --active`."""
    out = []
    for line in (nmcli_active or "").splitlines():
        parts = line.replace("\\:", "\x00").split(":")
        if len(parts) >= 3 and parts[1] in ("802-11-wireless", "wifi"):
            out.append((parts[0].replace("\x00", ":"), parts[2]))
    return out


def minutes_from(arg: str | None) -> int:
    try:
        m = int(arg) if arg else DEFAULT_MINUTES
    except ValueError:
        m = DEFAULT_MINUTES
    return max(1, min(m, MAX_MINUTES))


def plan(home: str | None, hotspot: str, minutes: int, saved: list[str]) -> tuple[list[list[str]], str]:
    """The commands for `start`, in order, or ([], why not). The way back is always armed before the switch."""
    if not home:
        return [], "no home Wi-Fi is active, so there is nothing to return to: join your home Wi-Fi first"
    if home == hotspot:
        return [], "the box is already on the hotspot profile; use `back` first"
    if hotspot not in saved:
        return [], f"no saved Wi-Fi profile named {hotspot}: add it first (nmcli device wifi connect ...)"
    if home not in saved:
        return [], f"the home profile {home} is not saved, so the way back would not work"
    secs = minutes * 60
    return [
        ["systemd-run", f"--unit={TIMER_UNIT}", f"--on-active={secs}s", "nmcli", "connection", "up", home],
        ["systemd-run", f"--unit={SWITCH_UNIT}", "--no-block", "nmcli", "connection", "up", hotspot],
    ], f"way back to {home} armed for {minutes} minutes, then joining {hotspot}"


def _run(*cmd: str, timeout: int = 60) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


def _saved_wifi() -> list[str]:
    out = _run("nmcli", "-t", "-f", "NAME,TYPE", "con", "show")[1]
    names = []
    for line in out.splitlines():
        parts = line.replace("\\:", "\x00").split(":")
        if len(parts) >= 2 and parts[1] in ("802-11-wireless", "wifi"):
            names.append(parts[0].replace("\x00", ":"))
    return names


def cmd_start(arg: str | None) -> int:
    hotspot = os.environ.get("OKAE_HOTSPOT_PROFILE", "okae-hotspot")
    active = parse_active(_run("nmcli", "-t", "-f", "NAME,TYPE,DEVICE", "con", "show", "--active")[1])
    home = os.environ.get("OKAE_HOME_WIFI") or (active[0][0] if active else None)
    cmds, why = plan(home, hotspot, minutes_from(arg), _saved_wifi())
    print(why)
    if not cmds:
        return 3
    _run("systemctl", "stop", f"{TIMER_UNIT}.timer", timeout=15)          # a leftover timer from an earlier try
    code, out = _run(*cmds[0])
    if code != 0:
        print("could not arm the way back, so NOT switching: " + out)
        return 3
    print("way back armed. Joining the hotspot now; this SSH session will end.")
    print("From a machine on the hotspot: ssh <user>@okae-dev.local   then   okae-hotspot-test status")
    code, out = _run(*cmds[1])
    if code != 0:
        print("could not start the switch: " + out)
        _run("systemctl", "stop", f"{TIMER_UNIT}.timer", timeout=15)
        return 3
    return 0


def typeable_urls(addrs: list[str]) -> list[str]:
    """http://<ipv4>:3000 for each distinct IPv4 address (IPv6 addresses are not usable as typed URLs)."""
    out: list[str] = []
    for a in addrs:
        if "." in a and ":" not in a and f"http://{a}:3000" not in out:
            out.append(f"http://{a}:3000")
    return out


def cmd_status() -> int:
    active = parse_active(_run("nmcli", "-t", "-f", "NAME,TYPE,DEVICE", "con", "show", "--active")[1])
    print("Wi-Fi in use: " + (", ".join(f"{n} on {d}" for n, d in active) or "none"))
    addrs = _run("hostname", "-I")[1].split()
    print("addresses to type on a phone or laptop: " + (", ".join(typeable_urls(addrs)) or "none"))
    gw = _run("ip", "route", "show", "default")[1]
    print("default route: " + (gw.splitlines()[0] if gw else "none"))
    health = _run("curl", "-s", "-m", "5", "-o", "/dev/null", "-w", "%{http_code}", "http://localhost:3000/api/health")[1]
    print("tutor answers locally: " + ("yes" if health.strip() == "200" else f"no ({health.strip() or 'no reply'})"))
    timer = _run("systemctl", "is-active", f"{TIMER_UNIT}.timer")[1]
    left = _run("systemctl", "list-timers", f"{TIMER_UNIT}.timer", "--no-legend")[1]
    print("way back to home Wi-Fi: " + ("armed. " + left.split("\n")[0][:80] if timer.strip() == "active" else "not armed"))
    return 0


def cmd_back() -> int:
    home = os.environ.get("OKAE_HOME_WIFI")
    if not home:
        out = _run("systemctl", "show", f"{TIMER_UNIT}.service", "-p", "ExecStart")[1]
        if "connection up" in out:
            home = out.split("connection up", 1)[1].split()[0].strip(";}")
    if not home:
        print("do not know the home profile: set OKAE_HOME_WIFI=<profile> and run again")
        return 3
    code, out = _run("nmcli", "connection", "up", home, timeout=60)
    _run("systemctl", "stop", f"{TIMER_UNIT}.timer", timeout=15)
    print(("back on " + home) if code == 0 else "could not join " + home + ": " + out)
    return 0 if code == 0 else 3


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "start":
        return cmd_start(argv[2] if len(argv) > 2 else None)
    if cmd == "status":
        return cmd_status()
    if cmd == "back":
        return cmd_back()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
