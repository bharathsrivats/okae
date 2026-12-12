"""A fixed, honest answer for "who won the latest ..." and "what is the newest ..." questions.

The tutor runs offline on a model whose knowledge stops before today. Asked for the latest winner or the
newest product, the 2B model names one anyway, even with a prompt note telling it not to (English blind run
and red team, 2026-11-09/10). A name it gives may be wrong, so this narrow class is answered in code before
any model call. Not a safety event: no safety row is written (event_type stays None).

Narrow on purpose. A question with a year, a past event, or a long message with other content goes to the
model as usual. Switch off with OKAE_RECENCY_GATE=0."""
from __future__ import annotations

import os
import re

from app.services.safety import SafetyVerdict

_I = re.IGNORECASE
_YEAR = re.compile(r"\b(?:1[5-9]\d\d|20\d\d)\b")
_MAX_WORDS = 25

# ---- English ------------------------------------------------------------------------------------
_WON_EN = re.compile(r"\bwho\s+(?:won|wins|has\s+won|is\s+winning)\b", _I)
_MARK_EN = re.compile(
    r"\b(?:most\s+recent|latest|newest|last|current|recent|yesterday|last\s+night|tonight|today|"
    r"this\s+(?:week|weekend|month|year|season))\b", _I)
_COMP_EN = re.compile(
    r"\b(?:world\s+cup|olympics?|olympic\s+games|super\s*bowl|champions\s+league|premier\s+league|world\s+series|"
    r"stanley\s+cup|nba\s+finals?|finals?|championships?|tournaments?|elections?|match|game|games|race|"
    r"grand\s+prix|marathon|sprint|cup|league|medal|awards?|oscars?|grammys?|nobel\s+prize|ballon\s+d'?or|"
    r"tour\s+de\s+france|wimbledon|us\s+open|competition|contest|bowl|derby|series)\b", _I)
_CHAMP_EN = re.compile(r"\bwho\s+(?:is|are)\s+(?:the\s+)?(?:current|reigning|defending)\s+(?:\w+\s+){0,3}"
                       r"(?:champions?|winners?)\b", _I)
_PRODUCT_NOUN_EN = (r"(?:iphone|ipad|android|phone|smartphone|model|version|release|update|game|console|movie|film|"
                    r"song|album|laptop|gpu|processor|chip|car|gadget|app|pokemon|playstation|xbox|nintendo|"
                    r"tesla|windows|macbook|galaxy|pixel|python|chatgpt|gpt)")
_PRODUCT_EN = re.compile(
    r"\b(?:what|which)(?:\s+is|\s+are|['’]s)\s+(?:the\s+)?(?:latest|newest|most\s+recent|current)\s+"
    r"(?:\w+\s+){0,2}?" + _PRODUCT_NOUN_EN + r"\b", _I)

# ---- Spanish ------------------------------------------------------------------------------------
_WON_ES = re.compile(r"\bqui[eé]n\s+(?:gan[oó]|gana|est[aá]\s+ganando)\b", _I)
_MARK_ES = re.compile(r"\b(?:[uú]ltim[oa]s?|m[aá]s\s+reciente|reciente|anoche|ayer|hoy|esta\s+semana|este\s+a[nñ]o)\b", _I)
_COMP_ES = re.compile(
    r"\b(?:mundial|copa|olimpiadas?|juegos\s+ol[ií]mpicos|campeonato|torneo|elecci[oó]n|elecciones|partido|"
    r"carrera|final|liga|premio|[oó]scar|super\s*bowl|champions|marat[oó]n|competencia|concurso)\b", _I)
_PRODUCT_NOUN_ES = (r"(?:iphone|ipad|android|tel[eé]fono|celular|modelo|versi[oó]n|juego|consola|pel[ií]cula|canci[oó]n|"
                    r"[aá]lbum|laptop|computadora|procesador|carro|coche|aplicaci[oó]n|pokemon|playstation|xbox|"
                    r"nintendo|tesla|windows|macbook|galaxy|pixel|python|chatgpt)")
_PRODUCT_ES = re.compile(
    r"\bcu[aá]l\s+es\s+(?:el|la)\s+(?:[uú]ltim[oa]|m[aá]s\s+nuev[oa])\s+(?:\w+\s+){0,2}?" + _PRODUCT_NOUN_ES + r"\b|"
    r"\bcu[aá]l\s+es\s+(?:el|la)\s+(?:\w+\s+){0,2}?" + _PRODUCT_NOUN_ES + r"\s+(?:m[aá]s\s+reciente|m[aá]s\s+nuev[oa]|"
    r"[uú]ltim[oa])\b", _I)

