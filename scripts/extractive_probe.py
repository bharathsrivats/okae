#!/usr/bin/env python3
"""Probe: answer from the textbook's own sentences, chosen by code, with no model writing anything.

    python3 scripts/extractive_probe.py SET.json OUT.jsonl   (run from a copy of the app with its library)
For each question: search the library as the tutor does; if the match is tight, return the 2 sentences of the top
passages that share the most question words, with their source; otherwise decline. Output has the bench_set shape
so scripts/grade_local.py can grade it. A probe for measuring, not a shipped feature."""
import json
import re
import sys
import time
from pathlib import Path

STOP = set("a an the is are was were of to in on at for and or what why how when who whom which does do did can i my me you your it its this that these those with as by from be been about tell explain between difference whats".split())


def words(t):
    return {w for w in re.findall(r"[a-z0-9']+", t.lower()) if w not in STOP and len(w) > 1}


def sentences(t):
    t = re.sub(r"\s+", " ", t)
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", t) if len(s.strip()) > 25]


def main():
    items = json.loads(Path(sys.argv[1]).read_text())["items"]
    out = Path(sys.argv[2])
    from app.main import app
    from app.services.rag import retrieve
    with app.app_context():
        for it in items:
            q = it["question"]
            t0 = time.time()
            r = retrieve(q)
            blocks = (r.get("context") or "").split("\n---\n")
            qw = words(q)
            scored = []
            for bi, b in enumerate(blocks[:4]):
                for s in sentences(b):
                    ov = len(qw & words(s))
                    if ov:
                        scored.append((ov / (1 + 0.15 * bi), bi, s))
            scored.sort(key=lambda x: -x[0])
            picks = []
            for sc, bi, s in scored:
                if s not in picks and (not picks or sc >= 1.5):
                    picks.append(s)
                if len(picks) == 2:
                    break
            src = [f"{x.get('source')} p{x.get('page')}" for x in (r.get("sources") or [])[:2]]
            if r.get("tightly_grounded") and picks and scored[0][0] >= 1.5:
                a = " ".join(picks) + f"\n\nFrom your textbook: {src[0] if src else ''}"
            else:
                a = "I couldn't find this in your textbooks, so I won't guess. Try asking with the words your lesson uses, or ask your teacher."
            rec = {"id": it["id"], "run": 1, "q": q, "a": a, "sources": src, "gated": a.startswith("I couldn't"),
                   "first_s": None, "stats": {}, "error": "", "total_s": round(time.time() - t0, 2)}
            with out.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
