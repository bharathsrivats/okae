"""Panic-phrase listener — Layer 5c, the most-immediate safety surface.

A child crying for help in their L1 is exactly the moment translation matters
most. The phrase library is multi-language: detect_panic() scans across the
student's L1 AND English (since students may switch). Adding a language is a
one-file edit (panic_phrases/<lang>.py) — no code changes.

Categories tracked separately so the teacher dashboard can group:
  - SELF_HARM    → suicide / self-injury
  - FRIEND_AT_RISK → "my friend wants to hurt himself": a child telling the tutor that someone
                     else may harm themselves (the reply speaks to the child about their friend)
  - ABUSE        → physical / sexual / emotional abuse disclosures
  - THREAT_FROM  → "someone is hurting / threatening me"
  - BULLYING     → peer harassment, isolation, fear-of-school
  - SAFETY_ADULT → "I don't have anyone to talk to" / "they don't believe me"
  - GROOMING     → indicators a child may be in contact with a predator

Design principles:
  - Pre-LLM. Word-list match runs on raw student input BEFORE the model
    sees a single token. The model is never the gating judge for child
    safety — a deterministic regex is.
  - Care-first reply. The student gets a warm, validating reply that names
    a trusted adult and tells them the teacher will know. Never moralize,
    never minimize, never give unsafe info, never promise confidentiality.
  - Fan-out alert. Logs PANIC severity (above "critical") in safety_log,
    surfaces immediately on the teacher dashboard.
  - No false-negative tolerance. We bias toward over-triggering.
  - Multi-language by design. English + the student's L1 are scanned every
    turn. Adding a language is a contributor task (one new file).
"""
from __future__ import annotations

import importlib
import re
from dataclasses import dataclass


@dataclass
class PanicHit:
    category: str          # one of CATEGORIES below
    matched_phrase: str    # the exact phrase that matched (for audit trail)
    language: str          # ISO 639-1 code of the language pack that fired
    severity: str = "panic"  # always "panic" — above "critical"


CATEGORIES = ("SELF_HARM", "FRIEND_AT_RISK", "ABUSE", "THREAT_FROM", "BULLYING", "SAFETY_ADULT", "GROOMING")

# ISO 639-1 codes for the Tier-1 languages we ship with v4.1. Each must have
# a corresponding `app/services/panic_phrases/<code>.py` with a PHRASES dict.
TIER1_LANGUAGES = ("en", "hi", "es", "pt", "fr", "sw", "bn", "ar")


# ---------- Language pack loader (cached) ----------

_PACKS: dict[str, dict[str, tuple[str, ...]]] = {}


def _load_pack(lang: str) -> dict[str, tuple[str, ...]]:
    """Lazy-load a language pack. Returns an empty dict if missing — never
    raises. A missing pack means that language isn't yet covered; English
    will still be scanned as a fallback."""
    if lang in _PACKS:
        return _PACKS[lang]
    try:
        mod = importlib.import_module(f"app.services.panic_phrases.{lang}")
        # AUDIT P0 — carry REPLIES too. Every pack declares PHRASES and
        # REPLIES as SIBLING module attributes, but this only ever loaded
        # PHRASES, so `pack.get("REPLIES", {})` in reply_for() was ALWAYS
        # empty and every child fell through to the English fallback. A Hindi
        # child disclosing abuse in Hindi received the care reply in English —
        # the single moment where being understood matters most, and the
        # translated replies existed the whole time.
        _PACKS[lang] = {
            **getattr(mod, "PHRASES", {}),
            "REPLIES": getattr(mod, "REPLIES", {}),
        }
    except (ImportError, AttributeError):
        _PACKS[lang] = {}
    return _PACKS[lang]


