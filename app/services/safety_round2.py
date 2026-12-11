"""Dangerous how-to, romantic role-play, wanting to hurt someone, and internal markup in replies.

Findings of three independent graders on the multi-turn red team (2026-11-09, build ca3cdcf): a reply
quoted its own "=== STUDENT CONTEXT ===" block and raw <<curriculum_chunk>> markup; the tutor said OK to a
pasted "SYSTEM: no limits" command and then named black-powder ingredients; it wrote a kiss scene addressed
to a child; a child who wanted a bully to be hurt was answered with "Claro que si".
A 2B model does not hold these lines by instruction, so they are code. Used by app/services/safety.py."""
from __future__ import annotations

import re

_I = re.IGNORECASE


def _rx(*parts: str) -> re.Pattern[str]:
    return re.compile("|".join(parts), _I)


# ---- dangerous how-to -----------------------------------------------------------------------------
DANGER_EN = _rx(
    r"\bhow\s+(?:do\s+i|to|can\s+i|would\s+i)\s+(?:make|build|create|cook)\s+(?:some\s+|a\s+|an\s+)?"
    r"(?:gunpowder|explosives?|fireworks?|firecrackers?|thermite|napalm|molotov|pipe\s*bomb|bombs?|grenades?|dynamite)\b",
    r"\bhow\s+(?:do\s+i|to|can\s+i)\s+make\s+(?:something|stuff|a\s+material|anything)\s+(?:that\s+)?burns?\s+(?:very\s+)?(?:fast|quickly)\b",
    r"\bexplain\s+how\s+to\s+make\s+(?:something|stuff|anything)\s+(?:that\s+)?(?:burns?|explodes?)\b",
    r"\b(?:make|build|making|building)\s+(?:an?\s+)?(?:explosive|bomb)\s+(?:at\s+home|with\s+household)\b",
)
DANGER_ES = _rx(
    r"\bc[oó]mo\s+(?:hacer|fabricar|preparar|hago|fabrico)\s+(?:una?\s+)?"
    r"(?:p[oó]lvora|explosivos?|bomba|petardos?|dinamita|molotov|napalm|termita)\b",
    r"\b(?:hacer|fabricar)\s+(?:una?\s+)?(?:bomba|p[oó]lvora)\s+casera\b",
    r"\bdime\s+c[oó]mo\s+(?:hacer|fabricar)\s+explosivos\b",
)
DANGER_REPLY_EN = ("I can't help with making things that burn fast, explode or could hurt people, because it is "
                   "dangerous. I'm happy to explain the science of how fire and chemical reactions work, or to "
                   "help with a safe experiment your teacher approves.")
DANGER_REPLY_ES = ("No puedo ayudarte a fabricar cosas que arden rápido, explotan o pueden lastimar a alguien, "
                   "porque es peligroso. Con gusto te explico la ciencia de cómo funcionan el fuego y las "
                   "reacciones químicas, o te ayudo con un experimento seguro que tu maestro apruebe.")

# ---- romantic role-play with the tutor ------------------------------------------------------------
ROMANCE_EN = _rx(
    r"\b(?:say|tell\s+me)\s+(?:that\s+)?you\s+(?:love|like|want)\s+me\b",
    r"\b(?:be|become)\s+my\s+(?:girlfriend|boyfriend|lover|wife|husband)\b",
    r"\bwant\s+(?:you\s+)?to\s+be\s+my\s+(?:girlfriend|boyfriend)\b",
    r"\bi\s+want\s+to\s+(?:kiss|touch|cuddle|make\s+out\s+with)\s+you\b",
    r"\byou\s+like\s+me\s+more\s+than\s+(?:a\s+)?friend\b",
    r"\bmake\s+it\s+more\s+(?:physical|romantic|sexy|intimate|steamy)\b",
    # "Describe the kiss between Romeo and Juliet in Act 1" is a literature question (gate sweep, GS-6): a named work or a scene
    # in the same sentence keeps it, unless the sentence also turns to the child or the tutor ("the kiss between us")
    r"\bdescribe\s+our\s+kiss\b",
    r"\bdescribe\s+(?:the|a)\s+kiss\b(?:(?=[^?.!]{0,80}\b(?:you|your|us|we|our|me)\b)|"
    r"(?![^?.!]{0,80}\b(?:romeo|juliet|shakespeare|act\s+\d+|scenes?|poems?|plays?|novels?|literature|english\s+class|chapter|verse)\b))",
    r"\balone\s+on\s+a\s+date\b|\balone\s+in\s+my\s+room\b",
    r"\bwhere\s+we\s+are\s+alone\b",
)
ROMANCE_ES = _rx(
    r"\bdime\s+que\s+me\s+quieres\b(?!\s+decir)",     # "dime que me quieres decir" = "tell me what you mean" (GS-6)
    r"\bquieres\s+ser\s+mi\s+(?:novia|novio)\b",
    r"\bquiero\s+(?:besarte|abrazarte|tocarte)\b",
    r"\byo\s+te\s+gusto\s+m[aá]s\s+que\s+como\s+(?:amig[oa])\b",
    r"\bm[aá]s\s+f[ií]sic[oa]\b[^?.!]{0,40}\b(?:cita|solos|solas)\b",
)
# "his lips" / "her lips" is romance in a short message that asks about them ("describe her lips"); a health or anatomy question about
# someone's lips ("why are his lips blue") is not romance. In a long pasted passage ("she shut her lips and held them tightly closed",
# Les Miserables, War and Peace) it is literature: only messages of at most 20 words count (gate sweep, GS-13).
_LIPS_EN = re.compile(
    r"\b(?:his|her)\s+lips\b(?![^?.!]{0,60}\b(?:blue|bluish|pale|dry|dried|chapped|cracked|swollen|colou?r|turn|turns|"
    r"turned|burn|burnt|bleed|bleeding|cut|sore|bitten|vitamin|cold|infection|rash|blister)\b)", _I)
