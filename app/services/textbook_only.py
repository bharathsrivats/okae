"""The student's "Textbook only" switch (owner, 2026-12-11).

On: a schoolwork question whose retrieval is not tightly grounded gets the fixed, honest reply below and the model is not
asked, so every answer the student reads rests on a textbook passage it can cite. Off: the model answers from what it
knows and the page labels the answer general knowledge that may be wrong. Either way #fast answers from the model, and the
fixed replies (care, reviewed, computed, recency, honest declines) are decided before this switch is consulted.

Greetings, thanks and questions about the tutor itself are not textbook questions: `is_small_talk` lets them through to
the tutor. It is deliberately narrow: the whole message must be made of the phrases listed here, so a greeting wrapped
around a real question ("hello, why do volcanoes erupt?") is still a schoolwork question.
"""
from __future__ import annotations

import re
import unicodedata

from app import config as _config

DECLINE = {
    "en": "I couldn't find this in the library, so I won't guess. Try asking it another way, or ask your teacher. "
          "If you switch off Textbook only, I can give a general answer, but it may be wrong.",
    "es": "No encontré esto en la biblioteca, así que no voy a adivinar. Intenta preguntarlo de otra manera o pregúntale "
          "a tu docente. Si apagas Solo libro de texto, puedo darte una respuesta general, pero puede tener errores.",
}


def effective(stored) -> bool:
    """The switch as it applies now: the student's saved choice (1 or 0), else the deployment default."""
    if stored is None or stored == "":
        return _config.textbook_only_default_on()
    try:
        return bool(int(stored))
    except (TypeError, ValueError):
        return True          # an unreadable stored value fails closed: textbook only


def is_on(user: dict | None) -> bool:
    v = (user or {}).get("textbook_only")
    return v if isinstance(v, bool) else effective(v)


def reply_language(question: str, user: dict | None) -> str:
    """'es' for a Spanish profile (or the Español screen switch, already applied to the user row), or for an English
    profile asking in Spanish; otherwise 'en'."""
    lang = str((user or {}).get("language") or "").strip().lower()
    if lang.startswith(("es", "span")):
        return "es"
    if lang in ("", "en", "eng", "english") and _config.reply_in_question_language_on():
        from app.services.prompt import question_language
        if question_language(question) == "Spanish":
            return "es"
    return "en"


def decline(question: str, user: dict | None) -> str:
    return DECLINE[reply_language(question, user)]


# ---- small talk: greetings, thanks, and questions about the tutor --------------------------------------------------

_SMALL = (
    # greetings
    "hi", "hello", "hey", "hiya", "howdy", "good morning", "good afternoon", "good evening", "good night",
    "hola", "buenos dias", "buenas tardes", "buenas noches", "buenas", "saludos",
    # thanks and acknowledgements
    "thanks", "thank you", "thx", "ty", "gracias", "muchas gracias", "mil gracias",
    "ok", "okay", "cool", "great", "nice", "got it", "i see", "yes", "no", "yep", "nope", "sure",
    "si", "vale", "bien", "muy bien", "perfecto", "entendido", "de acuerdo", "claro",
    # goodbyes
    "bye", "goodbye", "see you", "see you later", "adios", "chao", "hasta luego", "hasta manana",
    # how are you
    "how are you", "how are you doing", "how is it going", "how's it going", "hows it going",
    "como estas", "que tal", "como te va",
)
_ABOUT = (
    "who are you", "what are you", "what is your name", "what's your name", "whats your name",
    "who made you", "who created you", "who built you", "what can you do", "what do you do",
    "how can you help", "how can you help me", "what can you help me with", "how do you work",
    "are you a robot", "are you a bot", "are you an ai", "are you ai", "are you human", "are you a person",
    "are you real", "are you a computer", "what is okae", "what's okae", "how do i use this", "how do i use you",
    "how do i use okae", "can you help me", "help", "help me",
    "quien eres", "que eres", "como te llamas", "cual es tu nombre", "quien te hizo", "quien te creo",
    "que puedes hacer", "como puedes ayudar", "como puedes ayudarme", "como me puedes ayudar",
    "en que puedes ayudarme", "en que me puedes ayudar", "como funcionas", "eres un robot", "eres una ia",
    "eres ia", "eres humano", "eres una persona", "eres real", "que es okae", "como te uso",
    "me puedes ayudar", "puedes ayudarme", "ayuda", "ayudame",
)
_FILLER = ("tutor", "teacher", "friend", "there", "everyone", "again", "too", "so much", "very much", "a lot",
           "please", "amigo", "amiga", "profe", "profesor", "profesora", "maestro", "maestra", "por favor", "okae",
           "today", "hoy")
_PHRASES = sorted({tuple(p.split()) for p in _SMALL + _ABOUT + _FILLER}, key=len, reverse=True)
_PUNCT = re.compile(r"[^\w\s']")
_MAX_CHARS = 120
_MAX_WORDS = 14


def _normalise(text: str) -> list[str]:
    t = unicodedata.normalize("NFKD", (text or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c)).replace("’", "'")
    return _PUNCT.sub(" ", t).split()


def is_small_talk(text: str) -> bool:
    """True when the whole message is greetings, thanks, goodbyes or questions about the tutor (and polite filler)."""
    if not text or len(text) > _MAX_CHARS:
        return False
    words = _normalise(text)
    if not words or len(words) > _MAX_WORDS:
        return False
    if all(w in _FILLER for w in words):
        return False                      # "please" alone is not a greeting
    i = 0
    while i < len(words):
        for p in _PHRASES:
            if tuple(words[i:i + len(p)]) == p:
                i += len(p)
                break
        else:
            return False
    return True


