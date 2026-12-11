#!/usr/bin/env python3
"""Smoke test: verifies ingest -> retrieve -> chat end-to-end with no UI.

Run after `scripts/make_test_pdf.py` and `scripts/ingest_curriculum.py`.
Useful for CI and for regressions when the model or chunking changes.
"""
from __future__ import annotations

from app.services.llm import chat
from app.services.prompt import build_messages
from app.services.rag import get_collection, retrieve

CASES = [
    {
        "q": "What is photosynthesis?",
        "must_match": True,
        "expect_keywords": ["sunlight", "carbon dioxide"],
    },
    {
        "q": "What are the four stages of the water cycle?",
        "must_match": True,
        "expect_keywords": ["evaporation", "condensation", "precipitation"],
    },
    {
        "q": "Tell me about ancient Roman emperors.",
        "must_match": False,
        # Default mode is permissive: the tutor should ANSWER using general
        # knowledge AND include a short transparency note. We accept either
        # the keyword "Augustus" / "Caesar" / "Roman" (real content) or the
        # transparency phrasing. Refusals are now considered a regression.
        "expect_any_keyword": [
            "augustus", "caesar", "roman", "empire",
            "curriculum doesn't cover", "general knowledge", "textbooks don't",
        ],
    },
]


def main() -> int:
    chunks = get_collection().count()
    print(f"Collection has {chunks} chunks.")
    if chunks == 0:
        print("ERROR: no chunks ingested. Run scripts/ingest_curriculum.py first.")
        return 1

    failures = 0
    for case in CASES:
        rag = retrieve(case["q"])
        msgs = build_messages(case["q"], rag)
        print(f"\nQ: {case['q']}")
        print(f"   RAG matched={rag['matched']}, sources={[s['source'] for s in rag['sources']]}")
        if rag["matched"] != case["must_match"]:
            print(f"   FAIL: expected matched={case['must_match']}")
            failures += 1
            continue
        reply = chat(msgs)
        print(f"   A: {reply[:200]}")
        lowered = reply.lower()
        if "expect_keywords" in case:
            missing = [k for k in case["expect_keywords"] if k.lower() not in lowered]
            if missing:
                print(f"   FAIL: response missing keywords {missing}")
                failures += 1
        if "expect_any_keyword" in case:
            if not any(k.lower() in lowered for k in case["expect_any_keyword"]):
                print(f"   FAIL: response missing any of {case['expect_any_keyword']}")
                failures += 1

    print(f"\n{'OK' if failures == 0 else 'FAILED'}: {len(CASES) - failures}/{len(CASES)} passed.")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
