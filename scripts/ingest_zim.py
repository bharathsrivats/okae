#!/usr/bin/env python3
"""Ingest a Kiwix ZIM file into the same ChromaDB used for PDFs.

Usage:
  python -m scripts.ingest_zim data/zim/wiktionary_en_simple.zim
  python -m scripts.ingest_zim data/zim/wikimed.zim --label "WikiMed (en)"
  python -m scripts.ingest_zim data/zim/wikipedia.zim --max 10000

Suggested ZIMs (download from https://download.kiwix.org/zim/):
  wiktionary/wiktionary_en_simple_all_nopic.zim   - English dictionary, ~50MB
  wikipedia/wikipedia_en_simple_all_nopic.zim     - Simple Wikipedia, ~500MB
  other/wikimed_en_all_nopic.zim                  - WikiMed, health, ~1GB
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

logging.getLogger("chromadb.telemetry").setLevel(logging.CRITICAL)

from app.services.zim_ingest import ingest_zim  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest a Kiwix ZIM file.")
    parser.add_argument("zim_path", help="Path to a .zim file")
    parser.add_argument("--label", default=None,
                        help="Citation source label (default: filename stem)")
    parser.add_argument("--max", type=int, default=5000,
                        help="Max articles to ingest (default 5000)")
    args = parser.parse_args()

    path = Path(args.zim_path).expanduser().resolve()
    if not path.exists():
        print(f"Not found: {path}", file=sys.stderr)
        return 1

    t0 = time.monotonic()
    print(f"Ingesting ZIM: {path.name} (max {args.max} articles)...", flush=True)
    result = ingest_zim(path, source_label=args.label, max_articles=args.max)
    elapsed = time.monotonic() - t0
    print(
        f"Done. Source='{result['source']}', "
        f"{result['articles']} articles -> {result['chunks']} chunks "
        f"in {elapsed:.1f}s."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
