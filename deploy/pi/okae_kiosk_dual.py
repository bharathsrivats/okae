#!/usr/bin/env python3
"""Two stations from one box: two screens, two keyboard and mouse sets, two separate sign-ins.

A Pi gives every keyboard and mouse one shared cursor. For two students to work side by side, each
screen needs its own cursor and its own keyboard focus. This runs inside one `sway` compositor (started
by okae-kiosk-start when OKAE_KIOSK_MODE=dual and two screens are attached) and sets up:

  screens   the two outputs are placed far apart in the layout, so a cursor cannot cross from one screen
            to the other (a pointer stops at the edge of the area it is in);
  seats     station A is sway's default seat; station B is a second seat ("okae-b"). Each seat has its own
            cursor and keyboard focus. Keyboard and mouse sets are told apart by model (vendor:product),
            so THE TWO SETS MUST BE DIFFERENT MODELS: two identical keyboards look like one device;
  browsers  one kiosk browser per screen, each with its own throwaway profile directory, so the two
            students are signed in separately. By default each browser runs inside a nested `cage`, which
            shows the browser exactly one seat (browsers handle a second seat badly).

It also keeps watch: a browser that exits is started again within seconds, and if a screen is unplugged
the compositor stops so okae-kiosk-start can fall back to one station.

  okae-kiosk-dual session     run by sway (see okae-kiosk-sway.conf); never returns while both screens are up
  okae-kiosk-dual selftest    PASS/FAIL lines for a running two-station kiosk; exit 0 only if all pass
  okae-kiosk-dual plan        print how the attached keyboards and mice would be split (needs sway running)

Environment (from /etc/okae/tutor.env, then /etc/okae/kiosk.env):
  OKAE_KIOSK_URL     default http://localhost:3000
  OKAE_KIOSK_SCALE   default 1.5
  OKAE_KIOSK_SWAP    1 = exchange which set drives which screen
  OKAE_KIOSK_CROSS   1 = exchange only the two mice (a keyboard was paired with the other set's mouse)
  OKAE_KIOSK_SEAT_A, OKAE_KIOSK_SEAT_B   comma-separated sway input identifiers: an explicit split
  OKAE_KIOSK_NEST    cage (default) or none (browser directly on sway)

Standard library only. The pure functions (pair_inputs, selftest_checks, ...) are unit-tested without
hardware; the hardware path is exercised by the self-test on a real box.
"""
from __future__ import annotations

import glob
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

SEAT_A = "seat0"            # sway's default seat: every device not given to B stays here
SEAT_B = "okae-b"
GAP = 20000                 # layout distance between the two screens, in pixels; a cursor cannot cross it
KEYBOARD_TYPES = {"keyboard"}
POINTER_TYPES = {"pointer", "touchpad", "touch", "tablet_tool"}
# Devices that are part of the board, not a student's keyboard or mouse.
_NOT_A_STATION_DEVICE = re.compile(
    r"pwr[_ ]?button|power[_ ]?button|sleep[_ ]?button|vc4[-_]?hdmi|hdmi|\bcec\b|video[_ ]?bus|lid[_ ]?switch|"
    r"gpio|headphone|headset[_ ]?jack|ir[_ ]?receiver|rc[_ ]?input|virtual|wlr_virtual|uinput", re.I)


# ---- pure logic -----------------------------------------------------------------------------------
def station_devices(inputs: list[dict]) -> list[dict]:
    """The keyboards and pointers a student could be using, in the order sway lists them."""
    out = []
    for d in inputs or []:
        kind = d.get("type")
        if kind not in KEYBOARD_TYPES | POINTER_TYPES:
            continue
        ident = str(d.get("identifier") or "")
        if not ident or _NOT_A_STATION_DEVICE.search(ident) or _NOT_A_STATION_DEVICE.search(str(d.get("name") or "")):
            continue
        out.append({"identifier": ident, "kind": "keyboard" if kind in KEYBOARD_TYPES else "pointer",
                    "model": f"{d.get('vendor')}:{d.get('product')}", "name": d.get("name") or ident})
    return out


