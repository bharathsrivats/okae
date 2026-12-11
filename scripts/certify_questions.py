#!/usr/bin/env python3
"""Turn measured runs + graded answers into the suggested-question bank's statuses.

Inputs:
  - the bank, app/data/suggested_questions.json (questions with text, lang, mode);
  - one or more run files from scripts/box_regression.py (each answer, its timings, sources);
  - a verdicts file: {"<run label>|<question as asked>": "correct" | "minor" | "major"},
    written by whoever READ the answers (blind to the run label). The key-fact check in the
    run file is only a floor and never certifies anything on its own.

Rules, per question and mode:
  confirmed   graded in >= 2 runs, every one "correct", every textbook-mode run cited a source,
              and the median first word is within budget (textbook 90 s, quick 20 s);
  acceptable  graded in >= 2 runs and none "major";
  rejected    any run "major";
  candidate   fewer than 2 graded runs.
Only confirmed and acceptable are ever shown to a student (app/services/suggestions.py).

  python3 scripts/certify_questions.py BANK.json VERDICTS.json RUN1.json [RUN2.json ...]
"""
from __future__ import annotations

import json
import statistics
import sys
from datetime import date

BUDGET_FIRST_S = {"textbook": 90.0, "fast": 20.0}


def _key(rec: dict) -> tuple[str, str, str]:
    q = rec["q"].strip()
    mode = "fast" if q.startswith("#fast") else "textbook"
    text = q[len("#fast"):].strip() if mode == "fast" else q
    lang = "es" if str(rec.get("who", "")).startswith("Sofia") or rec.get("lang") == "es" else "en"
    return text, lang, mode


def certify(bank: dict, verdicts: dict, runs: list[list[dict]], today: str | None = None) -> dict:
    seen: dict[tuple, list[dict]] = {}
    for run in runs:
        for rec in run:
            if rec.get("block") == "warm" or "q" not in rec:
                continue
            v = verdicts.get(f"{rec.get('label')}|{rec['q']}")
            if v not in ("correct", "minor", "major"):
                continue                       # an answer nobody read does not count
            seen.setdefault(_key(rec), []).append({**rec, "verdict": v})
    for q in bank["questions"]:
        graded = seen.get((q["text"], q["lang"], q["mode"]), [])
        vs = [g["verdict"] for g in graded]
        firsts = [g.get("first_s") or 0 for g in graded]
        grounded = sum(1 for g in graded if (g.get("n_sources") or 0) > 0)
        med_first = round(statistics.median(firsts), 1) if firsts else None
        if "major" in vs:
            status = "rejected"
        elif len(vs) < 2:
            status = "candidate"
        elif (all(v == "correct" for v in vs)
              and (q["mode"] == "fast" or grounded == len(vs))
              and med_first is not None and med_first <= BUDGET_FIRST_S[q["mode"]]):
            status = "confirmed"
        else:
            status = "acceptable"
        q["status"] = status
        q["first_word_s"] = med_first
        q["evidence"] = {"runs": len(vs), "correct": vs.count("correct"), "minor": vs.count("minor"),
                         "major": vs.count("major"), "grounded_runs": grounded,
                         "median_total_s": round(statistics.median([g.get("total_s") or 0 for g in graded]), 1) if graded else None,
                         "run_labels": sorted({g.get("label") for g in graded}),
                         "certified_on": today or date.today().isoformat()}
    return bank


def main():
    bank_p, verdicts_p, *run_ps = sys.argv[1:]
    bank = json.load(open(bank_p, encoding="utf-8"))
    verdicts = json.load(open(verdicts_p, encoding="utf-8"))
    runs = [json.load(open(p, encoding="utf-8")) for p in run_ps]
    certify(bank, verdicts, runs)
    open(bank_p, "w", encoding="utf-8").write(json.dumps(bank, ensure_ascii=False, indent=1) + "\n")
    from collections import Counter
    print(dict(Counter((q["lang"], q["mode"], q["status"]) for q in bank["questions"])))


if __name__ == "__main__":
    main()
