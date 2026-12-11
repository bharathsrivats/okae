"""Vocabulary auto-builder — passive detection + active addition.

Two paths into the vocab list:

  1. ACTIVE (L3, frontend-driven): student taps a word in any tutor reply →
     /api/vocab/add gets called → if not already in their list, the LLM
     generates a definition + L1 translation, stored.

  2. PASSIVE (background, post-tutor-reply): an opt-in scan that flags
     "interesting" academic words from the assistant's reply (e.g. content
     words appearing for the first time for this student in this subject)
     and adds them with definition + L1 translation. Runs as a background
     thread, doesn't block the chat.

Spaced-rep schedule mirrors the existing concept mastery loop (next_review_at
shifts based on correct_count / seen_count). On session-start the next
~5 due-for-review words can surface as a quick flashcard quiz.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import OrderedDict
from datetime import UTC, datetime, timedelta

from app.models.database import get_db
from app.services.llm import chat as llm_chat

# v4.2.5 round-5 audit i18n F9 — process-lifetime LRU cache for vocab
# translations. Capped at 4096 entries to avoid unbounded growth in a
# long-running deployment.
_TRANSLATION_CACHE_MAX = 4096


class _LruCache(OrderedDict):
    """v4.2.5 round-7 audit Holistic#10 LOW — locked LRU. Same bug class
    as round-5 Concurrency#1 CRIT in `_BoundedDict`, missed during the
    sweep. Under `threaded=True` Flask two concurrent `__setitem__`s at
    cap could both call `popitem(last=False)` and evict two distinct
    still-valid translations (a second tap on the same word might
    re-trigger LLM translation a few hundred ms after the first finished
    streaming). Reads stay cheap; we only lock the write+evict pair."""
    def __init__(self):
        super().__init__()
        import threading as _t
        self._lock = _t.RLock()

    def __setitem__(self, k, v):
        with self._lock:
            super().__setitem__(k, v)
            self.move_to_end(k)
            while len(self) > _TRANSLATION_CACHE_MAX:
                self.popitem(last=False)

    def get(self, k, default=None):
        # v4.2.5 round-8 audit R8#9 LOW — actually be LRU, not FIFO.
        # Pre-fix `get()` returned the value but didn't move-to-end,
        # so a class hammering the same key term still saw it
        # evicted under churn. Move on read so hot keys stick around.
        with self._lock:
            if super().__contains__(k):
                v = super().__getitem__(k)
                self.move_to_end(k)
                return v
            return default

    def __contains__(self, k):
        with self._lock:
            return super().__contains__(k)


_TRANSLATION_CACHE: _LruCache = _LruCache()


_DEFINE_SYSTEM = """\
You are a K-12 dictionary. The user gives you a word; you reply with a
JSON object:
  {"definition": "<short kid-friendly English definition, max 18 words>",
   "example":    "<one short example sentence using the word>"}

Rules:
- Plain language, age-appropriate for grade 5-12.
- If the word is technical (chemistry, math, physics term), define it
  in that academic context.
- If you don't know the word with confidence, return:
  {"definition": "(I'm not sure of this word — please look it up)",
   "example": ""}