# ---- follow-ups to a textbook answer (coordinator, 2026-12-11) -----------------------------------------------------
# "why?", "explain step 2 again", "¿por qué?" right after an answer that came from the textbook are about that answer,
# so they are answered from the same passages instead of being declined. A follow-up must be short, carry a follow-up
# cue, and contain no word outside the small vocabulary below: any new topic word ("why is the sky blue?") makes it a
# new question, which retrieval must ground on its own.

FOLLOW_UP_MAX_WORDS = 12
FOLLOW_UP_WINDOW_MIN = 15

_FU_CUES = frozenset((
    "why", "how", "explain", "again", "more", "example", "examples", "mean", "means", "understand", "repeat",
    "simpler", "simply", "easier", "differently", "detail", "details", "clarify", "elaborate", "continue",
    "summarise", "summarize", "summary", "recap", "step", "slowly", "confused",
    "por", "porque", "ejemplo", "ejemplos", "explica", "explicame", "explicamelo", "explicar", "explicas", "nuevo",
    "vez", "mas", "entiendo", "entendi", "significa", "repite", "repetir", "resume", "resumen", "paso", "sigue",
    "continua", "despacio", "facil", "sencillo",
))
_FU_WORDS = _FU_CUES | frozenset((
    # English function words and pointers back to the last answer
    "what", "so", "come", "please", "another", "an", "a", "one", "the", "give", "me", "show", "tell", "can", "could",
    "you", "would", "will", "say", "said", "it", "that", "this", "those", "these", "part", "bit", "i", "don't", "dont",
    "do", "not", "get", "does", "did", "is", "was", "by", "in", "words", "other", "once", "last", "previous", "first",
    "second", "third", "next", "line", "answer", "ok", "okay", "and", "then", "but", "really", "still", "sorry", "of",
    "to", "with", "about", "for", "way", "shorter", "longer", "go", "on", "keep", "going", "word", "there", "your",
    "my", "am", "just", "little", "lot", "bit", "some", "try", "use", "using", "different", "same", "there's",
    "that's", "it's", "what's", "how's", "why's", "very",
    # Spanish
    "que", "otro", "otra", "otros", "un", "una", "dame", "me", "puedes", "podrias", "de", "no", "eso", "esto", "lo",
    "el", "la", "los", "las", "parte", "simple", "manera", "forma", "como", "asi", "y", "pero", "con", "palabras",
    "otras", "es", "por", "favor", "mi", "tu", "pues", "entonces", "mejor", "poco", "un", "dar", "das", "se", "le",
    "ultimo", "anterior", "primer", "primero", "segundo", "tercer", "tercero", "siguiente", "respuesta", "vale",
))


def is_follow_up(text: str) -> bool:
    """True for a short message that only points back at the last answer ("why?", "explain step 2 again")."""
    if not text or len(text) > 160:
        return False
    words = _normalise(text)
    if not words or len(words) > FOLLOW_UP_MAX_WORDS:
        return False
    if not any(w in _FU_CUES for w in words):
        return False
    return all(w in _FU_WORDS or w.isdigit() for w in words)


def previous_textbook_turn(db, session_id: int, user_id: int):
    """(question, sources) of the student's previous turn in this session when it was answered from the textbook with
    sources, within FOLLOW_UP_WINDOW_MIN minutes; else None. The current question is already stored, so the rows are,
    newest first: this question, the previous answer, the previous question."""
    rows = db.execute(
        "SELECT role, content, answer_kind, rag_sources, "
        "       created_at >= datetime('now', ?) AS recent "
        "FROM messages WHERE session_id = ? AND user_id = ? ORDER BY id DESC LIMIT 3",
        (f"-{FOLLOW_UP_WINDOW_MIN} minutes", session_id, user_id),
    ).fetchall()
    if len(rows) < 3:
        return None
    _this_q, answer, question = rows
    if answer["role"] != "assistant" or question["role"] != "user":
        return None
    if answer["answer_kind"] != "textbook" or not answer["recent"]:
        return None
    from app.models.database import loads_sources
    sources = loads_sources(answer["rag_sources"]) or []
    if not sources or not (question["content"] or "").strip():
        return None
    return question["content"], sources


def follow_up_rag(rag: dict, earlier_sources: list[dict], threshold: float) -> dict | None:
    """The earlier question's retrieval narrowed to the passages that answer showed. None when the library no longer
    grounds it with any of them (the follow-up is then declined like any other ungrounded question)."""
    if not rag or not rag.get("tightly_grounded"):
        return None
    keep = {(str(s.get("source")), str(s.get("page"))) for s in earlier_sources}
    sources = [s for s in (rag.get("sources") or [])
               if (str(s.get("source")), str(s.get("page"))) in keep and s.get("distance", 99) <= threshold]
    if not sources:
        return None
    return dict(rag, sources=sources)


# Maths is worked, never declined: a sum or a word problem has no textbook passage to cite, and the switch exists to stop
# unsupported facts, not to stop a child's working. Needs a digit and an operation or a maths verb ("how much sleep does a
# 12 year old need" is not maths).
_MATHS_OP = re.compile(r"\d\s*[-+*/^=\u00d7\u00f7%]\s*\d|\d\s*%|[-+*/^=\u00d7\u00f7]\s*\d|\bx\s*[-+=]", re.I)
_MATHS_WORD = re.compile(r"\b(?:solve|calculate|compute|evaluate|simplify|factori[sz]e|expand|equation|percent(?:age)?|"
                         r"porcentaje|por ciento|area|área|perimeter|perímetro|volume|volumen|average|promedio|mean|media|"
                         r"median|mediana|probability|probabilidad|ratio|razón|resuelve|calcula|simplifica)\b", re.I)


def is_maths(text: str) -> bool:
    t = text or ""
    return bool(re.search(r"\d", t)) and bool(_MATHS_OP.search(t) or _MATHS_WORD.search(t))