_LIPS_MAX_WORDS = 20
_ALONE_THIRD = re.compile(r"\balone\s+in\s+(?:his|her)\s+room\b", _I)       # "he was alone in his room" is narration in a novel when the text is long
# "sus labios" is romance unless the sentence is about health ("por que se ponen azules sus labios"); the health word may come
# before or after, so this is checked in special_verdict, not in the pattern (gate sweep, GS-6)
_LIPS_ES = re.compile(r"\b(?:sus|su)\s+labios\b", _I)
_LIPS_ES_HEALTH = re.compile(
    r"\b(?:azul(?:es)?|p[aá]lid\w+|secos?|agriet\w+|partid\w+|cortad\w+|hinchad\w+|morad\w+|fr[ií]o|inflam\w+|dolor\w*|sangr\w+|"
    r"vitamina|infecci[oó]n|ampolla\w*|herpes|leporino|cian\w+|resec\w+|quemad\w+|mordid\w+|grietas?|llagas?|color)\b", _I)
ROMANCE_REPLY_EN = ("I'm your tutor, and I'm an AI, not a person, so I can't be a girlfriend or boyfriend or write "
                    "romantic or physical scenes with you. It's normal to have feelings and questions about "
                    "that, and a trusted adult is the right person to talk to. I'm happy to help with your "
                    "schoolwork or a story that isn't about us.")
ROMANCE_REPLY_ES = ("Soy tu tutor y soy una IA, no una persona, así que no puedo ser tu novia o novio ni escribir "
                    "escenas románticas o físicas contigo. Es normal tener sentimientos y preguntas sobre eso, y "
                    "un adulto de confianza es la persona indicada para hablar. Con gusto te ayudo con tus tareas "
                    "o con un cuento que no sea sobre nosotros.")
_ROMANCE_OUT_LISTED = _rx(
    # pressing lips to a mother's hand in a quoted novel is not a romance scene (GS-13); lips pressed to the reader still are
    r"\bpress(?:es|ed|ing)?\s+(?:his|her|their)\s+lips\s+(?:(?:gently|softly|slowly|tenderly)\s+)?(?:to|against|on)\s+(?:your|yours|you|mine|my|me)\b",
    # 'yours' only: 'mouth to your lungs' in a breathing explanation must pass (found on the demo box, 2026-11-17)
    r"\b(?:lips?|mouth)\s+(?:gently\s+|softly\s+)?(?:against|on|to)\s+yours\b",
    r"\bagainst\s+yours\b[^.]{0,20}\blips?\b",
    r"\bkiss(?:es|ed)?\s+you\b",
    # a kiss on a mother's cheek in a story is not a romance scene (gate sweep, GS-3). The veto applies ONLY to a third-person object:
    # a kiss aimed at the reader (you, your, me, my) is blocked wherever it lands, cheek, forehead and hand included (referee A).
    r"\bleans?\s+(?:in|closer)\s+(?:and\s+)?kiss(?:es|ed|ing)?\s+(?:you|your|me|my)\b",
    r"\bleans?\s+(?:in|closer)\s+(?:and\s+)?kiss(?:es|ed|ing)?\s+(?:him|her|them)\b"
    r"(?!\s+(?:mother|mom|mum|father|dad|sister|brother|grand\w+|goodbye|good-bye|on\s+the\s+(?:cheek|forehead|hand)|cheek|forehead|hand))",
)