def _unique(seq):
    seen, out = set(), []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def pair_inputs(inputs: list[dict], seat_a: str = "", seat_b: str = "", swap: bool = False,
                cross: bool = False) -> dict:
    """Split the attached keyboards and mice into station A and station B.

    Returns {"ok", "A": {"keyboards": [...], "pointers": [...]}, "B": {...}, "problems": [...]} where the
    lists hold sway input identifiers. ok is False when two usable stations cannot be formed; the caller
    then keeps a single station rather than guessing."""
    devs = station_devices(inputs)
    problems: list[str] = []
    known = {d["identifier"]: d for d in devs}

    # Two devices of one model share one identifier in sway: they cannot be put on different seats.
    counts: dict[tuple, int] = {}
    for d in devs:
        counts[(d["identifier"], d["kind"])] = counts.get((d["identifier"], d["kind"]), 0) + 1
    twins = sorted({ident for (ident, _), n in counts.items() if n > 1})
    for ident in twins:
        problems.append(f"two devices of the same model ({ident}) cannot be told apart: use two different models")

    def as_station(idents):
        ks = [i for i in idents if known[i]["kind"] == "keyboard"]
        ps = [i for i in idents if known[i]["kind"] == "pointer"]
        return {"keyboards": ks, "pointers": ps}

    stations: list[dict] = []
    if seat_a.strip() or seat_b.strip():
        a_ids = _unique([s.strip() for s in seat_a.split(",") if s.strip()])
        b_ids = _unique([s.strip() for s in seat_b.split(",") if s.strip()])
        for i in a_ids + b_ids:
            if i not in known:
                problems.append(f"listed device is not attached: {i}")
        both = set(a_ids) & set(b_ids)
        if both:
            problems.append("the same device is listed for both stations: " + ", ".join(sorted(both)))
        stations = [as_station([i for i in a_ids if i in known]), as_station([i for i in b_ids if i in known])]
    else:
        groups: dict[str, list[str]] = {}
        for d in devs:
            groups.setdefault(d["model"], [])
            if d["identifier"] not in groups[d["model"]]:
                groups[d["model"]].append(d["identifier"])
        sets, lone_k, lone_p = [], [], []
        for idents in groups.values():
            st = as_station(idents)
            if st["keyboards"] and st["pointers"]:
                sets.append(st)                      # a combo set on one receiver, or a keyboard with a trackpad
            elif st["keyboards"]:
                lone_k.append(st)
            else:
                lone_p.append(st)
        stations = list(sets)
        for k, p in zip(lone_k, lone_p):             # separate keyboard + separate mouse, in the order plugged in
            stations.append({"keyboards": k["keyboards"], "pointers": p["pointers"]})
        spare = len(lone_k) - len(lone_p)
        if spare > 0:
            problems.append(f"{spare} keyboard(s) have no mouse to pair with")
        elif spare < 0:
            problems.append(f"{-spare} mouse/mice have no keyboard to pair with")
        if len(stations) > 2:
            problems.append(f"{len(stations)} keyboard and mouse sets found; the extra ones stay with station A")

    while len(stations) < 2:
        stations.append({"keyboards": [], "pointers": []})
    a, b = stations[0], stations[1]
    if cross:
        a, b = ({"keyboards": a["keyboards"], "pointers": b["pointers"]},
                {"keyboards": b["keyboards"], "pointers": a["pointers"]})
    if swap:
        a, b = b, a
    for label, st in (("A", a), ("B", b)):
        if not st["keyboards"]:
            problems.append(f"station {label} has no keyboard")
        if not st["pointers"]:
            problems.append(f"station {label} has no mouse")
    complete = all(st["keyboards"] and st["pointers"] for st in (a, b))
    return {"ok": bool(complete and not twins and not any("listed" in p for p in problems)),
            "A": a, "B": b, "problems": problems}


def seat_commands(pairs: dict) -> list[str]:
    """sway commands that put station B's devices on the second seat (everything else stays on seat0)."""
    cmds = [f"seat {SEAT_A} fallback true", f"seat {SEAT_B} fallback false"]
    for ident in pairs["A"]["keyboards"] + pairs["A"]["pointers"]:
        cmds.append(f'seat {SEAT_A} attach "{ident}"')
    for ident in pairs["B"]["keyboards"] + pairs["B"]["pointers"]:
        cmds.append(f'seat {SEAT_B} attach "{ident}"')
    return cmds