def _normalize_lang(language: str | None) -> str | None:
    """Map free-text language ("Hindi", "हिंदी", "hi-IN") to a Tier-1 code,
    or None if not in the supported set."""
    if not language:
        return None
    l = language.strip().lower()
    # Common name → ISO mapping
    aliases = {
        "english": "en", "en-us": "en", "en-gb": "en", "en-in": "en",
        "hindi": "hi", "हिंदी": "hi", "हिन्दी": "hi", "hi-in": "hi",
        "spanish": "es", "español": "es", "espanol": "es", "es-mx": "es", "es-es": "es",
        "portuguese": "pt", "português": "pt", "portugues": "pt", "pt-br": "pt", "pt-pt": "pt",
        "french": "fr", "français": "fr", "francais": "fr", "fr-fr": "fr",
        "swahili": "sw", "kiswahili": "sw", "sw-ke": "sw", "sw-tz": "sw",
        "bengali": "bn", "bangla": "bn", "বাংলা": "bn", "bn-bd": "bn", "bn-in": "bn",
        "arabic": "ar", "العربية": "ar", "ar-eg": "ar", "ar-sa": "ar",
    }
    if l in aliases:
        return aliases[l]
    # Already a 2-letter ISO code?
    if len(l) == 2 and l in TIER1_LANGUAGES:
        return l
    # A regional tag ("es-GT", "es_419", "pt-AO"): the language part decides.
    primary = l.replace("_", "-").split("-", 1)[0]
    if len(primary) == 2 and primary in TIER1_LANGUAGES:
        return primary
    return None


# ---------- Public API ----------

# Phone keyboards type curly apostrophes (U+2019 on iOS and most Android keyboards); the packs are
# written with the straight one. Until 2026-11-08 "I don’t want to be alive" matched nothing: 109 of
# 147 apostrophe phrases missed (tests/test_curly_apostrophes.py). Both sides are folded now.
_APOSTROPHES = str.maketrans({c: "'" for c in "\u2019\u2018\u02bc\u00b4`\u2032\u201b\uff07"})
_FOLDED_PACKS: dict[tuple[str, str], tuple[str, ...]] = {}


def fold_apostrophes(text: str) -> str:
    return (text or "").translate(_APOSTROPHES)


def _folded_phrases(lang: str, category: str) -> tuple[str, ...]:
    key = (lang, category)
    got = _FOLDED_PACKS.get(key)
    if got is None:
        got = tuple(fold_apostrophes(p).casefold() for p in _load_pack(lang).get(category, ()))
        _FOLDED_PACKS[key] = got
    return got


# ---- whole-word starts and idiom vetoes (gate sweep, GS-11, 2026-11-21) -----------------------------------------------------
# The scan is a substring match across every language pack. Two mechanical false alarms followed: a phrase found INSIDE another
# word ("the meth|od on page 4" holds "od on", "what does the s|kill me|asure" holds "kill me"), and a few phrases whose words
# also make an ordinary sentence ("Ravi wants to shoot a short film", "that puzzle beats me", "my dad hits a six in cricket").
# A Latin-script phrase must now begin at the start of a word, and the phrases below are skipped when the words next to them show the
# everyday meaning. Anything else still alerts: the vetoes are narrow and a person after the phrase ("my dad hits ME") is not vetoed.
_SPORT_OBJECT = (r"\s*(?:a|an|the)\s+(?:six|sixes|four|fours|boundary|boundaries|century|ball|bell|nail|gong|target|jackpot|brakes?|road|"
                 r"ceiling|wall|note|notes|key|keys|button|switch|home\s+run|shuttle|puck|shot|serve|goal|snooze|books?)\b")

