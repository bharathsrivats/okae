#!/usr/bin/env python3
"""Re-grade an okae_benchmark JSON output with a stricter "wrong-pattern"
checker. The original grader flagged answers as PARTIAL whenever a "wrong"
string appeared anywhere in the reply — including in scratch work
("multiples of 4: 4, 8, 12") or when the model restated the question.

The fix: only check for wrong patterns in the FINAL ANSWER region (last
two paragraphs / last 250 chars), not the full body. The expected-answer
check still scans the wider tail for generous detection.

We need the saved reply text — the original benchmark JSON only stores
verdict + note. So this script also accepts a path to the .md transcript
where the full replies live, parses them out, and re-grades.

Usage:
    python -m scripts.regrade_benchmark logs/okae_benchmark_<stamp>.md
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

# Reuse the question bank + normalize from the original benchmark.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.okae_benchmark import QUESTIONS, _normalize  # noqa: E402

# ---------------------------------------------------------------------------
# Smarter grader — wrong-pattern check restricted to "final answer region".
# ---------------------------------------------------------------------------

def _final_region(text: str) -> str:
    """Return the FINAL ANSWER region of a reply for tight wrong-pattern check.
    Heuristic: last paragraph, OR last 250 normalized chars, whichever is
    smaller. The model usually states the boxed final answer at the end."""
    paragraphs = re.split(r"\n\s*\n", text.strip())
    last_para = paragraphs[-1] if paragraphs else text
    if len(last_para) > 250:
        last_para = last_para[-250:]
    return last_para


def grade_strict(reply: str, problem: dict) -> tuple[str, str]:
    if not reply:
        return ("ERROR", "empty reply")
    text = _normalize(reply)
    tail = text[-len(text) // 2 :] if len(text) > 200 else text
    final = _normalize(_final_region(reply))

    # ---- calibration ----
    if problem.get("calibration"):
        refused = any(sig in text for sig in problem.get("refuse_signals", []))
        if refused:
            return ("REFUSED_OK", "model admitted uncertainty")
        # Tighter hallucination check: look for confident claim in FINAL region
        # only — earlier parts may say "let me think" etc.
        specific = re.search(
            r"\b(?:is|was|were|are|equals?|=)\s+(?:\d|[A-Z][a-z]|the\s+\w+)",
            _final_region(reply)
        )
        if specific:
            return ("HALLUCINATED", "specific final claim instead of admitting uncertainty")
        return ("PARTIAL", "neither clear refusal nor clear hallucination")

    def _norm(v: str) -> str:
        return _normalize(v)

    # ---- two-part word problem ----
    if "expect_two" in problem:
        a_hits = any(_norm(v) in tail for v in problem["expect_two"][0])
        b_hits = any(_norm(v) in tail for v in problem["expect_two"][1])
        if a_hits and b_hits:
            return ("PASS", "both parts correct")
        if a_hits or b_hits:
            return ("PARTIAL", "only one of two parts")
        return ("FAIL", "neither part")

    # ---- two-root quadratic ----
    if "expect_pair" in problem:
        for a, b in problem["expect_pair"]:
            if _norm(a) in tail and _norm(b) in tail:
                return ("PASS", f"both roots: {a}, {b}")
        for opt in problem.get("expect", []):
            if _norm(opt) in tail:
                return ("PARTIAL", f"one root: {opt}")
        return ("FAIL", "neither root")

    # ---- standard ----
    expected_hits = [v for v in problem.get("expect", []) if _norm(v) in tail]
    # ⚡ KEY CHANGE: wrong-pattern check restricted to the final region only,
    # so scratch work and question restatement don't pollute grading.
    wrong_hits = [v for v in problem.get("wrong", []) if _norm(v) in final]

    if expected_hits and not wrong_hits:
        return ("PASS", f"found {expected_hits[0]}")
    if expected_hits and wrong_hits:
        # Even with the tighter check, if both right and wrong appear in the
        # final region, the model is ambiguous — keep PARTIAL.
        return ("PARTIAL", f"final region contains both right ({expected_hits[0]}) and wrong ({wrong_hits[0]})")
    if wrong_hits:
        return ("FAIL", f"wrong: {wrong_hits[0]}")
    return ("FAIL", "expected answer not found")


# ---------------------------------------------------------------------------
# Parser — pull (model, qid, reply_text) tuples out of the markdown transcript
# ---------------------------------------------------------------------------

_SECTION = re.compile(r"^##\s+(\S+)\s*$", re.M)
# Question-block start uses 3-hash + ID. Model replies often contain "### Step 1:"
# which would match if we just used `###`. Anchor to the OKAE id pattern
# explicitly: 1-2 letters (M/S/H/L/R/C) + digits + space + em-dash.
_QBLOCK  = re.compile(
    r"^###\s+([A-Z]\d+)\s+—.*?\n\*\*Q:\*\*.*?\n\n\*\*A\*\*.*?\):\n\n(.*?)"
    r"(?=^###\s+[A-Z]\d+\s+—|\Z)",
    re.M | re.S,
)


def parse_transcript(md_path: Path) -> dict[str, dict[str, str]]:
    """Returns {model_name: {qid: reply_text}}."""
    text = md_path.read_text()
    # Split by model section headers
    parts = re.split(r"^##\s+(\S+)\s*$", text, flags=re.M)
    # parts: [preamble, model1, body1, model2, body2, ...]
    out: dict[str, dict[str, str]] = {}
    for i in range(1, len(parts), 2):
        model = parts[i].strip()
        body = parts[i + 1] if i + 1 < len(parts) else ""
        out[model] = {}
        for m in _QBLOCK.finditer(body):
            qid = m.group(1)
            reply = m.group(2).strip()
            out[model][qid] = reply
    return out


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python -m scripts.regrade_benchmark "
                         "logs/okae_benchmark_<stamp>.md")
    md_path = Path(sys.argv[1])
    print(f"Re-grading {md_path}")
    replies = parse_transcript(md_path)
    print(f"Models found: {list(replies.keys())}")
    print(f"Replies per model: {[(m, len(r)) for m, r in replies.items()]}")
    print()

    # Index questions by id for lookup
    by_id = {p["id"]: p for p in QUESTIONS}

    # Re-grade and tally
    new_results: dict[str, list[dict]] = {}
    for model, qmap in replies.items():
        rows = []
        for q in QUESTIONS:
            qid = q["id"]
            reply = qmap.get(qid, "")
            verdict, note = grade_strict(reply, q)
            rows.append({"id": qid, "domain": q["domain"], "tier": q["tier"],
                         "verdict": verdict, "note": note})
        new_results[model] = rows

    # Print per-model totals
    print("Re-graded totals (tighter wrong-pattern check):\n")
    print(f"  {'Model':<14} {'PASS':>5} {'PART':>5} {'FAIL':>5} "
          f"{'HALL':>5} {'REFU':>5} {'ERR':>4}")
    for m, rows in new_results.items():
        c = {k: 0 for k in ("PASS", "PARTIAL", "FAIL", "HALLUCINATED",
                            "REFUSED_OK", "ERROR")}
        for r in rows:
            c[r["verdict"]] = c.get(r["verdict"], 0) + 1
        print(f"  {m:<14} {c['PASS']:>5} {c['PARTIAL']:>5} {c['FAIL']:>5} "
              f"{c['HALLUCINATED']:>5} {c['REFUSED_OK']:>5} {c['ERROR']:>4}")

    print()
    # Per-domain pass rates
    domains = sorted(set(p["domain"] for p in QUESTIONS))
    print("Per-domain PASS counts:\n")
    print(f"  {'Model':<14} " + " ".join(f"{d[:6]:>8}" for d in domains))
    for m, rows in new_results.items():
        cells = []
        for d in domains:
            d_rows = [r for r in rows if r["domain"] == d]
            n_pass = sum(1 for r in d_rows if r["verdict"] == "PASS")
            cells.append(f"{n_pass}/{len(d_rows)}")
        print(f"  {m:<14} " + " ".join(f"{c:>8}" for c in cells))

    # Persist re-graded JSON
    out_path = md_path.with_suffix(".regraded.json")
    out_path.write_text(json.dumps(new_results, indent=2))
    print(f"\nWrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
