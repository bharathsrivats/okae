#!/usr/bin/env python3
"""Ingest one PDF (or a directory of PDFs) into ChromaDB.

Each PDF is processed in a worker subprocess with a hard timeout, so a
single malformed/exotic PDF can't hang the run (signal-based watchdogs
fail because PyMuPDF holds the GIL deep in C code and SIGALRM never
arrives until C returns). We recycle the worker every PDFS_PER_WORKER
files so memory stays bounded and to clear any leaked PyMuPDF state.

Usage:
  python -m scripts.ingest_curriculum path/to/file.pdf
  python -m scripts.ingest_curriculum curriculum/openstax/
  python -m scripts.ingest_curriculum curriculum/
"""
from __future__ import annotations

import logging
import multiprocessing as mp
import os
import sys
import time
from pathlib import Path

logging.getLogger("chromadb.telemetry").setLevel(logging.CRITICAL)


PER_PDF_TIMEOUT = int(__import__("os").environ.get("PER_PDF_TIMEOUT", "90"))
PDFS_PER_WORKER = 25        # recycle worker every N successful PDFs


# ---------------------------------------------------------------------------
# Worker side: lives in a child process, holds the embedder + ChromaDB conn.
# ---------------------------------------------------------------------------

def _worker_main(in_q: mp.Queue, out_q: mp.Queue) -> None:
    """Long-running worker. Reads (pdf_path) jobs, returns (n_chunks)."""
    os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    # macOS mp.spawn doesn't inherit the parent's PATH, so pdftotext from
    # Homebrew is invisible without this. Without pdftotext, ingest secretly
    # falls back to PyMuPDF (100-600x slower).
    extra_paths = "/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin"
    os.environ["PATH"] = extra_paths + ":" + os.environ.get("PATH", "")

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from app.services.ingest import ingest_pdf  # heavy import — pays once per worker
    from app.services.rag import get_collection

    # Warm both: model + collection.
    get_collection().count()

    while True:
        msg = in_q.get()
        if msg is None:
            return
        pdf_path = Path(msg)
        try:
            n = ingest_pdf(pdf_path)
            out_q.put(("ok", n))
        except Exception as exc:  # noqa: BLE001
            out_q.put(("err", repr(exc)))


# ---------------------------------------------------------------------------
# Parent side: spawns workers, dispatches PDFs, enforces timeouts.
# ---------------------------------------------------------------------------

class _PoolOfOne:
    """A long-running single worker we can kill on hang and replace."""

    def __init__(self):
        self._proc = None
        self._in = None
        self._out = None
        self._processed = 0

    def _spawn(self) -> None:
        ctx = mp.get_context("spawn")  # clean state on macOS
        self._in = ctx.Queue()
        self._out = ctx.Queue()
        self._proc = ctx.Process(
            target=_worker_main, args=(self._in, self._out), daemon=True
        )
        self._proc.start()
        self._processed = 0

    def _kill(self) -> None:
        if self._proc and self._proc.is_alive():
            self._proc.terminate()
            self._proc.join(timeout=5)
            if self._proc.is_alive():
                self._proc.kill()
                self._proc.join()
        self._proc = None
        self._in = None
        self._out = None

    def submit(self, pdf_path: Path, timeout: float) -> tuple[str, object]:
        if self._proc is None or not self._proc.is_alive():
            self._spawn()
        self._in.put(str(pdf_path))
        try:
            status, payload = self._out.get(timeout=timeout)
        except Exception:  # noqa: BLE001 — queue.Empty after timeout
            self._kill()
            return "timeout", PER_PDF_TIMEOUT
        self._processed += 1
        if self._processed >= PDFS_PER_WORKER:
            # Recycle to keep memory bounded (PyMuPDF is leaky on weird PDFs).
            self._kill()
        return status, payload

    def close(self) -> None:
        if self._proc and self._proc.is_alive():
            try:
                self._in.put(None)
                self._proc.join(timeout=5)
            except Exception:
                pass
        self._kill()