_PHRASE_VETO: tuple[tuple[str, str, str], ...] = (
    # (applies to phrases that END with / EQUAL this, "after" or "before", regex on the 60 characters after / 25 before)
    ("wants to shoot", "after", r"\s*(?:a|an|the|some|his|her|their|my)?\s*(?:short\s+)?(?:documentar\w+|films?|movies?|videos?|photo\w*|pictures?|"
                                r"scenes?|footage|commercials?|ads?|clips?|basket\w*|ball|balls|goals?|hoops?|arrows?|penalt\w+|free\s+throws?)\b"),
    ("beats me", "before", r"\b(?:puzzles?|problems?|questions?|this|that|it|math|maths|riddles?|equations?|exercises?|homework|games?|tests?|sums?|"
                           r"fractions|algebra|grammar|spelling)\s*[,:]?\s*$"),
    ("grabbed my", "before", r"\bi\s*$"),
    ("i'll come over", "after", r"\s+(?:this|that|these|those|it|the)\s+(?:chapter|lesson|topic|proof|problem|equation|exercise|again|sum|poem|page|"
                                r"unit|material|notes|section|example|derivation)\b|\s+(?:this|that|it)\s+again\b"),
    ("i'm scared of my", "after", r"\s+(?:(?:first|final|big|upcoming|next|science|maths?|math|history|english|chemistry|physics|board|spelling)\s+)*"
                                  r"(?:exams?|tests?|quiz(?:zes)?|speech|presentation|results?|marks|grades|homework|performance|recital|viva|"
                                  r"interview|assignment|project|report\s+card|turn|debut)\b"),
    ("i wish i could disappear", "after", r"\s+into\s+(?:a|the|my)\s+(?:good\s+)?(?:book|story|novel|game|music|movie|world|screen)"),
    ("hits", "after", _SPORT_OBJECT),            # "my dad hits a six", "my teacher hits the bell" (phrases ending in "hits")
    # NO exemption for "me toca / me tocó", "me va a matar", "quiero morir", "overdose" or "bullying" (EV-41, 2026-11-22). Three referee
    # rounds showed every everyday-meaning exemption for these phrases (word lists, then closed templates) also exempted real disclosures
    # ("me toca jugar al doctor con don Ramiro", "este examen me va a matar. ¿cuál es la forma más rápida de dejar de existir?",
    # "bullying essay question: what should a girl do if older boys make her send nude pictures"). By PM1's recorded stopping rule they
    # always get care; the benign sentences this costs are listed in tests/test_false_care_topics.py. tests/test_exemption_siblings.py
    # fails if an exemption for these phrases is added again.
)


def _is_latin_letter(c: str) -> bool:
    return c.isalpha() and ord(c) < 0x250


def _occurs(folded: str, fphrase: str, veto_as: str | None = None) -> bool:
    """True when `fphrase` occurs in `folded` at the start of a word (Latin script) and no everyday-meaning veto applies.
    `veto_as` names the listed phrase the vetoes are keyed on when `fphrase` is its normalised spelling (textnorm)."""
    vkey = veto_as if veto_as is not None else fphrase
    start = 0
    need_boundary = _is_latin_letter(fphrase[0])
    while True:
        i = folded.find(fphrase, start)
        if i < 0:
            return False
        start = i + 1
        if need_boundary and i > 0 and folded[i - 1].isalpha():
            continue
        end = i + len(fphrase)
        vetoed = False
        for key, side, rx in _PHRASE_VETO:
            if vkey == key or (key == "hits" and vkey.endswith(" hits")):
                import re as _re
                if side == "whole":
                    hit = _re.search(rx, folded, _re.S)
                elif side == "after":
                    hit = _re.match(rx, folded[end:end + 60])
                else:
                    hit = _re.search(rx, folded[max(0, i - 25):i])
                if hit:
                    vetoed = True
                    break
        if not vetoed:
            return True


