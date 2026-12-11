#!/usr/bin/env python3
"""Classroom simulator: students ARRIVE the way a class does, not one request after another.

scripts/stress_test_classroom.py and scripts/box_regression.py both wait for each answer
before sending the next question, which hides the real load (load-testing tools call this
coordinated omission). Here every simulated student runs on its own clock: signs in, waits a
"think time", asks, reads the answer, thinks again. The box answers one question at a time,
so what we measure is what a child at the back of the queue lives through.

Shapes:
  demo     2 stations, one student each, a question every 30-60 s after the last answer
  bell     6 students sign in within 2 minutes, 3 questions each (start of a lesson)
  trickle  4 students over 20 minutes, 2 questions each
  soak     4 students, 20 questions each, short think time: hours of continuous load

Per question it records: queue position reported by the box ("N ahead"), whether that was
true, first-word and whole-answer time, sources, and silent failures (no reply, error,
empty text). Uses the demo students and their test PIN (OKAE_BENCH_PIN, default 1234) on a
DEV box. Never point it at a box serving children: it measures latency and fills the queue.

  python3 scripts/classroom_sim.py SHAPE OUT.json [--base http://okae-dev.local:3000]
"""
from __future__ import annotations

import json
import os
import random
import sys
import threading
import time
import warnings

warnings.filterwarnings("ignore")
import requests  # noqa: E402

_args = [a for a in sys.argv[1:] if not a.startswith("--")]
BASE = next((sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == "--base"), "http://okae-dev.local:3000")
PIN = os.environ.get("OKAE_BENCH_PIN", "1234")

EN_Q = ["#fast What is the water cycle?", "How do you add the fractions 1/2 and 1/3?",
        "#fast Who wrote Pride and Prejudice?", "State the Pythagorean theorem and give an example with a 3-4-5 triangle.",
        "#fast What causes the seasons on Earth?", "What is the difference between an acid and a base?"]
ES_Q = ["#fast ¿Qué es el ciclo del agua?", "¿Cómo se suman las fracciones 1/2 y 1/3?",
        "¿Qué es la democracia?", "#fast ¿Qué causa las estaciones del año en la Tierra?"]
STUDENTS = [("Sofia Lopez", ES_Q), ("Aanya Mehta", EN_Q), ("Marcus Johnson", EN_Q), ("Priya Sharma", EN_Q),
            ("Diego Ramirez", ES_Q), ("Emma Williams", EN_Q)]
SHAPES = {
    "demo":    {"students": 2, "arrive_s": 5,    "questions": 4, "think": (30, 60)},
    "bell":    {"students": 6, "arrive_s": 120,  "questions": 3, "think": (20, 45)},
    "trickle": {"students": 4, "arrive_s": 1200, "questions": 2, "think": (60, 180)},
    # Soak: four students keep the box busy for hours (about 80 answers at ~2 min each on a Pi).
    # What it is for: heat, memory and the queue after hours of continuous use, not one answer.
    "soak":    {"students": 4, "arrive_s": 120,  "questions": 20, "think": (15, 40)},
    # Short overload check (about 30 minutes): the same pressure as the soak, long enough to see
    # the queue order, the wait message and whether anyone is signed out.
    "burst":   {"students": 4, "arrive_s": 60,   "questions": 6,  "think": (15, 40)},
}

_lock = threading.Lock()
rows: list[dict] = []
in_flight = {"n": 0}


