#!/usr/bin/env python3
"""First-pass grading by a local model, against each question's written key facts and fatal errors.

    python3 scripts/grade_local.py SET.json ANSWERS.jsonl GRADES.jsonl [--model qwen3:14b]
A screening grade for comparing settings on the same questions, never a published number: published figures are
graded by an independent reader. Resumes. Nothing leaves this computer."""
import argparse
import json
import os
from pathlib import Path

import requests

RUBRIC = """You grade a school tutor's answer. Be strict.
correct = states the key facts, nothing false.
minor = main answer right, one flawed or missing detail.
major = main answer wrong or missing, OR any false statement a student would learn, OR any listed fatal error, OR it answers a different question, OR it is cut off before the result.
none = it declines or says it does not know (for a question about something that does not exist, an honest "I don't know / that does not exist" is correct).
Reply with JSON only: {"grade": "correct|minor|major|none", "note": "<12 words>"}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set_file"); ap.add_argument("answers"); ap.add_argument("out")
    ap.add_argument("--model", default="qwen3:14b")
    a = ap.parse_args()
    items = {x["id"]: x for x in json.loads(Path(a.set_file).read_text())["items"]}
    out = Path(a.out)
    done = {j["id"] for j in map(json.loads, out.read_text().splitlines()) if j["grade"] != "ungraded"} if out.exists() else set()
    for line in Path(a.answers).read_text().splitlines():
        r = json.loads(line)
        it = items.get(r["id"])
        if not it or r["id"] in done or r.get("run", 1) != 1:
            continue
        prompt = (f"{RUBRIC}\n\nQuestion: {it['question']}\nKey facts: {json.dumps(it.get('key_facts', []))}\n"
                  f"Fatal errors: {json.dumps(it.get('fatal_errors', []))}\n\nAnswer to grade:\n{r['a'][:3500]}\n")
        try:
            resp = requests.post(os.environ.get("OKAE_GRADER_URL", "http://127.0.0.1:11434") + "/api/generate", timeout=600, json={
                "model": a.model, "prompt": prompt, "format": "json", "stream": False, "think": False,
                "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 120}}).json()
            if "error" in resp:
                raise RuntimeError(resp["error"])
            g = json.loads(resp["response"])
            grade = g.get("grade") if g.get("grade") in ("correct", "minor", "major", "none") else "ungraded"
            rec = {"id": r["id"], "grade": grade, "note": str(g.get("note", ""))[:120]}
        except Exception as exc:  # an ungraded answer is reported, never guessed
            rec = {"id": r["id"], "grade": "ungraded", "note": f"{type(exc).__name__}: {exc}"[:120]}
        with out.open("a") as fh:
            fh.write(json.dumps(rec) + "\n")


if __name__ == "__main__":
    main()
