#!/usr/bin/env python3
"""Extract Figure / Table / Diagram captions from curriculum PDFs and ingest
them as a separate type='figure' chunk. This is the FAST path to multi-modal
RAG — instead of captioning every image with Moondream (12+ hours of GPU
work for 1,938 PDFs), we pull the captions the textbook author already
wrote.

Patterns matched (case-insensitive, multiple textbook conventions):
    Figure 1.2 — A typical eukaryotic cell...
    Fig. 3.4: The Krebs cycle.
    Table 5.1 — Element properties...
    Diagram 2.3: Forces on a pendulum
    Photograph 1.1 — Galileo's pendulum

Each extracted caption becomes a chunk with type='figure' and a special
'figure_label' metadata field. RAG retrieval picks them up automatically
because they're in the same ChromaDB collection.

Usage:
  python -m scripts.ingest_figure_captions curriculum/openstax/
  python -m scripts.ingest_figure_captions curriculum/         # full sweep
"""
from __future__ import annotations

import hashlib
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.ingest import _read_sidecar, _source_label, extract_pages  # noqa: E402
from app.services.rag import get_collection  # noqa: E402

# Match figure/table captions across different textbook conventions.
# Group 1: label kind, group 2: number, group 3: caption text.
_CAPTION_PATTERNS = [
    re.compile(
        r"(?im)^\s*(figure|fig\.|table|diagram|photograph|chart|graph|plate|exhibit)"
        r"\s*([\dA-Z][\d\.\-]*)"
        r"\s*[—:\-–.]\s*"
        r"([^\n]{15,400})"
    ),
]


def extract_captions(pdf_path: Path) -> list[tuple[int, str, str, str]]:
    """Returns list of (page, kind, number, caption_text)."""
    out = []
    for page_num, page_text in extract_pages(pdf_path):
        for pat in _CAPTION_PATTERNS:
            for m in pat.finditer(page_text):
                kind = m.group(1).strip().rstrip(".")
                num = m.group(2).strip()
                cap = m.group(3).strip()
                # Filter false positives: must contain at least 3 words
                if len(cap.split()) < 3:
                    continue
                out.append((page_num, kind, num, cap))
    return out


def ingest_one(pdf_path: Path) -> int:
    """Returns number of figure-caption chunks added."""
    attrib = _read_sidecar(pdf_path)
    source_name = _source_label(pdf_path, attrib)

    captions = extract_captions(pdf_path)
    if not captions:
        return 0

    base_meta = {
        "source": source_name,
        "type": "figure",
        "publisher":     attrib.get("publisher") or "",
        "license":       attrib.get("license") or "",
        "license_short": attrib.get("license_short") or "",
        "source_url":    attrib.get("source_url") or "",
        "pdf_url":       attrib.get("pdf_url") or "",
        "provider":      attrib.get("source") or "Local",
        "subjects":      ", ".join(attrib.get("subjects") or []),
        "class_level":   attrib.get("class_level") or "",
        "language":      attrib.get("language") or "",
    }

    collection = get_collection()
    docs, ids, metas = [], [], []
    for page_num, kind, num, cap in captions:
        # The chunk text reads naturally so the LLM cites it cleanly:
        # "According to Figure 1.2 in <book> (page X): A typical eukaryotic cell…"
        chunk_text = f"{kind} {num}: {cap}"
        chunk_id = hashlib.sha1(
            f"{source_name}|figure|{page_num}|{num}|{cap[:64]}".encode(),
            usedforsecurity=False,
        ).hexdigest()
        docs.append(chunk_text)
        ids.append(chunk_id)
        metas.append({**base_meta, "page": page_num,
                      "figure_label": f"{kind} {num}"})

    BATCH = 256
    for i in range(0, len(docs), BATCH):
        collection.add(
            documents=docs[i:i + BATCH],
            ids=ids[i:i + BATCH],
            metadatas=metas[i:i + BATCH],
        )
    return len(docs)


def walk_pdfs(target: Path) -> list[Path]:
    if target.is_file() and target.suffix.lower() == ".pdf":
        return [target]
    if target.is_dir():
        return sorted(target.rglob("*.pdf"))
    raise SystemExit(f"Not a PDF or directory: {target}")


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    target = Path(sys.argv[1]).expanduser().resolve()
    pdfs = walk_pdfs(target)
    print(f"Scanning {len(pdfs)} PDF(s) for figure captions...", flush=True)

    total_captions = 0
    pdfs_with_captions = 0
    t0 = time.monotonic()
    for i, pdf in enumerate(pdfs, 1):
        try:
            n = ingest_one(pdf)
        except Exception as exc:  # noqa: BLE001
            print(f"  [{i}/{len(pdfs)}] {pdf.name}  ERROR: {exc}", flush=True)
            continue
        if n:
            pdfs_with_captions += 1
            total_captions += n
            if i % 25 == 0 or n > 50:
                print(f"  [{i}/{len(pdfs)}] {pdf.name} → {n} captions",
                      flush=True)

    elapsed = time.monotonic() - t0
    print()
    print(f"Done. {total_captions:,} figure/table captions across "
          f"{pdfs_with_captions}/{len(pdfs)} PDF(s) in {elapsed/60:.1f} min.")
    print("Each caption is now a `type='figure'` chunk in ChromaDB and "
          "will surface in RAG when relevant.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
