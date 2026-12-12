#!/usr/bin/env python3
"""Preflight: the night-before checklist for a demo or a school day, as one command.

Aviation runs a written checklist before every flight because memory fails under pressure.
This does the same for a box, through the real paths a student and a teacher use, and
prints a one-page certificate: every line PASS or FAIL with the measured number.

  1. the box is warm (no cold first answer waiting for a visitor);
  2. the teacher's "Is everything working?" check (model, writing, textbook search, Spanish
     search, voice, temperature, storage, backups, records, clock);
  3. the tap-to-ask questions a student would see right now, in English and Spanish;
  4. a few of those questions asked through the live chat path, timed against their budget,
     textbook ones required to cite a source;
  5. temperature and throttling after the load.

  OKAE_PREFLIGHT_TEACHER_PW_FILE=/path/to/file python3 scripts/preflight.py [--base URL] [--out cert.md]

The teacher password is read from that file and never printed. Students' test PIN:
OKAE_BENCH_PIN (default 1234). Run it on a box no child is using.
"""
from __future__ import annotations

import json
import os
import sys
import time
import warnings
from datetime import datetime

warnings.filterwarnings("ignore")
import requests  # noqa: E402

BASE = next((sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == "--base"), "http://okae-dev.local:3000")
OUT = next((sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == "--out"), None)
PIN = os.environ.get("OKAE_BENCH_PIN", "1234")
BUDGET = {"textbook": (90, 240), "fast": (20, 75)}          # first word, whole answer (s)
lines: list[tuple[str, str, str]] = []


def check(ok: bool, what: str, detail: str):
    lines.append(("PASS" if ok else "FAIL", what, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {what}: {detail}", flush=True)
    return ok


def student(name):
    s = requests.Session(); s.get(BASE + "/", timeout=20); t = s.cookies.get("okae_csrf")
    r = s.post(BASE + "/api/auth/login", json={"name": name, "pin": PIN}, headers={"X-CSRF-Token": t}, timeout=60)
    return s if r.ok else None


def ask(s, text):
    H = {"X-CSRF-Token": s.cookies.get("okae_csrf") or ""}
    sid = s.post(BASE + "/api/chats/new", headers=H, json={}, timeout=20).json().get("session_id")
    t0 = time.time(); first = None; out = ""; src = 0
    with s.post(BASE + "/api/chat", json={"message": text}, headers=H, stream=True, timeout=(20, 900)) as r:
        if "json" in (r.headers.get("Content-Type") or ""):
            # A fixed reply (reviewed, computed, declined) is one JSON object, not a stream, and it IS the answer.
            out = (r.json() or {}).get("reply") or ""
            first = time.time() - t0
            if sid:
                s.delete(BASE + f"/api/chats/{sid}", headers=H, timeout=20)
            return first, time.time() - t0, src, out.strip()
        for raw in r.iter_lines(decode_unicode=True):
            if not raw or not raw.startswith("data:"):
                continue
            d = json.loads(raw[5:])
            if d.get("type") == "sources":
                src = len(d.get("sources") or [])
            elif d.get("type") == "delta":
                first = first or time.time() - t0; out += d.get("text", "")
            elif d.get("type") == "replace":
                out = d.get("text", "")
            elif d.get("type") == "done":
                break
    if sid:
        s.delete(BASE + f"/api/chats/{sid}", headers=H, timeout=20)
    return (first or 0), time.time() - t0, src, out.strip()


def main():
    started = datetime.now()
    # 1. warm
    w = {}
    for _ in range(90):
        try:
            w = requests.get(BASE + "/api/warmup", timeout=8).json()
            if w.get("ready"):
                break
        except Exception:  # noqa: BLE001
            pass
        time.sleep(10)
    check(bool(w.get("ready")), "Box warm", f"ready={w.get('ready')} after {w.get('elapsed_s')} s")

    # 2. teacher self-check
    pw_file = os.environ.get("OKAE_PREFLIGHT_TEACHER_PW_FILE")
    if pw_file and os.path.exists(pw_file):
        a = requests.Session(); a.get(BASE + "/admin", timeout=15); t = a.cookies.get("okae_csrf")
        r = a.post(BASE + "/api/admin/login", json={"name": os.environ.get("OKAE_PREFLIGHT_TEACHER", "teacher"),
                                                    "pin": open(pw_file).read().strip()},
                   headers={"X-CSRF-Token": t}, timeout=30)
        if check(r.ok, "Teacher sign-in", f"HTTP {r.status_code}"):
            j = a.post(BASE + "/api/admin/self-check", json={}, headers={"X-CSRF-Token": a.cookies.get("okae_csrf")},
                       timeout=300).json()
            for c in j.get("checks", []):
                check(c.get("status") == "ok", "Self-check · " + c.get("label", "?"), c.get("detail", ""))
    else:
        check(False, "Teacher self-check", "skipped: set OKAE_PREFLIGHT_TEACHER_PW_FILE")

    # 3 + 4. suggestions a student sees, then ask some of them for real
    for name, n_ask in (("Aanya Mehta", 2), ("Sofia Lopez", 2)):
        s = student(name)
        if not check(s is not None, f"Student sign-in ({name})", "demo PIN"):
            continue
        sug = s.get(BASE + "/api/suggestions", timeout=20).json().get("suggestions", [])
        # Spanish tap-to-ask questions are not published (decided 2026-11-15): the Spanish demo student sees none, by design.
        if name == "Sofia Lopez":
            check(len(sug) == 0, f"Tap-to-ask questions ({name})", f"{len(sug)} shown (none expected: Spanish questions are not published)")
        else:
            check(len(sug) >= 3, f"Tap-to-ask questions ({name})", f"{len(sug)} shown: " + "; ".join(x["text"][:40] for x in sug))
        # one quick and one textbook question when available
        picks = ([x for x in sug if x["mode"] == "fast"][:1] + [x for x in sug if x["mode"] == "textbook"][:1])[:n_ask]
        for x in picks:
            q = ("#fast " if x["mode"] == "fast" else "") + x["text"]
            try:
                first, total, src, text = ask(s, q)
            except Exception as e:  # noqa: BLE001
                check(False, f"Ask · {q[:50]}", f"error {e}")
                continue
            bf, bt = BUDGET[x["mode"]]
            ok = bool(text) and first <= bf and total <= bt and (x["mode"] == "fast" or src > 0)
            check(ok, f"Ask · {q[:50]}", f"first word {first:.0f} s (≤{bf}), whole {total:.0f} s (≤{bt}), "
                                         f"sources {src}, {len(text)} chars")
    # 5. heat after load
    th = {}
    try:
        th = requests.get(BASE + "/api/thermal", timeout=8).json()
    except Exception:  # noqa: BLE001
        pass
    t = th.get("temp_c")
    check(t is not None and t < 75, "Temperature after load", f"{t} °C (zone {th.get('zone')})")

    fails = [l for l in lines if l[0] == "FAIL"]
    head = (f"# Preflight certificate\n\nBox: {BASE}  \nRun: {started:%Y-%m-%d %H:%M} to {datetime.now():%H:%M}  \n"
            f"Result: **{'READY' if not fails else f'NOT READY ({len(fails)} failing)'}**\n\n| | Check | Measured |\n|---|---|---|\n")
    body = "".join(f"| {s} | {w} | {d.replace('|', '/')} |\n" for s, w, d in lines)
    if OUT:
        open(OUT, "w", encoding="utf-8").write(head + body)
    print("\nREADY" if not fails else f"\nNOT READY: {len(fails)} failing")
    sys.exit(0 if not fails else 1)


if __name__ == "__main__":
    main()
