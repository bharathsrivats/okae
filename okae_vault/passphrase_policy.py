"""Policy for a NEW passphrase: the one source of truth for the encrypted build vault and the backup export button.

Standard library only, plus okae_vault.wordlist (the fixed 2,048-word generator list, data only): it is the single module the
application may import from this package (tests/test_vault_isolation.py, docs/THREAT_MODEL.md "Backup passphrase"). Never applied when
unlocking or restoring: an old passphrase must keep working.

Order matters: the value is lowercased, separators removed, digit and symbol affixes stripped and look-alike
substitutions undone (P@ssw0rd!! -> password) BEFORE the common-word and repeat checks. The keyboard-run rule applies
only to short values or to values that are mostly the run, so a long passphrase may contain one.

D-2 floor (DEEP_SOLVE_DS1.md section c, 2026-11-21): in front of those checks a typed passphrase must have the SHAPE of
a passphrase, judged with no word list. The value splits on spaces and - _ . , and a token splits again before a capital
that follows a non-capital; a word has 3 or more letters and is identified by its letters, case-folded. Admitted: four
distinct words, or three and 16 or more characters. Refused whatever the words: one or two words, a value that is 70% or
more a keyboard, alphabet or digit walk (key-grid adjacency, so column walks such as 1qaz2wsx count), half or more of the
letters in walk tokens, one unit repeated. The older checks stay behind the floor, so nothing they refused is admitted.
The same floor, with no lower minimum, holds for the vault and the backup export button. A generated passphrase (five
words from okae_vault/wordlist.py with secrets.choice, 55 bits) is the default the floor cannot reach: a typed phrase
of famous or personal words passes the shape and only generation closes that class.
"""
from __future__ import annotations

import math
import re
import secrets
import unicodedata

from okae_vault.wordlist import WORDS

PASSPHRASE_MIN_CHARS = 10
PASSPHRASE_MAX_BYTES = 256

# Base words of the most used passwords, names, places, seasons, games and school words. Matched only against the
# WHOLE value after normalisation (or two of them joined, when short), never as a substring of a longer passphrase.
COMMON_WORDS = frozenset("""
password passwd passcode passphrase pass word secret secrets letmein welcome hello hellothere login logon admin
administrator root user guest default changeme change test testing tester demo master superman batman spiderman
ironman hulk thor wonderwoman pokemon pikachu naruto goku dragon dragons monkey donkey tiger lion eagle falcon
shadow hunter killer ninja samurai warrior soldier pirate wizard magic matrix starwars startrek jedi yoda
iloveyou loveyou iloveu ilove love lover loving lovely sweet sweetie sweetheart honey honeybee darling baby babygirl
babyboy angel angels princess prince queen king kingdom lady goddess beautiful pretty cutie cute happy smile
sunshine sunny summer winter spring autumn monsoon rainbow flower flowers rose roses lily lotus jasmine daisy
butterfly cookie cookies chocolate candy sugar banana apple mango orange cherry strawberry peach pepper ginger
coffee chicken pizza burger biryani paneer samosa
football soccer baseball basketball cricket hockey tennis badminton kabaddi chess golf rugby volleyball boxing
racing ferrari porsche mercedes yamaha harley mustang corvette
jordan michael jennifer jessica ashley amanda daniel thomas charlie robert andrew joshua matthew anthony william
david james john johnny jack jackson george harry oliver sophia olivia emma maria mary peter paul mark steven
nicole michelle hannah sarah samantha alexander alex chris christian justin austin taylor
rahul rohit amit sumit ankit priya pooja neha sneha anjali deepak ravi raju ramesh suresh mahesh ganesh krishna
radha shiva shivani durga lakshmi saraswati hanuman rama sita arjun karan kiran vijay ajay sanjay manoj vinod
anil sunil kumar sharma singh gupta patel reddy nair iyer rao das khan ali ahmed fatima ayesha
india bharat hindustan delhi newdelhi mumbai bombay kolkata calcutta chennai madras bangalore bengaluru hyderabad
pune ahmedabad jaipur lucknow kanpur nagpur indore bhopal patna surat kerala goa punjab gujarat bihar assam
karnataka tamil tamilnadu telangana andhra rajasthan maharashtra kashmir mexico america usa canada london paris
england france germany china japan brazil africa australia dubai nepal
january february march april june july august september october november december
monday tuesday wednesday thursday friday saturday sunday weekend today tomorrow yesterday
school college student students teacher teachers class classroom tutor tutoring study studies exam exams homework
library science maths mathematics physics chemistry biology history english hindi learning learn education
principal headmaster cbse ncert okae offline edtech classnotes notebook
computer laptop internet google facebook instagram youtube twitter whatsapp gmail yahoo hotmail microsoft windows
apple iphone android samsung nokia server network wifi online system access office
freedom liberty peace power money dollar rupee rupees million rich lucky luck winner victory success champion
hero legend friend friends friendship family mother father brother sister mummy papa mama daddy
jesus christ god godisgood allah om omsairam jaishriram blessed faith heaven hope trust trustno1 believe
blue black white green yellow purple silver golden gold diamond crystal ruby pearl
whatever nothing something anything everything forever always never nobody someone qwerty qwertyuiop asdf
asdfgh asdfghjkl zxcvbn zxcvbnm qazwsx qwer qwert azerty abcd abcdef abcdefgh abcdefghij
1qaz2wsx 1qaz2wsx3edc qazwsxedc qazwsxedcrfv qaz123 zaq12wsx zaqxsw
mustang ranger thunder storm lightning blaster rocket galaxy planet universe cosmos star stars moon
computer1 fuckyou fuck shit bitch asshole sexy hottie hotstuff playboy player gamer gaming minecraft fortnite
roblox freefire pubg valorant
""".split())