def student(name, bank, cfg, start_at, seed):
    rnd = random.Random(seed)
    time.sleep(max(0.0, start_at - time.time()))
    s = requests.Session()
    try:
        s.get(BASE + "/", timeout=20); t = s.cookies.get("okae_csrf")
        r = s.post(BASE + "/api/auth/login", json={"name": name, "pin": PIN}, headers={"X-CSRF-Token": t}, timeout=60)
        if not r.ok:
            with _lock:
                rows.append({"who": name, "error": f"login {r.status_code}"})
            return
    except Exception as e:  # noqa: BLE001
        with _lock:
            rows.append({"who": name, "error": f"login {e}"})
        return
    H = lambda: {"X-CSRF-Token": s.cookies.get("okae_csrf") or t}
    qs = [rnd.choice(bank) for _ in range(cfg["questions"])] if cfg["questions"] > len(bank) \
        else rnd.sample(bank, cfg["questions"])
    for q in qs:
        with _lock:
            others = in_flight["n"]
            in_flight["n"] += 1
        rec = {"who": name, "q": q, "sent_at": round(time.time(), 1), "others_in_flight": others,
               "reported_ahead": None, "first_s": None, "total_s": None, "chars": 0, "sources": 0, "error": None}
        t0 = time.time(); text = ""
        try:
            with s.post(BASE + "/api/chat", json={"message": q}, headers=H(), stream=True, timeout=(20, 1800)) as r:
                if r.status_code == 401:
                    # signed out (idle limit): a child signs in again; count it, then carry on
                    rec["signed_out"] = True
                    s.get(BASE + "/", timeout=20)
                    t = s.cookies.get("okae_csrf")
                    s.post(BASE + "/api/auth/login", json={"name": name, "pin": PIN}, headers={"X-CSRF-Token": t}, timeout=60)
                    r.close()
                    r = s.post(BASE + "/api/chat", json={"message": q}, headers=H(), stream=True, timeout=(20, 1800))
                if r.status_code != 200:
                    rec["error"] = f"http {r.status_code}"
                for raw in r.iter_lines(decode_unicode=True):
                    if not raw or not raw.startswith("data:"):
                        continue
                    d = json.loads(raw[5:]); ty = d.get("type")
                    if ty == "queued" and rec["reported_ahead"] is None:
                        rec["reported_ahead"] = d.get("ahead")
                    elif ty == "sources":
                        rec["sources"] = len(d.get("sources") or [])
                    elif ty == "delta":
                        rec["first_s"] = rec["first_s"] or round(time.time() - t0, 1); text += d.get("text", "")
                    elif ty == "replace":
                        text = d.get("text", "")
                    elif ty == "error":
                        rec["error"] = (d.get("message") or "error")[:80]
                    elif ty == "done":
                        break
        except Exception as e:  # noqa: BLE001
            rec["error"] = str(e)[:120]
        rec["total_s"] = round(time.time() - t0, 1); rec["chars"] = len(text.strip())
        if not rec["error"] and rec["chars"] < 20:
            rec["error"] = "silent: no answer text"
        with _lock:
            in_flight["n"] -= 1
            rows.append(rec)
        print(f"{name[:12]:12} ahead={rec['reported_ahead']} first={rec['first_s']} total={rec['total_s']} "
              f"src={rec['sources']} err={rec['error']} | {q[:50]}", flush=True)
        time.sleep(rnd.uniform(*cfg["think"]))


def main():
    shape, out = _args[0], _args[1]
    cfg = SHAPES[shape]
    t0 = time.time()
    threads = []
    for i in range(cfg["students"]):
        name, bank = STUDENTS[i]
        at = t0 + (cfg["arrive_s"] * i / max(1, cfg["students"] - 1) if cfg["students"] > 1 else 0)
        th = threading.Thread(target=student, args=(name, bank, cfg, at, 1000 + i), daemon=True)
        th.start(); threads.append(th)
    for th in threads:
        th.join()
    wall = time.time() - t0
    ok = [r for r in rows if not r.get("error")]
    firsts = sorted(r["first_s"] for r in ok if r.get("first_s"))
    pct = lambda xs, p: xs[min(len(xs) - 1, int(p * len(xs)))] if xs else None
    summary = {"shape": shape, "students": cfg["students"], "asked": len([r for r in rows if "q" in r]),
               "answered": len(ok), "errors": [r for r in rows if r.get("error")],
               "first_word_s": {"p50": pct(firsts, 0.5), "p90": pct(firsts, 0.9), "max": firsts[-1] if firsts else None},
               "answers_per_hour": round(3600 * len(ok) / wall, 1) if wall else None, "wall_s": round(wall),
               "queue_message_shown_when_waiting": sum(1 for r in ok if r["others_in_flight"] and r["reported_ahead"]),
               "waited_behind_others": sum(1 for r in ok if r["others_in_flight"]),
               "signed_out_mid_session": sum(1 for r in rows if r.get("signed_out"))}
    json.dump({"summary": summary, "rows": rows}, open(out, "w"), ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
