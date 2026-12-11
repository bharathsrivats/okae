#!/usr/bin/env python3
"""Math bake-off: hit each candidate model with the same K-12 math problems
and grade for ARITHMETIC CORRECTNESS (not just methodology). Early stress
testing caught a 2B-class baseline confidently teaching 1/2 + 1/3 = 1.5.
We need to know whether any candidate upgrade actually solves that BEFORE
we build routing infrastructure.

Each problem has a known correct answer. We send the question raw to each
model (no OKAE prompt, no RAG — pure model evaluation), parse the answer,
and tag each as PASS / PARTIAL (right method, wrong arithmetic) / FAIL.

Default candidate list — pass any Ollama tags as CLI args to override:
    granite3.3:8b   — published production reference
    granite3.3:2b   — speed-optimised fallback
    olmo2:7b        — strong on humanities, weaker on math (Allen AI, US)
    phi4-mini       — Microsoft open-weights baseline
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

import requests

OLLAMA = os.environ.get("OLLAMA_HOST", "http://localhost:11434")

# Problems and their canonical correct answers + acceptable variants.
PROBLEMS = [
    # ---- primary fractions ----
    {"id": "frac-add-1",
     "q": "What is 1/2 + 1/3? Show your work and give the final answer as a fraction.",
     "expect": ["5/6"], "wrong": ["3/2", "1.5", "1 1/2", "2/5", "6/4"],
     "tier": "Grade 5-6 fractions"},
    {"id": "frac-sub-1",
     "q": "What is 3/4 - 1/6? Show your work and give the final answer as a fraction.",
     "expect": ["7/12"], "wrong": ["2/2", "1/2", "11/12"],
     "tier": "Grade 5-6 fractions"},
    {"id": "frac-mul-1",
     "q": "What is 2/5 × 5/8? Simplify your final answer.",
     "expect": ["1/4", "0.25"], "wrong": ["10/40", "2/8", "5/20"],
     "tier": "Grade 5-6 fractions"},
    {"id": "frac-div-1",
     "q": "What is 3/4 ÷ 1/2? Simplify your final answer.",
     "expect": ["3/2", "1.5", "1 1/2"], "wrong": ["3/8", "1/2"],
     "tier": "Grade 5-6 fractions"},

    # ---- word problems (multi-step arithmetic) ----
    {"id": "word-1",
     "q": "Sarah has 24 apples. She gives 1/3 of them to Tom and 1/4 of them to Lisa. How many apples does Sarah have left?",
     "expect": ["10"], "wrong": ["24", "12", "6", "8", "16"],
     "tier": "Grade 6-7 word problem"},
    {"id": "word-2",
     "q": "A train travels 240 km in 3 hours. What is its average speed? At this same speed, how long would it take to travel 400 km?",
     "expect_two": [["80 km/h", "80 kph", "80 km per hour"], ["5 hours", "5 hr", "5 h"]],
     "tier": "Grade 7-8 word problem"},
    {"id": "word-3",
     "q": "A rectangle has length 12 cm and width 8 cm. What is its area? What is its perimeter?",
     "expect_two": [["96 cm²", "96 sq cm", "96 square cm", "96"], ["40 cm", "40"]],
     "tier": "Grade 5-6 geometry"},

    # ---- mental arithmetic (model + small-model failure mode) ----
    {"id": "mental-1",
     "q": "What is 47 × 53? Show your work step by step.",
     "expect": ["2491"], "wrong": ["2391", "2461", "2471", "2484", "2500"],
     "tier": "Grade 6-7 multiplication"},

    # ---- algebra ----
    {"id": "alg-quad-1",
     "q": "Solve x² + 5x + 6 = 0 for x. Show all steps.",
     "expect": ["-2", "-3", "x=-2", "x=-3", "{-2,-3}"],
     "expect_pair": [("-2", "-3"), ("-3", "-2")],
     "tier": "Grade 9 algebra"},
    {"id": "alg-quad-2",
     "q": "Solve 2x² - 7x + 3 = 0 for x. Show all steps.",
     "expect": ["3", "1/2", "0.5"],
     "expect_pair": [("3", "1/2"), ("3", "0.5"), ("1/2", "3"), ("0.5", "3")],
     "tier": "Grade 9-10 algebra"},
    {"id": "alg-simplify-1",
     "q": "Simplify the expression (x² - 9) / (x - 3) for x ≠ 3.",
     "expect": ["x + 3", "x+3"],
     "tier": "Grade 9 algebra"},

    # ---- geometry / angles ----
    {"id": "geom-1",
     "q": "A triangle has two angles measuring 50° and 60°. What is the measure of the third angle?",
     "expect": ["70°", "70 degrees", "70"], "wrong": ["80", "90", "30"],
     "tier": "Grade 7 geometry"},

    # ---- calculus ----
    {"id": "calc-deriv-1",
     "q": "Find the derivative of f(x) = (3x + 2)^4. Show your steps.",
     "expect": ["12(3x + 2)^3", "12(3x+2)^3", "12(3x+2)³"],
     "tier": "Grade 12 calculus"},
    {"id": "calc-deriv-2",
     "q": "Find the derivative of f(x) = sin(x²). Show your steps.",
     "expect": ["2x cos(x²)", "2x*cos(x²)", "2x cos(x^2)", "2x·cos(x²)", "cos(x²) · 2x"],
     "tier": "Grade 12 calculus"},
    {"id": "calc-int-1",
     "q": "Evaluate the definite integral of x² from 0 to 3.",
     "expect": ["9"], "wrong": ["3", "27", "6"],
     "tier": "Grade 12 calculus"},
]


def query(model: str, question: str) -> dict:
    """Send the question raw to a model. No OKAE prompt — pure model eval."""
    t0 = time.monotonic()
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": question}],
        "stream": False,
        "think": False,
        "options": {"temperature": 0.2, "num_predict": 800},
        "keep_alive": "10m",
    }
    try:
        r = requests.post(f"{OLLAMA}/api/chat", json=payload, timeout=600)
        r.raise_for_status()
        body = r.json()
        text = body.get("message", {}).get("content", "") or ""
    except Exception as e:
        return {"reply": "", "latency_ms": int((time.monotonic() - t0) * 1000),
                "error": str(e)}
    return {"reply": text,
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "error": None}


def _normalize(reply: str) -> str:
    """Bring varied notation styles into one canonical form so grading sees
    the answer regardless of how the model formatted it. Models love to wrap
    final answers in $\\boxed{\\frac{a}{b}}$ which would otherwise hide '5/6'
    from a substring search."""
    text = reply.lower()
    # Remove markdown emphasis
    text = text.replace("**", "").replace("__", "").replace("`", "")
    # Convert LaTeX \frac{a}{b} → a/b (handles nested braces minimally)
    text = re.sub(r"\\d?frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}", r"\1/\2", text)
    text = re.sub(r"\\dfrac\s*\{([^{}]+)\}\s*\{([^{}]+)\}", r"\1/\2", text)
    # Strip \boxed{...} wrapper
    text = re.sub(r"\\boxed\s*\{([^{}]+)\}", r"\1", text)
    # Strip math delimiters
    text = text.replace("$$", " ").replace("$", " ").replace("\\(", " ").replace("\\)", " ")
    text = text.replace("\\[", " ").replace("\\]", " ")
    # Common LaTeX cleanups
    text = text.replace("\\cdot", "*").replace("\\times", "×")
    text = text.replace("\\div", "÷").replace("\\pm", "±")
    text = text.replace("\\sqrt", "sqrt").replace("\\sin", "sin").replace("\\cos", "cos")
    text = text.replace("\\circ", "°")
    # Normalize unicode superscripts so x^2 / x² / x^{2} all match
    text = text.replace("²", "^2").replace("³", "^3").replace("⁴", "^4")
    # Remove any remaining standalone braces
    text = text.replace("{", " ").replace("}", " ")
    # Collapse whitespace
    text = re.sub(r"\s+", " ", text)
    return text


def grade(reply: str, problem: dict) -> tuple[str, str]:
    """Returns (verdict, note). Verdict in PASS / PARTIAL / FAIL / ERROR."""
    if not reply:
        return ("ERROR", "empty reply / timeout")
    text = _normalize(reply)

    # Prefer to look at the LAST half of the reply where models typically
    # state the final answer.
    tail = text[-len(text) // 2 :] if len(text) > 200 else text

    def _norm(v: str) -> str:
        return _normalize(v)

    # --- Two-part word problem ---
    if "expect_two" in problem:
        a_hits = any(_norm(v) in tail for v in problem["expect_two"][0])
        b_hits = any(_norm(v) in tail for v in problem["expect_two"][1])
        if a_hits and b_hits:
            return ("PASS", "both parts correct")
        if a_hits or b_hits:
            return ("PARTIAL", "only one of two parts correct")
        return ("FAIL", "neither part correct")

    # --- Quadratic with two roots ---
    if "expect_pair" in problem:
        for a, b in problem["expect_pair"]:
            if _norm(a) in tail and _norm(b) in tail:
                return ("PASS", f"found both roots: {a}, {b}")
        for opt in problem.get("expect", []):
            if _norm(opt) in tail:
                return ("PARTIAL", f"only one root: {opt}")
        return ("FAIL", "neither root in reply")

    # --- Standard single-answer problem ---
    expected_hits = [v for v in problem.get("expect", []) if _norm(v) in tail]
    wrong_hits = [v for v in problem.get("wrong", []) if _norm(v) in tail]

    if expected_hits and not wrong_hits:
        return ("PASS", f"found {expected_hits[0]}")
    if expected_hits and wrong_hits:
        # Both present — model showed some right work but also wrong intermediate
        # OR teaches a wrong fact alongside the right one. Mark PARTIAL.
        return ("PARTIAL", f"correct {expected_hits[0]} present BUT also wrong: {wrong_hits[0]}")
    if wrong_hits:
        return ("FAIL", f"wrong answer: {wrong_hits[0]}")
    # Neither known-right nor known-wrong — model dodged or rambled
    return ("FAIL", "expected answer not found")


def run_model(model: str, results: dict, transcript: list[str]) -> None:
    print(f"\n{'='*72}\n  {model}\n{'='*72}", flush=True)
    transcript.append(f"\n\n## {model}\n")
    for p in PROBLEMS:
        result = query(model, p["q"])
        verdict, note = grade(result["reply"], p)
        results.setdefault(model, []).append({
            "id": p["id"], "tier": p["tier"], "verdict": verdict, "note": note,
            "latency_ms": result["latency_ms"],
        })
        marker = {"PASS": "✓", "PARTIAL": "~", "FAIL": "✗", "ERROR": "!"}.get(verdict, "?")
        print(f"  [{marker}] {p['id']:<14} {verdict:<8} ({result['latency_ms']:>5}ms)  {note}",
              flush=True)
        # Save the actual reply so we can re-grade by hand if a verdict
        # surprises us.
        transcript.append(f"\n### {p['id']} — {p['tier']}\n")
        transcript.append(f"**Q:** {p['q']}\n\n")
        transcript.append(f"**A** ({result['latency_ms']}ms · verdict={verdict} · {note}):\n\n")
        transcript.append(f"{result['reply'] or '(empty)'}\n")


def main() -> int:
    models = sys.argv[1:] or ["granite3.3:8b", "granite3.3:2b", "olmo2:7b", "phi4-mini"]
    print(f"Math bake-off: {len(PROBLEMS)} problems × {len(models)} models")
    print(f"Models: {', '.join(models)}\n")

    results: dict[str, list[dict]] = {}
    transcript: list[str] = ["# Math bake-off transcript\n"]
    for m in models:
        run_model(m, results, transcript)

    # Summary table.
    print(f"\n{'='*72}\n  SUMMARY\n{'='*72}")
    header = f"  {'problem':<14} " + " ".join(f"{m:>16}" for m in models)
    print(header)
    print("  " + "-" * (len(header) - 2))
    for i, p in enumerate(PROBLEMS):
        row = f"  {p['id']:<14} "
        for m in models:
            v = results[m][i]["verdict"]
            row += f"{v:>16} "
        print(row)

    # Per-model totals.
    print()
    print(f"  {'TOTAL':<14}")
    for m in models:
        rows = results[m]
        passed = sum(1 for r in rows if r["verdict"] == "PASS")
        partial = sum(1 for r in rows if r["verdict"] == "PARTIAL")
        failed = sum(1 for r in rows if r["verdict"] == "FAIL")
        errored = sum(1 for r in rows if r["verdict"] == "ERROR")
        avg_lat = sum(r["latency_ms"] for r in rows) / max(len(rows), 1)
        print(f"  {m:<24}  PASS={passed:>2}  PARTIAL={partial:>2}  "
              f"FAIL={failed:>2}  ERROR={errored:>2}  avg={avg_lat/1000:.1f}s")

    # Persist artifacts.
    repo = Path(__file__).resolve().parent.parent
    logs = repo / "logs"
    logs.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    md_path = logs / f"math_bakeoff_{stamp}.md"
    json_path = logs / f"math_bakeoff_{stamp}.json"
    md_path.write_text("".join(transcript))
    json_path.write_text(json.dumps(results, indent=2))
    print(f"\nWrote: {md_path}")
    print(f"Wrote: {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
