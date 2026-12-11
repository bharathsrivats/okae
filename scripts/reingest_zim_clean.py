#!/usr/bin/env python3
"""Re-ingest a ZIM source CLEANLY using the fixed extractor.

Why this exists: a pre-fix `app/services/zim_ingest._strip_html` left
`<style>` and `<script>` BODIES (not just tags) in the chunked text,
causing 367k+ CSS-noise chunks to pollute retrieval. The extractor
is fixed; this script lets the operator re-ingest the affected ZIMs
so the lost article content is restored without the noise.

Usage:
    # Wikipedia (Simple English) — ~500MB ZIM, ~5-10 min on Pi 5
    python -m scripts.reingest_zim_clean wikipedia data/zim/wikipedia_en_simple_all_nopic.zim

    # WikiMed
    python -m scripts.reingest_zim_clean wikimed data/zim/wikimed_en_all_nopic.zim

    # Wiktionary
    python -m scripts.reingest_zim_clean wiktionary data/zim/wiktionary_en_simple_all_nopic.zim

The first arg is the source label that matches the existing label
in the DB; the script first deletes any existing chunks with that
exact source, then re-ingests cleanly.

ZIM downloads (one-time, ~5GB total):
    https://download.kiwix.org/zim/wikipedia/wikipedia_en_simple_all_nopic.zim
    https://download.kiwix.org/zim/wiktionary/wiktionary_en_simple_all_nopic.zim
    https://download.kiwix.org/zim/other/wikimed_en_all_nopic.zim
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

# Canonical source labels — must match what's in the DB so the
# delete-before-ingest is idempotent.
LABELS = {
    "wikipedia":  "Wikipedia (Simple English)",
    "wiktionary": "Wiktionary (Simple English)",
    "wikimed":    "WikiMed (English)",
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("source_key", choices=list(LABELS.keys()),
                        help="Which canonical source to re-ingest.")
    parser.add_argument("zim_path", help="Path to the .zim file")
    parser.add_argument("--max", type=int, default=10000,
                        help="Max articles to ingest (default 10,000)")
    args = parser.parse_args()

    label = LABELS[args.source_key]
    zim_path = Path(args.zim_path).expanduser().resolve()
    if not zim_path.exists():
        print(f"ERROR: ZIM not found: {zim_path}", file=sys.stderr)
        print("  Download from: https://download.kiwix.org/zim/", file=sys.stderr)
        return 1

    from app.services.rag import get_collection
    col = get_collection()
    before = col.count()
    existing = col.get(where={"source": label}, limit=200000, include=[])
    n_existing = len(existing["ids"]) if existing.get("ids") else 0

    print(f"==> Re-ingesting source label: {label!r}")
    print(f"    ZIM:           {zim_path.name}  ({zim_path.stat().st_size // (1024*1024)} MB)")
    print(f"    Max articles:  {args.max}")
    print(f"    Existing chunks for this source: {n_existing} (will be replaced)")
    print(f"    Collection before: {before:,} chunks")
    print()

    from app.services.zim_ingest import ingest_zim
    t0 = time.monotonic()
    result = ingest_zim(zim_path, source_label=label, max_articles=args.max)
    elapsed = time.monotonic() - t0

    after = col.count()
    print()
    print(f"==> Done in {elapsed:.0f}s.")
    print(f"    Articles ingested: {result['articles']}")
    print(f"    Chunks added:      {result['chunks']}")
    print(f"    Collection now:    {after:,} chunks  ({after-before:+,})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
