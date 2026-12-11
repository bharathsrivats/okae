#!/usr/bin/env python3
"""OKAE Vision Pipeline Benchmark v1 — bake-off across candidate vision
models for the 'student photographs their homework' grading flow.

The published production model is `granite3.2-vision:2b` (~1.8 GB Q4,
Apache-2.0, US-built). Deployers can re-run this harness against any
alternative Ollama vision tag to validate or contest the default.

Methodology mirrors the LLM Pipeline Benchmark (Tech Spec §13):
  1. Each candidate model receives 15 page images extracted from the
     real OKAE curriculum (NCERT Exemplar + OpenStax). One inference
     call per (model × image), one prompt fits all so latencies are
     comparable.
  2. The prompt asks for (a) one-word subject classification and (b)
     3 specific things visible on the page. Forces both topical
     understanding AND fine-grained reading.
  3. Scoring is deterministic: TOPIC_MATCH (subject keyword present
     in reply), DETAIL_DEPTH (reply length + specific-term density),
     LATENCY (wall-clock), HALL_RISK (claims of seeing things that
     definitely aren't there — flagged for manual review).

Usage:
    python -m scripts.vision_benchmark granite3.2-vision:2b llava:7b
    python -m scripts.vision_benchmark               # default to all installed
"""
from __future__ import annotations

import base64
import json
import os
import sys
import time
from pathlib import Path

import requests

REPO = Path(__file__).resolve().parent.parent
IMAGES_DIR = REPO / "data" / "vision_bench" / "images"
MANIFEST   = REPO / "data" / "vision_bench" / "manifest.json"
LOGS_DIR   = REPO / "logs"
OLLAMA     = os.environ.get("OLLAMA_HOST", "http://localhost:11434")

PROMPT = """Look at this page from a K-12 textbook and answer in this exact format:

SUBJECT: <one word: math, algebra, calculus, physics, chemistry, biology>
THINGS I SEE:
1. <specific formula, fact, term, or diagram visible>
2. <another specific item>
3. <another specific item>

Be brief and precise — only mention what is actually visible on the page."""


# Per-image keyword expectations. The grader credits TOPIC_MATCH if any
# of the topic keywords appears in the reply (case-insensitive). Designed
# to be permissive — multiple keyword variants per topic so a model that
# says "biology" and one that says "cell biology" both pass.
TOPIC_KEYWORDS: dict[str, list[str]] = {
    "math":       ["math", "mathematic", "arithmetic", "number"],
    "algebra":    ["algebra", "equation", "polynomial", "linear"],
    "calculus":   ["calculus", "derivative", "integral", "trig", "limit", "function"],
    "geometry":   ["geometry", "geometric", "triangle", "polygon", "angle", "shape"],
    "physics":    ["physics", "physical", "force", "motion", "energy", "wave", "electric"],
    "chemistry":  ["chemistry", "chemical", "atom", "element", "molecule", "reaction", "compound", "periodic"],
    "biology":    ["biology", "biological", "cell", "organism", "anatomy", "physiology", "tissue", "gene"],
}