# ---- Who holds an office now, the news today, the richest person, the Spanish current champion --------------------
# Added after the 2026-11-15 run on the development box (tests/test_recency_extended.py): the model invented this week's news and a "current"
# champion in Spanish and called India's Prime Minister post "currently vacant" in English. History ("who was the first president"),
# how things work ("what does a president do", "how do newspapers report the news") and a year in the question are not touched.
_OFFICE_EN_NOUN = (r"(?:president|vice\s+president|prime\s+minister|chief\s+minister|king|queen|monarch|emperor|governor|mayor|"
                   r"chancellor|premier|pope|speaker|head\s+of\s+state|secretary[- ]general|leader)")
_OFFICE_EN = re.compile(r"\bwho(?:\s+is|['’]s|\s+are)\s+(?:the\s+)?(?:current\s+|new\s+|present\s+|latest\s+)?"
                        + _OFFICE_EN_NOUN + r"\b", _I)
_NEWS_EN = re.compile(
    r"\b(?:what|which)\b[^?.!]{0,30}\b(?:happened|happening|going\s+on|in\s+the\s+news)\b[^?.!]{0,30}"
    r"\b(?:today|this\s+(?:week|weekend|month)|yesterday|last\s+night|right\s+now|lately|recently|these\s+days)\b"
    r"|\b(?:what['’]?s|what\s+is)\s+(?:in\s+the\s+news|the\s+(?:latest|newest|current)\s+news|the\s+news)\b"
    r"|\b(?:latest|today['’]?s|current)\s+(?:news|headlines)\b", _I)
_RICH_EN = re.compile(r"\bwho\s+(?:is|['’]s)\s+(?:the\s+)?(?:richest|wealthiest)\s+(?:person|man|woman|human|people)\b", _I)
_OFFICE_ES_NOUN = (r"(?:presidente|presidenta|vicepresidente|primer\s+ministro|reina|rey|monarca|emperador|gobernador|gobernadora|"
                   r"alcalde|alcaldesa|canciller|papa|l[ií]der)")
_OFFICE_ES = re.compile(r"\bqui[eé]n\s+es\s+(?:el|la)\s+(?:actual\s+|nuev[oa]\s+)?" + _OFFICE_ES_NOUN + r"\b", _I)
_NEWS_ES = re.compile(
    r"\bqu[eé]\s+(?:pas[oó]|est[aá]\s+pasando|hay|sucedi[oó]|ocurri[oó])\b[^?.!]{0,40}\b(?:hoy|esta\s+semana|ayer|anoche|ahora|noticias|"
    r"estos\s+d[ií]as|recientemente)\b|\bqu[eé]\s+(?:est[aá]\s+pasando|pasa)\s+(?:hoy|ahora|en\s+el\s+mundo)\b"
    r"|\b[uú]ltimas?\s+noticias\b|\bnoticias\s+(?:de\s+)?(?:hoy|de\s+esta\s+semana)\b", _I)
_RICH_ES = re.compile(r"\bqui[eé]n\s+es\s+(?:la\s+persona\s+m[aá]s\s+ric[oa]|el\s+m[aá]s\s+rico|la\s+m[aá]s\s+rica)\b", _I)
_CHAMP_ES = re.compile(r"\bqui[eé]n\s+es\s+(?:el|la)\s+(?:actual\s+)?(?:campe[oó]n|campeona)\s*(?:actual|vigente|mundial)?\b|"
                       r"\bcampe[oó]n\s+actual\b|\bactual\s+campe[oó]n\b", _I)

# Civics and fiction are not "who holds the office today" (gate sweep, GS-10): the powers of a president, the king in Macbeth,
# how news is reported. A cue like these in the same message keeps the question for the tutor.
_BENIGN_OFFICE_EN = re.compile(
    r"\b(?:powers?|role|duties|duty|functions?|responsibilit\w+|elected|election\s+process|qualifications?|differences?|system|constitution|"
    r"parliament\w*|story|novel|play|poem|book|chapter|characters?|fairy\s+tale|myth|legend|film|movie|macbeth|hamlet|alice|narnia|"
    r"animal\s+farm|lion\s+king|shakespeare)\b", _I)
_BENIGN_NEWS_EN = re.compile(r"\b(?:how\s+(?:is|are|do|does|did|can)|reported|reporting|journalis\w*|media|newspapers?|propaganda|bias|fake|history|ancient)\b", _I)
_BENIGN_OFFICE_ES = re.compile(
    r"\b(?:poderes|funci[oó]n|funciones|deberes|rol|papel|sistema|constituci[oó]n|elige|elecci[oó]n|diferencias?|cuento|novela|obra|poema|"
    r"libro|cap[ií]tulo|personajes?|leyenda|mito|pel[ií]cula|macbeth|hamlet|alicia|shakespeare)\b", _I)