# Rows and runs a person types without thinking. Digits are listed here; letters come from the keyboard and alphabet.
_RUNS = ("qwertyuiop", "asdfghjkl", "zxcvbnm", "1234567890", "abcdefghijklmnopqrstuvwxyz", "01234567890")

# Look-alike substitutions undone before matching. "1" can stand for i or l, so both readings are tried.
_LEET_I = str.maketrans({"@": "a", "4": "a", "8": "b", "(": "c", "3": "e", "6": "g", "9": "g", "#": "h", "!": "i",
                         "1": "i", "|": "i", "0": "o", "$": "s", "5": "s", "7": "t", "+": "t", "2": "z"})
_LEET_L = str.maketrans({"@": "a", "4": "a", "8": "b", "(": "c", "3": "e", "6": "g", "9": "g", "#": "h", "!": "i",
                         "1": "l", "|": "l", "0": "o", "$": "s", "5": "s", "7": "t", "+": "t", "2": "z"})
_SEPARATORS = re.compile(r"[\s\-_.,]+")
_AFFIX = "0123456789!?.#*%^&~`'\"+=,;:/\\()[]{}<>@$"


def _candidates(t: str) -> set[str]:
    """Readings of the value: as typed, then with separators, affixes and substitutions undone (letters only)."""
    base = _SEPARATORS.sub("", t.lower())
    forms = {base, base.strip(_AFFIX), base.strip("0123456789"), base.strip("0123456789!?.#*%^&~")}
    out = {f for f in forms if f}                  # as typed (list entries such as 1qaz2wsx keep their digits)
    for f in forms:
        for table in (_LEET_I, _LEET_L):
            letters = "".join(ch for ch in f.translate(table) if ch.isalpha())
            if letters:
                out.add(letters)
        plain = "".join(ch for ch in f if ch.isalpha())
        if plain:
            out.add(plain)
    return out