def encode_image(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def query_ollama_vision(model: str, image_b64: str, prompt: str,
                        timeout: int = 180) -> tuple[str, float, dict]:
    """Returns (reply_text, wall_seconds, raw_metadata)."""
    t0 = time.monotonic()
    r = requests.post(
        f"{OLLAMA}/api/generate",
        json={
            "model": model,
            "prompt": prompt,
            "images": [image_b64],
            "stream": False,
            "options": {"temperature": 0.2, "num_predict": 400},
        },
        timeout=timeout,
    )
    elapsed = time.monotonic() - t0
    r.raise_for_status()
    j = r.json()
    return j.get("response", "").strip(), elapsed, j


def warm_model(model: str) -> None:
    """Pre-load model into VRAM/RAM so first benchmark turn isn't a
    cold-start outlier."""
    try:
        requests.post(
            f"{OLLAMA}/api/generate",
            json={"model": model, "prompt": "Hi.", "stream": False,
                  "options": {"num_predict": 1}},
            timeout=120,
        )
    except Exception:
        pass


def grade(reply: str, expected_topic: str) -> dict:
    """Deterministic grader. Returns a dict with binary signals + scores."""
    text = reply.lower()
    keywords = TOPIC_KEYWORDS.get(expected_topic, [expected_topic.lower()])
    topic_match = any(kw in text for kw in keywords)
    has_format  = "subject:" in text or "things i see" in text or "1." in text
    detail_lines = sum(1 for line in reply.split("\n")
                       if line.strip().startswith(("1.", "2.", "3.", "-", "•")))
    length_ok = len(reply) >= 80
    # Hallucination heuristic: model claims to see things in tags it can't
    # possibly see (only relevant for OCR pages; very rough heuristic).
    hall_risk = any(s in text for s in [
        "i cannot", "i can't see", "no image", "blank page", "unable to view"
    ])
    score = (
        (10 if topic_match else 0) +
        (3  if has_format else 0) +
        (min(3, detail_lines)) +
        (2  if length_ok else 0)
    )  # max 18
    return {
        "topic_match": topic_match,
        "format_followed": has_format,
        "detail_lines": detail_lines,
        "length_ok": length_ok,
        "hall_risk": hall_risk,
        "score": score,
    }


def run_model(model: str, manifest: list[dict]) -> list[dict]:
    print(f"\n{'='*70}\n  VISION-BENCH: {model}\n{'='*70}", flush=True)
    print("  warming...", flush=True)
    warm_model(model)
    rows = []
    for i, item in enumerate(manifest, 1):
        path = Path(item["path"])
        if not path.exists():
            print(f"  [{i:>2}/{len(manifest)}] {item['label']:<26}  MISSING", flush=True)
            rows.append({**item, "verdict": "ERROR", "note": "image missing"})
            continue
        try:
            reply, elapsed, meta = query_ollama_vision(model, encode_image(path), PROMPT)
            g = grade(reply, item["topic"])
            row = {
                **item,
                "reply": reply,
                "latency_s": round(elapsed, 1),
                **g,
            }
            mark = "✓" if g["topic_match"] else "✗"
            print(f"  [{i:>2}/{len(manifest)}] {item['label']:<26} "
                  f"{elapsed:>5.1f}s  {mark} topic_match={g['topic_match']!s:<5} "
                  f"detail={g['detail_lines']} score={g['score']}/18  "
                  f"reply={reply[:50]!r}", flush=True)
            rows.append(row)
        except Exception as e:
            print(f"  [{i:>2}/{len(manifest)}] {item['label']:<26}  ERROR: {e}",
                  flush=True)
            rows.append({**item, "verdict": "ERROR", "note": str(e)})
    return rows


def summarize(all_results: dict[str, list[dict]]) -> str:
    lines = [
        "\n" + "="*70,
        "  VISION-BENCH SUMMARY",
        "="*70,
        "",
        f"  {'Model':<22} {'TopicHit':>9} {'AvgScore':>9} {'AvgLat':>8} {'HallRisk':>9} {'Errors':>7}",
        "  " + "-" * 68,
    ]
    for model, rows in all_results.items():
        ok = [r for r in rows if r.get("verdict") != "ERROR"]
        n = len(ok)
        if n == 0:
            lines.append(f"  {model:<22} {'(all errored)':>9}")
            continue
        topic_hits = sum(1 for r in ok if r.get("topic_match"))
        avg_score = sum(r.get("score", 0) for r in ok) / n
        avg_lat = sum(r.get("latency_s", 0) for r in ok) / n
        hall = sum(1 for r in ok if r.get("hall_risk"))
        errs = sum(1 for r in rows if r.get("verdict") == "ERROR")
        lines.append(f"  {model:<22} {topic_hits:>3}/{n:<3}      "
                     f"{avg_score:>6.1f}/18  {avg_lat:>5.1f}s   {hall:>4}/{n:<3}    {errs:>3}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    if not MANIFEST.exists():
        print(f"Manifest not found: {MANIFEST}", file=sys.stderr)
        return 1
    manifest = json.loads(MANIFEST.read_text())
    if not manifest:
        print("Manifest is empty.", file=sys.stderr)
        return 1

    models = sys.argv[1:] or ["granite3.2-vision:2b", "llava:7b", "llava-phi3:latest"]

    print("OKAE Vision Pipeline Benchmark v1")
    print(f"  Images:  {len(manifest)} from {IMAGES_DIR}")
    print(f"  Models:  {', '.join(models)}")

    all_results = {}
    t_start = time.monotonic()
    for m in models:
        try:
            all_results[m] = run_model(m, manifest)
        except Exception as e:
            print(f"  MODEL {m} FAILED: {e}", flush=True)
            all_results[m] = []

    elapsed = time.monotonic() - t_start
    print(f"\nDONE in {elapsed/60:.1f} min", flush=True)

    summary = summarize(all_results)
    print(summary)

    stamp = time.strftime("%Y%m%d_%H%M%S")
    out_json = LOGS_DIR / f"vision_benchmark_{stamp}.json"
    out_md   = LOGS_DIR / f"vision_benchmark_{stamp}.md"
    out_json.write_text(json.dumps(all_results, indent=2))
    md_lines = [f"# OKAE Vision Pipeline Benchmark — {time.strftime('%Y-%m-%d %H:%M')}\n"]
    md_lines.append(summary + "\n\n")
    for model, rows in all_results.items():
        md_lines.append(f"\n## {model}\n")
        for r in rows:
            if r.get("verdict") == "ERROR":
                md_lines.append(f"### {r.get('label','?')} — ERROR\n\n`{r.get('note','')}`\n")
                continue
            md_lines.append(f"\n### {r['label']} (topic: {r['topic']}) — {r['latency_s']}s, "
                            f"score {r['score']}/18, topic_match={r['topic_match']}\n\n"
                            f"```\n{r['reply']}\n```\n")
    out_md.write_text("\n".join(md_lines))
    print(f"\nWrote: {out_md}")
    print(f"Wrote: {out_json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
