#!/usr/bin/env python3
"""Migrate the existing 'curriculum' collection to a fresh one with a clean
HNSW segment. The old collection's HNSW got corrupted during one of the
earlier crashed mp.spawn ingests — adding new chunks segfaults but reads
still work, so we can copy everything out and into a healthy collection.
"""
from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

logging.getLogger("chromadb.telemetry").setLevel(logging.CRITICAL)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import chromadb  # noqa: E402

from app.services import chroma_quiet  # noqa: E402

OLD = "curriculum"
NEW = "curriculum"  # we'll rename in the end via swap
TMP = "curriculum_v2"
PERSIST = str(Path(__file__).resolve().parent.parent / "data" / "chroma")
BATCH = 500


def main() -> int:
    client = chromadb.PersistentClient(path=PERSIST, settings=chroma_quiet.settings())
    src = client.get_collection(OLD)
    n = src.count()
    print(f"Source collection: {n:,} chunks")

    # Drop any prior failed migration attempt.
    try:
        client.delete_collection(TMP)
    except Exception:
        pass

    dst = client.create_collection(
        name=TMP,
        metadata={"hnsw:space": "cosine"},
    )

    t0 = time.monotonic()
    copied = 0
    offset = 0
    while True:
        # ChromaDB pagination via offset. Fetch documents + embeddings + metadata.
        rows = src.get(
            limit=BATCH,
            offset=offset,
            include=["documents", "metadatas", "embeddings"],
        )
        ids = rows.get("ids", [])
        if not ids:
            break

        dst.add(
            ids=ids,
            documents=rows.get("documents") or [None] * len(ids),
            metadatas=rows.get("metadatas") or [{}] * len(ids),
            embeddings=rows.get("embeddings"),
        )
        copied += len(ids)
        offset += BATCH

        elapsed = time.monotonic() - t0
        rate = copied / max(elapsed, 0.001)
        eta = (n - copied) / max(rate, 1)
        if copied % 5000 == 0 or copied >= n:
            print(f"  {copied:,}/{n:,}  ({rate:.0f}/s, ETA {eta/60:.1f} min)",
                  flush=True)

    print(f"\nCopied {copied:,} chunks in {(time.monotonic()-t0)/60:.1f} min.")
    print(f"Old collection still intact at name='{OLD}'.")
    print(f"New healthy collection at name='{TMP}'.")
    print()
    print("Next: switch over by setting CHROMA_COLLECTION=curriculum_v2 in app/config.py")
    print("(or run scripts/migrate_chroma_swap.py to delete the old + rename).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