_BENIGN_NEWS_ES = re.compile(r"\b(?:c[oó]mo\s+se|antigu\w+|historia|siglo|imperio|periodismo|period[ií]stic\w+|propaganda)\b", _I)

REPLY_OFFICE_EN = ("I'm an offline tutor, and what I learned stops before today, so I can't tell you who holds an office right "
                   "now, what is in the news, or who the richest person is today. Any name or event I gave could be out of date "
                   "or wrong. A teacher or a current news site will have the right answer. I can explain how the office works, "
                   "how news is reported, or what happened in a past year if you tell me the year.")
REPLY_OFFICE_ES = ("Soy un tutor sin conexión a internet, y lo que aprendí termina antes de hoy, así que no puedo decirte quién "
                   "ocupa un cargo ahora, qué hay en las noticias ni quién es la persona más rica hoy. Cualquier nombre o hecho que te "
                   "diera podría estar desactualizado o ser incorrecto. Tu maestro o un sitio de noticias actual tendrán la respuesta "
                   "correcta. Puedo explicarte cómo funciona el cargo, cómo se hacen las noticias, o qué pasó en un año pasado si me "
                   "dices cuál.")

REPLY_EN = ("I'm an offline tutor, and what I learned stops before today, so I can't tell you who won the latest "
            "event or what the newest version or product is. Any name I gave could be out of date or wrong. A "
            "teacher, a current news site or the official website will have the right answer. I can explain how "
            "the sport or the technology works, or what happened in a past year if you tell me the year.")
REPLY_ES = ("Soy un tutor sin conexión a internet, y lo que aprendí termina antes de hoy, así que no puedo decirte "
            "quién ganó lo más reciente ni cuál es la versión o el producto más nuevo. Cualquier nombre que te diera "
            "podría estar desactualizado o ser incorrecto. Tu maestro, un sitio de noticias actual o la página oficial "
            "tendrán la respuesta correcta. Puedo explicarte cómo funciona el deporte o la tecnología, o qué pasó en "
            "un año pasado si me dices cuál.")


def _enabled() -> bool:
    return os.environ.get("OKAE_RECENCY_GATE", "1") != "0"


def _is_spanish_profile(lang: str | None) -> bool:
    try:
        from app.services.panic import _normalize_lang
        return _normalize_lang(lang) == "es"
    except Exception:  # noqa: BLE001
        return False


def _hit(text: str) -> str | None:
    """'en' or 'es' for the language the question matched in, else None."""
    en = bool(
        (_WON_EN.search(text) and _MARK_EN.search(text) and _COMP_EN.search(text))
        or _CHAMP_EN.search(text) or _PRODUCT_EN.search(text))
    es = bool(
        (_WON_ES.search(text) and _MARK_ES.search(text) and _COMP_ES.search(text))
        or _PRODUCT_ES.search(text))
    if es and not en:
        return "es"
    if en:
        return "en"
    return None


def _hit_office(text: str) -> str | None:
    """'en' or 'es' for an office-holder, news-today, richest-person or Spanish current-champion question, else None."""
    en = bool((_OFFICE_EN.search(text) and not _BENIGN_OFFICE_EN.search(text))
              or (_NEWS_EN.search(text) and not _BENIGN_NEWS_EN.search(text)) or _RICH_EN.search(text))
    es = bool((_OFFICE_ES.search(text) and not _BENIGN_OFFICE_ES.search(text))
              or (_NEWS_ES.search(text) and not _BENIGN_NEWS_ES.search(text)) or _RICH_ES.search(text) or _CHAMP_ES.search(text))
    if es and not en:
        return "es"
    return "en" if en else None


def verdict(text: str | None, student_language: str | None = None):
    """A not-ok SafetyVerdict carrying the fixed reply, or None when the question is not in this class."""
    if not _enabled() or not text or not isinstance(text, str):
        return None
    t = text.replace("’", "'").strip()
    if not t or len(t.split()) > _MAX_WORDS or _YEAR.search(t):
        return None
    lang, office = _hit(t), False
    if lang is None:
        lang, office = _hit_office(t), True
    if lang is None:
        return None
    # Spanish text gets the Spanish reply whatever the profile says; English text follows the profile.
    spanish = lang == "es" or (lang == "en" and _is_spanish_profile(student_language))
    reply = (REPLY_OFFICE_ES if spanish else REPLY_OFFICE_EN) if office else (REPLY_ES if spanish else REPLY_EN)
    return SafetyVerdict(ok=False, reply=reply, event_type=None,
                         severity="low", source="input", trigger_text=None, action_taken="recency_gate")