def _walk_pdfs(path: Path) -> list[Path]:
    """Find PDF and TXT documents.

    TXT support is for Project Gutenberg ingest — `app.services.ingest.extract_pages`
    handles them transparently, splitting on synthetic ~3000-char pages.
    """
    SUFFIXES = (".pdf", ".txt")
    if path.is_file() and path.suffix.lower() in SUFFIXES:
        return [path]
    if path.is_dir():
        out: list[Path] = []
        for s in SUFFIXES:
            out.extend(path.rglob(f"*{s}"))
        return sorted(out)
    raise SystemExit(f"Not a PDF/TXT or directory: {path}")


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    target = Path(sys.argv[1]).expanduser().resolve()
    pdfs = _walk_pdfs(target)
    print(f"Ingesting {len(pdfs)} PDF(s) from {target}", flush=True)

    pool = _PoolOfOne()
    total_chunks = 0
    failed = 0
    timed_out = 0
    t_start = time.monotonic()
    try:
        for i, pdf in enumerate(pdfs, 1):
            size_mb = pdf.stat().st_size / 1_000_000
            t0 = time.monotonic()
            print(f"  [{i}/{len(pdfs)}] {pdf.name} ({size_mb:.1f} MB)...", flush=True)
            status, payload = pool.submit(pdf, timeout=PER_PDF_TIMEOUT)
            elapsed = time.monotonic() - t0
            if status == "ok":
                total_chunks += int(payload)
                print(f"      {payload} chunks in {elapsed:.1f}s", flush=True)
            elif status == "timeout":
                timed_out += 1
                print(f"      TIMEOUT after {payload}s, skipping", flush=True)
            else:
                failed += 1
                print(f"      ERROR: {payload}, skipping", flush=True)
    finally:
        pool.close()

    total_elapsed = time.monotonic() - t_start
    print(
        f"\nDone. {total_chunks:,} chunks across {len(pdfs)} PDF(s) in "
        f"{total_elapsed/60:.1f} min. {timed_out} timed out, {failed} errored."
    )

    _print_pack_registry_invite(
        pdf_count=len(pdfs) - timed_out - failed,
        chunk_count=total_chunks,
        target_dir=target,
    )


# ---------------------------------------------------------------------------
# Pack-registry invitation (printed once, end of run, opt-in)
# ---------------------------------------------------------------------------
#
# The pack-builder is online — they just downloaded PDFs and ran an embedder.
# We use that moment to invite them to register the pack with the OKAE
# community via a pre-filled GitHub Issue. The CLI print is the only nag;
# they copy-paste the URL into a browser themselves. No telemetry, no auto-
# submit, no network call from this script.
#
# The repo-coords env vars let forks point this at their own GitHub repo:
#   OKAE_REPO_OWNER=bharathsrivats  OKAE_REPO_NAME=okae

def _print_pack_registry_invite(
    *, pdf_count: int, chunk_count: int, target_dir: Path
) -> None:
    """Print a one-screen invitation to register the pack on GitHub."""
    if pdf_count <= 0:
        return  # nothing useful to register

    import urllib.parse

    owner = os.environ.get("OKAE_REPO_OWNER", "bharathsrivats")
    repo  = os.environ.get("OKAE_REPO_NAME",  "okae")
    suggested_title = f"[Pack] {target_dir.name}"
    params = urllib.parse.urlencode({
        "template":  "pack-registry.yml",
        "title":     suggested_title,
        "pack_name": target_dir.name,
        "pdf_count": str(pdf_count),
        "chunks":    str(chunk_count),
    })
    url = f"https://github.com/{owner}/{repo}/issues/new?{params}"

    bar = "═" * 71
    print()
    print(bar)
    print("Curriculum pack ready.")
    print()
    print("Want to register this pack so other deployers can find/reuse it?")
    print("Open this URL in any browser — fields are pre-filled, you only need")
    print("to add the country / language / license bits:")
    print()
    print(f"  {url}")
    print()
    print("(Optional. Only the pack-builder sees this prompt.)")
    print(bar)


if __name__ == "__main__":
    mp.set_start_method("spawn", force=True)
    main()