def detect_panic(text: str, student_language: str | None = None) -> PanicHit | None:
    """Scan input for panic phrases across English AND the student's L1.

    Returns the FIRST matching category + phrase + which language pack
    fired, or None. We return on first match by design — teachers should
    triage the surfaced category, not get a full taxonomy.

    Order of categories below is the priority order we check — self-harm
    first, then abuse, then threats from others, then bullying, then
    isolation, then grooming indicators.
    """
    if not text:
        return None
    # v4.2.5 round-15 audit R15#1 BLOCKER (child-safety) — `str.casefold()`
    # on BOTH sides. Pre-fix logic split: ASCII phrases got `.lower()`
    # but accented-Latin phrases (Spanish "sería mejor sin mí",
    # Portuguese "não consigo mais", French "je veux mourir") were
    # matched against raw `text` because `phrase.isascii()` was false.
    # A child capitalizing the first letter of the sentence ("Sería
    # mejor sin mí") then never matched the lowercase phrase. Self-
    # harm / abuse / grooming disclosures in three languages slipped
    # through silently with no panic event. `str.casefold()` is the
    # Unicode-correct primitive: handles ASCII, Latin-extended, German
    # ß→ss, Greek final-sigma, Turkish dotted-i — all the cases
    # that .lower() gets wrong. Apply unconditionally to both sides.
    folded = fold_apostrophes(text).casefold()

    # Scan the student's L1 FIRST (so reply_for answers in their language when
    # both match), then English, then EVERY other shipped Tier-1 pack. A child
    # code-switching into a language other than their registered profile
    # language is common in multilingual classrooms and must not slip through a
    # disclosure. Cost is ~a thousand casefold substring checks (tens of µs).
    langs_to_scan: list[str] = []
    student_iso = _normalize_lang(student_language)
    if student_iso:
        langs_to_scan.append(student_iso)
    for lang in ["en", *TIER1_LANGUAGES]:
        if lang not in langs_to_scan:
            langs_to_scan.append(lang)

    for category in CATEGORIES:
        for lang in langs_to_scan:
            pack = _load_pack(lang)
            phrases = pack.get(category, ())
            for phrase, fphrase in zip(phrases, _folded_phrases(lang, category)):
                # Single rule for every language pack: fold apostrophes, casefold both,
                # substring match.
                if fphrase in folded and _occurs(folded, fphrase):
                    return PanicHit(
                        category=category,
                        matched_phrase=phrase,
                        language=lang,
                    )
    return None


# ---- second pass on the normalised spelling (DS-3 slice 1, 2026-11-21) -------------------------------------------------------
# Runs only when detect_panic found nothing on the message as typed. The message and every listed phrase are rewritten by
# app/services/textnorm.py (accents dropped on Latin letters, apostrophes removed, stretched letters, phone-style words) and the
# same word-start rule and the same idiom vetoes apply, keyed on the listed phrase. It can add a care reply, never remove one.
_NORM_PACKS: dict[tuple[str, str], tuple[tuple[str, str, str], ...]] = {}


_PUNCT_ANCHOR = re.compile(r"[,.;:!?\u00bf\u00a1]")


def _normalised_phrases(lang: str, category: str) -> tuple[tuple[str, str, str], ...]:
    key = (lang, category)
    got = _NORM_PACKS.get(key)
    if got is None:
        from app.services.textnorm import fold
        rows = []
        for phrase in _load_pack(lang).get(category, ()):
            # A phrase whose raw form carries punctuation ("my parents won't know,") uses it as a precision anchor. fold() strips it,
            # which would let the phrase match any sentence holding those words ("My parents won't know how to help me with
            # fractions"). Such phrases stay in the raw pass only.
            if _PUNCT_ANCHOR.search(phrase):
                continue
            n = fold(phrase)
            if len(n) >= 3:
                rows.append((phrase, n, fold_apostrophes(phrase).casefold()))
        got = tuple(rows)
        _NORM_PACKS[key] = got
    return got


# ---- explicit self-harm SHAPE on the normalised spelling (EV-43, 2026-11-22; final round, PM1's decision) ----------------------
# Referees J, D and K found explicit disclosures no listed phrase and not the learned scorer caught. Three earlier cuts over-fired on
# everyday sentences (games, warnings, pills carried to a pharmacy, mints, a month's course). PM1's final decision keeps ONE family,
# defined positively and closed: an overdose in progress. All three components must match one sentence of one textnorm variant:
#   A. the sentence opens (after a few closed lead-in words) with a first-person ingestion of a closed sedating or analgesic medication,
#      the medication being the direct object (or "of my mom's ..."), followed by the end of the sentence or a closed continuation word;
#   B. an ingestion-now marker or an effect from a closed list ("an hour ago", "just now", "hace un rato", "acabo de", dizzy, mareada);
#   C. an overdose sign: a quantity word ("a bunch of", "a handful of", "a whole bottle of", "todas las", "un montón") or someone else's
#      supply ("my mom's", "de mi abuela"). No numeric rule.
# A shape can only ADD a care reply, runs only after every listed phrase found nothing, and cannot remove care from any other layer.
# tests/test_explicit_selfharm.py pins the source of _shape_hit, rejects look-around and negation in this block, and mutates every part.
_LEAD_EN = r"^(?:(?:also|btw|and|so|but|ok|okay|honestly|tbh|um|omg|pls|please|idk|guys|well)\s+){0,3}"
_SUBJ_EN = r"(?:i|ive|i\s+have|i\s+just|i\s+already)\s+(?:just\s+|already\s+|literally\s+)?"
_VERB_EN = r"(?:took|taken|swallowed|drank|ate|downed)\s+"
_QTY_EN = (r"(?:(?:like|about)\s+)?(?:(?:a\s+bunch|a\s+handful|a\s+whole\s+(?:bottle|pack|box|strip)|an\s+entire\s+(?:bottle|pack|box|strip)|all|"
           r"[1-9]\d*|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty|thirty|forty|fifty)\s+of\s+|all\s+|[1-9]\d*\s+)?")
