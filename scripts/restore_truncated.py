#!/usr/bin/env python3
"""Restore truncated OpenStax sources in-process — no mp.spawn, no watchdog.

The mp.spawn workers on macOS don't reliably inherit PATH, which means our
pdftotext fallback was secretly firing PyMuPDF (slow) and hitting the 30-min
watchdog. This script bypasses all that complexity: single Python process,
sequential, pdftotext is fast enough that no watchdog is needed.
"""
from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path

logging.getLogger("chromadb.telemetry").setLevel(logging.CRITICAL)
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.ingest import _read_sidecar, _source_label, ingest_pdf  # noqa: E402
from app.services.library import list_sources  # noqa: E402


def main() -> int:
    oxs_dir = Path(__file__).resolve().parent.parent / "curriculum" / "openstax"
    indexed = {s["source"]: s for s in list_sources()}

    # Find PDFs whose canonical title is currently a 256-chunk stub
    targets: list[Path] = []
    for pdf in sorted(oxs_dir.glob("*.pdf")):
        attrib = _read_sidecar(pdf)
        title = _source_label(pdf, attrib)
        existing = indexed.get(title)
        if existing and existing["chunks"] <= 256:
            targets.append(pdf)

    print(f"Restoring {len(targets)} truncated OpenStax book(s):")
    for p in targets:
        size_mb = p.stat().st_size / 1_000_000
        print(f"  · {p.name} ({size_mb:.1f} MB)")

    print()
    t_start = time.monotonic()
    total = 0
    for i, pdf in enumerate(targets, 1):
        size_mb = pdf.stat().st_size / 1_000_000
        t0 = time.monotonic()
        print(f"[{i}/{len(targets)}] {pdf.name} ({size_mb:.1f} MB)...", flush=True)
        try:
            n = ingest_pdf(pdf)
            total += n
            print(f"    {n:,} chunks in {time.monotonic()-t0:.1f}s", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"    ERROR: {exc!r}", flush=True)

    print()
    print(f"Done. {total:,} chunks across {len(targets)} books in "
          f"{(time.monotonic()-t_start)/60:.1f} min.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
