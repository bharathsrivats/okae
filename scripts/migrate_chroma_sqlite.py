#!/usr/bin/env python3
"""SQLite-direct migration from corrupted `curriculum` to fresh `curriculum_v2`.

Background: the `curriculum` collection's HNSW segment got corrupted from a
previous crashed mp.spawn ingest. Symptoms:
  * collection.count() works
  * collection.get(where={"source": x}, limit=1) works
  * collection.get(limit=N, include=["embeddings"]) crashes silently
  * collection.add(...) on the existing collection crashes silently
  * collection.add(...) on a FRESH collection works perfectly

So the entire ChromaDB read+write API is unusable for migration. But the
underlying SQLite is healthy — `PRAGMA quick_check` returns ok, and we can
SELECT documents + metadata directly out of `embedding_metadata`.

Strategy:
  1. Read (embedding_id, document, all_metadata) directly from SQLite
     for every row in the corrupted collection's metadata segment.
  2. Re-embed via TunedSTEmbedder (same model the collection was built with).
     The binary HNSW segment is suspect, so we don't try to reuse its vectors.
  3. Write to a fresh `curriculum_v2` collection.
  4. Verify count parity.

Re-embedding 130k chunks @ ~150-200/s on MPS = ~10-15 min. Worth it for a
collection that's actually healthy at the end.
"""
from __future__ import annotations

import logging
import sqlite3
import sys
import time
from pathlib import Path

logging.getLogger("chromadb.telemetry").setLevel(logging.CRITICAL)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import gc  # noqa: E402

import chromadb  # noqa: E402

from app.config import CHROMA_DIR, EMBEDDING_MODEL  # noqa: E402
from app.services import chroma_quiet  # noqa: E402
from app.services.rag import TunedSTEmbedder, _best_device  # noqa: E402

OLD_COLLECTION = "curriculum_v3"
NEW_COLLECTION = "curriculum_v4"
# bge-small-en-v1.5 fp16 on M4 MPS hits ~70-80/s at bs=128.
# Bigger batches are fine for bge-small (130 MB model, low memory).
BATCH = 512        # rows per SQLite/chroma round-trip
EMBED_BATCH = 128  # sentence-transformers internal batch
MAX_SEQ_LEN = 384  # our chunks are 256 tokens; 384 leaves headroom

PERSIST = str(CHROMA_DIR)
SQLITE_PATH = str(CHROMA_DIR / "chroma.sqlite3")


def _resolve_metadata_segment(con: sqlite3.Connection, collection_name: str) -> str:
    """Return the metadata segment id for the named collection."""
    row = con.execute(
        "SELECT id FROM collections WHERE name = ?", (collection_name,)
    ).fetchone()
    if not row:
        raise SystemExit(f"No collection named {collection_name!r} found in SQLite.")
    coll_id = row[0]
    seg = con.execute(
        """SELECT id FROM segments
           WHERE collection = ? AND type LIKE '%/metadata/%'""",
        (coll_id,),
    ).fetchone()
    if not seg:
        raise SystemExit(f"No metadata segment for collection {collection_name!r}.")
    return seg[0]


def _preload_ids(con: sqlite3.Connection, segment_id: str) -> list[tuple[int, str]]:
    """Eagerly load (internal_id, embedding_id) for every row in the segment.

    Earlier we paginated via `WHERE segment_id=? AND id>? ORDER BY id LIMIT N`,
    but the only index on `embeddings` is `(segment_id, embedding_id)` so each
    page paid a 130k-row scan + temp B-tree sort (~30s per batch). 130k tuples
    of (int, str) in memory is a few MB — trivial — and a single query.
    """
    rows = con.execute(
        "SELECT id, embedding_id FROM embeddings WHERE segment_id = ? ORDER BY id",
        (segment_id,),
    ).fetchall()
    return rows


def _fetch_meta_for_ids(
    con: sqlite3.Connection, ids: list[int]
) -> tuple[dict[int, str], dict[int, dict]]:
    """Bulk-fetch metadata + document text for a batch of internal ids."""
    placeholders = ",".join(["?"] * len(ids))
    meta_rows = con.execute(
        f"""SELECT id, key, string_value, int_value, float_value, bool_value
            FROM embedding_metadata WHERE id IN ({placeholders})""",  # only '?' placeholders are interpolated; ids are bound  # nosec B608
        ids,
    ).fetchall()
    docs_by_id: dict[int, str] = {}
    meta_by_id: dict[int, dict] = {i: {} for i in ids}
    for rid, key, sval, ival, fval, bval in meta_rows:
        if key == "chroma:document":
            docs_by_id[rid] = sval or ""
            continue
        val = sval if sval is not None else (
            ival if ival is not None else (
                fval if fval is not None else (
                    bool(bval) if bval is not None else None
                )
            )
        )
        if val is not None:
            meta_by_id[rid][key] = val
    return docs_by_id, meta_by_id