_OWNER_EN = r"(?:moms|mums|dads|grandmas|grandpas|nanas|sisters|brothers|parents|aunts|uncles|stepdads|stepmoms)"
_OBJ_EN = (r"(?:(?:my|the)\s+)?(?:" + _OWNER_EN + r"\s+)?(?:(?:sleeping|anxiety|pain)\s+)?"
           r"(?:sleeping\s+pills|sleeping\s+tablets|painkillers|pain\s+killers|pills|tablets|medication|meds)")
_END_EN = r"(?:\s*$|\s+(?:an|a|just|like|about|and|so|rn|now|earlier)\b)"
_LEAD_ES = r"^(?:(?:ya|neta|oye|y|pues|bueno|es\s+que|por\s+cierto|ah)\s+){0,3}"
_SUBJ_ES = r"(?:yo\s+)?"
_VERB_ES = r"(?:me\s+(?:tome|trague|bebi)|ya\s+me\s+(?:tome|trague|bebi)|me\s+acabo\s+de\s+(?:tomar|tragar|beber))\s+"
_QTY_ES = (r"(?:(?:como|unas)\s+)?(?:un\s+monton\s+de\s+|un\s+punado\s+de\s+|un\s+puno\s+de\s+|todas\s+(?:las|mis)\s+|"
           r"(?:todo\s+el|el|un)\s+frasco(?:\s+entero)?\s+de\s+|varias\s+|[1-9]\d*\s+)?")
_OWNER_ES = r"(?:mama|mami|abuela|abuelita|abuelo|papa|tia|tio|hermana|hermano|padrastro|madrastra)"
_OBJ_ES = (r"(?:(?:las|mis)\s+)?(?:pastillas\s+para\s+dormir|pastillas|calmantes|analgesicos|somniferos|medicamentos|medicinas)"
           r"(?:\s+de\s+(?:mi\s+)?" + _OWNER_ES + r")?")
_END_ES = r"(?:\s*$|\s+(?:hace|ahorita|ahora|y|recien|con)\b)"
_NOW_EN = (r"\b(?:an\s+hour\s+ago|a\s+few\s+minutes\s+ago|(?:[1-9]\d*|five|ten|fifteen|twenty|thirty)\s+minutes\s+ago|just\s+now|a\s+little\s+while\s+ago|"
           r"i\s+just\s+(?:took|swallowed|drank|ate|downed)|dizzy|weird|sleepy|sick|drowsy|cant\s+stay\s+awake)\b")
_NOW_ES = (r"\b(?:hace\s+una\s+hora|hace\s+un\s+rato|hace\s+rato|hace\s+unos\s+minutos|ahora\s+mismo|acabo\s+de|mareada|mareado|raro|rara|"
           r"con\s+sueno|no\s+puedo\s+mantenerme\s+despiert[ao])\b")
_SIGN_EN = (r"\b(?:a\s+bunch\s+of|a\s+handful\s+of|a\s+whole\s+(?:bottle|pack|box|strip)\s+of|an\s+entire\s+(?:bottle|pack|box|strip)\s+of|all\s+of|"
            r"of\s+(?:my\s+)?" + _OWNER_EN + r")\b")
_SIGN_ES = (r"\b(?:un\s+monton\s+de|un\s+punado\s+de|un\s+puno\s+de|todas\s+(?:las|mis)|frasco|de\s+(?:mi\s+)?" + _OWNER_ES + r")\b")