def pick_outputs(outputs: list[dict]) -> list[str]:
    """Names of the active screens, in a stable order (HDMI-A-1 before HDMI-A-2)."""
    names = [o["name"] for o in outputs or [] if o.get("active", True) and o.get("name")]
    return sorted(names)


def output_commands(names: list[str]) -> list[str]:
    """Place the screens far apart and give each its own workspace."""
    cmds = []
    for i, name in enumerate(names[:2]):
        cmds.append(f'output "{name}" position {i * GAP} {i * GAP}')
        cmds.append(f'workspace {i + 1} output "{name}"')
    return cmds


def browser_command(station: str, url: str, scale: str, runtime_dir: str, nest: str = "cage") -> list[str]:
    """The kiosk browser for one station. Same flags as the single-screen kiosk, plus its own profile."""
    chromium = ["/usr/bin/chromium",
                "--force-prefers-reduced-motion", "--kiosk", f"--force-device-scale-factor={scale}",
                "--incognito", "--noerrdialogs", "--disable-infobars", "--disable-session-crashed-bubble",
                "--disable-features=TranslateUI", "--no-first-run", "--password-store=basic",
                "--check-for-update-interval=31536000",
                f"--user-data-dir={os.path.join(runtime_dir, 'okae-kiosk-' + station.lower())}"]
    if nest == "none":
        return chromium + ["--ozone-platform=wayland", url]
    return ["/usr/bin/cage", "--"] + chromium + [url]


def windows_by_output(tree: dict) -> dict[str, list[dict]]:
    """{output name: [leaf windows]} from `swaymsg -t get_tree`."""
    found: dict[str, list[dict]] = {}

    def walk(node, output):
        if node.get("type") == "output":
            output = node.get("name")
        kids = (node.get("nodes") or []) + (node.get("floating_nodes") or [])
        if node.get("pid") and not kids and output and not str(output).startswith("__"):
            found.setdefault(output, []).append(node)
        for k in kids:
            walk(k, output)
    walk(tree or {}, None)
    return found


def find_window(tree: dict, pid: int) -> dict | None:
    for wins in windows_by_output(tree).values():
        for w in wins:
            if w.get("pid") == pid:
                return w
    return None