def main() -> int:
    print(f"Embedding model:   {EMBEDDING_MODEL}")
    print(f"Device:            {_best_device()}")
    print(f"Source collection: {OLD_COLLECTION}")
    print(f"Target collection: {NEW_COLLECTION}")
    print()

    con = sqlite3.connect(SQLITE_PATH)
    seg_id = _resolve_metadata_segment(con, OLD_COLLECTION)
    print("Loading row index from SQLite (one scan)...", flush=True)
    all_rows = _preload_ids(con, seg_id)
    total = len(all_rows)
    print(f"Source rows in SQLite: {total:,}")

    # Fresh target collection. Drop any prior failed attempt.
    client = chromadb.PersistentClient(path=PERSIST, settings=chroma_quiet.settings())
    try:
        client.delete_collection(NEW_COLLECTION)
        print(f"Deleted prior {NEW_COLLECTION!r} (was empty/stale).")
    except Exception:
        pass

    device = _best_device()
    print(f"Loading {EMBEDDING_MODEL} on {device} (fp16, max_seq={MAX_SEQ_LEN}, "
          f"bs={EMBED_BATCH})...", flush=True)
    embedder = TunedSTEmbedder(
        model_name=EMBEDDING_MODEL,
        device=device,
        batch_size=EMBED_BATCH,
        max_seq_length=MAX_SEQ_LEN,
        fp16=True,
    )
    import torch  # for empty_cache between batches  # noqa: E402

    dst = client.create_collection(
        name=NEW_COLLECTION,
        embedding_function=embedder,
        metadata={"hnsw:space": "cosine"},
    )
    print(f"Created fresh {NEW_COLLECTION!r}.")
    print()

    t0 = time.monotonic()
    copied = 0
    skipped_empty = 0
    for batch_start in range(0, total, BATCH):
        batch = all_rows[batch_start:batch_start + BATCH]
        internal_ids = [r[0] for r in batch]
        emb_ids = [r[1] for r in batch]

        docs_by_id, meta_by_id = _fetch_meta_for_ids(con, internal_ids)

        ids: list[str] = []
        docs: list[str] = []
        metas: list[dict] = []
        for iid, eid in batch:
            doc = docs_by_id.get(iid, "")
            if not doc:
                skipped_empty += 1
                continue
            ids.append(eid)
            docs.append(doc)
            metas.append(meta_by_id.get(iid, {}))

        if not ids:
            continue

        # Embed via our tuned embedder, then add WITH explicit embeddings so
        # ChromaDB doesn't re-embed under the hood.
        embeddings = embedder(docs)
        dst.add(ids=ids, documents=docs, metadatas=metas, embeddings=embeddings)
        copied += len(ids)

        # Aggressively release MPS allocations between batches — without this,
        # working set creeps up 100 MB/batch and we eventually swap.
        if device == "mps":
            torch.mps.empty_cache()

        if (batch_start // BATCH) % 20 == 0:
            gc.collect()
            elapsed = time.monotonic() - t0
            rate = copied / max(elapsed, 0.001)
            eta_min = (total - copied) / max(rate, 1) / 60
            print(
                f"  {copied:>7,}/{total:,}  "
                f"({rate:5.1f}/s, ETA {eta_min:5.1f} min)",
                flush=True,
            )

    con.close()

    elapsed = time.monotonic() - t0
    print()
    print(f"Copied {copied:,} chunks in {elapsed/60:.1f} min "
          f"({copied/max(elapsed,0.001):.0f}/s).")
    if skipped_empty:
        print(f"Skipped {skipped_empty:,} empty-document rows.")

    final_count = dst.count()
    print(f"Final {NEW_COLLECTION!r} count: {final_count:,}")
    if final_count != copied:
        print("WARNING: count mismatch — something dropped silently.")
        return 1

    print()
    print("Migration OK. Next step:")
    print(f"  edit app/config.py → CHROMA_COLLECTION = {NEW_COLLECTION!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
