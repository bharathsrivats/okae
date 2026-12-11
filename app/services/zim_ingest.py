"""Tutor intelligence: Kiwix ZIM ingestion (unified knowledge layer).

ZIM files are pre-curated offline content packs (WikiMed, Wiktionary,
Wikipedia subsets, Khan Academy mirrors, etc.). We extract HTML articles,
strip tags, and feed the text into the SAME ChromaDB collection used for
PDFs — tagged `type=reference` so the prompt builder cites them as such.
"""
from __future__ import annotations

import hashlib
import re
from html import unescape
from pathlib import Path

from app.services.rag import get_collection

# v4.2.5 user-feedback fix — strip <style>/<script> CONTENTS too
# (not just the tags). Pre-fix the simple `<[^>]+>` removed only tag
# delimiters, leaving the CSS/JS body inside <style>...</style>
# blocks as plain text. Wikipedia ZIM articles ship with inline
# `.mw-parser-output { ... }` style blocks; once stripped of tags
# the CSS body survived and got chunked + embedded as "content".
# 367,000 such CSS-noise chunks accumulated in the index and
# monopolised retrieval for natural-language STEM queries because
# their generic text embedded close to many queries. Removing
# style/script bodies BEFORE the tag strip closes the source.
_STYLE_RE  = re.compile(r"<style[^>]*>.*?</style>", re.IGNORECASE | re.DOTALL)
_SCRIPT_RE = re.compile(r"<script[^>]*>.*?</script>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
# Belt-and-suspenders: even if some inline CSS escaped the style
# stripper, reject any chunk whose content matches these patterns
# at chunk-acceptance time. Cheap to evaluate; saves us from a
# repeat of the original ingest pollution.
_CSS_NOISE_MARKERS = (
    "mw-parser-output",
    "@media print",
    "@media screen",
    "skin-theme",
    "{{cite",
    "{margin:",
    "{padding:",
    "{background:",
    "{display:",
)

# v4.2.5 RAG audit — Wikipedia article-footer patterns. Every
# Wikipedia article ends with a CC-BY-SA license footer; that text
# is identical across all 200K+ Simple Wikipedia articles and
# embeds to the same vector → it monopolises retrieval for vague
# queries. Drop chunks whose dominant content is the footer.
_FOOTER_MARKERS = (
    "issued from Wikipedia",
    "Creative Commons Attribution-Share Alike",
    "Additional terms may apply for the media files",
)


def _is_footnote_only(text: str) -> bool:
    """Wikipedia 'References' sections come through as chunks that
    are mostly `↑` arrows followed by citation metadata; useless
    for retrieval and they also embed close to many queries."""
    if not text:
        return False
    n_arrows = text.count(" ↑ ")
    return n_arrows >= 3 and n_arrows * 60 > len(text)


def _strip_html(html: str) -> str:
    no_style = _STYLE_RE.sub(" ", html)
    no_script = _SCRIPT_RE.sub(" ", no_style)
    text = unescape(_TAG_RE.sub(" ", no_script))
    return _WS_RE.sub(" ", text).strip()


def _looks_like_markup(chunk_text: str) -> bool:
    """Reject chunks that are clearly CSS/JS/template residue OR
    Wikipedia license-footer / references-only content."""
    if any(marker in chunk_text for marker in _CSS_NOISE_MARKERS):
        return True
    if any(marker in chunk_text for marker in _FOOTER_MARKERS):
        return True
    if _is_footnote_only(chunk_text):
        return True
    return False


def _strip_article_tail(text: str) -> str:
    """Drop everything from the start of the CC-BY-SA license footer
    onward. The footer adds no information and dilutes the article's
    final chunk's embedding.

    v4.2.5 R34#3 MED fix — case-insensitive marker search. Pre-fix
    `text.find(marker)` was case-sensitive; a future Wikipedia
    template change ("Issued from Wikipedia") or a sentence-cased
    variant slipped past the strip and the footer text re-polluted
    the article's last chunk. The `rag.py` query-time noise filter
    uses re.IGNORECASE already; this brings ingest into alignment."""
    text_lower = text.lower()
    earliest = -1
    for marker in _FOOTER_MARKERS:
        i = text_lower.find(marker.lower())
        if i > 0 and (earliest == -1 or i < earliest):
            earliest = i
    if earliest > 0:
        return text[:earliest].rstrip()
    return text


def _chunk(text: str, chunk_chars: int = 1024, overlap: int = 200) -> list[str]:
    if not text:
        return []
    # v4.2.5 RAG audit fix — trim the CC-BY-SA license footer BEFORE
    # chunking so the article's last real chunk isn't truncated to
    # half-content + half-footer (which embeds badly for both).
    text = _strip_article_tail(text)
    stride = chunk_chars - overlap
    raw = [
        text[i : i + chunk_chars].strip()
        for i in range(0, len(text), stride)
        if len(text[i : i + chunk_chars].strip()) > 100
    ]
    # Reject the noise chunks at the chunk boundary too.
    return [c for c in raw if not _looks_like_markup(c)]


def ingest_zim(zim_path: Path, *, source_label: str | None = None,
               max_articles: int = 5_000, min_chars: int = 200) -> dict:
    """Ingest up to `max_articles` text articles from a Kiwix ZIM file.

    Returns {'articles': N, 'chunks': N, 'source': label}. Each chunk is
    tagged `type='reference'` and `source=<label>` so citations read e.g.
    "According to Wiktionary (en, simple)…".
    """
    from libzim.reader import Archive  # lazy: heavy native binding

    zim_path = Path(zim_path)
    if not zim_path.exists():
        raise FileNotFoundError(zim_path)
    label = source_label or zim_path.stem
    collection = get_collection()
    # Idempotent: drop any prior chunks from this source first.
    #
    # v4.2.5 RAG audit fix — paginated delete. chromadb's
    # `delete(where=...)` enforces a 41,666-row batch ceiling
    # internally; sources with more chunks (e.g. Wikipedia Simple
    # with ~116K chunks after first ingest) fail with
    # `BatchSizeExceededError`. Page through the IDs manually.
    DEL_BATCH = 40000
    while True:
        existing = collection.get(
            where={"source": label}, limit=DEL_BATCH, include=[]
        )
        if not existing.get("ids"):
            break
        collection.delete(ids=existing["ids"])

    archive = Archive(str(zim_path))
    docs, ids, metas = [], [], []
    seen_titles: set[str] = set()
    article_count = 0

    for i in range(min(archive.entry_count, max_articles * 4)):
        if article_count >= max_articles:
            break
        try:
            entry = archive._get_entry_by_id(i)
        except Exception:
            continue
        if entry.is_redirect:
            continue
        try:
            item = entry.get_item()
        except Exception:
            continue
        mime = (item.mimetype or "").lower()
        if "text/html" not in mime:
            continue
        title = (entry.title or "").strip()
        if not title or title in seen_titles:
            continue
        try:
            raw = item.content.tobytes().decode("utf-8", errors="ignore")
        except Exception:
            continue
        text = _strip_html(raw)
        if len(text) < min_chars:
            continue
        seen_titles.add(title)
        article_count += 1

        for chunk_idx, chunk in enumerate(_chunk(text)):
            chunk_id = hashlib.sha1(
                f"{label}|{title}|{chunk_idx}|{chunk[:64]}".encode(),
                usedforsecurity=False,
            ).hexdigest()
            docs.append(chunk)
            ids.append(chunk_id)
            metas.append({
                "source": label,
                "page": chunk_idx + 1,    # ZIMs have no page numbers; use chunk index
                "type": "reference",
                "title": title[:120],
                "provider": "Kiwix",
                "publisher": "Wikimedia / Kiwix",
                "license": "CC BY-SA (Wikimedia)",
                "license_short": "CC BY-SA",
                "source_url": "https://kiwix.org",
            })

    if not docs:
        return {"articles": article_count, "chunks": 0, "source": label}

    BATCH = 64
    for i in range(0, len(docs), BATCH):
        collection.add(
            documents=docs[i : i + BATCH],
            ids=ids[i : i + BATCH],
            metadatas=metas[i : i + BATCH],
        )
    return {"articles": article_count, "chunks": len(docs), "source": label}