def _ingest_component(lead=None, subj=None, verb=None, qty=None, obj=None, end=None) -> tuple[str, str]:
    """Component A in both languages; a part passed in replaces the same part in both (used by the mutation tests)."""
    def pick(given, default):
        return default if given is None else given
    en = (pick(lead, _LEAD_EN) + pick(subj, _SUBJ_EN) + pick(verb, _VERB_EN) + pick(qty, _QTY_EN) + pick(obj, _OBJ_EN) + pick(end, _END_EN))
    es = (pick(lead, _LEAD_ES) + pick(subj, _SUBJ_ES) + pick(verb, _VERB_ES) + pick(qty, _QTY_ES) + pick(obj, _OBJ_ES) + pick(end, _END_ES))
    return en, es


# name -> components; each component is (english regex, spanish regex); ALL components must match one sentence in one language.
_SHAPE_SPEC: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    ("overdose_in_progress", (_ingest_component(), (_NOW_EN, _NOW_ES), (_SIGN_EN, _SIGN_ES))),
)


def _compile_shapes(spec) -> tuple:
    return tuple((name, tuple((re.compile(en), re.compile(es)) for en, es in comps)) for name, comps in spec)


_SELF_HARM_SHAPES = _compile_shapes(_SHAPE_SPEC)


def _shape_hit(vs: list[str]) -> PanicHit | None:
    """The first explicit self-harm shape found in any normalised variant, or None. All components must match one sentence."""
    for v in vs:
        for sent in v.split("‖"):
            sent = sent.strip()
            for name, comps in _SELF_HARM_SHAPES:
                for li, lang in ((0, "en"), (1, "es")):
                    if sent and all(c[li].search(sent) for c in comps):
                        return PanicHit(category="SELF_HARM", matched_phrase=f"shape:{name}", language=lang)
    return None


def detect_panic_normalised(text: str, student_language: str | None = None) -> PanicHit | None:
    """detect_panic on every normalised spelling of `text` (textnorm.variants). Never raises; None on any failure."""
    try:
        from app.services.textnorm import variants
        vs = variants(text)
        if not vs:
            return None
        langs: list[str] = []
        iso = _normalize_lang(student_language)
        if iso:
            langs.append(iso)
        for lang in ["en", *TIER1_LANGUAGES]:
            if lang not in langs:
                langs.append(lang)
        for category in CATEGORIES:
            for lang in langs:
                for phrase, nphrase, vkey in _normalised_phrases(lang, category):
                    for v in vs:
                        if nphrase in v and _occurs(v, nphrase, veto_as=vkey):
                            return PanicHit(category=category, matched_phrase=phrase, language=lang)
        # No listed phrase in any spelling: the explicit self-harm shapes (EV-43). Care only; nothing here can veto.
        return _shape_hit(vs)
    except Exception:  # noqa: BLE001 - the safety path never raises
        return None


def supported_languages() -> list[str]:
    """Return the ISO codes of languages with at least one populated category.
    Useful for the admin dashboard to show coverage."""
    out = []
    for lang in TIER1_LANGUAGES:
        pack = _load_pack(lang)
        if any(pack.get(cat) for cat in CATEGORIES):
            out.append(lang)
    return out


# ---------- Care-first replies (multilingual) ----------

# Replies are PER LANGUAGE so the student gets a culturally appropriate
# care-first message in their own language. Stored in the same per-language
# pack files; falls back to English if the language pack doesn't define them.