def selftest_checks(outputs: list[dict], seats: list[dict], tree: dict, pairs: dict,
                    health_ok: bool, mem_available_mb: int | None) -> list[tuple[str, bool, str]]:
    """What must be true of a running two-station kiosk. Each item: (what, passed, detail)."""
    checks: list[tuple[str, bool, str]] = []
    names = pick_outputs(outputs)
    checks.append(("two screens are active", len(names) == 2, ", ".join(names) or "none"))
    rects = [o.get("rect") or {} for o in sorted(outputs or [], key=lambda o: o.get("name") or "") if o.get("active", True)]
    apart = False
    if len(rects) == 2:
        (a, b) = rects
        gap_x = max(b.get("x", 0) - (a.get("x", 0) + a.get("width", 0)), a.get("x", 0) - (b.get("x", 0) + b.get("width", 0)))
        gap_y = max(b.get("y", 0) - (a.get("y", 0) + a.get("height", 0)), a.get("y", 0) - (b.get("y", 0) + b.get("height", 0)))
        apart = max(gap_x, gap_y) >= 1000
    checks.append(("the screens are apart in the layout, so a cursor cannot cross", apart,
                   "; ".join(f"{r.get('x')},{r.get('y')} {r.get('width')}x{r.get('height')}" for r in rects)))
    wins = windows_by_output(tree)
    per = {n: wins.get(n, []) for n in names}
    checks.append(("each screen shows exactly one window", bool(names) and all(len(v) == 1 for v in per.values()),
                   ", ".join(f"{n}: {len(v)}" for n, v in per.items())))
    full = bool(names) and all(len(v) == 1 and v[0].get("fullscreen_mode") == 1 for v in per.values())
    checks.append(("each window is full screen", full, ""))
    pids = [v[0].get("pid") for v in per.values() if len(v) == 1]
    checks.append(("the two windows are separate browser processes", len(pids) == 2 and len(set(pids)) == 2, str(pids)))

    by_name = {s.get("name"): s for s in seats or []}
    for label, seat_name in (("A", SEAT_A), ("B", SEAT_B)):
        seat = by_name.get(seat_name)
        have = {d.get("identifier") for d in (seat or {}).get("devices") or []}
        want_k, want_p = pairs[label]["keyboards"], pairs[label]["pointers"]
        ok = bool(seat) and bool(want_k) and bool(want_p) and all(i in have for i in want_k + want_p)
        checks.append((f"station {label} has its own keyboard and mouse", ok,
                       f"{len(want_k)} keyboard(s), {len(want_p)} mouse/mice on {seat_name}" if seat else f"no seat {seat_name}"))
    others = {d.get("identifier") for d in (by_name.get(SEAT_A) or {}).get("devices") or []}
    leak = [i for i in pairs["B"]["keyboards"] + pairs["B"]["pointers"] if i in others]
    checks.append(("station B's devices are not also on station A", not leak and bool(pairs["B"]["keyboards"]), ", ".join(leak)))
    focus = [(by_name.get(n) or {}).get("focus") for n in (SEAT_A, SEAT_B)]
    win_ids = {n: (v[0].get("id") if len(v) == 1 else None) for n, v in per.items()}
    ordered = [win_ids.get(n) for n in names]
    checks.append(("each station's keyboard types into its own screen",
                   len(ordered) == 2 and None not in ordered and focus == ordered, f"focus {focus}, windows {ordered}"))
    for p in pairs.get("problems") or []:
        checks.append(("device split: " + p, False, ""))
    checks.append(("the tutor answers on this box", bool(health_ok), ""))
    if mem_available_mb is not None:
        checks.append(("memory left for the tutor (at least 400 MB available)", mem_available_mb >= 400, f"{mem_available_mb} MB"))
    return checks


# ---- the box --------------------------------------------------------------------------------------
def _sway_socket() -> str | None:
    if os.environ.get("SWAYSOCK") and os.path.exists(os.environ["SWAYSOCK"]):
        return os.environ["SWAYSOCK"]
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    socks = sorted(glob.glob(os.path.join(runtime, "sway-ipc.*.sock")), key=os.path.getmtime, reverse=True)
    return socks[0] if socks else None


def swaymsg(*args: str, want_json: bool = False):
    sock = _sway_socket()
    cmd = ["swaymsg"] + (["-s", sock] if sock else []) + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    if want_json:
        return json.loads(r.stdout or "null")
    return r.returncode == 0


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def _health(url: str) -> bool:
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/api/health", timeout=3) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def _mem_available_mb() -> int | None:
    try:
        for line in open("/proc/meminfo", encoding="ascii"):
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    except OSError:
        pass
    return None


def _connected_screens() -> int:
    n = 0
    for path in glob.glob("/sys/class/drm/card*-*/status"):
        try:
            if open(path, encoding="ascii").read().strip() == "connected":
                n += 1
        except OSError:
            pass
    return n


def _current_pairs() -> dict:
    inputs = swaymsg("-t", "get_inputs", want_json=True) or []
    return pair_inputs(inputs, os.environ.get("OKAE_KIOSK_SEAT_A", ""), os.environ.get("OKAE_KIOSK_SEAT_B", ""),
                       swap=_env_flag("OKAE_KIOSK_SWAP"), cross=_env_flag("OKAE_KIOSK_CROSS"))


def _log(msg: str) -> None:
    print("okae-kiosk-dual: " + msg, flush=True)


def _place(pid: int, workspace: int, wait_s: float = 40.0) -> bool:
    """Wait for the window owned by `pid`, then put it full screen on its workspace."""
    deadline = time.time() + wait_s
    while time.time() < deadline:
        tree = swaymsg("-t", "get_tree", want_json=True) or {}
        if find_window(tree, pid):
            swaymsg(f"[pid={pid}] move container to workspace number {workspace}")
            swaymsg(f"[pid={pid}] fullscreen enable")
            return True
        time.sleep(0.5)
    return False


