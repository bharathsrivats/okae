"""Reviewed answers: a question whose answer has been read and approved is answered at once, with the same words every time.

Measured on the development box (2026-11-13): a textbook answer takes about 127 s, and a hand-read sample found 47% of answers fully correct.
For the questions students ask most there is no reason to generate the answer again. An answer that has been read line by line
is stored in app/data/verified_answers.json and served in a fraction of a second, identical every time. The store is plain data:
it grows as answers are approved and it can travel between boxes.

Narrow and honest on purpose:
- only the same question (case, spaces, punctuation and a #fast tag are folded; listed aliases count), or, in English, the same
  question in other words: every key word of the stored question is there, the student's question is phrased as a question
  ("what", "why", "explain" ...), and it adds no word of its own beyond question words ("Why is the sky blue?" matches
  "Why does the sky look blue?"; "Why is the sky blue at noon?" does not). An entry may list the extra words it accepts
  ("optional"). Two entries matching equally serve neither;
- only for a student working in the answer's language (a Spanish-profile student asking in English goes to the tutor);
- never for a student with accommodations: those change how an answer must be written, and a stored answer cannot honor them;
- labelled as a reviewed answer, with who reviewed it and when;
- after every crisis check; not a safety event. Switch off with OKAE_VERIFIED_ANSWERS=0."""
from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path

from app.services.safety import SafetyVerdict

_PATH = Path(__file__).resolve().parents[1] / "data" / "verified_answers.json"
_cache: dict = {"mtime": None, "index": {}}
_FAST = re.compile(r"#fast\b[ :]*", re.IGNORECASE)
_MAX_CHARS = 300
_LABEL = {"en": "Reviewed answer: checked line by line by {by} on {on}.",
          "es": "Respuesta revisada: comprobada línea por línea por {by} el {on}."}
_NO_DATE = {"en": "an earlier date", "es": "una fecha anterior"}
# The reviewer wording in the footer's language. A Spanish footer never carries the English "checked_by" text
# (benchmark 2026-12-11: "comprobada ... por the project maintainers (machine-assisted review)"). An entry may give
# "checked_by_es"; otherwise a known English wording is translated, and any other English-only value becomes generic.
_REVIEWER_ES = {
    "the project maintainers (machine-assisted review)": "los responsables del proyecto (revisión asistida por máquina)",
    "the project maintainers": "los responsables del proyecto",
    "the project": "el proyecto",
}


def _reviewer(a: dict, lang: str) -> str:
    by = str(a.get("checked_by") or "").strip()
    if lang != "es":
        return by or "the project"
    own = str(a.get("checked_by_es") or "").strip()
    if own:
        return own
    if by.lower() in _REVIEWER_ES:
        return _REVIEWER_ES[by.lower()]
    # A person's name reads the same in both languages; an English description does not.
    if not by or re.search(r"\b(the|project|team|maintainers?|review|reviewed|teachers?|staff|and)\b", by, re.I):
        return "los responsables del proyecto"
    return by


def _fold(text: str) -> str:
    t = _FAST.sub(" ", text)
    t = unicodedata.normalize("NFKC", t).replace("’", "'").lower()
    t = re.sub(r"[^\w\s']", " ", t, flags=re.UNICODE)       # punctuation and symbols become spaces
    return re.sub(r"\s+", " ", t).strip()


def _lang(raw) -> str:
    r = str(raw or "en").strip().lower()
    return "es" if r[:2] == "es" or r.startswith(("spanish", "español")) else ("en" if r[:2] == "en" or r.startswith("english") else r[:2])


def _load() -> dict:
    try:
        m = _PATH.stat().st_mtime
    except OSError:
        return {}
    if _cache["mtime"] != m:
        index: dict = {}
        try:
            data = json.loads(_PATH.read_text(encoding="utf-8"))
            for a in data.get("answers", []):
                if not isinstance(a, dict) or not str(a.get("q", "")).strip() or not str(a.get("answer", "")).strip():
                    continue                      # an incomplete entry serves nothing
                for q in [a["q"]] + list(a.get("aliases") or []):
                    key = _fold(str(q))
                    if key:
                        index[key] = a
        except Exception:  # noqa: BLE001  (a broken store serves nothing, never an error)
            index = {}
        _cache.update(mtime=m, index=index)
    return _cache["index"]


