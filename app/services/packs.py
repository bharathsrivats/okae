"""Curriculum pack toggles.

A "pack" is a provider — OpenStax, NCERT, Kiwix-Wiktionary, or any user-uploaded
content. Teachers can flip any pack on/off; when disabled, RAG retrieval
ignores chunks from that provider. Default: every pack enabled.

State lives in the `pack_settings` SQLite table so toggles survive restart.
"""
from __future__ import annotations

from app.models.database import get_db
from app.services.library import list_sources

# v4.2.4 perf-fix #21 — module-level version counter. Bumped on every
# toggle write; rag.py reads it as the cache key instead of issuing a
# `SELECT MAX(updated_at) FROM pack_settings` per chat turn.
_PACK_VERSION = 0


def pack_version() -> int:
    return _PACK_VERSION


def _all_known_providers() -> list[str]:
    """Distinct providers currently present in the ChromaDB metadata."""
    seen = set()
    for s in list_sources():
        p = (s.get("provider") or "Local").strip()
        seen.add(p)
    return sorted(seen)


def list_packs() -> list[dict]:
    """Returns one row per provider with name, enabled flag, and stats."""
    sources = list_sources()
    by_provider: dict[str, dict] = {}
    for s in sources:
        p = (s.get("provider") or "Local").strip()
        bucket = by_provider.setdefault(p, {
            "provider": p, "sources": 0, "chunks": 0,
        })
        bucket["sources"] += 1
        bucket["chunks"] += s.get("chunks", 0)

    db = get_db()
    rows = db.execute("SELECT provider, enabled FROM pack_settings").fetchall()
    explicit = {(r["provider"] or "").strip(): bool(r["enabled"]) for r in rows}

    out = []
    for prov, agg in by_provider.items():
        agg["enabled"] = explicit.get(prov, True)  # default ON
        out.append(agg)
    return sorted(out, key=lambda r: r["provider"].lower())


def set_pack_enabled(provider: str, enabled: bool) -> dict:
    global _PACK_VERSION
    db = get_db()
    db.execute(
        """
        INSERT INTO pack_settings (provider, enabled, updated_at)
        VALUES (?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(provider) DO UPDATE SET
            enabled = excluded.enabled,
            updated_at = CURRENT_TIMESTAMP
        """,
        (provider.strip(), 1 if enabled else 0),
    )
    db.commit()
    _PACK_VERSION += 1   # perf-fix #21 — invalidate the rag.py cache
    return {"provider": provider, "enabled": enabled}


def enabled_providers() -> list[str]:
    """List of provider names currently enabled. Used by RAG to filter."""
    return [p["provider"] for p in list_packs() if p["enabled"]]
