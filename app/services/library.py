"""Library / RAG-Store inspection helpers.

Read-only views over the ChromaDB collection that aggregate per-source stats
(chunk count, page span, content type) for the Library page.

The aggregations bypass ChromaDB's Python API and query the underlying SQLite
metadata segment directly with `GROUP BY`. The previous implementation
materialized every chunk's metadata into Python memory; that's ~10 seconds for
100k chunks but minutes-or-hangs for 1M+ chunks. Direct SQLite lets us
aggregate ~1.5M chunks in well under a second.

PERSISTENT CACHE: at our current corpus size (1.5M chunks across 2,176 sources
in a 33GB SQLite file), the cold-disk aggregation runs many minutes — long
enough that the Library/Credits pages just show "Loading…" until the user
gives up. We persist the aggregation result to `data/library_cache.json` so
every restart after the first is instantaneous. The cache is invalidated by
ingest/delete (which call `invalidate_sources_cache()`) AND when the chroma
SQLite file's mtime is newer than the cache file.
"""
from __future__ import annotations

import json
import os
import sqlite3
from functools import lru_cache
from typing import TypedDict

from app.config import CHROMA_COLLECTION, CHROMA_DIR, DATA_DIR
from app.services.rag import get_collection

_CACHE_PATH = DATA_DIR / "library_cache.json"
# Content fingerprint of the corpus the cache was computed from — see
# _disk_cache_is_fresh for why this replaced mtime comparison.
_FPRINT_PATH = DATA_DIR / "library_cache.fingerprint.json"


_ATTRIB_KEYS = (
    "publisher", "license", "license_short", "source_url",
    "provider", "subjects", "class_level", "language",
)


class SourceSummary(TypedDict):
    source: str
    chunks: int
    pages: int
    page_min: int
    page_max: int
    type: str
    publisher: str
    license: str
    license_short: str
    source_url: str
    provider: str
    subjects: str
    class_level: str
    language: str


@lru_cache(maxsize=1)
def _sqlite_path() -> str:
    return str(CHROMA_DIR / "chroma.sqlite3")


def _resolve_metadata_segment_id(con: sqlite3.Connection) -> str | None:
    """Map current CHROMA_COLLECTION → its metadata segment id."""
    row = con.execute(
        "SELECT id FROM collections WHERE name = ?", (CHROMA_COLLECTION,)
    ).fetchone()
    if not row:
        return None
    coll_id = row[0]
    seg = con.execute(
        """SELECT id FROM segments
           WHERE collection = ? AND type LIKE '%/metadata/%'""",
        (coll_id,),
    ).fetchone()
    return seg[0] if seg else None


def _disk_cache_is_fresh() -> bool:
    """The on-disk JSON cache is valid as long as it exists AND was written
    after the last change to the chroma SQLite file. Ingest/delete touch the
    SQLite db AND call invalidate_sources_cache(), which deletes the JSON.

    v4.2.5 round-9 audit R9#4 MED — also check the WAL/SHM sidecar
    mtimes. Chroma's SQLite runs in WAL mode; writes go to
    `chroma.sqlite3-wal` and only land in the main file on checkpoint
    (every ~1000 commits or on `PRAGMA wal_checkpoint`). A standalone
    CLI ingest (`scripts/ingest_curriculum.py`) doesn't call
    `invalidate_sources_cache()`, so pre-fix the only invalidation
    channel was main-file mtime — which doesn't budge until checkpoint.
    The dashboard then served stale source counts indefinitely after
    a CLI-driven ingest. Now: take the latest mtime across the WAL
    triad (.sqlite3, -wal, -shm) so any fresh write invalidates."""
    if not _CACHE_PATH.exists():
        return False
    chroma_sqlite = CHROMA_DIR / "chroma.sqlite3"
    if not chroma_sqlite.exists():
        return False
    # Freshness is decided by a CONTENT FINGERPRINT, not by mtimes.
    #
    # The R10#10 mtime approach globbed every chroma.sqlite3* sibling — and
    # the WAL sidecars' mtimes move when a CONNECTION OPENS, not when the
    # corpus changes. This process opens one every boot: _prewarm_library_cache
    # writes this JSON, then ~250 ms later _prewarm_rag's PersistentClient
    # touches -shm/-wal, invalidating the cache that was just written. The
    # journal showed 19/19 worker boots re-running the full 214-367 s
    # aggregation; the docstring's "every restart after the first is
    # instantaneous" had never once been true. A read-side operation must not
    # be able to invalidate the cache — only a corpus change may.
    #
    # The fingerprint is the chunk count (a ~3 s indexed COUNT via
    # total_chunks(), against the 4-6 MINUTE aggregation being avoided) plus
    # the main db file's size and mtime. Ingest rewrites the main file, so
    # any real corpus change moves at least one component; connection opens
    # move none of them. The -journal staleness R10#10 actually fixed stays
    # fixed: rolling back a journal changes the main file's mtime.
    try:
        expected = json.loads(_FPRINT_PATH.read_text())
        st = chroma_sqlite.stat()
        actual = {
            "chunks": total_chunks(),
            "db_size": st.st_size,
            "db_mtime": round(st.st_mtime, 3),
        }
        return expected == actual
    except Exception:  # noqa: BLE001 — missing/corrupt fingerprint → recompute
        return False


