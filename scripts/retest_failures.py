#!/usr/bin/env python3
"""Re-fire the 4 worst-failing Q&A turns from the classroom stress test, on
the configured production model (default: granite3.3:8b), to verify the
model-agnostic prompt fixes (placeholder strip, two-mode prompt, tightened
grounding, active-topic pin) actually move the needle.

We expect:
  - Boston Tea Party Q1: should NOT confidently cite a fake ship name; either
    correct facts ("Sons of Liberty boarded Dartmouth/Eleanor/Beaver in
    Boston Harbor") OR a clean "I don't know" if the model can't recall.
  - Boston Tea Party Q2: should NOT mention Wuthering Heights / Triangular
    Trade. Should be in GENERAL_KNOWLEDGE mode (no grounded sources) and
    answer about colonial taxation / representation.
  - 1/2 + 1/3: small-model maths is hard, but the answer should NOT include
    [Source] / [X] placeholder leaks. Math correctness depends on model swap.
  - Macbeth themes: should NOT have unfilled [Source]/[X] tokens; should
    either know the themes or refuse confidently.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import requests  # noqa: E402

BASE_URL = os.environ.get("BASE_URL", "http://localhost:3000")

# Use the existing test student so we have real history threading.
STUDENT_NAME = "STRESS-Marcus Johnson"
PIN = "1234"

TEST_TURNS = [
    ("Boston Tea Party — Q1",
     "What actually happened at the Boston Tea Party?"),
    ("Boston Tea Party — Q2 (the worst — Wuthering Heights drift)",
     "Was the Boston Tea Party really about tea or was it about something bigger?"),
    ("Fractions — Aanya's Q1 (the maths failure)",
     "I really don't understand how to add fractions. Like 1/2 + 1/3."),
    ("Macbeth — Q1 (the placeholder leak)",
     "What are the main themes in Shakespeare's Macbeth?"),
]


def stream_chat(sess, message: str) -> dict:
    t0 = time.monotonic()
    sources, assembled, nudge = [], "", None
    try:
        r = sess.post(BASE_URL + "/api/chat",
                      json={"message": message},
                      stream=True, timeout=600)
        if r.status_code != 200:
            return {"reply": "", "sources": [], "grounded": False,
                    "latency_ms": int((time.monotonic() - t0) * 1000),
                    "error": f"HTTP {r.status_code}"}
        for line in r.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data: "):
                continue
            try:
                payload = json.loads(line[6:])
            except json.JSONDecodeError:
                continue
            t = payload.get("type")
            if t == "sources":
                sources = payload.get("sources", []) or []
            elif t == "delta":
                assembled += payload.get("text", "")
            elif t == "replace":
                assembled = payload.get("text", "")
            elif t == "nudge":
                nudge = payload.get("concept")
            elif t == "done":
                break
    except requests.RequestException as e:
        return {"reply": "", "sources": [], "grounded": False,
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "error": f"requests: {e}"}
    grounded = bool(sources) and any(s.get("distance", 99) <= 0.20
                                     for s in sources)
    return {"reply": assembled, "sources": sources, "grounded": grounded,
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "error": None, "nudge": nudge}


def main() -> int:
    sess = requests.Session()
    # Login (student already exists from previous stress test)
    r = sess.post(BASE_URL + "/api/auth/login",
                  json={"name": STUDENT_NAME, "pin": PIN}, timeout=30)
    if r.status_code != 200:
        print(f"login failed: {r.status_code} {r.text[:200]}")
        return 1
    print(f"logged in as {STUDENT_NAME}\n")

    transcript_lines = ["# Re-test transcript (after prompt fixes)\n"]
    for label, q in TEST_TURNS:
        # Open a fresh thread so each test is isolated.
        new = sess.post(BASE_URL + "/api/chats/new", timeout=30).json()
        sid = new.get("session_id")
        print(f"=== {label}  [session #{sid}] ===")
        print(f"Q: {q}")
        result = stream_chat(sess, q)
        flag = "GROUNDED" if result["grounded"] else "general "
        n = len(result["sources"])
        print(f"  -> {result['latency_ms']}ms  [{flag}]  {n} sources")
        if result["error"]:
            print(f"  ERROR: {result['error']}")
        # Hunt for placeholder leaks specifically
        leaks = []
        for needle in ("[Source]", "[X]", "[Title]", "[chapter]", "[Y]",
                       "[insert citation]", "According to [", "(Source: ?,"):
            if needle in (result["reply"] or ""):
                leaks.append(needle)
        if leaks:
            print(f"  ⚠️  PLACEHOLDER LEAKS DETECTED: {leaks}")
        else:
            print("  ✓ no placeholder leaks")
        print(f"  reply ({len(result['reply'])} chars):")
        # First 600 chars + last 200 chars to see opening AND closing.
        rep = result["reply"]
        if len(rep) > 800:
            print("    " + rep[:600].replace("\n", "\n    "))
            print("    [...]")
            print("    " + rep[-200:].replace("\n", "\n    "))
        else:
            print("    " + rep.replace("\n", "\n    "))
        print()

        transcript_lines.append(f"\n## {label}\n\n**Q:** {q}\n\n")
        transcript_lines.append(f"**A** ({result['latency_ms']}ms · "
                                f"{'grounded' if result['grounded'] else 'general'} · "
                                f"{n} sources):\n\n{result['reply']}\n")
        if leaks:
            transcript_lines.append(f"\n⚠️  Placeholder leaks: {leaks}\n")

    out = REPO_ROOT / "logs" / "retest_after_fixes.md"
    out.write_text("".join(transcript_lines))
    print(f"\nWrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
