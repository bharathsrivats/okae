"""Classroom-level context: one brief, written once by the teacher, read by the tutor on every turn.

The teacher describes the class in their own words ("a rural Guatemala classroom, children speak
K'iche' and Spanish at home, ..."). The model DRAFTS a short brief from that; the teacher edits and
approves it; only the approved brief reaches the tutor. A draft the teacher has not saved is never
used. The same draft step turns a casual per-student note or accommodation into a clean instruction.
"""
from __future__ import annotations

import re

from app.services import settings as app_settings

RAW_MAX = 1500
BRIEF_MAX = 700
FAST_BRIEF_MAX = 260
_K_RAW, _K_BRIEF, _K_AT = "class_raw", "class_brief", "class_updated_at"

_CLASS_SYSTEM = (
    "You write a classroom brief that an AI tutor reads before every answer. The reader is the TUTOR, "
    "never the children: do not greet anyone, do not say 'class' or 'we', and describe the children in "
    "the third person. Use ONLY facts the teacher wrote; never add a fact, name or number. Keep every "
    "language, place, food, crop, currency and festival the teacher named. Write four labelled lines, "
    "each one short:\n"
    "Setting: ...\nHome languages and English level: ...\nLocal examples to use: ...\nStudying: ...\n"
    "Then one line starting 'Tutor:' with how to speak to these children (short sentences, define new "
    "words, give the home-language word when it helps).\n\n"
    "EXAMPLE. Teacher wrote: 'A town school near Kisumu, Kenya. Children speak Dholuo and Swahili at home "
    "and learn in English. They sit KCPE. Use maize, fishing on Lake Victoria and shillings in examples.'\n"
    "Brief:\nSetting: Town school near Kisumu, Kenya.\n"
    "Home languages and English level: Dholuo and Swahili at home; learning in English.\n"
    "Local examples to use: maize, fishing on Lake Victoria, Kenyan shillings.\n"
    "Studying: Kenyan curriculum; the children sit KCPE.\n"
    "Tutor: Use short sentences, define new words simply, and give the Swahili word when it helps."
)
_STUDENT_SYSTEM = {
    "notes": (
        "Rewrite a teacher's private note about one child as an instruction for an AI tutor. The reader is "
        "the TUTOR. Use ONLY what the teacher wrote: keep every fact, every number and every time, and add "
        "no diagnosis or fact. Two lines:\n"
        "About the child: (the teacher's facts, in order, in plain words)\n"
        "Tutor: (three short adjustments that follow directly from those facts)\n\n"
        "EXAMPLE. Teacher wrote: 'slow reader, good at drawing, gives up after two wrong tries'.\n"
        "About the child: Reads slowly. Good at drawing. Gives up after two wrong tries.\n"
        "Tutor: Use short texts. Use drawings or diagrams to explain. Encourage another try before giving the answer."
    ),
    "accommodations": (
        "Rewrite a teacher's note about one child's learning accommodations as rules for an AI tutor. The "
        "reader is the TUTOR. Keep every accommodation the teacher gave, with its numbers and times, and add "
        "none. Write short plain sentences the tutor must follow every turn, one per accommodation.\n\n"
        "EXAMPLE. Teacher wrote: 'extra time, no idioms, read maths questions aloud'.\n"
        "Allow extra time to answer. Do not use idioms or figures of speech. Read maths questions aloud when voice is on."
    ),
}


def missing_terms(raw: str, draft: str, limit: int = 6) -> list[str]:
    """Words the teacher wrote that the draft left out, so a dropped fact is visible in the form.
    Whole-word match with simple endings ("fraction" matches "fractions"), so "quetzal" is not
    satisfied by "Quetzaltenango". Short filler is skipped; longer words are listed first."""
    stop = set("about their there which these those would could should while where being because "
               "through other children student students class school many most some very also often "
               "speak speaks needs after before every again still".split())
    low = (draft or "").lower()
    seen, out = set(), []
    for w in re.findall(r"[A-Za-z\u00C0-\u017F][A-Za-z\u00C0-\u017F'\-]{4,}", raw or ""):
        k = w.lower()
        stem = re.sub(r"(ing|ed|es|s)$", "", k) if len(k) > 6 else k
        if k in stop or stem in seen:
            continue
        seen.add(stem)
        if not re.search(r"(?<![a-z\u00C0-\u017F])" + re.escape(stem) + r"(s|es|ed|ing)?(?![a-z\u00C0-\u017F])", low):
            out.append(w)
    out.sort(key=len, reverse=True)   # names and long content words first
    return out[:limit]


def get() -> dict:
    return {"raw": app_settings.get(_K_RAW, "") or "",
            "brief": app_settings.get(_K_BRIEF, "") or "",
            "updated_at": app_settings.get(_K_AT, "") or ""}


def save(raw: str, brief: str) -> dict:
    import datetime as _dt
    raw = (raw or "").strip()[:RAW_MAX]
    brief = (brief or "").strip()[:BRIEF_MAX]
    app_settings.set(_K_RAW, raw)
    app_settings.set(_K_BRIEF, brief)
    app_settings.set(_K_AT, _dt.datetime.now(_dt.UTC).strftime("%Y-%m-%d %H:%M UTC"))
    return get()


def _trim_sentences(text: str, limit: int) -> str:
    """Cut at the last full sentence within `limit` characters (or at a word if there is none)."""
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    m = list(re.finditer(r"[.!?](?=\s|$)", cut))
    if m and m[-1].end() >= limit * 0.4:
        return cut[: m[-1].end()]
    return cut.rsplit(" ", 1)[0].rstrip(",;:") + "."


def brief_for_prompt(*, short: bool = False) -> str:
    """The approved brief, safe to place in a prompt; empty when none is saved."""
    try:
        brief = app_settings.get(_K_BRIEF, "") or ""
    except Exception:  # noqa: BLE001 — no DB context (tests, scripts): no brief
        return ""
    brief = _trim_sentences(brief, FAST_BRIEF_MAX if short else BRIEF_MAX)
    if not brief:
        return ""
    from app.services.exams import _strip_sentinels
    return _strip_sentinels(brief)


def _draft(system: str, text: str, max_tokens: int = 220) -> str:
    from app.services.llm import chat
    out = chat([{"role": "system", "content": system},
                {"role": "user", "content": text.strip()[:RAW_MAX]}], num_predict=max_tokens)
    out = re.sub(r"^\s*(brief|instruction|rules)\s*:\s*", "", (out or "").strip(), flags=re.I)
    return out.strip()


def draft_class_brief(raw: str) -> str:
    return _trim_sentences(_draft(_CLASS_SYSTEM, raw), BRIEF_MAX)


def draft_student_note(raw: str, kind: str = "notes") -> str:
    return _trim_sentences(_draft(_STUDENT_SYSTEM.get(kind, _STUDENT_SYSTEM["notes"]), raw, 160), 600)
