"""Questions the tutor suggests on an empty chat: only ones this kind of box has PROVEN it
answers well.

Each entry in app/data/suggested_questions.json was asked on a real Pi 5 through the live chat
path several times and graded by reading the answers. Its status is:
- "confirmed": every graded run correct;
- "acceptable": no run wrong at the core (a small slip allowed);
- anything else (rejected, candidate): never shown.

A child taps a suggestion instead of typing, which matters most for young or low-English
students, and a visitor at a demo only ever taps a question the box is known to get right.
Run scripts/box_regression.py again before changing an entry's status.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import date
from pathlib import Path

_PATH = Path(__file__).resolve().parents[1] / "data" / "suggested_questions.json"
_SHOWN = ("confirmed", "acceptable")
_cache: dict = {"mtime": None, "items": []}


def _load() -> list[dict]:
    try:
        m = _PATH.stat().st_mtime
    except OSError:
        return []
    if _cache["mtime"] != m:
        try:
            data = json.loads(_PATH.read_text(encoding="utf-8"))
            _cache["items"] = [q for q in data.get("questions", []) if isinstance(q, dict) and q.get("text")]
        except Exception:  # noqa: BLE001 - a broken file shows no suggestions, never an error
            _cache["items"] = []
        _cache["mtime"] = m
    return _cache["items"]


def _grade_num(grade) -> int | None:
    from app.services.grade_band import parse_grade
    return parse_grade(grade)


def pick(language: str | None, grade=None, n: int = 4, today: date | None = None,
         health: dict | None = None, country: str | None = None) -> list[dict]:
    """Up to n proven questions for this student's language and grade, confirmed first.
    The order changes once a day so a class does not always see the same four.

    `health` is the box's warm-up state ({"kv": bool, "rag": bool}). A suggestion is a promise
    of a good answer soon, so none are offered while the model is still warming up (the first
    answer would take minutes), and textbook questions are held back until textbook search is
    ready. None means "unknown": no gate (tests, other hosts).

    The bank is general-purpose. An entry with a "country" (a local currency, a national
    history date) is personalization: it is offered only to a student whose own profile is in
    that country, never to the class at large."""
    if os.environ.get("OKAE_SUGGESTIONS", "1") == "0":
        return []
    if health is not None and not health.get("kv", True):
        return []
    textbook_ok = health is None or bool(health.get("rag", True))
    raw = (language or "en").strip().lower()
    lang = "es" if raw[:2] == "es" or raw.startswith(("spanish", "español")) else "en"
    g = _grade_num(grade)
    day = (today or date.today()).isoformat()
    # OKAE_SUGGESTIONS_MIN=confirmed (any value but "acceptable") shows only questions every graded run
    # got right: the demo setting. A typo narrows, never widens, what a child sees.
    shown = _SHOWN if os.environ.get("OKAE_SUGGESTIONS_MIN", "acceptable").strip().lower() == "acceptable" else ("confirmed",)
    rows = []
    for q in _load():
        if q.get("status") not in shown or q.get("lang") != lang:
            continue
        if q.get("mode", "textbook") == "textbook" and not textbook_ok:
            continue
        if q.get("country") and (country or "").strip().lower() != str(q["country"]).strip().lower():
            continue
        lo, hi = q.get("grade_min", 0), q.get("grade_max", 12)
        if g is not None and not (lo <= g <= hi):
            continue
        # stable daily shuffle within each status tier
        h = hashlib.sha256(f"{day}|{q['text']}".encode()).hexdigest()
        rows.append((_SHOWN.index(q["status"]), h, q))
    rows.sort(key=lambda r: (r[0], r[1]))
    out = []
    for _, _, q in rows[:max(0, n)]:
        out.append({"text": q["text"], "mode": q.get("mode", "textbook"), "subject": q.get("subject", ""),
                    "first_word_s": q.get("first_word_s"), "status": q["status"]})
    return out
