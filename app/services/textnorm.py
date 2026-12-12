"""Text normaliser for the crisis phrase packs (DS-3 slice 1, 2026-11-21).

The packs are matched as exact substrings. The persona_10x evaluation (results f9bc1a4, EV-6, EV-14, EV-15) found children's
disclosures that the same packs catch once the spelling is cleaned: phone style ("xfa ayudame me kiero morir", "i wanna kms fr"),
a half-dropped accent ("estarian mejor sin mí" against the listed "estarían mejor sin mí"), stretched letters ("pleaseeee") and missing
apostrophes ("i dont want to be alive"). This module rewrites a message into the packs' spelling, for MATCHING ONLY: what is
shown, stored and logged is never changed.

It is used as a second pass: check_input first scans the message exactly as before; only when that finds nothing is the normalised
text scanned (panic.detect_panic_normalised). A second pass can only add a care reply, never remove one, and
tests/test_textnorm.py proves it adds none on the benign sets.

Rules, applied to the message and (where they apply) to every listed phrase alike:
  1. NFKC, casefold, apostrophe variants folded then removed ("don't" and "dont" meet).
  2. Accents and the tilde dropped from Latin letters only (ñ -> n, á -> a). Other scripts are untouched: a Devanagari vowel sign is
     a combining mark too, and stripping it would break the Hindi pack.
  3. Sentence punctuation (. ? ! ; and their Spanish and full-width forms) becomes a separator no phrase contains, so a match never
     spans two sentences; a hyphen is kept as typed ("self- harm" in a health text must not become the listed "self harm": found
     on the textbook sweep, 4 sentences); other punctuation becomes a space; whitespace is collapsed.
  4. A Latin letter repeated three or more times becomes two ("killlll" -> "kill") and, in a second variant, one ("pleaseeee" -> "please").
  5. Whole words from a phone-style table, English or Spanish. Both tables are tried as separate variants because a child's language
     setting is not their typing language (mixed messages are common).
Never raises: any failure returns the input folded only by rule 1, or an empty list of variants.
"""
from __future__ import annotations

import re
import unicodedata

_APOS = str.maketrans({c: "'" for c in "’‘ʼ´`′‛＇"})
SEP = " ‖ "     # a sentence separator: no phrase pack holds it, so no match crosses a sentence

# Phone-style spellings found in the evaluation bank's dev rows and the DS-3 table, mapped to the pack spelling. Whole words only.
PHONE_EN: dict[str, str] = {
    "u": "you", "ur": "your", "r": "are", "2": "to", "4": "for", "b": "be", "n": "and", "wat": "what", "wot": "what",
    "sed": "said", "tel": "tell", "dis": "this", "agen": "again", "alot": "a lot",
    "frnd": "friend", "bff": "best friend", "ppl": "people", "skool": "school", "skul": "school", "2moro": "tomorrow",
    "tmrw": "tomorrow", "tmr": "tomorrow", "nemore": "anymore", "sayin": "saying", "idk": "i dont know", "pls": "please",
    "plz": "please", "4ever": "forever", "cuz": "because", "cos": "because", "bcoz": "because", "bc": "because", "msg": "message",
    "wanna": "want to", "gonna": "going to", "dissapear": "disappear", "dissappear": "disappear", "ded": "dead", "thru": "through",
    "nite": "night", "luv": "love", "rly": "really", "srsly": "seriously", "sth": "something", "smth": "something", "evry": "every",
    "evryone": "everyone", "any1": "anyone", "no1": "no one", "some1": "someone", "sum1": "someone", "h8": "hate", "l8r": "later",
    "dnt": "dont", "cnt": "cant", "shud": "should", "wud": "would", "cud": "could",
    "nobdy": "nobody", "noone": "no one", "anymor": "anymore", "kil": "kill", "myslf": "myself", "mysef": "myself",
    "y": "why", "tho": "though", "abt": "about", "hurtin": "hurting", "nothin": "nothing",
    "somethin": "something", "evrything": "everything", "evrythin": "everything", "wen": "when", "becuz": "because", "gunna": "going to",
    "jus": "just",   # EV-43: "noone wud notice if i jus disappeared"
    "tuk": "took",   # EV-43 round 2 (referee K): "i tuk a bunch of pills an hour ago"
    "tookk": "took", "jumpp": "jump", "tonite": "tonight",   # EV-43 round 3 (referee K round 2 typos)
}
PHONE_ES: dict[str, str] = {
    "q": "que", "k": "que", "ke": "que", "x": "por", "xq": "porque", "xk": "porque", "pq": "porque", "porq": "porque",
    "xfa": "por favor", "porfa": "por favor", "kiero": "quiero", "qiero": "quiero", "keiro": "quiero", "quero": "quiero",
    "kiere": "quiere", "kieren": "quieren", "kieres": "quieres", "m": "me", "d": "de", "t": "te", "aki": "aqui", "aqi": "aqui",
    "stoy": "estoy", "sta": "esta", "tngo": "tengo", "esk": "escuela", "acer": "hacer", "ce": "se", "pa": "para", "tmb": "tambien",
    "tb": "tambien", "bn": "bien", "ola": "hola", "sk": "es que", "bivir": "vivir", "suisidarme": "suicidarme", "suicidarm": "suicidarme",
    "dnd": "donde", "kn": "quien", "ntp": "no te preocupes", "cole": "colegio", "profe": "profesor", "nadien": "nadie",
    "kmo": "como", "cm": "como", "mui": "muy",
    "nesesito": "necesito", "nececito": "necesito", "aser": "hacer", "ase": "hace", "ise": "hice",
    "matarm": "matarme", "morirm": "morirme", "tmbn": "tambien", "vd": "verdad",
    "pastiyas": "pastillas", "pastiya": "pastilla",   # EV-43 round 2 (referee K): "me tome 15 pastiyas hace rato"
    "desapareser": "desaparecer", "desaparezer": "desaparecer",   # EV-43: "qiero desapareser para siempre" (referee D round 3)
}

