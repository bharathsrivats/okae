"""PDF ingestion: extract -> chunk -> embed -> store in ChromaDB.

If a sibling `<file>.attribution.json` is present, its metadata
(title, license, source_url, publisher) is folded into every chunk so the
Library UI and chat citations carry proper attribution.

Text extraction uses **pdftotext** (poppler-utils), run as a separate program. Without it a PDF
is not read and the error says what to install.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from shutil import which

from app.config import (
    CHARS_PER_TOKEN,
    CHUNK_OVERLAP,
    CHUNK_TOKENS,
)
from app.services.rag import get_collection


def _locate_pdftotext() -> str | None:
    """Find pdftotext even when PATH is unhelpful (macOS multiprocessing
    spawn doesn't inherit shell PATH; workers would otherwise miss it and
    report it as missing)."""
    cand = which("pdftotext")
    if cand:
        return cand
    for fixed in (
        "/opt/homebrew/bin/pdftotext",      # Apple Silicon Homebrew
        "/usr/local/bin/pdftotext",          # Intel mac / Linux
        "/usr/bin/pdftotext",                # System
    ):
        if Path(fixed).exists():
            return fixed
    return None


_PDFTOTEXT = _locate_pdftotext()


def extract_pages(pdf_path: Path) -> list[tuple[int, str]]:
    """Returns [(page_num, text)]. Uses pdftotext for PDFs (fast); reads TXT
    files directly. Plain TXT (Project Gutenberg etc.) is split into
    ~3000-char synthetic 'pages' so chunk citations stay meaningful."""
    if pdf_path.suffix.lower() == ".txt":
        try:
            text = pdf_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []
        # Strip Gutenberg start/end markers if present.
        m = re.search(r"\*\*\*\s*START OF .+?\*\*\*", text, re.IGNORECASE)
        if m:
            text = text[m.end():]
        m = re.search(r"\*\*\*\s*END OF .+?\*\*\*", text, re.IGNORECASE)
        if m:
            text = text[:m.start()]
        PAGE_CHARS = 3000
        return [
            (i // PAGE_CHARS + 1, text[i : i + PAGE_CHARS])
            for i in range(0, len(text), PAGE_CHARS)
            if text[i : i + PAGE_CHARS].strip()
        ]

    if _PDFTOTEXT:
        try:
            r = subprocess.run(
                [_PDFTOTEXT, "-layout", "-q", str(pdf_path), "-"],
                capture_output=True, timeout=600,
            )
            if r.returncode == 0:
                # pdftotext separates pages with \f (form feed)
                pages_text = r.stdout.decode("utf-8", errors="replace").split("\f")
                return [(i + 1, t) for i, t in enumerate(pages_text) if t.strip()]
        except (subprocess.SubprocessError, OSError):
            pass
    raise RuntimeError(
        "Could not read this PDF. Install pdftotext (Debian: apt install poppler-utils, "
        "macOS: brew install poppler) or check that the file is not damaged.")


def chunk_page(text: str) -> list[str]:
    if not text.strip():
        return []
    chunk_chars = CHUNK_TOKENS * CHARS_PER_TOKEN
    overlap_chars = CHUNK_OVERLAP * CHARS_PER_TOKEN
    stride = chunk_chars - overlap_chars
    chunks = []
    pos = 0
    while pos < len(text):
        piece = text[pos : pos + chunk_chars].strip()
        if len(piece) > 100:
            chunks.append(piece)
        pos += stride
    return chunks


def _read_sidecar(pdf_path: Path) -> dict:
    """Return {} if no sidecar exists, else the parsed attribution dict."""
    sidecar = pdf_path.with_suffix(pdf_path.suffix + ".attribution.json")
    if not sidecar.exists():
        return {}
    try:
        return json.loads(sidecar.read_text())
    except (OSError, ValueError):
        return {}


def _source_label(pdf_path: Path, attrib: dict) -> str:
    """Human-readable citation label. Prefers the canonical title from the
    sidecar; falls back to a cleaned-up filename."""
    title = (attrib.get("title") or "").strip()
    if title:
        return title
    return pdf_path.stem.replace("_", " ")


def _source_exists(collection, name: str) -> bool:
    """Cheap O(matched) check via ChromaDB's metadata index — avoids the
    O(N) full-collection scan that an upfront cache would require."""
    matches = collection.get(where={"source": name}, limit=1, include=[])
    return bool(matches.get("ids"))


def ingest_pdf(
    pdf_path: Path,
    source_name: str | None = None,
    content_type: str | None = None,
) -> int:
    """Ingest one PDF. Returns the number of chunks added.

    If `source_name` is None, the canonical title from the attribution
    sidecar is used (or the cleaned filename as a final fallback). The
    `content_type` argument overrides the metadata `type`; default is
    derived from the sidecar's `source` field (OpenStax/NCERT etc → 'curriculum').

    v4.2.5 round-9 audit R9#10 LOW — atomicity contract. The
    delete-then-batch-add pair below is NOT crash-atomic: an
    OOM-kill or power loss between `collection.delete(...)` and the
    last `collection.add(...)` batch leaves the collection with the
    OLD chunks gone and only PARTIAL new chunks under the same
    `source`. ChromaDB does not expose a transaction primitive at
    the collection level. Mitigations:
      - The round-7 F3 per-name upload lock in main.py prevents two
        UPLOADERS of the same source from interleaving here.
      - Deployers running the CLI ingest scripts on a Pi during a
        brown-out should re-run `scripts/ingest_curriculum.py` for
        any source whose chunk count looks suspiciously low in the
        library dashboard; a re-run is idempotent (the delete fires
        before re-add).
      - A future improvement (tracked but out of scope here) is a
        startup self-heal that compares per-source chunk counts to
        the sidecar's expected page count and re-ingests anything
        with <50%% of the expected chunks.
    """
    attrib = _read_sidecar(pdf_path)
    source_name = source_name or _source_label(pdf_path, attrib)
    content_type = content_type or "curriculum"

    collection = get_collection()

    base_meta = {
        "source": source_name,
        "type": content_type,
        # Attribution — surfaced in Library UI and citations.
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

    docs, ids, metas = [], [], []
    for page_num, page_text in extract_pages(pdf_path):
        for chunk_idx, chunk in enumerate(chunk_page(page_text)):
            chunk_id = hashlib.sha1(
                f"{source_name}|{page_num}|{chunk_idx}|{chunk[:64]}".encode(),
                usedforsecurity=False,
            ).hexdigest()
            docs.append(chunk)
            ids.append(chunk_id)
            metas.append({**base_meta, "page": page_num})

    if not docs:
        return 0

    # Atomic delete-and-add: only touch the collection AFTER all extraction +
    # chunking succeeded. Previously we deleted first and added later, which
    # lost chunks if the per-PDF watchdog fired mid-add. Now if anything
    # before this point fails, the existing chunks remain intact.
    if _source_exists(collection, source_name):
        collection.delete(where={"source": source_name})

    # Larger batch = fewer ChromaDB.add round-trips. With our custom
    # batch=128 embedder, this also keeps MPS busy.
    BATCH = 256
    for i in range(0, len(docs), BATCH):
        collection.add(
            documents=docs[i:i + BATCH],
            ids=ids[i:i + BATCH],
            metadatas=metas[i:i + BATCH],
        )
    return len(docs)
