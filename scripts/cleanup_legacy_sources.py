#!/usr/bin/env python3
"""Remove legacy / duplicate sources from ChromaDB.

Early in the project we ingested OER PDFs without attribution sidecars, so
they were stored under filename-derived source names (e.g. 'OpenStax_Biology_2e').
The downloader now ingests the same content with canonical titles ('Biology 2e')
and full attribution. This script drops the legacy entries so the Library
shows each work only once, with proper publisher / license metadata.

Safe to run any time. Idempotent. Doesn't touch PDFs on disk.
"""
from __future__ import annotations

import logging

logging.getLogger("chromadb.telemetry").setLevel(logging.CRITICAL)

from app.services.library import delete_source, list_sources  # noqa: E402

# Sources whose canonical (attributed) replacement now exists.
LEGACY_NAMES = [
    "OpenStax_Biology_2e",
    "OpenStax_Astronomy_2e",
    "OpenStax_Prealgebra_2e",
    "photosynthesis_intro",        # the original generated test PDF
] + [
    f"NCERT_Class7_Curiosity_Ch{i:02d}" for i in range(1, 13)
] + [
    "NCERT_Class7_Curiosity_PrelimsAndAppendix",
]


def main() -> int:
    existing = {s["source"] for s in list_sources()}
    removed = 0
    for name in LEGACY_NAMES:
        if name in existing:
            n = delete_source(name)
            print(f"  - {name}: dropped {n} chunks")
            removed += 1
    print(f"\nDropped {removed} legacy source(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