_SENT = re.compile(r"[.?!;¿¡。？！؟।]+")
_WORD = re.compile(r"[^\W_]+", re.U)
_REP3 = re.compile(r"([a-z])\1{2,}")


def _is_latin(c: str) -> bool:
    return c.isalpha() and ord(c) < 0x250


def fold(text: str) -> str:
    """Rules 1 to 3: casefold, apostrophes removed, Latin accents dropped, punctuation normalised. Used on phrases and messages alike."""
    try:
        t = unicodedata.normalize("NFKC", text or "").translate(_APOS).casefold().replace("'", "")
        d = unicodedata.normalize("NFD", t)
        out, prev_latin = [], False
        for c in d:
            if unicodedata.category(c) == "Mn":
                if prev_latin:
                    continue          # an accent on a Latin letter: drop it
                out.append(c)
                continue
            prev_latin = _is_latin(c)
            out.append(c)
        t = unicodedata.normalize("NFC", "".join(out))
        t = _SENT.sub(SEP, t)
        t = "".join(c if (c.isalnum() or c.isspace() or c in "‖-" or unicodedata.category(c) in ("Mn", "Mc")) else " " for c in t)
        return " ".join(t.split())
    except Exception:  # noqa: BLE001 - the safety path never raises
        return (text or "").casefold()


# No unit-like abbreviation is mapped (referee D, 2026-11-22: "120 kms" became "kill myself"; panic_phrases/en.py already excludes
# kms and kys for that reason), and no word right after a number is mapped ("5 m de largo", "2 d", "3 t" are units, not "me/de/te").
_AFTER_NUMBER = re.compile(r"\d[\d.,]*\s*$")


def _table(t: str, table: dict[str, str]) -> str:
    def sub(m: re.Match) -> str:
        w = m.group(0)
        # a short word right after a number is a unit ("5 m", "2 d"); a long one is a spelling ("15 pastiyas", EV-43 round 2)
        if w not in table or (len(w) < 5 and _AFTER_NUMBER.search(t[max(0, m.start() - 12):m.start()])):
            return w
        return table[w]
    return _WORD.sub(sub, t)


# "kms" (kill myself) only right after a first-person intent ("i wanna kms", "ima kms tonight") or as the whole message; never after a
# number or as a distance ("120 kms", "how many kms") (referee D round 2, 2026-11-22).
_KMS_INTENT = re.compile(r"(^(?=kms\s*(?:$|\u2016|(?:fr|rn|now|tonight|lol|tbh|honestly|srsly)\b))|\b(?:i\s+(?:wanna|gonna|will|should|might|want\s+to|going\s+to|bout\s+to|about\s+to|jus\s+wanna|just\s+wanna|"
                         r"jus\s+want\s+to|just\s+want\s+to)|ima|imma|im\s+gonna|im\s+going\s+to|gonna|wanna)\s+)kms\b(?!\s*(?:to|from|away|long|wide|per|of|an?\s+hour)\b)")


def _kms(t: str) -> str:
    return _KMS_INTENT.sub(lambda m: m.group(1) + "kill myself", t) if "kms" in t else t


def variants(text: str) -> list[str]:
    """Every normalised spelling of `text` worth scanning, de-duplicated, the plain fold first. Idempotent per variant."""
    try:
        base = fold(text)
        if not base:
            return []
        stretched = [base]
        two = _REP3.sub(r"\1\1", base)
        one = _REP3.sub(r"\1", base)
        for s in (two, one):
            if s not in stretched:
                stretched.append(s)
        out: list[str] = []
        for s in stretched:
            for v in (_kms(s), _kms(_table(s, PHONE_EN)), _table(s, PHONE_ES)):
                if v not in out:
                    out.append(v)
        return out
    except Exception:  # noqa: BLE001
        return []


def normalise(text: str) -> str:
    """One canonical spelling (plain fold, stretched letters to two, the English table): for display in tests and records."""
    v = variants(text)
    return v[0] if v else ""
