"""Source-name → on-disk PDF path mapping.

The chat citations and Library source rows are clickable links into the
actual PDF (with `#page=N` so browsers jump to the cited page). This module
maintains the lookup from canonical source name (as stored in ChromaDB
metadata) back to the file path.

Map is built lazily from `*.attribution.json` sidecars under `curriculum/`,
with un-attributed PDFs (filename-as-source) added as a fallback. Refreshed
on each call so newly-uploaded PDFs become clickable without a restart.
"""
from __future__ import annotations

import json
from pathlib import Path

from app.config import CURRICULUM_DIR


def build_path_map() -> dict[str, Path]:
    """Map source-canonical-name → absolute PDF path on disk.

    v4.2.5 user-feedback fix — also indexes under several alternative
    label shapes so older saved chat citations (whose `source` was
    written under an earlier ingest's labelling convention) can still
    resolve back to the on-disk PDF without re-ingesting:

      * sidecar `title`              (current ingest convention)
      * sidecar `source: title`      (e.g. "Project Gutenberg: Macbeth")
      * just-the-source-prefix       (e.g. "NCERT Class 6 Science" → first
                                       matching "NCERT Class 6 · Science … "
                                       chapter PDF; ambiguous → first match)
      * filename stem                (un-attributed teacher uploads)
    """
    out: dict[str, Path] = {}
    if not CURRICULUM_DIR.exists():
        return out

    # Pass 1: PDFs with attribution sidecars use the sidecar's `title` as
    # their source name (matches what ingest.py stamps into ChromaDB metadata).
    for sidecar in CURRICULUM_DIR.rglob("*.attribution.json"):
        try:
            data = json.loads(sidecar.read_text())
        except (OSError, ValueError):
            continue
        title = (data.get("title") or "").strip()
        if not title:
            continue
        pdf_path = Path(str(sidecar)[: -len(".attribution.json")])
        if not pdf_path.exists():
            continue
        out.setdefault(title, pdf_path)

        # v4.2.5 user-feedback fix — also index under
        # `<source>: <title>` shape, which is how Project Gutenberg
        # chunks were labeled in some ingest passes. E.g. sidecar
        # title="Macbeth" + source="Project Gutenberg" → also map
        # "Project Gutenberg: Macbeth" → same PDF.
        src_publisher = (data.get("source") or "").strip()
        if src_publisher:
            composite = f"{src_publisher}: {title}"
            out.setdefault(composite, pdf_path)

        # v4.2.5 — also map common shorter shapes that older
        # ChromaDB metadata used. NCERT Class 6 Science chapters are
        # currently titled "NCERT Class 6 · Curiosity (Science, NEW) ·
        # Chapter X (fecu1)" but earlier ingests used the shorter
        # "NCERT Class 6 Science (Curiosity) · Chapter X" form,
        # which won't match the current key. Index a prefix-form
        # so any prior label that's a recognisable substring resolves
        # to *some* PDF in the same series (the chapter ambiguity is
        # resolved by `#page=` in the citation — the same PDF holds
        # the cited page in either case for chapter-1 content; a
        # later-chapter citation still lands in the same textbook
        # series so the click delivers useful content).
        for key_prefix in _alt_label_keys(title):
            out.setdefault(key_prefix, pdf_path)

    # Pass 2: un-attributed PDFs (e.g. teacher uploads via the Library UI)
    # — they live under their filename stem.
    for pdf in CURRICULUM_DIR.rglob("*.pdf"):
        stem = pdf.stem
        out.setdefault(stem, pdf)
    return out


def _alt_label_keys(title: str) -> list[str]:
    """Produce alternative label keys older citations may have used.

    Examples (all generated from the canonical sidecar title
    "NCERT Class 6 · Mathematics — Ganita Prakash (NEW) · Chapter 1 (fegp1)"):

      → "NCERT Class 6 Mathematics"
      → "NCERT Class 6 Maths"           ← user-typed shorthand
      → "NCERT Class 6 Math"            ← another shorthand
      → "NCERT Class 6 Ganita Prakash"  ← series subtitle

    The goal is to cover every reasonable shorter label a previous
    ingest, demo-seed, or saved chat-history row could carry, so
    a click on the source pill still resolves to a real PDF.
    """
    alts: list[str] = []
    parts = title.split(" · ")
    if not parts:
        return alts
    head = parts[0].strip()  # e.g. "NCERT Class 6"
    if not head:
        return alts

    # v1.0 rev2 — expanded token map. If the canonical title contains the
    # "long form" token, index ALL the short forms too. Keys are the
    # canonical/long form found in titles; values are alternate spellings
    # downstream labels commonly use.
    SHORT_FORM_GROUPS = [
        ("Mathematics", ["Mathematics", "Maths", "Math"]),
        ("Science",     ["Science"]),
        ("Social Science", ["Social Science", "Social"]),
        ("Curiosity",   ["Curiosity"]),
        ("Ganita Prakash", ["Ganita Prakash"]),
        ("Biology",     ["Biology", "Bio"]),
        ("Chemistry",   ["Chemistry", "Chem"]),
        ("Physics",     ["Physics"]),
        ("History",     ["History"]),
        ("Geography",   ["Geography", "Geo"]),
        ("English",     ["English"]),
        ("Hindi",       ["Hindi"]),
        ("Civics",      ["Civics"]),
        ("Economics",   ["Economics", "Econ"]),
    ]
    for long_form, short_forms in SHORT_FORM_GROUPS:
        if long_form not in title:
            continue
        for sf in short_forms:
            composite = f"{head} {sf}"
            if composite not in alts:
                alts.append(composite)
    return alts


def _tokenize(s: str) -> set[str]:
    """Lowercase tokens (alphanumeric runs) for fuzzy matching."""
    import re
    return set(re.findall(r"[a-z0-9]+", s.lower()))


def find_pdf(source_name: str) -> Path | None:
    """Return the on-disk PDF for a canonical source name, or None.

    Resolution tiers (most-specific first):
      1. Exact map hit
      2. Case-insensitive map hit
      3. Token-overlap fuzzy match — for very old / demo-seed labels
         that don't match any alt-key. Best non-zero overlap wins,
         with a minimum overlap of 3 tokens to avoid false positives.

    Tier 3 lets a saved-chat label like "NCERT Class 6 Maths" still
    resolve to "NCERT Class 6 · Mathematics — Ganita Prakash · Chapter 1"
    even if the alt-key indexing missed it.
    """
    if not source_name:
        return None
    s = source_name.strip()
    m = build_path_map()
    # Tier 1: exact
    if s in m:
        return m[s]
    # Tier 2: case-insensitive
    s_lower = s.lower()
    for k, v in m.items():
        if k.lower() == s_lower:
            return v
    # Tier 3: token-overlap fuzzy match. Score each key by Jaccard-ish
    # similarity to the query tokens; require at least 3 shared tokens
    # (e.g. "NCERT", "Class", "6") to avoid matching across publishers.
    query_tokens = _tokenize(s)
    if len(query_tokens) < 2:
        return None
    best: tuple[int, Path | None] = (0, None)
    for k, v in m.items():
        key_tokens = _tokenize(k)
        overlap = len(query_tokens & key_tokens)
        if overlap >= 3 and overlap > best[0]:
            best = (overlap, v)
    return best[1]