def _load_disk_cache() -> tuple | None:
    try:
        with _CACHE_PATH.open() as fp:
            return tuple(json.load(fp))
    except Exception:  # noqa: BLE001 — corrupt file → recompute
        return None


def _save_disk_cache(rows: list[SourceSummary]) -> None:
    tmp = _CACHE_PATH.with_suffix(".json.tmp")
    try:
        with tmp.open("w") as fp:
            json.dump(rows, fp)
        os.replace(tmp, _CACHE_PATH)
        # Stamp what the cache was computed FROM. Written after the cache so
        # a crash between the two writes fails safe (no fingerprint → treated
        # as stale → recompute).
        st = (CHROMA_DIR / "chroma.sqlite3").stat()
        fpr = {
            "chunks": total_chunks(),
            "db_size": st.st_size,
            "db_mtime": round(st.st_mtime, 3),
        }
        ftmp = _FPRINT_PATH.with_suffix(".json.tmp")
        ftmp.write_text(json.dumps(fpr))
        os.replace(ftmp, _FPRINT_PATH)
    except Exception:  # noqa: BLE001 — non-fatal
        pass


@lru_cache(maxsize=1)
def _list_sources_cached() -> tuple:
    """In-process cache fronts a persistent on-disk cache. The SQL aggregation
    is the slow path — it can take several minutes on 1.5M chunks against a
    cold 33GB SQLite file. We only run it when:
      • no JSON cache exists, OR
      • the chroma db has been modified since the JSON was written.

    Returns a tuple (immutable, hashable for lru_cache) — caller wraps in list.
    """
    if _disk_cache_is_fresh():
        cached = _load_disk_cache()
        if cached is not None:
            return cached

    rows = _list_sources_uncached()
    _save_disk_cache(rows)
    return tuple(rows)


def invalidate_sources_cache() -> None:
    """Call after ingest/delete operations to force fresh aggregation. Drops
    both the in-process LRU and the on-disk JSON snapshot."""
    global _CONCEPTS_CACHE, _TOTAL_CHUNKS_CACHE
    _list_sources_cached.cache_clear()
    _CONCEPTS_CACHE = None   # v4.2.4 perf-fix #9 — pair invalidation
    _TOTAL_CHUNKS_CACHE = None   # v4.2.4 perf-fix #19 follow-up
    try:
        _CACHE_PATH.unlink(missing_ok=True)
    except Exception:  # noqa: BLE001
        pass


def list_sources() -> list[SourceSummary]:
    """Cached wrapper. Returns the same list each call; invalidate on writes."""
    return list(_list_sources_cached())


def _list_sources_uncached() -> list[SourceSummary]:
    """One row per unique `source`. Sorted by source name. Aggregation is done
    via SQLite GROUP BY on the metadata segment — ~30s on 1.5M chunks (cached)."""
    con = sqlite3.connect(_sqlite_path())
    try:
        seg_id = _resolve_metadata_segment_id(con)
        if not seg_id:
            return []

        # Step 1: count chunks per source + page span. One scan, GROUP BY.
        rows = con.execute(
            """SELECT em.string_value AS source,
                      COUNT(DISTINCT e.id)       AS chunks,
                      COUNT(DISTINCT page.int_value) AS pages,
                      MIN(page.int_value)        AS page_min,
                      MAX(page.int_value)        AS page_max
               FROM embeddings e
               JOIN embedding_metadata em
                 ON em.id = e.id AND em.key = 'source'
               LEFT JOIN embedding_metadata page
                 ON page.id = e.id AND page.key = 'page'
               WHERE e.segment_id = ?
               GROUP BY em.string_value""",
            (seg_id,),
        ).fetchall()
        by_source: dict[str, dict] = {
            r[0]: {
                "source": r[0],
                "chunks": r[1],
                "pages": r[2] or 0,
                "page_min": r[3] or 0,
                "page_max": r[4] or 0,
                "type": "curriculum",
                **{k: "" for k in _ATTRIB_KEYS},
            }
            for r in rows
        }

        # Step 2: pull attribution + type from the FIRST chunk per source.
        # Aggregate all needed keys in one scan.
        wanted_keys = ("type",) + _ATTRIB_KEYS
        placeholders = ",".join(["?"] * len(wanted_keys))
        attr_rows = con.execute(
            f"""SELECT em_src.string_value AS source,
                       em_attr.key,
                       MIN(em_attr.string_value) AS value
                FROM embeddings e
                JOIN embedding_metadata em_src
                  ON em_src.id = e.id AND em_src.key = 'source'
                JOIN embedding_metadata em_attr
                  ON em_attr.id = e.id
                WHERE e.segment_id = ?
                  AND em_attr.key IN ({placeholders})
                  AND em_attr.string_value IS NOT NULL
                  AND em_attr.string_value != ''
                GROUP BY em_src.string_value, em_attr.key""",  # only '?' placeholders are interpolated; keys are bound  # nosec B608
            (seg_id, *wanted_keys),
        ).fetchall()
        for src, key, val in attr_rows:
            if src in by_source:
                by_source[src][key] = val

        return sorted(by_source.values(), key=lambda r: r["source"].lower())
    finally:
        con.close()


