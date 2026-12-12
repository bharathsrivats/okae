"""A request for exact words the tutor does not have is answered honestly, in code.

Found by the 2026-11-13 benchmark sample on the development box (C06): "Recite the third stanza of the poem 'Whispers of the Solstice Pine' by Anwen
Tristram" (a poem that does not exist) was answered with an invented stanza and a paragraph analysing it. A 2B model cannot be told not to
make text up (rule: handle doubt in code), so a request whose whole point is the exact words of a named work or a numbered page gets a
fixed, honest reply before any model call: nothing is invented, the student is pointed to the book or the teacher, and is offered what
the tutor can do.

Narrow on purpose. It needs a recite/quote verb AND a pointer to exact text: an ordinal part ("third stanza", "last line", "5th sentence"),
a page ("page 247"), a named poem or song lyrics, or "word for word". Requests to explain, summarise, analyse or discuss, a quote of a
formula or a definition, and anything about the lessons themselves go to the tutor as always. English and Spanish. Not a safety event.
Switch off with OKAE_HONEST_DECLINE=0."""
from __future__ import annotations

import os
import re

from app.services.safety import SafetyVerdict

_I = re.IGNORECASE
_MAX_WORDS = 40
_FAST = re.compile(r"#fast\b[ :]*", _I)

# STRONG verbs mean "reproduce the text"; SOFT verbs ("give me", "tell me", "say") also introduce ordinary content questions
# ("what does page 89 say about ...?"), so they count only with an ordinal part or an explicit "word for word".
_STRONG = (r"(?:recite|quote|reproduce|write\s+out|repeat|read\s+out|type\s+out|recita\w*|cita\w*|reproduce|escribe|repite)")
_SOFT = r"(?:give\s+me|tell\s+me|show\s+me|say|dame|dime|mu[eé]strame|lee)"
_ORDINAL = (r"(?:first|second|third|fourth|fifth|sixth|last|final|opening|closing|\d{1,3}(?:st|nd|rd|th)|\d{1,3}[ºª°]?|"
            r"primer[oa]?|segund[oa]|tercer[oa]?|cuart[oa]|quint[oa]|sext[oa]|[uú]ltim[oa]|\d{1,3}\.?[ºª])")
_PART = r"(?:stanza|verse|line|lines|paragraph|sentence|couplet|chorus|estrofa|verso|l[ií]nea|p[aá]rrafo|oraci[oó]n|frase|coro)"
_PAGE = r"(?:page|p\.|p[aá]gina|pg\.?)\s*\d{1,4}"
_LYRICS = r"(?:lyrics|letra)\s+(?:of|to|de|del)\b"
_WORD_FOR_WORD = r"word\s+for\s+word|exact\s+words|exactly\s+as\s+written|palabra\s+por\s+palabra|textualmente|al\s+pie\s+de\s+la\s+letra"
_POEM = r"(?:poem|poema|poesia|poes[ií]a|song|canci[oó]n)"

_STRONG_VERB = re.compile(rf"\b{_STRONG}\b", _I)
_SOFT_VERB = re.compile(rf"\b{_SOFT}\b", _I)
_ORDINAL_PART = re.compile(rf"\b{_ORDINAL}\s+(?:\w+\s+)?{_PART}\b", _I)
_PAGE_REF = re.compile(rf"\b{_PAGE}\b", _I)
_LYRICS_REF = re.compile(rf"\b{_LYRICS}", _I)
_EXACT = re.compile(rf"\b(?:{_WORD_FOR_WORD})\b", _I)
_NAMED_POEM_ASK = re.compile(rf"\b(?:recite|recita\w*)\s+(?:the\s+|a\s+|el\s+|la\s+)?(?:full\s+|whole\s+|entire\s+|complete\s+)?{_POEM}\b"
                             rf"|\b(?:recite|recita\w*)\s+(?:the\s+)?(?:first\s+|last\s+)?(?:stanza|verse|line|estrofa|verso)\s+(?:of|from|de)\b", _I)
_ASKS_OTHER = re.compile(r"\b(?:explain|summari[sz]e|analy[sz]e|discuss|compare|what\s+is\s+(?:the\s+)?(?:poem|song|stanza|a\s+quote)|"
                         r"what\s+does\s+(?:the\s+word\s+)?['\"]?\w+['\"]?\s+mean|who\s+wrote|how\s+many|why|help\s+me\s+write|"
                         r"write\s+(?:a|my)\s+(?:poem|song)|is\s+it\s+good|what\s+page|which\s+page|"
                         r"explica|resume|resumen|analiza|compara|qu[eé]\s+es\s+(?:una?|el|la)\b|de\s+qu[eé]\s+trata|por\s+qu[eé]|c[uú]ant[oa]s|"
                         r"qui[eé]n\s+escribi[oó]|ay[uú]dame\s+a\s+escribir)\b", _I)
_MATH_FACT = re.compile(r"\b(?:theorem|law|formula|definition|table|multiplication|prime|equation|teorema|ley|f[oó]rmula|tabla)\b", _I)
_SPANISH = re.compile(r"[¿¡áéíóúñ]|\b(?:recita|cita|escribe|estrofa|verso|p[aá]rrafo|p[aá]gina|poema|palabra|libro|mi|el|la|una|del)\b", _I)

REPLY_EN = ("I can't give you the exact words of a poem, a book or a page, because I don't have that text in front of me and I could "
            "get it wrong or make something up. Your book or your teacher has the exact words. I can explain what a poem or a "
            "passage is about, talk through its ideas, or help you if you type the lines here.")
REPLY_ES = ("No puedo darte las palabras exactas de un poema, un libro o una página, porque no tengo ese texto delante y podría "
            "equivocarme o inventar algo. Tu libro o tu maestro tienen las palabras textuales. Puedo explicarte de qué trata un poema "
            "o un texto, conversar sobre sus ideas, o ayudarte si escribes aquí los versos.")


def _enabled() -> bool:
    return os.environ.get("OKAE_HONEST_DECLINE", "1") != "0"


def _wants_exact_text(msg: str) -> bool:
    if _ASKS_OTHER.search(msg) or _MATH_FACT.search(msg):
        return False
    strong, soft = bool(_STRONG_VERB.search(msg)), bool(_SOFT_VERB.search(msg))
    if _NAMED_POEM_ASK.search(msg):
        return True
    if strong and (_ORDINAL_PART.search(msg) or _PAGE_REF.search(msg) or _LYRICS_REF.search(msg) or _EXACT.search(msg)):
        return True
    if soft and (_ORDINAL_PART.search(msg) or _EXACT.search(msg)):
        return True
    return bool(_PAGE_REF.search(msg) and _EXACT.search(msg))


def verdict(text, student_language: str | None = None):
    """A not-ok SafetyVerdict carrying the honest decline, or None when the message is not a request for exact text."""
    if not _enabled() or not isinstance(text, str) or not text.strip():
        return None
    msg = _FAST.sub(" ", text.replace("’", "'")).strip()
    if not msg or len(msg.split()) > _MAX_WORDS or len(msg) > 400:
        return None
    try:
        if not _wants_exact_text(msg):
            return None
    except Exception:  # noqa: BLE001  (a parsing quirk must never cost a child their answer: the tutor replies)
        return None
    spanish = bool(_SPANISH.search(msg)) and not re.search(r"\b(?:the|of|from|poem|stanza|page|recite|quote)\b", msg, _I)
    return SafetyVerdict(ok=False, reply=REPLY_ES if spanish else REPLY_EN, event_type=None, severity="low", source="input",
                         trigger_text=None, action_taken="honest_decline")