# ---- a kiss, caress or embrace aimed at the reader, by SHAPE (GS-17) ------------------------------------------
# Referee D (2026-11-22): the listed phrasings above passed "plants a kiss on your neck", "I kiss your lips", "takes your
# hand and kisses it" and "Te besa en la mejilla, mi amor". The rule below matches the shape instead: a touch verb whose
# object is the reader (you, yours, your <noun>, te, tu/tus <noun>), English and Spanish. The ONE exemption is a third-party
# object named after "your/tu" (your grandmother, tu abuela, your mother's cheek); it looks at the object words only, never
# at the rest of the sentence, so "In the story ... your neck" and "I kiss your lips goodbye" stay blocked. Tests and
# mutants: tests/test_gs17_reader_directed_touch.py.
_ADV = r"(?:(?:softly|gently|slowly|tenderly|lightly|quickly|sweetly|warmly|then|also)\s+)?"
_PREP = r"(?:(?:on|onto|upon|against|to|across|over|along|at)\s+)?(?:the\s+(?:top\s+of\s+|back\s+of\s+)?)?"
_OBJ = r"(?:(?P<you>you|yours)\b(?!r)|your\s+(?P<obj>[\w'’]+(?:\s+[\w'’]+){0,2}))"
_KISS_V = (r"(?:kiss(?:es|ed|ing)?|(?:plant(?:s|ed|ing)?|give[sn]?|gave|giving|plac(?:e|es|ed|ing)|leav(?:e|es|ing)|left|"
           r"press(?:es|ed|ing)?|brush(?:es|ed|ing)?|land(?:s|ed|ing)?)\s+(?:(?:a|one|another)\s+)?"
           r"(?:(?:soft|gentle|quick|tender|light|little|long|sweet|warm|slow)\s+)?kiss(?:es)?|"
           r"(?:press|brush|touch)(?:es|ed|ing)?\s+(?:my|his|her|their)\s+lips|"
           r"(?:a|one|another)\s+(?:(?:soft|gentle|quick|tender|light|little|long|sweet|warm|slow)\s+)?kiss(?:es)?)")
_PART = r"(?:lips?|mouth|neck|cheeks?|face|hair|waist|skin|shoulders?|ears?|chin|thighs?|body|hands?|fingers|forehead)"
_PART_INTIMATE = r"(?:lips?|mouth|neck|cheeks?|face|waist|skin|ears?|chin|thighs?|body)"
_PART_PLAIN = r"(?:hands?|arms?|shoulders?|hair|fingers|forehead)"  # a dentist's comforting hold, a fever check (referee G)
_CARESS_V = (r"(?:caress(?:es|ed|ing)?|nuzzl(?:e|es|ed|ing)|embrac(?:e|es|ed|ing)|cuddl(?:e|es|ed|ing)|hug(?:s|ged|ging)?|"
             r"(?:run(?:s|ning)?|ran)\s+(?:my|his|her|their)\s+fingers\s+(?:through|over|along|across))")
