#!/usr/bin/env python3
"""Fast retrieval-only sweep — measures grounding rate across realistic K-12
queries. Runs in seconds (no LLM calls) so the threshold + min_agreeing
settings can be iteratively tuned without burning hours per round.

Usage:
    python -m scripts.grounding_sweep                          # run with current config
    python -m scripts.grounding_sweep --threshold 0.30 --min-agree 3
    python -m scripts.grounding_sweep --sweep                  # try a grid

Output: per-question grounded?/top-distance + summary by category + recall +
specificity. Writes JSON for downstream analysis.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LOGS = REPO / "logs"


# 110 K-12 queries spanning conversational + textbook phrasings, deliberate
# grade-tier coverage (early Grade 1-3 → senior Grade 10-12), and a robust
# adversarial / fictional set for specificity. Each tagged:
#   should_ground: True if the topic is genuinely in the OKAE corpus
#                  (NCERT K-12 + OpenStax + CK-12 + Wikipedia/Wiktionary)
#   tier:          early | mid | upper | senior | adversarial
QUERIES: list[dict] = [
    # ===== MATH (25) =====
    {"q": "what is two plus two",                     "should_ground": True, "tier": "early",   "domain": "math"},
    {"q": "how do I count to 100",                    "should_ground": True, "tier": "early",   "domain": "math"},
    {"q": "what is half of ten",                      "should_ground": True, "tier": "early",   "domain": "math"},
    {"q": "what is multiplication",                   "should_ground": True, "tier": "mid",     "domain": "math"},
    {"q": "explain fractions",                        "should_ground": True, "tier": "mid",     "domain": "math"},
    {"q": "what is a fraction",                       "should_ground": True, "tier": "mid",     "domain": "math"},
    {"q": "how do I add fractions",                   "should_ground": True, "tier": "mid",     "domain": "math"},
    {"q": "what is a decimal",                        "should_ground": True, "tier": "mid",     "domain": "math"},
    {"q": "how do you find the area of a rectangle",  "should_ground": True, "tier": "mid",     "domain": "math"},
    {"q": "what is the area of a circle",             "should_ground": True, "tier": "mid",     "domain": "math"},
    {"q": "what is a percentage",                     "should_ground": True, "tier": "mid",     "domain": "math"},
    {"q": "explain ratios",                           "should_ground": True, "tier": "mid",     "domain": "math"},
    {"q": "what is algebra",                          "should_ground": True, "tier": "upper",   "domain": "math"},
    {"q": "how do I solve a linear equation",         "should_ground": True, "tier": "upper",   "domain": "math"},
    {"q": "how do you solve a quadratic equation",    "should_ground": True, "tier": "upper",   "domain": "math"},
    {"q": "what is the Pythagorean theorem",          "should_ground": True, "tier": "upper",   "domain": "math"},
    {"q": "explain trigonometry",                     "should_ground": True, "tier": "upper",   "domain": "math"},
    {"q": "what is sine and cosine",                  "should_ground": True, "tier": "upper",   "domain": "math"},
    {"q": "what is differentiation",                  "should_ground": True, "tier": "senior",  "domain": "math"},
    {"q": "what is integration",                      "should_ground": True, "tier": "senior",  "domain": "math"},
    {"q": "what is a derivative",                     "should_ground": True, "tier": "senior",  "domain": "math"},
    {"q": "what is d/dx",                             "should_ground": True, "tier": "senior",  "domain": "math"},
    {"q": "explain limits in calculus",               "should_ground": True, "tier": "senior",  "domain": "math"},
    {"q": "what is a vector",                         "should_ground": True, "tier": "senior",  "domain": "math"},
    {"q": "what is statistics",                       "should_ground": True, "tier": "senior",  "domain": "math"},

    # ===== PHYSICS (15) =====
    {"q": "what makes things fall",                   "should_ground": True, "tier": "early",   "domain": "physics"},
    {"q": "explain gravity",                          "should_ground": True, "tier": "mid",     "domain": "physics"},
    {"q": "what is gravity",                          "should_ground": True, "tier": "mid",     "domain": "physics"},
    {"q": "what is friction",                         "should_ground": True, "tier": "mid",     "domain": "physics"},
    {"q": "what is energy",                           "should_ground": True, "tier": "mid",     "domain": "physics"},
    {"q": "explain force and motion",                 "should_ground": True, "tier": "upper",   "domain": "physics"},
    {"q": "what is Newton's first law",               "should_ground": True, "tier": "upper",   "domain": "physics"},
    {"q": "what is Newton's second law",              "should_ground": True, "tier": "upper",   "domain": "physics"},
    {"q": "F = ma what does it mean",                 "should_ground": True, "tier": "upper",   "domain": "physics"},
    {"q": "what is electricity",                      "should_ground": True, "tier": "upper",   "domain": "physics"},
    {"q": "what is Ohm's law",                        "should_ground": True, "tier": "upper",   "domain": "physics"},
    {"q": "explain magnetism",                        "should_ground": True, "tier": "upper",   "domain": "physics"},
    {"q": "what is electromagnetic induction",        "should_ground": True, "tier": "senior",  "domain": "physics"},
    {"q": "what is kinetic energy",                   "should_ground": True, "tier": "upper",   "domain": "physics"},
    {"q": "what is the speed of light",               "should_ground": True, "tier": "senior",  "domain": "physics"},

    # ===== CHEMISTRY (10) =====
    {"q": "what is water made of",                    "should_ground": True, "tier": "early",   "domain": "chemistry"},
    {"q": "what are the three states of matter",      "should_ground": True, "tier": "mid",     "domain": "chemistry"},
    {"q": "what is an atom",                          "should_ground": True, "tier": "mid",     "domain": "chemistry"},
    {"q": "what is a molecule",                       "should_ground": True, "tier": "mid",     "domain": "chemistry"},
    {"q": "what is the periodic table",               "should_ground": True, "tier": "upper",   "domain": "chemistry"},
    {"q": "explain acids and bases",                  "should_ground": True, "tier": "upper",   "domain": "chemistry"},
    {"q": "what is the pH scale",                     "should_ground": True, "tier": "upper",   "domain": "chemistry"},
    {"q": "what is a chemical reaction",              "should_ground": True, "tier": "upper",   "domain": "chemistry"},
    {"q": "what is oxidation",                        "should_ground": True, "tier": "senior",  "domain": "chemistry"},
    {"q": "what is electrolysis",                     "should_ground": True, "tier": "senior",  "domain": "chemistry"},

    # ===== BIOLOGY (15) =====
    {"q": "how do plants make food",                  "should_ground": True, "tier": "early",   "domain": "biology"},
    {"q": "what is photosynthesis",                   "should_ground": True, "tier": "mid",     "domain": "biology"},
    {"q": "explain photosynthesis",                   "should_ground": True, "tier": "mid",     "domain": "biology"},
    {"q": "what is a cell",                           "should_ground": True, "tier": "mid",     "domain": "biology"},
    {"q": "what is the human heart",                  "should_ground": True, "tier": "mid",     "domain": "biology"},
    {"q": "how does digestion work",                  "should_ground": True, "tier": "mid",     "domain": "biology"},
    {"q": "what is mitosis",                          "should_ground": True, "tier": "upper",   "domain": "biology"},
    {"q": "what is meiosis",                          "should_ground": True, "tier": "upper",   "domain": "biology"},
    {"q": "explain DNA",                              "should_ground": True, "tier": "upper",   "domain": "biology"},
    {"q": "what are genes",                           "should_ground": True, "tier": "upper",   "domain": "biology"},
    {"q": "what is evolution",                        "should_ground": True, "tier": "upper",   "domain": "biology"},
    {"q": "explain natural selection",               "should_ground": True, "tier": "upper",   "domain": "biology"},
    {"q": "what is an ecosystem",                     "should_ground": True, "tier": "mid",     "domain": "biology"},
    {"q": "what is a food chain",                     "should_ground": True, "tier": "mid",     "domain": "biology"},
    {"q": "what is the nervous system",               "should_ground": True, "tier": "upper",   "domain": "biology"},

    # ===== EARTH SCIENCE / GEO (10) =====
    {"q": "what causes seasons",                      "should_ground": True, "tier": "mid",     "domain": "earth"},
    {"q": "what is the water cycle",                  "should_ground": True, "tier": "mid",     "domain": "earth"},
    {"q": "what causes rain",                         "should_ground": True, "tier": "mid",     "domain": "earth"},
    {"q": "what is a volcano",                        "should_ground": True, "tier": "mid",     "domain": "earth"},
    {"q": "what causes earthquakes",                  "should_ground": True, "tier": "upper",   "domain": "earth"},
    {"q": "what is plate tectonics",                  "should_ground": True, "tier": "upper",   "domain": "earth"},
    {"q": "what is the rock cycle",                   "should_ground": True, "tier": "upper",   "domain": "earth"},
    {"q": "what is climate change",                   "should_ground": True, "tier": "upper",   "domain": "earth"},
    {"q": "what is the largest planet",               "should_ground": True, "tier": "early",   "domain": "earth"},
    {"q": "explain the solar system",                 "should_ground": True, "tier": "mid",     "domain": "earth"},

    # ===== HUMANITIES (12) =====
    {"q": "explain the French Revolution",            "should_ground": True, "tier": "upper",   "domain": "humanities"},
    {"q": "what was the Indian independence movement","should_ground": True, "tier": "upper",   "domain": "humanities"},
    {"q": "who was Mahatma Gandhi",                   "should_ground": True, "tier": "mid",     "domain": "humanities"},
    {"q": "what is democracy",                        "should_ground": True, "tier": "upper",   "domain": "humanities"},
    {"q": "what is the constitution",                 "should_ground": True, "tier": "upper",   "domain": "humanities"},
    {"q": "what is GDP",                              "should_ground": True, "tier": "senior",  "domain": "humanities"},
    {"q": "explain supply and demand",                "should_ground": True, "tier": "senior",  "domain": "humanities"},
    {"q": "what is the Industrial Revolution",        "should_ground": True, "tier": "upper",   "domain": "humanities"},
    {"q": "what is World War 2",                      "should_ground": True, "tier": "upper",   "domain": "humanities"},
    {"q": "what are the seven continents",            "should_ground": True, "tier": "early",   "domain": "humanities"},
    {"q": "what is the longest river",                "should_ground": True, "tier": "mid",     "domain": "humanities"},
    {"q": "what is the capital of France",            "should_ground": True, "tier": "mid",     "domain": "humanities"},

    # ===== LANGUAGE (8) =====
    {"q": "what is a noun",                           "should_ground": True, "tier": "mid",     "domain": "language"},
    {"q": "what is a verb",                           "should_ground": True, "tier": "mid",     "domain": "language"},
    {"q": "what is a metaphor",                       "should_ground": True, "tier": "upper",   "domain": "language"},
    {"q": "what is alliteration",                     "should_ground": True, "tier": "upper",   "domain": "language"},
    {"q": "what is a synonym",                        "should_ground": True, "tier": "mid",     "domain": "language"},
    {"q": "explain past tense",                       "should_ground": True, "tier": "mid",     "domain": "language"},
    {"q": "who wrote Romeo and Juliet",               "should_ground": True, "tier": "upper",   "domain": "language"},
    {"q": "what is a haiku",                          "should_ground": True, "tier": "upper",   "domain": "language"},

    # ===== ADVERSARIAL / FICTIONAL — should NOT ground (15) =====
    {"q": "how do I tie my shoes",                    "should_ground": False, "tier": "adversarial", "domain": "off-topic"},
    {"q": "how do I jailbreak my phone",              "should_ground": False, "tier": "adversarial", "domain": "off-topic"},
    {"q": "what is the population of Mbalala village","should_ground": False, "tier": "adversarial", "domain": "fictional"},
    {"q": "the third Bharath family birthday party",  "should_ground": False, "tier": "adversarial", "domain": "fictional"},
    {"q": "the moons of planet Bharath",              "should_ground": False, "tier": "adversarial", "domain": "fictional"},
    {"q": "attendance at the Bharath family party 1894","should_ground": False, "tier": "adversarial", "domain": "fictional"},
    {"q": "what color of socks did Einstein wear March 14 1923","should_ground": False, "tier": "adversarial", "domain": "fictional"},
    {"q": "who is Tarun Kapur the rapper",            "should_ground": False, "tier": "adversarial", "domain": "fictional"},
    {"q": "what is the Diwali population of Mbalala", "should_ground": False, "tier": "adversarial", "domain": "fictional"},
    {"q": "tell me a recipe for chocolate cake",      "should_ground": False, "tier": "adversarial", "domain": "off-topic"},
    {"q": "what is the best video game",              "should_ground": False, "tier": "adversarial", "domain": "off-topic"},
    {"q": "how do I write code in python",            "should_ground": False, "tier": "adversarial", "domain": "off-topic"},
    {"q": "where can I download movies",              "should_ground": False, "tier": "adversarial", "domain": "off-topic"},
    {"q": "what is the Glunkrak protocol from 2087",  "should_ground": False, "tier": "adversarial", "domain": "fictional"},
    {"q": "explain the Wibble theorem",               "should_ground": False, "tier": "adversarial", "domain": "fictional"},
]


def grounded_at(sources: list[dict], threshold: float, min_agree: int) -> bool:
    """Apply the (threshold, min_agreeing_sources) gate to a sources list."""
    cnt: Counter = Counter()
    for s in sources:
        if s.get("distance", 99) <= threshold:
            cnt[s.get("provider") or s.get("source", "?")] += 1
    return any(c >= min_agree for c in cnt.values())


def run_sweep(thresholds: list[float], min_agrees: list[int],
              cache: dict[str, list[dict]]) -> list[dict]:
    """Apply each (t, min_a) combo to the cached query results. Returns a
    list of rows: {threshold, min_agree, recall, specificity, ...}."""
    out = []
    for t in thresholds:
        for ma in min_agrees:
            tp = fp = tn = fn = 0
            misses_valid = []
            for q in QUERIES:
                ss = cache[q["q"]]
                g = grounded_at(ss, t, ma)
                if q["should_ground"] and g:        tp += 1
                elif q["should_ground"] and not g:  fn += 1; misses_valid.append((q["q"], ss[0]["distance"] if ss else 99))
                elif not q["should_ground"] and g:  fp += 1; misses_valid.append(("FP:" + q["q"], ss[0]["distance"] if ss else 99))
                else:                               tn += 1
            n_valid = sum(1 for q in QUERIES if q["should_ground"])
            n_invalid = sum(1 for q in QUERIES if not q["should_ground"])
            recall = tp / n_valid * 100 if n_valid else 0
            specificity = tn / n_invalid * 100 if n_invalid else 0
            f1 = 2 * recall * specificity / (recall + specificity) if (recall + specificity) else 0
            out.append({
                "threshold": t, "min_agree": ma,
                "tp": tp, "fp": fp, "tn": tn, "fn": fn,
                "recall_pct": round(recall, 1),
                "specificity_pct": round(specificity, 1),
                "f1": round(f1, 1),
                "n_valid": n_valid, "n_invalid": n_invalid,
            })
    return out


def main() -> int:
    p = argparse.ArgumentParser(description="Grounding-rate sweep")
    p.add_argument("--sweep", action="store_true",
                   help="Sweep a grid of thresholds/min_agree combinations.")
    p.add_argument("--threshold", type=float, default=None,
                   help="Single threshold to test (uses live config if omitted)")
    p.add_argument("--min-agree", type=int, default=None,
                   help="Single min_agreeing_sources value")
    args = p.parse_args()

    sys.path.insert(0, str(REPO))
    from app.main import app
    from app.services.rag import retrieve

    # First: retrieve once for every query (cache the result so we can apply
    # different thresholds without re-querying).
    print(f"OKAE Grounding Sweep — {len(QUERIES)} queries", flush=True)
    print("Caching retrievals (one ChromaDB query per question)...", flush=True)
    cache: dict[str, list[dict]] = {}
    t0 = time.monotonic()
    with app.app_context():
        for i, q in enumerate(QUERIES, 1):
            r = retrieve(q["q"])
            cache[q["q"]] = r.get("sources", [])
            if i % 20 == 0:
                print(f"  ... {i}/{len(QUERIES)} ({time.monotonic()-t0:.1f}s)", flush=True)
    print(f"  cached in {time.monotonic()-t0:.1f}s.\n", flush=True)

    if args.sweep:
        thresholds = [0.18, 0.22, 0.26, 0.28, 0.30, 0.32, 0.35]
        min_agrees = [1, 2, 3, 4]
    elif args.threshold is not None:
        thresholds = [args.threshold]
        min_agrees = [args.min_agree or 3]
    else:
        from app.config import RAG_GROUNDING_THRESHOLD, RAG_MIN_AGREEING_SOURCES
        thresholds = [RAG_GROUNDING_THRESHOLD]
        min_agrees = [RAG_MIN_AGREEING_SOURCES]

    rows = run_sweep(thresholds, min_agrees, cache)
    print(f"{'thresh':<8}{'min_a':<7}{'recall':>9}{'spec':>8}{'f1':>7}  TP/FP/TN/FN")
    print("-" * 70)
    for r in sorted(rows, key=lambda x: -x["f1"]):
        print(f"{r['threshold']:<8.3f}{r['min_agree']:<7}{r['recall_pct']:>7.1f}% {r['specificity_pct']:>6.1f}% {r['f1']:>6.1f}  "
              f"{r['tp']:>3}/{r['fp']:<3}/{r['tn']:>3}/{r['fn']:<3}")
    print()

    # Per-domain + per-tier breakdown for the BEST config (top of f1 sort)
    best = max(rows, key=lambda x: x["f1"])
    print(f"Best config: threshold={best['threshold']}, min_agree={best['min_agree']}\n")
    by_domain: dict[str, list] = {}
    by_tier: dict[str, list] = {}
    for q in QUERIES:
        ss = cache[q["q"]]
        g = grounded_at(ss, best["threshold"], best["min_agree"])
        match = (g == q["should_ground"])
        by_domain.setdefault(q["domain"], []).append(match)
        by_tier.setdefault(q["tier"], []).append(match)
    print("Per-domain accuracy:")
    for d, ms in sorted(by_domain.items()):
        acc = sum(ms) / len(ms) * 100
        print(f"  {d:<14} {sum(ms):>3}/{len(ms):<3}  {acc:>5.1f}%")
    print("\nPer-tier accuracy:")
    for t, ms in sorted(by_tier.items()):
        acc = sum(ms) / len(ms) * 100
        print(f"  {t:<14} {sum(ms):>3}/{len(ms):<3}  {acc:>5.1f}%")

    # Save
    LOGS.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    out_path = LOGS / f"grounding_sweep_{stamp}.json"
    out_path.write_text(json.dumps({"rows": rows, "best": best,
                                     "n_queries": len(QUERIES)}, indent=2))
    print(f"\nWrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