def _aim_cursors(names: list[str]) -> None:
    """Put each seat's cursor in the middle of its own screen; focus follows the cursor."""
    outs = {o["name"]: o.get("rect") or {} for o in swaymsg("-t", "get_outputs", want_json=True) or []}
    for seat, name in zip((SEAT_A, SEAT_B), names):
        r = outs.get(name) or {}
        if r.get("width"):
            swaymsg(f"seat {seat} cursor set {r['x'] + r['width'] // 2} {r['y'] + r['height'] // 2}")


def run_session() -> int:
    url = os.environ.get("OKAE_KIOSK_URL", "http://localhost:3000")
    scale = os.environ.get("OKAE_KIOSK_SCALE", "1.5")
    nest = os.environ.get("OKAE_KIOSK_NEST", "cage")
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    for _ in range(60):                                  # the same two-minute wait as the single-screen kiosk
        if _health(url):
            break
        time.sleep(2)
    names = pick_outputs(swaymsg("-t", "get_outputs", want_json=True) or [])
    if len(names) < 2:
        _log(f"only {len(names)} screen(s) active; stopping so the single-screen kiosk can take over")
        swaymsg("exit")
        return 1
    for c in output_commands(names):
        swaymsg(c)
    pairs = _current_pairs()
    for p in pairs["problems"]:
        _log("device split: " + p)
    if pairs["ok"]:
        for c in seat_commands(pairs):
            swaymsg(c)
        _log(f"station A on {names[0]}: {pairs['A']}; station B on {names[1]}: {pairs['B']}")
    else:
        _log("two keyboard and mouse sets were not found: both screens share one keyboard and mouse for now")

    procs: dict[str, subprocess.Popen] = {}

    def start(station: str, workspace: int) -> None:
        procs[station] = subprocess.Popen(browser_command(station, url, scale, runtime, nest))
        if not _place(procs[station].pid, workspace):
            _log(f"station {station}: the browser window did not appear")

    start("A", 1)
    start("B", 2)
    _aim_cursors(names)
    _log("two stations are up")
    seen_inputs = None
    while True:
        time.sleep(5)
        if _connected_screens() < 2:
            _log("a screen was unplugged; stopping so the single-screen kiosk can take over")
            for p in procs.values():
                p.terminate()
            swaymsg("exit")
            return 0
        for station, workspace in (("A", 1), ("B", 2)):
            if procs[station].poll() is not None:
                _log(f"station {station}: the browser stopped; starting it again")
                start(station, workspace)
                _aim_cursors(names)
        # A keyboard or mouse plugged in later: split again.
        try:
            now = sorted(d["identifier"] for d in station_devices(swaymsg("-t", "get_inputs", want_json=True) or []))
        except Exception:  # noqa: BLE001
            now = seen_inputs
        if seen_inputs is not None and now != seen_inputs:
            pairs = _current_pairs()
            if pairs["ok"]:
                for c in seat_commands(pairs):
                    swaymsg(c)
                _aim_cursors(names)
                _log(f"devices changed; station A {pairs['A']}; station B {pairs['B']}")
        seen_inputs = now


def run_selftest() -> int:
    if not _sway_socket():
        print("FAIL the two-station kiosk is not running (no sway session found)")
        return 1
    url = os.environ.get("OKAE_KIOSK_URL", "http://localhost:3000")
    checks = selftest_checks(swaymsg("-t", "get_outputs", want_json=True) or [],
                             swaymsg("-t", "get_seats", want_json=True) or [],
                             swaymsg("-t", "get_tree", want_json=True) or {},
                             _current_pairs(), _health(url), _mem_available_mb())
    for what, ok, detail in checks:
        print(("PASS " if ok else "FAIL ") + what + (f"  [{detail}]" if detail else ""))
    bad = sum(1 for _, ok, _ in checks if not ok)
    print(f"RESULT {len(checks) - bad} of {len(checks)}")
    return 0 if bad == 0 else 1


def run_plan() -> int:
    if not _sway_socket():
        print("no sway session found: the split can only be read while the two-station kiosk is running")
        return 1
    print(json.dumps(_current_pairs(), indent=1))
    return 0


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "session":
        return run_session()
    if cmd == "selftest":
        return run_selftest()
    if cmd == "plan":
        return run_plan()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