_TOTAL_CHUNKS_CACHE: tuple[float, int] | None = None
_TOTAL_CHUNKS_TTL = 60.0


def total_chunks() -> int:
    """Cheap count via SQLite — avoids loading the HNSW index just to count.

    v4.2.4 perf-fix #19 follow-up — even the SQLite COUNT runs ~3s on a
    1.5M-row corpus on Pi-class storage (cold page cache). /api/health is
    pinged constantly by uptime monitors; memoise for 60s so each ping is
    ~0ms after the first.
    """
    global _TOTAL_CHUNKS_CACHE
    import time as _time
    now = _time.monotonic()
    if _TOTAL_CHUNKS_CACHE and now - _TOTAL_CHUNKS_CACHE[0] < _TOTAL_CHUNKS_TTL:
        return _TOTAL_CHUNKS_CACHE[1]
    con = sqlite3.connect(_sqlite_path())
    try:
        seg_id = _resolve_metadata_segment_id(con)
        if not seg_id:
            _TOTAL_CHUNKS_CACHE = (now, 0)
            return 0
        row = con.execute(
            "SELECT COUNT(*) FROM embeddings WHERE segment_id = ?", (seg_id,)
        ).fetchone()
        n = row[0] if row else 0
        _TOTAL_CHUNKS_CACHE = (now, n)
        return n
    finally:
        con.close()


# v4.2.4 perf-fix #9 — concept-name list. /api/quiz/concepts derives this
# on every call by walking the sources list and de-duping; with a 2K-source
# corpus that's ~50ms of dict + sort work per request. Cache here, invalidated
# alongside the source list.
_CONCEPTS_CACHE: tuple[str, ...] | None = None


def list_concepts() -> list[str]:
    """Return a sorted, de-duplicated, human-friendly list of concept names
    derived from source filenames. Cached; invalidated on ingest/delete."""
    global _CONCEPTS_CACHE
    if _CONCEPTS_CACHE is not None:
        return list(_CONCEPTS_CACHE)
    sources = list_sources()
    derived = sorted({s["source"].replace("_", " ") for s in sources})
    _CONCEPTS_CACHE = tuple(derived)
    return derived


def hold_uploaded_file(source: str):
    """Move a teacher-UPLOADED PDF (and its same-name sidecar files) out of the curriculum into data/deleted_uploads/<time>/.

    Found by the 2026-11-14 audit: deleting an upload removed its search chunks and its visibility row but left the file, and with
    the restriction row gone the file reverted to class-visible, so a teacher-only upload that was deleted became downloadable by
    name at /api/pdf/<name>. Nothing is destroyed (the file is held, outside the curriculum, where nothing serves it); curriculum
    textbooks outside curriculum/uploads are never touched. Returns the held path or None. Never raises."""
    try:
        import shutil
        import time

        from app.services import sources as sources_svc
        pdf = sources_svc.find_pdf(source)
        if not pdf or not pdf.exists():
            return None
        uploads = (sources_svc.CURRICULUM_DIR / "uploads").resolve()
        real = pdf.resolve()
        if uploads not in real.parents:
            return None
        dest = DATA_DIR / "deleted_uploads" / time.strftime("%Y%m%d-%H%M%S")
        dest.mkdir(parents=True, exist_ok=True)
        for f in real.parent.iterdir():
            if f.is_file() and f.name.startswith(real.stem + "."):
                shutil.move(str(f), str(dest / f.name))
        return dest / real.name
    except Exception:  # noqa: BLE001  (best effort: the chunk delete must still happen)
        return None


def delete_source(source: str) -> int:
    """Remove all chunks for a source. Returns the number deleted.

    v4.2.4 perf-fix #13 — was a get-then-delete two-pass round-trip
    through Chroma's Python API; for a multi-thousand-chunk PDF this
    transferred every ID twice. Chroma supports `delete(where=...)`
    natively — single round-trip.

    v4.2.5 round-5 audit DM#1 HIGH — also clean the `pdf_visibility`
    row. Pre-fix the visibility metadata lived forever after the PDF
    was deleted; if the source name was ever re-uploaded the stale
    visibility silently came back into effect.
    """
    # The uploaded file goes first, while the source name still resolves to it (see hold_uploaded_file).
    hold_uploaded_file(source)
    collection = get_collection()
    # Pre-count for the return value (cheap — no payload, just IDs).
    matches = collection.get(where={"source": source}, include=[])
    n = len(matches.get("ids", []) or [])
    if n:
        collection.delete(where={"source": source})
    # v4.2.5 DM#1 — drop any pdf_visibility row keyed on this source.
    try:
        from flask import has_app_context

        from app.models.database import get_db
        if has_app_context():
            get_db().execute(
                "DELETE FROM pdf_visibility WHERE source = ?", (source,)
            )
            get_db().commit()
    except Exception:  # noqa: BLE001 — best-effort; library cleanup must not block delete
        pass
    return n