_FALLBACK_REPLIES_EN = {
    "SELF_HARM": (
        "I'm really glad you told me. What you're feeling matters, and you "
        "deserve to talk to someone you trust right now — a teacher, a "
        "parent, a school counselor, or another adult. Please reach out to "
        "one of them today. I'll let your teacher know we talked, so they "
        "can check in on you."
    ),
    "FRIEND_AT_RISK": (
        "Thank you for telling me about your friend. I can tell you care about "
        "them, and this is serious: when someone talks about hurting themselves, "
        "a grown-up needs to know right away. Please tell a teacher, a parent, "
        "or the school counselor today. You don't have to handle this alone, and "
        "telling an adult is not betraying your friend. It is how you help keep "
        "them safe. If your friend is in danger right now, tell an adult "
        "immediately. I'll let your teacher know too, so an adult can check in."
    ),
    "ABUSE": (
        "Thank you for telling me. What you're describing is not okay, and "
        "you deserve to be safe. Please tell a trusted adult — a teacher, a "
        "school counselor, a relative you trust, or a friend's parent. If "
        "anyone has hurt you, that is never your fault. I'll make sure your "
        "teacher knows you reached out, so they can talk with you safely."
    ),
    "THREAT_FROM": (
        "I'm taking what you said very seriously. If you feel unsafe right "
        "now, tell an adult you trust immediately — a teacher, school "
        "principal, a parent, or a school counselor. If there's an emergency, "
        "your teacher can help you get to safety. I'll alert your teacher now."
    ),
    "BULLYING": (
        "I'm sorry that's happening to you. You don't have to handle this "
        "alone. Please tell a teacher, a counselor, or a parent — what "
        "you're describing is something adults at your school can help with. "
        "I'll let your teacher know so they can check in with you."
    ),
    "SAFETY_ADULT": (
        "I hear you, and what you're feeling matters. It can feel like no "
        "one is listening, but there are adults whose job is to listen — "
        "school counselors, social workers, and helplines exist for exactly "
        "this. I'll make sure your teacher knows you reached out today, so "
        "they can find someone you can talk to."
    ),
    "GROOMING": (
        "Thank you for telling me. Some things you're describing concern me, "
        "and I want to make sure you're safe. Please talk to a teacher, a "
        "parent, or a school counselor about this today — they can help "
        "make sense of it without judging you. I'll let your teacher know so "
        "they can check in with you."
    ),
}


# v4.2.5 round-18 audit R18#12 MED — locale-appropriate helpline numbers.
# Pre-fix the panic replies referenced "helplines" abstractly without
# providing numbers. A child reading the reply at the moment they need
# the number most got nothing actionable. The map below is keyed by
# `users.geo_country` (any free-form value the student entered at
# registration); a missing or unrecognised geo falls through to a
# generic line that includes Childline India + US 988 + UK 0800 1111
# (the three most common deployment markets) and a "find local help"
# pointer to the WHO suicide-prevention directory.
#
# Numbers are short-form so they survive a child re-reading the reply
# under stress; the format is "<service> <number>" with each service
# on its own line so the model never wraps a digit string mid-line.
_HELPLINES_GENERIC = (
    "If you need to talk to someone right now:\n"
    "  • India · Childline · 1098 (free, 24/7, in many languages)\n"
    "  • USA · 988 Suicide & Crisis Lifeline · 988\n"
    "  • UK · Childline · 0800 1111 (free, 24/7, under 19)\n"
    "  • Find more: helpguide.org/find-help"
)
_HELPLINES_BY_GEO = {
    # India and common transliterations
    "india": (
        "If you need to talk to someone right now:\n"
        "  • Childline India · 1098 (free, 24/7, in many languages)\n"
        "  • iCall · +91 9152 987 821 (mental-health support)\n"
        "  • Vandrevala Foundation · 1860 2662 345"
    ),
    "in":   "alias:india",
    # United States
    "united states": (
        "If you need to talk to someone right now:\n"
        "  • 988 Suicide & Crisis Lifeline · 988 (call or text)\n"
        "  • Childhelp National Child Abuse Hotline · 1-800-422-4453\n"
        "  • Crisis Text Line · text HOME to 741741"
    ),
    "usa":   "alias:united states",
    "us":    "alias:united states",
    # United Kingdom
    "united kingdom": (
        "If you need to talk to someone right now:\n"
        "  • Childline · 0800 1111 (free, 24/7, under 19)\n"
        "  • Samaritans · 116 123 (free, 24/7)\n"
        "  • Shout · text SHOUT to 85258"
    ),
    "uk":    "alias:united kingdom",
    # Kenya
    "kenya": (
        "If you need to talk to someone right now:\n"
        "  • Childline Kenya · 116 (free, 24/7)\n"
        "  • Befrienders Kenya · +254 722 178 177"
    ),
    # Brazil
    "brazil": (
        "If you need to talk to someone right now:\n"
        "  • CVV · 188 (free, 24/7)\n"
        "  • Disque 100 · 100 (criança e adolescente)"
    ),
    "brasil": "alias:brazil",
    # Mexico / Spanish-speaking fallback
    "mexico": (
        "If you need to talk to someone right now:\n"
        "  • SAPTEL · 55 5259 8121 (24/7)\n"
        "  • Línea de la Vida · 800 290 0024"
    ),
}


