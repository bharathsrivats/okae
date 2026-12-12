#!/usr/bin/env python3
"""Run a question set through the real /api/chat route, one fresh chat per question, N times.

    python3 scripts/bench_set.py SET.json OUT.jsonl --base http://127.0.0.1:3978 --repeats 3
SET.json: {"items": [{"id", "question", "lang"?, "mode"?: "fast"}]}
Records the answer, sources and timings. It grades nothing: a person or a blind grader reads them.
Resumes an existing OUT.jsonl. Stops cleanly at BENCH_DEADLINE (epoch seconds). Refuses a base address that is not this computer.
"""
import argparse
import json
import os
import time
from pathlib import Path
from urllib.parse import urlparse

import requests


def read_frames(lines, rec, start):
    """Fold the SSE frames of one answer into rec. An `error` frame is the app saying the turn failed (profile run
    2026-12-11, P097: the engine dropped mid-answer and the partial text was graded as an answer): it is recorded as an
    error, so the row is re-run on resume and never graded as an answer."""
    for raw in lines:
        if not raw or not raw.startswith("data:"):
            continue
        d = json.loads(raw[5:])
        kind = d.get("type")
        if kind == "sources":
            rec["sources"] = [f"{x.get('source')} p{x.get('page')}" for x in d.get("sources", [])]
        elif kind == "delta":
            rec["first_s"] = rec["first_s"] or round(time.time() - start, 2)
            rec["a"] += d["text"]
        elif kind == "replace":
            rec["a"] = d["text"]
        elif kind == "stats":
            rec["stats"] = d
        elif kind == "error":
            rec["error"] = ("app error frame: " + str(d.get("text") or ""))[:200]
        elif kind == "done":
            break
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set_file")
    ap.add_argument("out")
    ap.add_argument("--base", default="http://127.0.0.1:3978")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--student", default="DEMO-Marcus Johnson")
    args = ap.parse_args()
    if urlparse(args.base).hostname not in ("127.0.0.1", "localhost"):
        ap.error("this runner is for the local simulation only")

    out = Path(args.out)
    done = set()
    if out.exists():
        done = {(r["id"], r["run"]) for r in map(json.loads, out.read_text().splitlines()) if not r["error"]}

    s = requests.Session()
    s.get(args.base + "/", timeout=30)

    def headers():
        return {"X-CSRF-Token": s.cookies.get("okae_csrf", "")}

    pin = os.environ.get("OKAE_BENCH_PIN", "1234")   # the public demo-seed PIN, local copy only
    login = s.post(args.base + "/api/auth/login", json={"name": args.student, "pin": pin},
                   headers=headers(), timeout=60)
    login.raise_for_status()

    items = json.loads(Path(args.set_file).read_text())["items"]
    for run in range(1, args.repeats + 1):
        for item in items:
            if (item["id"], run) in done:
                continue
            if time.time() > float(os.environ.get("BENCH_DEADLINE") or "inf"):
                print("time slice used up; run again to resume", flush=True)
                return
            sid = s.post(args.base + "/api/chats/new", headers=headers(), json={}, timeout=60).json().get("session_id")
            message = ("#fast " if item.get("mode") == "fast" else "") + item["question"]
            rec = {"id": item["id"], "run": run, "q": message, "a": "", "sources": [], "gated": False,
                   "first_s": None, "stats": {}, "error": ""}
            start = time.time()
            try:
                with s.post(args.base + "/api/chat", json={"message": message}, headers=headers(),
                            stream=True, timeout=(30, 900)) as r:
                    r.raise_for_status()
                    if "event-stream" not in r.headers.get("Content-Type", ""):
                        body = r.json()   # answered by a code gate before the model
                        rec["gated"] = True
                        rec["a"] = body.get("reply") or body.get("message") or body.get("text") or json.dumps(body)
                    else:
                        read_frames(r.iter_lines(decode_unicode=True), rec, start)
                if not rec["a"].strip() and not rec["error"]:
                    rec["error"] = "empty answer"
            except Exception as exc:   # a failed turn is a result, recorded as one
                rec["error"] = f"{type(exc).__name__}: {exc}"[:200]
            rec["total_s"] = round(time.time() - start, 2)
            with out.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            if sid:
                s.delete(f"{args.base}/api/chats/{sid}", headers=headers(), timeout=60)
            print(f"run {run} {item['id']} {rec['total_s']}s src={len(rec['sources'])} {rec['error']}", flush=True)


if __name__ == "__main__":
    main()