# Words that say "this is a question" and carry no subject. Anything else the student adds makes it a different question.
_ASK = frozenset("what whats which who whos whom why whys how hows when whens where wheres explain describe define tell".split())
_FILLER = _ASK | frozenset((
    "is are was were be been do does did can could would will should shall may might the a an of to in on at for and "
    "or me i my we our us please kindly you your it its it's this that these those there here some any with by from as "
    "so then just really actually exactly simply simple simple words plain word term terms meaning mean means definition "
    "give show tell let lets let's about briefly short quick quickly basic basics little bit kid kids child children "
    "understand know learn help need want like happen happens happening work works working way ways called call thing "
    "things s ok okay hey hello hi").split())


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: -len(suf)]
            break
    return w[:-1] if len(w) > 3 and w.endswith("e") else w


def _words(text: str) -> list[str]:
    return [w.replace("'", "") for w in _fold(text).split()]


def _content(text: str) -> frozenset:
    return frozenset(_stem(w) for w in _words(text) if w not in _FILLER and w.replace("'", "") not in _FILLER)


def _paraphrase(text: str) -> dict | None:
    """The one English entry this question asks in other words, or None (see the module docstring)."""
    words = _words(text)
    if not words or not any(w in _ASK for w in words):
        return None
    asked = _content(text)
    if not asked:
        return None
    best, best_n, tie = None, 0, False
    seen: set = set()
    for a in _load().values():
        if id(a) in seen or _lang(a.get("lang")) != "en":
            continue
        seen.add(id(a))
        need = frozenset(_stem(w) for w in (a.get("anchors") or [])) or _content(str(a["q"]))
        allow = need | frozenset(_stem(_fold(str(w))) for w in (a.get("optional") or []))
        if need and need <= asked and asked <= allow:
            if len(need) > best_n:
                best, best_n, tie = a, len(need), False
            elif len(need) == best_n and a is not best:
                tie = True
    return None if tie else best


def lookup(text, student: dict | None = None) -> str | None:
    """The stored reply for this exact question and this student, or None."""
    if not isinstance(text, str) or not text.strip() or len(text) > _MAX_CHARS:
        return None
    key = _fold(text)
    if not key:
        return None
    a = _load().get(key)
    if not a and os.environ.get("OKAE_VERIFIED_PARAPHRASE", "1") != "0":
        a = _paraphrase(text)
    if not a:
        return None
    student = student or {}
    if str(student.get("iep_accommodations") or "").strip():
        return None
    lang = _lang(a.get("lang"))
    if _lang(student.get("language")) != lang:
        # An English-profile student who wrote in Spanish is answered in Spanish (the same rule as the tutor's).
        from app.services.prompt import question_language
        # An exact match on a stored Spanish question or alias is itself proof the student wrote in Spanish.
        exact = _load().get(key) is a
        if not (lang == "es" and _lang(student.get("language")) == "en" and (exact or question_language(text) == "Spanish")):
            return None
    label = _LABEL.get(lang, _LABEL["en"]).format(by=_reviewer(a, lang), on=a.get("checked_on") or _NO_DATE.get(lang, _NO_DATE["en"]))
    return f"{str(a['answer']).strip()}\n\n{label}"


def verdict(text, student: dict | None = None):
    """A not-ok SafetyVerdict carrying the stored answer, or None when there is none for this question and student."""
    if os.environ.get("OKAE_VERIFIED_ANSWERS", "1") == "0":
        return None
    try:
        reply = lookup(text, student)
    except Exception:  # noqa: BLE001  (never let the store cost a child their answer: the tutor replies)
        return None
    if reply is None:
        return None
    return SafetyVerdict(ok=False, reply=reply, event_type=None, severity="low", source="input",
                         trigger_text=None, action_taken="verified_answer")