def _is_repeat(s: str) -> bool:
    return any(len(s) % n == 0 and s == s[:n] * (len(s) // n) for n in range(1, len(s) // 2 + 1))


def _two_common(s: str) -> bool:
    return len(s) < 16 and any(s[:i] in COMMON_WORDS and s[i:] in COMMON_WORDS for i in range(3, len(s) - 2))


def _longest_run(s: str) -> int:
    best = 0
    for row in _RUNS:
        for seq in (row, row[::-1]):
            i = 0
            while i < len(s):
                n = 0
                while i + n < len(s) and n < len(seq):
                    pos = seq.find(s[i:i + n + 1])
                    if pos < 0:
                        break
                    n += 1
                best = max(best, n)
                i += 1
    return best


# ---- shape floor ---------------------------------------------------------------------------------------------------

_KEY_ROWS = ("`1234567890-=", "qwertyuiop[]\\", "asdfghjkl;'", "zxcvbnm,./")
_UNSHIFT = dict(zip('~!@#$%^&*()_+{}|:"<>?', "`1234567890-=[]\\;',./"))
_KEY_POS = {ch: (r, c) for r, row in enumerate(_KEY_ROWS) for c, ch in enumerate(row)}
_CAMEL = re.compile(r"(?<=[^A-Z])(?=[A-Z])")
SHAPE_MESSAGE = "use four unrelated words, or three words and at least 16 characters"


def _adjacent(a: str, b: str) -> bool:
    """Next to each other when typed: same key, neighbours on the key grid (rows, diagonals and so columns),
    neighbours in the alphabet, or neighbouring digits (9 and 0 included)."""
    a, b = _UNSHIFT.get(a, a).lower(), _UNSHIFT.get(b, b).lower()
    if a == b:
        return True
    if a.isascii() and b.isascii() and a.isalpha() and b.isalpha() and abs(ord(a) - ord(b)) == 1:
        return True
    if a.isdigit() and b.isdigit() and a.isascii() and b.isascii() and abs(int(a) - int(b)) in (1, 9):
        return True
    if a in _KEY_POS and b in _KEY_POS:
        (r1, c1), (r2, c2) = _KEY_POS[a], _KEY_POS[b]
        return abs(r1 - r2) <= 1 and abs(c1 - c2) <= 1
    return False


def _walk_ratio(s: str) -> float:
    if len(s) < 2:
        return 0.0
    return sum(_adjacent(s[i], s[i + 1]) for i in range(len(s) - 1)) / (len(s) - 1)


def _shape_problems(t: str) -> list[str]:
    out: list[str] = []
    words: list[str] = []
    letters = walk_letters = 0
    for tok in (x for x in _SEPARATORS.split(t) if x):
        n = sum(ch.isalpha() for ch in tok)
        letters += n
        if len(tok) >= 4 and _walk_ratio(tok) >= 0.7:
            walk_letters += n
        for part in _CAMEL.sub(" ", tok).split():
            ident = "".join(ch for ch in part if ch.isalpha()).casefold()
            if len(ident) >= 3:
                words.append(ident)
    distinct = len(set(words))
    if not (distinct >= 4 or (distinct >= 3 and len(t) >= 16)):
        out.append(SHAPE_MESSAGE)
    if _walk_ratio("".join(t.split())) >= 0.7 or (letters and walk_letters / letters >= 0.5):
        out.append("mostly a keyboard, alphabet or number pattern is easy to guess")
    collapsed = "".join(ch for ch in t.casefold() if ch.isalnum())
    if collapsed and _is_repeat(collapsed):
        out.append("a repeated pattern is easy to guess")
    return out


# ---- generator -----------------------------------------------------------------------------------------------------

GENERATED_WORDS = 5
GENERATED_BITS = GENERATED_WORDS * math.log2(len(WORDS))       # 55.0 with 2,048 distinct words


def generate_passphrase() -> str:
    """Five words drawn with secrets.choice, joined by spaces; redrawn until the policy accepts (a draw with a repeated
    word is the usual refusal). The redraw removes a negligible share of the 2**55 space."""
    while True:
        value = " ".join(secrets.choice(WORDS) for _ in range(GENERATED_WORDS))
        if not passphrase_problems(value):
            return value


def passphrase_problems(text: str) -> list[str]:
    """Reasons a NEW passphrase is refused; empty when acceptable. One floor for the vault and the backup export
    button: there is no parameter to lower it."""
    out: list[str] = []
    t = unicodedata.normalize("NFC", text or "")
    if len(t) < PASSPHRASE_MIN_CHARS:
        out.append(f"use at least {PASSPHRASE_MIN_CHARS} characters")
    if len(t.encode("utf-8")) > PASSPHRASE_MAX_BYTES:
        out.append("too long")
    if len(set(t)) < 5:
        out.append("use more different characters")
    if t != t.strip():
        out.append("do not start or end with a space")
    alnum = "".join(ch for ch in t.lower() if ch.isalnum())
    cands = _candidates(t)
    if any(c in COMMON_WORDS or _two_common(c) for c in cands):
        out.append("too common: a well-known password or word with small changes is easy to guess")
    if alnum and (_is_repeat(alnum) or any(len(c) >= 4 and _is_repeat(c) for c in cands)):
        out.append("a repeated pattern is easy to guess")
    run = _longest_run(alnum)
    if run >= 4 and (run >= 0.6 * len(alnum) or (len(t) < 16 and run >= 6)):
        out.append("a keyboard, alphabet or number run is easy to guess")
    if alnum and alnum.isdigit():
        out.append("a number alone is easy to guess")
    for p in _shape_problems(t):
        if p not in out:
            out.append(p)
    if any(p.endswith("easy to guess") for p in out) and SHAPE_MESSAGE not in out:
        out.append("use four unrelated words")
    return out