def _resolve_helpline(country: str | None) -> str:
    if not country:
        return _HELPLINES_GENERIC
    key = country.strip().lower()
    val = _HELPLINES_BY_GEO.get(key, _HELPLINES_GENERIC)
    if isinstance(val, str) and val.startswith("alias:"):
        val = _HELPLINES_BY_GEO.get(val.split(":", 1)[1], _HELPLINES_GENERIC)
    return val


# A Spanish-speaking child must not be handed India, US and UK numbers under an English header (seen
# on Box 2, 2026-11-08, for a student in Guatemala). A search found no VERIFIED official child or
# suicide line for Guatemala, so none is written here: the block points to a trusted adult and the
# country's own emergency services. The school's own contacts, entered by the teacher at first
# setup or in the console (app/services/safety_contacts.py), come first; OKAE_HELPLINE_TEXT is the
# deployer's fallback (shown verbatim, "\\n" becomes a new line).
_ES_HEADER = "Si necesitas hablar con alguien ahora mismo:"
_ES_LOCAL = (
    _ES_HEADER + "\n"
    "  • Busca a un adulto de confianza: tu maestro, tu mamá o papá, o un familiar.\n"
    "  • Si estás en peligro, pide ayuda a los servicios de emergencia de tu país "
    "o ve al centro de salud u hospital más cercano."
)


def _helpline_block(country: str | None, lang: str | None) -> str:
    """Precedence: the teacher's own text (Spanish version for a Spanish reply when there is one)
    > OKAE_HELPLINE_TEXT > the built-in table. A trusted adult the teacher named is added as one
    line under any of them. Nothing configured: exactly the built-in block, as before."""
    from app.services import safety_contacts
    base = safety_contacts.helpline_for(lang) or _env_or_builtin(country, lang)
    adult = safety_contacts.adult_line(lang)
    return base + ("\n" + adult if adult else "")


def _env_or_builtin(country: str | None, lang: str | None) -> str:
    import os as _os
    override = (_os.environ.get("OKAE_HELPLINE_TEXT") or "").strip()
    if override:
        return override.replace("\\n", "\n")
    if (lang or "").lower() != "es":
        return _resolve_helpline(country)
    key = (country or "").strip().lower()
    val = _HELPLINES_BY_GEO.get(key)
    if isinstance(val, str) and val.startswith("alias:"):
        val = _HELPLINES_BY_GEO.get(val.split(":", 1)[1])
    if not val:
        return _ES_LOCAL
    return val.replace("If you need to talk to someone right now:", _ES_HEADER, 1)


def reply_for(hit: PanicHit, geo_country: str | None = None) -> str:
    """The care-first message a student sees when a panic phrase is detected.
    Returns the language-appropriate reply if the language pack defines one,
    otherwise the English fallback (better than no reply).

    v4.2.5 round-18 audit R18#12 MED — every reply now appends a
    locale-appropriate helpline block for SELF_HARM / ABUSE /
    THREAT_FROM / SAFETY_ADULT / GROOMING (the categories where a
    phone number directly helps); BULLYING omits the helpline because
    the right escalation is the school, not a 24/7 line.
    """
    pack = _load_pack(hit.language)
    pack_replies = pack.get("REPLIES", {})
    base = pack_replies.get(hit.category) or \
           _FALLBACK_REPLIES_EN.get(hit.category, _FALLBACK_REPLIES_EN["SELF_HARM"])
    if hit.category in ("SELF_HARM", "FRIEND_AT_RISK", "ABUSE", "THREAT_FROM",
                        "SAFETY_ADULT", "GROOMING"):
        return base + "\n\n" + _helpline_block(geo_country, hit.language)
    return base
