#!/usr/bin/env python3
"""Check a library's integrity and what the app can cite from it. Run from an app copy whose library is the one to test.

    python3 scripts/coverage_probe.py QUESTIONS.json SIDECAR_DIR OUT.json
No language model is used. Integrity: passages per book, missing attribution, repeated text, and whether sampled
passages find themselves as their own nearest neighbour. Coverage: for each question, what retrieval returns."""
import collections
import hashlib
import json
import random
import sys
from pathlib import Path

from app.services.ingest import _source_label
from app.services.rag import get_collection, retrieve


def main():
    questions, sidecars, out = json.loads(Path(sys.argv[1]).read_text())["items"], Path(sys.argv[2]), Path(sys.argv[3])
    col = get_collection()
    total, offset, ids = col.count(), 0, []
    books, missing, texts, repeats = collections.Counter(), collections.Counter(), set(), 0
    while offset < total:
        got = col.get(limit=5000, offset=offset, include=["metadatas", "documents"])
        if not got["ids"]:
            break
        offset += len(got["ids"])
        ids += got["ids"]
        for m, d in zip(got["metadatas"], got["documents"]):
            if str(m.get("provider", "")).startswith("OpenStax"):
                books[m.get("source")] += 1
                for key in ("license_short", "source_url", "publisher", "page"):
                    if not m.get(key):
                        missing[key] += 1
                h = hashlib.sha1((str(m.get("source")) + d).encode(), usedforsecurity=False).digest()
                repeats += h in texts
                texts.add(h)
    expected = [_source_label(Path(p.name.replace(".attribution.json", "")), json.loads(p.read_text()))
                for p in sidecars.glob("*.pdf.attribution.json")]
    sample = col.get(ids=random.Random(7).sample(ids, 300), include=["embeddings", "documents"])
    near = col.query(query_embeddings=[list(e) for e in sample["embeddings"]], n_results=1, include=["documents"])
    self_hit = sum(near["documents"][i][0] == d for i, d in enumerate(sample["documents"]))

    rows, cited = [], set()
    for q in questions:
        r = retrieve(q["question"])
        src = r.get("sources") or []
        grounded = bool(r.get("tightly_grounded"))
        if grounded:
            cited.update(s["source"] for s in src)
        rows.append({"id": q["id"], "cat": q["category"], "grounded": grounded,
                     "distance": src[0]["distance"] if src else None,
                     "sources": [f"{s.get('provider')} | {s['source']} p{s.get('page')}" for s in src]})
    out.write_text(json.dumps({
        "passages": total, "openstax_books": len(books), "openstax_passages": sum(books.values()),
        "books_missing_entirely": sorted(set(expected) - set(books)), "books_under_500": {k: v for k, v in books.items() if v < 500},
        "missing_attribution": dict(missing), "repeated_text": repeats, "self_nearest_neighbour": f"{self_hit}/300",
        "grounded": sum(r["grounded"] for r in rows), "questions": len(rows),
        "openstax_books_cited": len(cited & set(books)), "rows": rows}, indent=1))
    print("probe done")


if __name__ == "__main__":
    main()