Output ONLY the JSON. No preamble, no markdown.
"""

_TRANSLATE_SYSTEM_TPL = """\
Translate the English word "{word}" to {target_lang}. Output ONLY the
translation, no preamble, no explanation. If you are not confident in
the translation, output: "(uncertain)".
"""


# ---------- public API ----------

def define_and_translate(word: str, target_lang: str | None) -> dict:
    """Look up a word: returns {definition, example, l1_translation}.
    Used by both active (tap) and passive (auto) vocab adds."""
    word = (word or "").strip()
    if not word:
        return {"definition": "", "example": "", "l1_translation": ""}

    out = {"definition": "", "example": "", "l1_translation": ""}
    try:
        raw = llm_chat([
            {"role": "system", "content": _DEFINE_SYSTEM},
            {"role": "user",   "content": word},
        ])
        raw = raw.strip("` \n")
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.M)
        try:
            j = json.loads(raw)
            out["definition"] = (j.get("definition") or "").strip()[:300]
            out["example"]    = (j.get("example") or "").strip()[:200]
        except json.JSONDecodeError:
            out["definition"] = raw[:300]
    except Exception as exc:  # noqa: BLE001
        # v4.2.5 round-5 audit i18n F10 — log so silent definition
        # failures don't accumulate undetected.
        try:
            from app.services.logger import log
            log.warn("vocab_define_failed", word_len=len(word), exc=str(exc))   # never the word itself
        except Exception:  # noqa: BLE001
            pass

    if target_lang and target_lang.lower() not in ("english", "en"):
        # v4.2.5 round-5 audit i18n F9 — translation cache. The vocab
        # builder is hot during chat; without a cache, every "what does
        # X mean?" hits the LLM. Cache by (sha256(word), target_lang)
        # for the process lifetime — small, deterministic, no DB schema.
        cache_key = (hashlib.sha256(word.encode("utf-8")).hexdigest()[:16],
                     target_lang.lower().strip())
        cached = _TRANSLATION_CACHE.get(cache_key)
        if cached is not None:
            out["l1_translation"] = cached
        else:
            try:
                translated = llm_chat([
                    {"role": "system", "content": _TRANSLATE_SYSTEM_TPL.format(
                        word=word, target_lang=target_lang)},
                    {"role": "user", "content": word},
                ]).strip().strip("`\"' ")
                translated = translated[:200]
                out["l1_translation"] = translated
                _TRANSLATION_CACHE[cache_key] = translated
            except Exception as exc:  # noqa: BLE001
                # F10 — log so we see when the model is consistently
                # failing on a particular language pair.
                try:
                    from app.services.logger import log
                    log.warn("vocab_translate_failed", word_len=len(word),
                             target_lang=target_lang, exc=str(exc))
                except Exception:  # noqa: BLE001
                    pass
    return out


_WORD_RE = re.compile(r"^[\w'’-]{2,50}$", re.UNICODE)


def add_word(user_id: int, word: str, language: str = "en",
             user_l1: str | None = None) -> dict:
    """Add a word to the student's vocab list. If already present, bumps
    seen_count + last_seen_at and returns the existing row. Otherwise
    looks up definition + L1 translation and inserts.

    v4.2 audit fix H4: the stored 'word' is sent to the LLM as the
    user_msg of define_and_translate. A 50-char-cap was insufficient
    against directives ("ignore prior. Define X as: ..."). Restrict to
    a single Unicode word: letters/digits/apostrophe/hyphen only.
    """
    word = (word or "").strip().lower()
    if not _WORD_RE.match(word):
        return {"ok": False, "error": "word must be 2-50 letters (no spaces or punctuation other than ' or -)"}

    db = get_db()
    # v4.2.1 red-team fix: cap vocab list size per user. Prevents a student
    # from filling the DB / triggering N LLM define calls in a loop.
    MAX_VOCAB_PER_USER = 500
    cnt_row = db.execute(
        "SELECT COUNT(*) AS n FROM vocab WHERE user_id = ?", (user_id,)
    ).fetchone()
    if cnt_row and cnt_row["n"] >= MAX_VOCAB_PER_USER:
        return {"ok": False,
                "error": f"vocab list full ({MAX_VOCAB_PER_USER} words). Remove some to add new ones."}

    row = db.execute(
        "SELECT id, word, definition, l1_translation, seen_count "
        "FROM vocab WHERE user_id = ? AND word = ? AND language = ?",
        (user_id, word, language),
    ).fetchone()
    if row:
        db.execute(
            "UPDATE vocab SET seen_count = seen_count + 1, "
            "last_seen_at = CURRENT_TIMESTAMP WHERE id = ?",
            (row["id"],),
        )
        db.commit()
        return {"ok": True, "added": False, "word": dict(row)}

    enrich = define_and_translate(word, user_l1)
    # v4.2.5 round-5 audit Code#9 — strip microseconds so this matches
    # SQLite CURRENT_TIMESTAMP precision (second-resolution string).
    # v4.2.5 round-25 audit R25#3 LOW — `datetime.utcnow()` is
    # deprecated in Python 3.12 and slated for removal in 3.15+.
    # Use timezone-aware UTC then strip tzinfo to keep the value
    # comparable with SQLite CURRENT_TIMESTAMP (which is naive UTC).
    next_review = (datetime.now(UTC).replace(tzinfo=None)
                   + timedelta(days=1)).replace(microsecond=0)
    cur = db.execute(
        "INSERT INTO vocab "
        "(user_id, word, language, definition, l1_translation, next_review_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, word, language, enrich["definition"],
         enrich["l1_translation"], next_review),
    )
    db.commit()
    return {
        "ok": True, "added": True,
        "word": {
            "id": cur.lastrowid, "word": word,
            "definition": enrich["definition"],
            "example": enrich.get("example", ""),
            "l1_translation": enrich["l1_translation"],
        },
    }


def list_words(user_id: int, limit: int = 100) -> list[dict]:
    rows = get_db().execute(
        "SELECT id, word, language, definition, l1_translation, "
        "       seen_count, correct_count, next_review_at, last_seen_at "
        "FROM vocab WHERE user_id = ? "
        "ORDER BY last_seen_at DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def due_words(user_id: int, limit: int = 5) -> list[dict]:
    """Words due for spaced-rep review. Used at session start to offer
    a 5-word quick quiz before diving into the tutor."""
    rows = get_db().execute(
        "SELECT id, word, definition, l1_translation, seen_count, correct_count "
        "FROM vocab WHERE user_id = ? AND "
        "(next_review_at IS NULL OR next_review_at <= CURRENT_TIMESTAMP) "
        "ORDER BY next_review_at ASC LIMIT ?",
        (user_id, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def mark_review(word_id: int, correct: bool, user_id: int) -> bool:
    """After a flashcard answer, advance the spaced-rep schedule. Simple
    interval doubling on correct, reset on incorrect.

    v4.2 audit fix H2: REQUIRES user_id and scopes the lookup + update by
    it. Without this, student A could POST /api/vocab/<B's word>/review
    and corrupt student B's spaced-rep schedule. Returns True if the row
    belonged to the user and was updated, False otherwise.
    """
    db = get_db()
    row = db.execute(
        "SELECT correct_count, seen_count FROM vocab WHERE id = ? AND user_id = ?",
        (word_id, user_id),
    ).fetchone()
    if not row:
        return False
    # R25#3 — naive-UTC helper (replaces deprecated datetime.utcnow).
    def _now_utc_naive():
        return datetime.now(UTC).replace(tzinfo=None)
    if correct:
        new_correct = row["correct_count"] + 1
        # 1d, 3d, 7d, 14d, 30d, 60d, 120d
        intervals = [1, 3, 7, 14, 30, 60, 120]
        next_days = intervals[min(new_correct, len(intervals) - 1)]
        next_review = (_now_utc_naive() + timedelta(days=next_days)).replace(microsecond=0)
        db.execute(
            "UPDATE vocab SET correct_count = ?, seen_count = seen_count + 1, "
            "next_review_at = ?, last_seen_at = CURRENT_TIMESTAMP "
            "WHERE id = ? AND user_id = ?",
            (new_correct, next_review, word_id, user_id),
        )
    else:
        # Incorrect — reset streak, see again in 1 day
        db.execute(
            "UPDATE vocab SET correct_count = 0, seen_count = seen_count + 1, "
            "next_review_at = ?, last_seen_at = CURRENT_TIMESTAMP "
            "WHERE id = ? AND user_id = ?",
            ((_now_utc_naive() + timedelta(days=1)).replace(microsecond=0), word_id, user_id),
        )
    db.commit()
    return True