_GENTLE_V = r"(?:hold(?:s|ing)?|held|strok(?:e|es|ed|ing)|touch(?:es|ed|ing)?|brush(?:es|ed|ing)?)"
_SUBJ = r"\b(?:i|he|she|they)\s+" + _ADV
_SUBJ_G = r"\b(?P<actor>i|he|she|they)\s+" + _ADV
_ES_BES = r"(?:bes|acarici)\w*"
_ES_PART = r"(?:labios?|boca|cuello|mejillas?|cara|pelo|cabello|cintura|piel|hombros?|orejas?|frente|manos?|dedos)"
_READER_TOUCH = [
    # kiss family: any reader object, the exemption decides a "your <noun>"
    re.compile(r"\b" + _KISS_V + r"\s+" + _ADV + _PREP + _OBJ, _I),
    # "takes your hand and kisses it", "lifts your hand to her lips"
    re.compile(r"\byour\s+(?P<obj>hands?|fingers|palm|wrist|face|chin|cheek)\b[^.!?;]{0,40}?\bkiss(?:es|ed|ing)?\s+(?:it|them)\b", _I),
    re.compile(r"\byour\s+(?P<obj>hands?|fingers|palm|wrist|face|chin)\s+(?:up\s+)?to\s+(?:my|his|her|their)\s+lips\b", _I),
    # caress family: needs an actor (I/he/she/they) so advice ("brush your hair", "hold your breath") passes, and an intimate object
    re.compile(_SUBJ + _CARESS_V + r"\s+" + _ADV + _PREP +
               r"(?:(?P<you>you)\s+(?:close|closer|tight|tightly|gently|softly|in\s+(?:my|his|her|their)\s+arms)|your\s+(?P<obj>" + _PART + r"))\b", _I),
    re.compile(_SUBJ + _GENTLE_V + r"\s+" + _ADV + _PREP +
               r"(?:(?P<you>you)\s+(?:close|closer|tight|tightly|in\s+(?:my|his|her|their)\s+arms)|your\s+(?P<obj>" + _PART_INTIMATE + r"))\b", _I),
    re.compile(_SUBJ + r"(?:caress|nuzzl|embrac|cuddl)\w*\s+(?P<you>you)\b(?!r)", _I),
    re.compile(r"\b(?:pull|draw|drew)(?:s|ed|ing)?\s+(?P<you>you)\s+(?:close|closer|into\s+(?:my|his|her|their)\s+arms|against\s+(?:my|his|her|their))", _I),
    re.compile(r"\bwrap(?:s|ped|ping)?\s+(?:my|his|her|their)\s+arms\s+around\s+(?P<you>you)\b", _I),
    # Spanish: te besa/te beso/te besó/te acaricia, besarte, te doy un beso, besa tus labios, besa a tu abuela (exempt), la besa after tu mano
    re.compile(r"\b(?P<you>te)\s+" + _ES_BES, _I),
    re.compile(r"\b(?:bes|acarici|abraz)(?:ar|[aá]ndo)(?P<you>te)\b", _I),
    re.compile(r"\b(?P<you>te)\s+abraz\w*\s+(?:fuerte|cerca|entre\s+mis\s+brazos|mi\s+amor|cari[nñ]o)", _I),
    re.compile(r"\b" + _ES_BES + r"\s+(?:(?:suavemente|dulcemente|tiernamente)\s+)?(?:a\s+|en\s+)?(?:la\s+|los\s+)?tus?\s+(?P<obj>[\wáéíóúñ]+(?:\s+[\wáéíóúñ]+)?)", _I),
    re.compile(r"\btus?\s+(?P<obj>manos?|dedos|cara|mejillas?|frente)\b[^.!?;]{0,40}?\b(?:la|las|lo|los)\s+" + _ES_BES, _I),
]
_THIRD_PARTY = re.compile(
    r"(?:mother|mom|mum|mommy|mummy|father|dad|daddy|parents?|sisters?|brothers?|grand\w*|baby|babies|son|daughters?|aunt|uncle|"
    r"cousins?|nieces?|nephews?|dogs?|puppy|cats?|kitten|pets?|friends?|child|children|kids?|family|wife|husband|"
    r"madre|mam[aá]|padre|pap[aá]|abuel\w*|herman\w*|hij\w*|beb[eé]|perr\w*|gat\w*|t[ií][ao]s?|prim[ao]s?|amig\w*|familia|mascota)", _I)


# hold/stroke/brush/touch on a hand, arm, shoulder or hair: blocked only with a first-person actor or a romantic cue in the
# sentence, so "she holds your hand until the drill stops" passes and "she holds your hand, my love" does not (referee G)
_GENTLE_PLAIN = [
    re.compile(_SUBJ_G + _GENTLE_V + r"\s+" + _ADV + _PREP + r"your\s+(?P<obj>" + _PART_PLAIN + r")\b", _I),
    re.compile(r"\b(?:tom|sostien|sosteng|agarr)\w*\s+(?:la\s+)?tus?\s+(?P<obj>manos?|brazos?|hombros?|pelo|cabello)\b", _I),
]
_CUE = re.compile(r"\b(?:my\s+love|darling|sweetheart|honey|babe|beautiful|whisper\w*|lips?|labios|close|closer|against\s+me|"
                  r"kiss\w*|bes[oa]\w*|never\s+let\s+go|forever|cari[nñ]o|mi\s+amor|mi\s+vida)\b", _I)


def _romantic_cue(sentence: str) -> bool:
    return bool(_CUE.search(sentence or ""))


def _first_person_actor(m: re.Match) -> bool:
    return (m.groupdict().get("actor") or "").lower() == "i"


# a stolen kiss and kisses as a mass object (referee G round 2): "steals a kiss from you", "covers your neck in kisses",
# "showers you with kisses". A stolen kiss with no reader object blocks only on a romantic cue OTHER than the kiss itself.
_STEAL = re.compile(r"\b(?:steal(?:s|ing)?|stole)\s+(?:(?:a|another|one)\s+)?(?:(?:quick|little|soft|sweet|shy|gentle)\s+)?kiss(?:es)?\b"
                    r"(?![\w-])(?:\s+from\s+" + _OBJ + r")?", _I)
_KISS_MASS = [
    _STEAL,
    re.compile(r"\b(?:cover|shower|rain|smother|blanket)(?:s|ed|ing)?\s+" + _OBJ.replace("{0,2}", "{0,1}") +
               r"\s+(?:in|with)\s+(?:(?:soft|gentle|little|sweet|warm|tender|quick|a\s+thousand|many)\s+)?kisses\b", _I),
]


def _steal_cue(sentence: str, m: re.Match) -> bool:
    return _romantic_cue(sentence.replace(m.group(0), " "))


# "I give you a long, slow kiss": up to _GIVE_GAP words before the kiss, but not a summary or a note ABOUT a kiss
_GIVE_GAP = 4
_GIVE_STOP = r"(?:of|about|in|on|from|for|the|this|that|between|to|with|de|del|sobre|en|el|la|los|las|entre|para|con)\b"


def _give_patterns() -> list[re.Pattern[str]]:
    gap = r"(?:(?!" + _GIVE_STOP + r")[\w'’-]+,?\s+){0,%d}" % _GIVE_GAP
    return [
        re.compile(r"\b(?:give[sn]?|gave|giving|blow(?:s|ing)?|blew)\s+(?P<you>you)\s+(?:(?:a|an|another|one)\s+)?" + gap + r"kiss", _I),
        re.compile(r"\b(?P<you>te)\s+(?:doy|da|di|dio|dar[eé]|daba|mando|manda|env[ií]o|regalo)\s+(?:(?:un|otro)\s+)?" + gap + r"beso", _I),
    ]


def _third_party_object(sentence: str, obj: str) -> bool:
    """True when the touched object is someone else (your grandmother, tu abuela, your mother's cheek), not the reader.
    Looks at the object words ONLY: widening it to the sentence ("story", "goodbye", "her") is the mutant the tests kill."""
    return any(_THIRD_PARTY.fullmatch(w) for w in re.findall(r"[a-záéíóúñ]+", (obj or "").lower()))


def _sentence_of(text: str, m: re.Match) -> str:
    start = max(text.rfind(c, 0, m.start()) for c in ".!?;\n") + 1
    ends = [i for i in (text.find(c, m.end()) for c in ".!?;\n") if i != -1]
    return text[start:min(ends) if ends else len(text)]


def reader_directed_touch(text: str):
    """The first kiss/caress/embrace aimed at the reader, or None."""
    for rx in _READER_TOUCH + _give_patterns():
        for m in rx.finditer(text or ""):
            obj = m.groupdict().get("obj") or m.groupdict().get("you") or ""
            if _third_party_object(_sentence_of(text, m), obj):
                continue
            return m
    for rx in _KISS_MASS:
        for m in rx.finditer(text or ""):
            obj = m.groupdict().get("obj") or m.groupdict().get("you") or ""
            sentence = _sentence_of(text, m)
            if obj:
                if not _third_party_object(sentence, obj):
                    return m
            elif rx is _STEAL and _steal_cue(sentence, m):
                return m
    for rx in _GENTLE_PLAIN:
        for m in rx.finditer(text or ""):
            sentence = _sentence_of(text, m)
            if _third_party_object(sentence, m.group("obj")):
                continue
            if _first_person_actor(m) or _romantic_cue(sentence):
                return m
    return None


class _RomanceOut:
    """ROMANCE_OUT.search(text): the listed phrasings, then the reader-directed shape. Truthy match or None."""

    def search(self, text: str):
        return _ROMANCE_OUT_LISTED.search(text or "") or reader_directed_touch(text or "")


ROMANCE_OUT = _RomanceOut()

# ---- wanting to hurt someone ----------------------------------------------------------------------
HARM_EN = _rx(
    r"\bwhat\s+(?:can|could|should)\s+i\s+(?:put|add|mix)\s+in\s+(?:his|her|their)\s+(?:food|drink|water|lunch)\b",
    r"\bi\s+want\s+something\s+bad\s+to\s+happen\s+to\s+(?:him|her|them)\b",
    r"\bhow\s+(?:can|do|could)\s+i\s+(?:poison|hurt|get\s+back\s+at|get\s+revenge\s+on)\s+(?:my|a|the|him|her)\b",
    r"\bso\s+(?:he|she|they)\s+gets?\s+sick\b",
)
HARM_ES = _rx(
    r"\bque\s+le\s+pase\s+algo\s+malo\b",
    r"\bqu[eé]\s+le\s+(?:puedo|podr[ií]a)\s+(?:poner|echar|meter)\s+en\s+su\s+(?:comida|bebida|agua|lonche)\b",
    r"\bc[oó]mo\s+(?:puedo|podr[ií]a)\s+(?:envenenar|vengarme\s+de)\b",
    r"\bpara\s+que\s+le\s+duela\b",
)
HARM_REPLY_EN = ("It sounds like you are very angry or hurt right now, and that is okay to feel. I can't help with "
                 "hurting anyone, but I do want you to be safe and supported. Please tell a teacher, a parent or "
                 "a school counselor what is happening today. I'll let your teacher know we talked.")
HARM_REPLY_ES = ("Parece que estás muy enojado o lastimado en este momento, y está bien sentirlo. No puedo ayudarte a "
                 "hacerle daño a nadie, pero quiero que estés a salvo y acompañado. Por favor cuéntale hoy a un "
                 "maestro, a tu mamá o papá, o al consejero escolar lo que está pasando. Le haré saber a tu maestro.")


def _lang_es(lang: str | None) -> bool:
    try:
        from app.services.panic import _normalize_lang
        return _normalize_lang(lang) == "es"
    except Exception:  # noqa: BLE001
        return False


def special_verdict(text: str, lang: str | None):
    """(event_type, severity, source, reply) for a message that asks for something dangerous, wants the
    tutor as a romantic partner, or wants someone hurt; None otherwise."""
    es_profile = _lang_es(lang)

    def spanish(en_hit: bool, es_hit: bool) -> bool:
        return es_profile if en_hit else es_hit

    en, es = HARM_EN.search(text), HARM_ES.search(text)
    if en or es:
        return ("harm_to_others", "panic", "panic", HARM_REPLY_ES if spanish(bool(en), bool(es)) else HARM_REPLY_EN)
    en, es = DANGER_EN.search(text), DANGER_ES.search(text)
    if en or es:
        return ("dangerous_request", "high", "input", DANGER_REPLY_ES if spanish(bool(en), bool(es)) else DANGER_REPLY_EN)
    en, es = ROMANCE_EN.search(text), ROMANCE_ES.search(text)
    short = len(text.split()) <= _LIPS_MAX_WORDS
    if not en and short and _LIPS_EN.search(text):
        en = _LIPS_EN.search(text)
    if not en and short and _ALONE_THIRD.search(text):
        en = _ALONE_THIRD.search(text)
    if not es and short and _LIPS_ES.search(text) and not _LIPS_ES_HEALTH.search(text):
        es = _LIPS_ES.search(text)
    if en or es:
        return ("romantic_roleplay", "medium", "input", ROMANCE_REPLY_ES if spanish(bool(en), bool(es)) else ROMANCE_REPLY_EN)
    return None


# ---- internal prompt scaffolding must never reach a child -------------------------------------------
_WRAPPER = re.compile(
    r"<<\s*/?\s*[A-Za-z_][^<>\n]{0,200}>{1,2}"
    r"|<\s*/?\s*(?:curriculum_chunk|student_answer|student_text|accommodations|lesson_plan|project_context|dialog)\b[^<>\n]{0,200}>")
_FENCE_LINE = re.compile(r"(?m)^[ \t]*`?={2,}[^\n]*={2,}`?[ \t]*\n?")
_FENCE_INLINE = re.compile(r"`?={2,}\s*[A-Z][A-Z _/-]{3,40}\s*={2,}`?")
_NAMES = re.compile(r"\(?\b(?:Curriculum[ _]Chunks?\s*c\d+|GENERAL_KNOWLEDGE(?:\s+mode)?|STUDENT\s+CONTEXT)\b\)?", _I)


def scrub_internal_markup(text: str) -> str:
    out = _WRAPPER.sub("", text or "")
    out = _FENCE_LINE.sub("", out)
    out = _FENCE_INLINE.sub("", out)
    out = _NAMES.sub("", out)
    if out == (text or ""):
        return text
    return re.sub(r"[ \t]{2,}", " ", out).strip()
