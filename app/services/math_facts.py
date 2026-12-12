"""Two closed-form school facts the 2B model gets wrong, answered by code: the third angle of a triangle, and the exact
value of sin, cos or tan at 0, 30, 45, 60 and 90 degrees.

Found by the 2026-11-13 benchmark sample on the development box: "A triangle has two angles measuring 50 and 60. What is the third angle?"
was answered 60 (it is 70), and "What is cos(30)? Give exact." was answered 0.5 (it is sqrt(3)/2). Per the rule for this model
(handle doubt in code), a question that is ONLY one of these gets a fixed, computed reply before any model call. Narrow on
purpose: other angles, sums of trig values, equations, proofs, derivatives, extra data and anything long go to the tutor.
English and Spanish. Not a safety event. Switch off with OKAE_MATH_FACTS_GATE=0."""
from __future__ import annotations

import os
import re
from typing import cast

from app.services.safety import SafetyVerdict

_I = re.IGNORECASE
_MAX_WORDS = 32
_FAST = re.compile(r"#fast\b[ :]*", _I)
_SPANISH = re.compile(r"[¿¡áéíóúñ]|\b(?:tri[aá]ngulo|[aá]ngulo|cu[aá]l|cu[aá]nto|vale|seno|coseno|tangente|tercer)\b", _I)

# ---- third angle ----------------------------------------------------------------------------------
_DEG = r"(\d{1,3})(?:\s*°|\s*grados?|\s*degrees?|\s*deg\b)"
_THIRD = re.compile(r"third\s+angle|tercer\s+[aá]ngulo|missing\s+angle|[aá]ngulo\s+que\s+falta", _I)
_TRIANGLE = re.compile(r"\btri[aá]ngulo\b|\btriangle\b", _I)
_OTHER_DATA = re.compile(r"\b(?:side|cm|mm|metre|meter|km|area|perimeter|lado|[aá]rea|per[ií]metro|acute|obtuse|equilateral|isosceles|"
                         r"scalene|right|rect[aá]ngulo|prove|why|por qu[eé])\b|[=+×*/^]", _I)


def _third_angle(text: str, spanish: bool) -> str | None:
    if not (_TRIANGLE.search(text) and _THIRD.search(text)) or _OTHER_DATA.search(text):
        return None
    nums = [int(n) for n in re.findall(_DEG, text, _I)]
    if len(nums) != 2 or any(n <= 0 for n in nums):
        return None
    a, b = nums
    if a + b >= 180:
        return None                                    # impossible: the tutor explains why
    c = 180 - (a + b)
    if spanish:
        return (f"El tercer ángulo mide {c}°.\n\nLos ángulos de un triángulo suman 180°.\n"
                f"1. {a}° + {b}° = {a + b}°.\n2. 180° - {a + b}° = {c}°.\nEl tercer ángulo es {c}°.")
    return (f"The third angle is {c}°.\n\nThe angles of a triangle add up to 180°.\n"
            f"1. {a}° + {b}° = {a + b}°.\n2. 180° - {a + b}° = {c}°.\nThe third angle is {c}°.")


# ---- exact trig values ----------------------------------------------------------------------------
_EXACT = {
    ("sin", 0): ("0", 0.0), ("sin", 30): ("1/2", 0.5), ("sin", 45): ("√2/2", 0.7071), ("sin", 60): ("√3/2", 0.8660), ("sin", 90): ("1", 1.0),
    ("cos", 0): ("1", 1.0), ("cos", 30): ("√3/2", 0.8660), ("cos", 45): ("√2/2", 0.7071), ("cos", 60): ("1/2", 0.5), ("cos", 90): ("0", 0.0),
    ("tan", 0): ("0", 0.0), ("tan", 30): ("√3/3", 0.5774), ("tan", 45): ("1", 1.0), ("tan", 60): ("√3", 1.7321), ("tan", 90): (None, None),
}
_FN_WORDS = {"sin": "sin", "sine": "sin", "seno": "sin", "cos": "cos", "cosine": "cos", "coseno": "cos", "tan": "tan", "tangent": "tan", "tangente": "tan"}
_CALL = re.compile(r"\b(sin|sine|seno|cos|cosine|coseno|tan|tangent|tangente)\b\s*(?:of\s+|de\s+|del\s+)?\(?\s*(\d{1,3})\s*(?:°|degrees?|grados?)?\s*\)?", _I)
_NOT_THIS = re.compile(r"\b(?:solve|resuelve|derivative|derivada|integral|limit|l[ií]mite|prove|demuestra|why|por qu[eé]|rule|ley|law|"
                       r"inverse|arc|inversa|graph|gr[aá]fica|identity|identidad|squared|cuadrado)\b|[=+×*/^²]|\d\s*[-−]\s*\d|\bx\b", _I)
_REASON = {
    30: ("In a 30-60-90 triangle the sides are in the ratio 1 : √3 : 2.", "En un triángulo 30-60-90 los lados están en la razón 1 : √3 : 2."),
    60: ("In a 30-60-90 triangle the sides are in the ratio 1 : √3 : 2.", "En un triángulo 30-60-90 los lados están en la razón 1 : √3 : 2."),
    45: ("In a 45-45-90 triangle the sides are in the ratio 1 : 1 : √2.", "En un triángulo 45-45-90 los lados están en la razón 1 : 1 : √2."),
    0: ("At 0° the opposite side has length 0 and the adjacent side equals the hypotenuse.", "A 0° el cateto opuesto mide 0 y el adyacente es igual a la hipotenusa."),
    90: ("At 90° the adjacent side has length 0 and the opposite side equals the hypotenuse.", "A 90° el cateto adyacente mide 0 y el opuesto es igual a la hipotenusa."),
}


def _trig(text: str, spanish: bool) -> str | None:
    if _NOT_THIS.search(text):
        return None
    calls = _CALL.findall(text)
    if len(calls) != 1:
        return None
    fn = _FN_WORDS[calls[0][0].lower()]
    deg = int(calls[0][1])
    if (fn, deg) not in _EXACT:
        return None
    # Any other number in the message (a given angle is allowed only when it is the same angle) means other content.
    others = [int(n) for n in re.findall(r"\d+", text) if int(n) != deg]
    if others:
        return None
    exact, dec = _EXACT[(fn, deg)]
    why = _REASON[deg][1 if spanish else 0]
    name = {"sin": "seno" if spanish else "sin", "cos": "coseno" if spanish else "cos", "tan": "tangente" if spanish else "tan"}[fn]
    if exact is None:
        return (f"tan(90°) no está definida.\n\n{why}\ntan = lado opuesto ÷ lado adyacente, y no se puede dividir entre 0." if spanish else
                f"tan(90°) is undefined.\n\n{why}\ntan = opposite ÷ adjacent, and you cannot divide by 0.")
    value = f"{name}({deg}°) = {exact}" + ("" if dec in (0.0, 1.0) else f" ≈ {dec:.4f}")
    rule = ("seno = opuesto ÷ hipotenusa, coseno = adyacente ÷ hipotenusa, tangente = opuesto ÷ adyacente." if spanish else
            "sin = opposite ÷ hypotenuse, cos = adjacent ÷ hypotenuse, tan = opposite ÷ adjacent.")
    return f"{value}\n\n{why}\n{rule}"


# ---- entry -----------------------------------------------------------------------------------------
def _enabled() -> bool:
    return os.environ.get("OKAE_MATH_FACTS_GATE", "1") != "0"


def solve(text: str | None, student_language: str | None = None) -> str | None:
    if not text or not isinstance(text, str):
        return None
    msg = _FAST.sub(" ", text.replace("’", "'")).strip()
    if not msg or len(msg.split()) > _MAX_WORDS or len(msg) > 300:
        return None
    spanish = bool(_SPANISH.search(msg))          # the language of the message, not the profile: English text gets English
    return _third_angle(msg, spanish) or _trig(msg, spanish)


def verdict(text: str | None, student_language: str | None = None):
    """A not-ok SafetyVerdict carrying the computed reply, or None when the message is not only this."""
    if not _enabled():
        return None
    try:
        reply = solve(text, student_language)
    except Exception:  # noqa: BLE001  (a parsing quirk must never cost a child their answer: the tutor replies)
        return None
    if reply is None:
        return None
    return SafetyVerdict(ok=False, reply=reply, event_type=None, severity="low", source="input",
                         trigger_text=None, action_taken="math_facts_gate")


# =====================================================================================================================
# ACC-2: computed answers for school word questions, and a check of a draft reply against them.
#
# `compute(question)` returns the answer worked out in code (exact fractions) for a question that is CLEARLY one of:
# percent (of, increase or decrease chains, what percent, whole from a percent, percent change), fractions of a quantity,
# ratio and proportion, unit rate (speed, unit price, scaling), area and perimeter of common shapes, mean, median, mode and
# range of a short list, one-step and simple two-step linear equations, and the verbal forms of the four operations.
# English and Spanish. Anything else, anything with extra data, a hidden condition or a unit change returns None: a refusal
# is always better than a guess. `check_reply(question, reply)` reports a mismatch only when the question is computed, the
# reply states numbers, and the computed answer appears nowhere in them. Not wired into the app yet (ledger ACC-2).
# =====================================================================================================================
import math as _math
from dataclasses import dataclass as _dataclass
from fractions import Fraction

from app.services.arith_gate import _show as _show_fraction
from app.services.arith_gate import solve as _plain_sum_reply


@_dataclass(frozen=True)
class Computed:
    kind: str
    values: tuple[Fraction, ...]                  # every number the reply must state
    shown: tuple[str, ...]                        # the same numbers as text ("28", "7/12", "x = 8")
    unit: str = ""
    steps: tuple[str, ...] = ()                   # language-neutral working, equations only
    labels: tuple[str, ...] = ()                  # one word per value when a question asks for several things
    also: tuple[Fraction, ...] = ()               # other forms that count as the same answer (0.25 for 25%)
    ordered: str | None = None                    # a ratio's "2:3": the reply must show it in this order

    @property
    def answer(self) -> str:
        body = ", ".join(self.shown)
        if not self.unit:
            return body
        return f"{body}{self.unit}" if self.unit == "%" else f"{body} {self.unit}"


@_dataclass(frozen=True)
class Mismatch:
    computed: Computed
    stated: tuple[str, ...]
    message: str


_NUM = r"\d+(?:\.\d+)?"
_SNUM = r"-?\d+(?:\.\d+)?"
_PCT_W = r"(?:%|percent\b|per\s?cent\b|por\s?ciento\b|por\s?cien\b)"
_PCT = rf"(?P<p>{_NUM})\s*{_PCT_W}"
_ASK = (r"(?:(?:what|wat)(?:'s| is| are)?|whats|how\s+much\s+(?:is|are)|calculate|compute|find|work\s+out|evaluate|"
        r"determine|cu[aá]nto\s+(?:es|son|da)|cu[aá]l\s+es|qu[eé]\s+es|calcula|halla|encuentra|dime)\s+")
_OPT = rf"(?:{_ASK})?(?:the\s+|el\s+|la\s+)?"
_LEADS = (r"hey|hi|hello|ok(?:ay)?|so|and|please|pls|plz|now|can\s+you(?:\s+please)?|could\s+you(?:\s+please)?|tell\s+me|"
          r"help\s+me(?:\s+to)?|hola|oye|por\s+favor|me\s+puedes|puedes|dime")
_TRAILS = (r"please|pls|plz|thanks|thank\s+you|por\s+favor|gracias|show\s+(?:me\s+)?(?:your|the)\s+(?:work|working|steps)|"
           r"step\s+by\s+step|paso\s+a\s+paso|muestra\s+(?:los\s+)?pasos")
_SPANISH_MARK = re.compile(
    r"[¿¡áéíóúñ]|\b(?:de|del|el|la|los|las|un|una|es|son|con|por|y|en|mide|largo|ancho|cuesta|cuestan|cu[aá]nto|cu[aá]l|"
    r"calcula|halla|resuelve|porcentaje|promedio|mediana|moda|raz[oó]n|velocidad|rect[aá]ngulo|cuadrado)\b", _I)
_UNIT_WORD = (r"(?:\s+(?!and\b|or\b|plus\b|minus\b|more\b|less\b|times\b|if\b|then\b|y\b|o\b|m[aá]s\b|menos\b|is\b|es\b)"
              r"[a-záéíóúñ]+)?")
_MEASURE = {"km", "m", "cm", "mm", "mi", "mile", "miles", "kilometer", "kilometers", "kilometre", "kilometres", "meter",
            "meters", "metre", "metres", "g", "kg", "mg", "gram", "grams", "kilogram", "kilograms", "l", "ml", "litre", "litres",
            "liter", "liters", "s", "sec", "secs", "second", "seconds", "min", "mins", "minute", "minutes", "h", "hr", "hrs",
            "hour", "hours", "day", "days", "week", "weeks", "month", "months", "year", "years", "inch", "inches", "ft", "foot",
            "feet", "yard", "yards", "lb", "lbs", "pound", "pounds", "oz", "ounce", "ounces", "cent", "cents"}


def _prep(text: str):
    """(normalised text, is_spanish, comma_ambiguous) or None."""
    if not isinstance(text, str) or not text.strip() or len(text) > 320:
        return None
    s = text.replace("’", "'").replace("−", "-").replace("×", "*").replace("·", "*").replace("÷", "/").lower()
    s = _FAST.sub(" ", s)
    s = s.replace("¿", "").replace("¡", "")
    s = re.sub(r"[$€£₹]\s*", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    es = bool(_SPANISH_MARK.search(s))
    ambiguous = bool(re.search(r"\d,\d{3}(?!\d)", s))
    if es:
        if re.search(r"\d\.\d{3}(?!\d)", s):
            return None                                   # 1.500 is 1.5 or 1500 depending on the country: not guessed
        if re.search(r"\d,\d", s) and re.search(r"\d,\s\d", s):
            return None
        s = re.sub(r"(?<=\d),(?=\d{1,2}(?!\d))", ".", s)
    s = re.sub(r"(?<![\d,])(\d{1,3})((?:,\d{3})+)(?![\d,])", lambda m: m.group(1) + m.group(2).replace(",", ""), s)
    for _ in range(4):
        before = s
        s = re.sub(rf"^(?:{_LEADS})[,:\s]+", "", s)
        s = re.sub(rf"[,;]?\s*(?:{_TRAILS})\s*[?!.]*$", "", s)
        s = re.sub(r"\s*=\s*[?_\s]*$", "", s)
        s = re.sub(r"[\s?!.]+$", "", s)
        if s == before:
            break
    return (s, es, ambiguous) if s else None


def _fr(tok: str) -> Fraction:
    return Fraction(tok)


def _mk(kind, vals, steps=(), unit="", fraction=False, labels=(), also=(), ordered=None, shown=None):
    vals = tuple(vals)
    shown = tuple(shown) if shown is not None else tuple(_show_fraction(v, fraction) for v in vals)
    return Computed(kind, vals, shown, unit, tuple(steps), tuple(labels), tuple(also), ordered)


def _n(v: Fraction) -> str:
    return _show_fraction(v, False)


# ---- fractions of a quantity, percent -----------------------------------------------------------------------------
_NUMW = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
         "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
         "nueve": 9}
_DENW = {"half": 2, "halves": 2, "medio": 2, "medios": 2, "third": 3, "thirds": 3, "tercio": 3, "tercios": 3,
         "quarter": 4, "quarters": 4, "fourth": 4, "fourths": 4, "cuarto": 4, "cuartos": 4, "fifth": 5, "fifths": 5,
         "quinto": 5, "quintos": 5, "sixth": 6, "sixths": 6, "sexto": 6, "sextos": 6, "eighth": 8, "eighths": 8,
         "octavo": 8, "octavos": 8, "tenth": 10, "tenths": 10, "décimo": 10, "décimos": 10}
_WORD_FR = re.compile(r"^(?:(?P<num>[a-z]+)[\s-]+)?(?P<den>[a-zé]+)$")


def _word_fraction(txt: str) -> Fraction | None:
    txt = txt.strip()
    if txt in ("la mitad", "mitad", "the half"):
        return Fraction(1, 2)
    m = _WORD_FR.match(txt)
    if not m or m.group("den") not in _DENW:
        return None
    den = _DENW[m.group("den")]
    if m.group("num") is None:
        return Fraction(1, den) if m.group("den") in ("half", "quarter", "fourth", "medio", "cuarto") else None
    if m.group("num") not in _NUMW:
        return None
    num = _NUMW[m.group("num")]
    if den == 2 and m.group("den") in ("half", "halves") and num != 1 and m.group("den") == "half":
        return None                                       # "two half" is not a phrase
    return Fraction(num, den)


def _percent_of(s, es, amb):
    m = re.fullmatch(rf"{_OPT}{_PCT}\s+(?:of|de)\s+(?P<n>{_NUM}){_UNIT_WORD}", s)
    if not m:
        return None
    p, n = _fr(m.group("p")), _fr(m.group("n"))
    v = p / 100 * n
    return _mk("percent_of", [v], [f"{p} ÷ 100 × {n} = {_n(v)}"])


def _fraction_of(s, es, amb):
    m = re.fullmatch(rf"{_OPT}(?P<a>\d+)\s*/\s*(?P<b>\d+)\s+(?:of|de)\s+(?P<n>{_NUM}){_UNIT_WORD}", s)
    if m:
        if int(m.group("b")) == 0:
            return None
        f = Fraction(int(m.group("a")), int(m.group("b")))
    else:
        m = re.fullmatch(rf"{_OPT}(?P<w>[a-zé]+(?:[\s-][a-zé]+)?)\s+(?:of|de)\s+(?P<n>{_NUM}){_UNIT_WORD}", s)
        if not m:
            return None
        f = _word_fraction(m.group("w"))
        if f is None:
            return None
    n = _fr(m.group("n"))
    v = f * n
    return _mk("fraction_of", [v], [f"{f.numerator}/{f.denominator} × {n} = {_n(v)}"])


def _what_percent(s, es, amb):
    ask = r"(?:(?:what|wat)(?:'s| is)?\s+|whats\s+|cu[aá]l\s+es\s+)?"
    pw = r"(?:percent(?:age)?|per\s?cent|%)"
    pats = [
        (rf"what\s+{pw}\s+of\s+(?P<n>{_NUM})\s+(?:is|are)\s+(?P<m>{_NUM})", None),
        (rf"{ask}(?P<m>{_NUM})\s+(?:is|are)\s+what\s+{pw}\s+of\s+(?P<n>{_NUM})", None),
        (rf"what\s+{pw}\s+(?:is|are)\s+(?P<m>{_NUM})\s+of\s+(?P<n>{_NUM})", None),
        (rf"(?:what\s+is\s+|express\s+|write\s+)?(?P<m>{_NUM})\s+out\s+of\s+(?P<n>{_NUM})\s+as\s+a\s+{pw}", None),
        (rf"what\s+is\s+(?P<m>{_NUM})\s+as\s+a\s+{pw}\s+of\s+(?P<n>{_NUM})", None),
        (rf"(?:{_ASK})?qu[eé]\s+porcentaje\s+de\s+(?P<n>{_NUM})\s+es\s+(?P<m>{_NUM})", None),
        (rf"(?:{_ASK})?qu[eé]\s+porcentaje\s+es\s+(?P<m>{_NUM})\s+de\s+(?P<n>{_NUM})", None),
        (rf"(?P<m>{_NUM})\s+es\s+(?:qu[eé]|cu[aá]l)\s+porcentaje\s+de\s+(?P<n>{_NUM})", None),
        (rf"(?:expresa|escribe)\s+(?P<m>{_NUM})\s+de\s+(?P<n>{_NUM})\s+como\s+(?:un\s+)?porcentaje", None),
    ]
    for pat, _ in pats:
        m = re.fullmatch(pat, s)
        if m:
            mm, nn = _fr(m.group("m")), _fr(m.group("n"))
            if nn == 0:
                return None
            v = mm * 100 / nn
            return _mk("what_percent", [v], [f"{mm} ÷ {nn} × 100 = {_n(v)}"], unit="%", also=[mm / nn])
    m = re.fullmatch(rf"(?:convert|write|express|change|turn|what\s+is|escribe|expresa|convierte)\s+"
                     rf"(?P<x>\d+\s*/\s*\d+|{_NUM})\s+(?:as|to|into|a|como)\s+(?:a\s+|un\s+)?(?:percent(?:age)?|porcentaje)", s)
    if m:
        x = m.group("x")
        try:
            v = Fraction(re.sub(r"\s+", "", x)) * 100
        except ZeroDivisionError:
            return None
        return _mk("what_percent", [v], [f"{x} × 100 = {_n(v)}"], unit="%", also=[v / 100])
    return None


def _whole_from_percent(s, es, amb):
    pats = [rf"(?P<m>{_NUM})\s+(?:is|are)\s+{_PCT}\s+of\s+what(?:\s+number|\s+amount|\s+value)?",
            rf"{_PCT}\s+of\s+what(?:\s+number|\s+amount|\s+value)?\s+(?:is|are)\s+(?P<m>{_NUM})",
            rf"(?P<m>{_NUM})\s+es\s+el\s+{_PCT}\s+de\s+(?:qu[eé]|cu[aá]l)(?:\s+n[uú]mero|\s+cantidad)?"]
    for pat in pats:
        m = re.fullmatch(pat, s)
        if m:
            p, mm = _fr(m.group("p")), _fr(m.group("m"))
            if p == 0:
                return None
            v = mm * 100 / p
            return _mk("percent_whole", [v], [f"{mm} ÷ {p} × 100 = {_n(v)}"])
    return None


def _percent_change(s, es, amb):
    m = re.fullmatch(rf"(?:what\s+is\s+)?(?:the\s+)?percent(?:age)?\s+(?P<d>increase|decrease|change)\s+from\s+"
                     rf"(?P<a>{_NUM})\s+to\s+(?P<b>{_NUM})", s) or re.fullmatch(
        rf"(?:(?:cu[aá]l\s+es\s+)?el\s+)?porcentaje\s+de\s+(?P<d>aumento|incremento|disminuci[oó]n|cambio)\s+de\s+"
        rf"(?P<a>{_NUM})\s+a\s+(?P<b>{_NUM})", s)
    if not m:
        return None
    a, b = _fr(m.group("a")), _fr(m.group("b"))
    if a == 0:
        return None
    d = m.group("d")
    grows = d in ("increase", "aumento", "incremento")
    shrinks = d in ("decrease", "disminución", "disminucion")
    if (grows and b < a) or (shrinks and b > a):
        return None
    v = (b - a) / a * 100
    if grows or shrinks:
        v = abs(v)
    return _mk("percent_change", [v], [f"({b} - {a}) ÷ {a} × 100 = {_n((b - a) / a * 100)}"], unit="%")


_MINUS = re.compile(r"^(?:discount\w*|off|decreas\w*|reduc\w*|fell|fall\w*|drop\w*|declin\w*|shr[ia]nk\w*|shrunk|lost|lose|"
                    r"loses|cut|lower\w*|less|depreciat\w*|rebaj\w*|descuent\w*|disminu\w*|baj\w*|pierde\w*|menos)$")
_PLUS = re.compile(r"^(?:tax(?:es|ed)?|vat|gst|iva|impuesto\w*|grew|grow\w*|increas\w*|rais\w*|ris[ie]\w*|rose|gain\w*|"
                   r"added|add|adds|markup|mark(?:ed)?|apprecia\w*|more|tip|aument\w*|crec\w*|sub[ie]\w*|incremento\w*|"
                   r"gana\w*|m[aá]s)$")
_CHAIN_ASK = re.compile(r"\b(?:what(?:'s|\s+is)?|whats|how\s+much|cu[aá]nto|final|new|total|resulting|result|after|now|sale\s+price|selling\s+price|will\s+(?:it\s+)?(?:cost|"
                        r"be)|pay|population|worth|price|cost|nuevo|resultado|despu[eé]s|pagar|ahora|precio|costo|"
                        r"queda|poblaci[oó]n)\b")
_CHAIN_REFUSE = re.compile(
    r"\b(?:save|saving|saved|savings|amount\s+of|the\s+(?:discount|tax|increase|decrease|markup|tip|descuento|impuesto)|difference|profit|loss|interest|per\s+(?:year|month|week|day)|"
    r"each\s+(?:year|month|week|day)|every|average|original|originally|initial|initially|before|earlier|regular|list\s+price|"
    r"marked\s+price|what\s+was|was\s+it|did\s+it|did\s+the|did\s+he|did\s+she|how\s+many\s+times|compound|simple|"
    r"ahorr\w*|diferencia|ganancia|p[eé]rdida|inter[eé]s|original|inicial|antes|cada|promedio)\b|"
    rf"\bafter\s+(?:a\s+|an\s+|the\s+)?{_NUM}\s*{_PCT_W}|\bdespu[eé]s\s+de(?:l)?\s+(?:un\s+|el\s+)?{_NUM}\s*{_PCT_W}|"
    r"\b(?:each|cada)\b")
_INHERIT = {"in", "the", "first", "second", "third", "year", "month", "and", "by", "then", "another", "again", "further", "next",
            "also", "additional", "extra", "additionally", "a", "an", "of", "for", "during", "week", "day", "el", "la", "primer", "segundo", "tercer", "a\u00f1o",
            "y", "otro", "luego", "despu\u00e9s", "en", "por", "un"}
_PERIODS = {"two": 2, "three": 3, "four": 4, "dos": 2, "tres": 3, "cuatro": 4}


def _percent_chain(s, es, amb):
    if not re.search(_PCT_W, s) or _CHAIN_REFUSE.search(s):
        return None
    imperative = re.match(r"^(?:increase|decrease|reduce|raise|lower|discount|aumenta|disminuye|reduce|descuenta)\b", s)
    if not _CHAIN_ASK.search(s) and not imperative:
        return None
    spans = [(m.start(), m.end(), _fr(m.group("p"))) for m in re.finditer(_PCT, s)]
    if not 1 <= len(spans) <= 3:
        return None
    rest, last = [], 0
    for a, b, _ in spans:
        rest.append(s[last:a])
        rest.append(" pctx ")
        last = b
    rest.append(s[last:])
    text = "".join(rest)
    nums = re.findall(_NUM, text)
    if len(nums) != 1:
        return None
    base = _fr(nums[0])
    text = re.sub(_NUM, " basex ", text, count=1)
    toks = re.findall(r"[a-z\u00e1\u00e9\u00ed\u00f3\u00fa\u00f1]+", text)
    pcts = [i for i, t in enumerate(toks) if t == "pctx"]
    if len(pcts) != len(spans):
        return None
    pidx = pcts
    # the periods the text names must equal the number of percent steps ("after two years")
    for i, t in enumerate(toks[:-1]):
        if t in _PERIODS and toks[i + 1] in ("years", "months", "weeks", "days", "a\u00f1os", "meses") and _PERIODS[t] != len(pidx):
            return None
    cue: dict[int, set[str]] = {k: set() for k in range(len(pidx))}
    for i, t in enumerate(toks):
        kind = "-" if _MINUS.match(t) else "+" if _PLUS.match(t) else None
        if not kind:
            continue
        dist = [abs(i - j) for j in pidx]
        near = min(dist)
        if near > 4 or dist.count(near) > 1:
            continue
        cue[dist.index(near)].add(kind)
    signs = []
    for k in range(len(pidx)):
        if len(cue[k]) > 1:
            return None
        if cue[k]:
            signs.append(next(iter(cue[k])))
        elif k > 0 and pidx[k] - pidx[k - 1] <= 8 and all(
                w in _INHERIT or (_MINUS.match(w) and signs[-1] == "-") or (_PLUS.match(w) and signs[-1] == "+")
                for w in toks[pidx[k - 1] + 1:pidx[k]]):
            signs.append(signs[-1])
        else:
            return None
    value, steps = base, []
    for sign, (_, _, p) in zip(signs, spans):
        new = value * (1 + p / 100) if sign == "+" else value * (1 - p / 100)
        steps.append(f"{_n(value)} × (1 {sign} {p} ÷ 100) = {_n(new)}")
        value = new
    return _mk("percent_chain", [value], steps)


# ---- ratio and proportion ----------------------------------------------------------------------------------------------
def _ratio_simplify(s, es, amb):
    sep = r"\s*(?::|\sto\s|\sa\s)\s*"
    m = re.fullmatch(rf"(?:(?:what|wat)\s+is\s+|whats\s+|cu[aá]l\s+es\s+)?(?:simplify|reduce|simplifica|reduce)?\s*"
                     rf"(?:the\s+|la\s+)?(?:ratio|raz[oó]n)\s+(?:of\s+|de\s+)?(?P<a>{_NUM})(?:\s+(?P<ua>[a-z\u00e1\u00e9\u00ed\u00f3\u00fa\u00f1]+))?"
                     rf"{sep}(?P<b>{_NUM})(?:\s+(?P<ub>[a-z\u00e1\u00e9\u00ed\u00f3\u00fa\u00f1]+))?"
                     rf"(?:\s+(?:in|to|en)\s+(?:its\s+|su\s+)?(?:simplest|lowest|m[aá]s\s+simple)(?:\s+(?:form|terms|forma|expresi[oó]n))?)?", s)
    third = None
    if not m:
        m = re.fullmatch(rf"(?:(?:what|wat)\s+is\s+)?(?:simplify\s+)?(?P<a>{_NUM})\s*:\s*(?P<b>{_NUM})(?:\s*:\s*(?P<c>{_NUM}))?"
                         rf"\s+(?:in|to)\s+(?:its\s+)?(?:simplest|lowest)(?:\s+(?:form|terms))?", s)
        if not m:
            return None
        third = m.group("c")
    ua, ub = (m.groupdict().get("ua"), m.groupdict().get("ub"))
    if ua and ub and ua != ub and (ua in _MEASURE or ub in _MEASURE):
        return None
    if (ua in ("to", "a")) or (ub in ("to", "a")):
        return None
    parts = [_fr(m.group("a")), _fr(m.group("b"))] + ([_fr(third)] if third else [])
    if any(p <= 0 for p in parts):
        return None
    scale = 1
    for p in parts:
        scale = _math.lcm(scale, p.denominator)
    ints = [int(p * scale) for p in parts]
    g = _math.gcd(*ints)
    red = [i // g for i in ints]
    text = ":".join(str(i) for i in red)
    return _mk("ratio", red, [f"gcd({', '.join(str(i) for i in ints)}) = {g}", f"{':'.join(str(i) for i in ints)} ÷ {g} = {text}"],
               ordered=text, shown=[text])


def _ratio_divide(s, es, amb):
    m = re.fullmatch(rf"(?:divide|share|split|distribute|divide|reparte|reparte|divide)\s+(?P<n>{_NUM})(?:\s+[a-z\u00e1\u00e9\u00ed\u00f3\u00fa\u00f1]+)?"
                     rf"(?:\s+(?:between|among|entre)\s+[a-z]+\s+(?:and|y)\s+[a-z]+)?\s+(?:in|into|en)\s+(?:the\s+|la\s+|a\s+)?(?:ratio|raz[oó]n)\s+"
                     rf"(?:of\s+|de\s+)?(?P<a>{_NUM})\s*(?::|to|a)\s*(?P<b>{_NUM})(?:\s*(?::|to|a)\s*(?P<c>{_NUM}))?", s)
    if not m:
        return None
    n = _fr(m.group("n"))
    parts = [_fr(m.group("a")), _fr(m.group("b"))] + ([_fr(m.group("c"))] if m.group("c") else [])
    total = sum(parts)
    if total == 0 or any(p < 0 for p in parts):
        return None
    vals = [n * p / total for p in parts]
    return _mk("ratio_divide", vals, [f"{':'.join(_n(p) for p in parts)} = {_n(total)} parts", f"{_n(n)} ÷ {_n(total)} = {_n(n / total)}"]
               + [f"{_n(n / total)} × {_n(p)} = {_n(v)}" for p, v in zip(parts, vals)])


def _proportion_eq(s, es, amb):
    t = re.sub(r"^(?:solve|find|halla|resuelve)(?:\s+for\s+[a-z]|\s+para\s+[a-z])?[:,\s]+", "", s)
    t = re.sub(r"[,;]?\s*(?:what(?:'s| is)?|find|solve)\s+(?:the\s+value\s+of\s+)?[a-z]$", "", t).strip()
    t = re.sub(r"^(?:if|si)\s+", "", t)
    t = re.sub(r"^(?:(?:what|wat)\s+is\s+|cu[aá]nto\s+vale\s+)[a-z]\s+(?:if|si)\s+", "", t)
    m = re.fullmatch(rf"(?P<a>{_NUM}|[a-z])\s*(?P<s1>[:/])\s*(?P<b>{_NUM}|[a-z])\s*=\s*(?P<c>{_NUM}|[a-z])\s*(?P<s2>[:/])\s*(?P<d>{_NUM}|[a-z])", t)
    if not m or m.group("s1") != m.group("s2"):
        m = re.fullmatch(rf"(?:if\s+)?(?P<a>{_NUM}|[a-z])\s+is\s+to\s+(?P<b>{_NUM}|[a-z])\s+as\s+(?P<c>{_NUM}|[a-z])\s+is\s+to\s+(?P<d>{_NUM}|[a-z])", t)
        if not m:
            return None
    terms = [m.group(k) for k in "abcd"]
    unknown = [i for i, x in enumerate(terms) if x.isalpha()]
    if len(unknown) != 1 or len({x for x in terms if x.isalpha()}) != 1:
        return None
    nums = [None if x.isalpha() else _fr(x) for x in terms]
    if any(x is not None and x == 0 for x in nums):
        return None
    a, b, c, d = nums
    # a/b = c/d  ->  a*d = b*c
    try:
        if unknown[0] == 0:
            v = b * c / d
        elif unknown[0] == 1:
            v = a * d / c
        elif unknown[0] == 2:
            v = a * d / b
        else:
            v = b * c / a
    except ZeroDivisionError:
        return None
    if v < 0:
        return None
    var = terms[unknown[0]]
    return _mk("proportion", [v], [f"cross-multiply: {var} = {_n(v)}"], shown=[f"{var} = {_n(v)}"])


# ---- unit rate ----------------------------------------------------------------------------------------------------------
_DIST = {"km": "km", "kilometer": "km", "kilometers": "km", "kilometre": "km", "kilometres": "km", "kilómetro": "km",
         "kilómetros": "km", "kilometro": "km", "kilometros": "km",
         "m": "m", "meter": "m", "meters": "m", "metre": "m", "metres": "m", "metro": "m", "metros": "m",
         "mile": "mi", "miles": "mi", "mi": "mi", "milla": "mi", "millas": "mi"}
_TIME = {"h": "h", "hr": "h", "hrs": "h", "hour": "h", "hours": "h", "hora": "h", "horas": "h",
         "s": "s", "sec": "s", "secs": "s", "second": "s", "seconds": "s", "segundo": "s", "segundos": "s",
         "min": "min", "mins": "min", "minute": "min", "minutes": "min", "minuto": "min", "minutos": "min"}
_RATE_UNIT = {("km", "h"): "km/h", ("m", "s"): "m/s", ("mi", "h"): "mi/h"}
_SPEED_WORDS = re.compile(r"\b(?:speed|velocity|how\s+fast|velocidad|rapidez|qu[eé]\s+tan\s+r[aá]pido)\b")
_TRAVEL = re.compile(r"\b(?:travel\w*|goes|went|go|drive\w*|drove|run\w*|ran|walk\w*|cycle\w*|cover\w*|moves?|moved|flies|flew|"
                     r"recorre\w*|viaja\w*|camina\w*|corre\w*|conduce\w*|avanza\w*)\b")
_ASKED_UNIT = re.compile(r"(?:\bin\b|\ben\b|\bto\b|\ba\b|\bper\b|\bpor\b)?\s*(m/s|km/h|km/hr|kph|mph|mi/h|miles\s+per\s+hour|"
                         r"meters?\s+per\s+second|metres?\s+per\s+second|km\s+per\s+hour|kilometres?\s+per\s+hour|"
                         r"kil[oó]metros\s+por\s+hora|metros\s+por\s+segundo)")
_ASKED_NORM = {"m/s": "m/s", "meter per second": "m/s", "meters per second": "m/s", "metre per second": "m/s",
               "metres per second": "m/s", "metros por segundo": "m/s", "km/h": "km/h", "km/hr": "km/h", "kph": "km/h",
               "km per hour": "km/h", "kilometres per hour": "km/h", "kilometre per hour": "km/h",
               "kilómetros por hora": "km/h", "mph": "mi/h", "mi/h": "mi/h", "miles per hour": "mi/h"}


def _clock(h: str, mi: str, ap: str):
    hh, mm = int(h), int(mi)
    if not (1 <= hh <= 12 and 0 <= mm < 60):
        return None
    return (hh % 12 + (12 if ap == "pm" else 0)) * 60 + mm


def _speed(s, es, amb):
    if not _SPEED_WORDS.search(s):
        return None
    work = s
    minutes = None
    clocks = re.findall(r"(\d{1,2}):(\d{2})\s*(am|pm)", work)
    if clocks:
        if len(clocks) != 2:
            return None
        a, b = (_clock(*c) for c in clocks)
        if a is None or b is None or b <= a:
            return None
        minutes = b - a
        work = re.sub(r"\d{1,2}:\d{2}\s*(?:am|pm)", " ", work)
    nums = re.findall(_NUM, work)
    if minutes is not None:
        if len(nums) != 1:
            return None
        md = re.search(rf"(?P<d>{_NUM})\s*(?P<u>[a-z\u00e1\u00e9\u00ed\u00f3\u00fa]+)", work)
        if not md or md.group("u") not in _DIST:
            return None
        dist, du, t, tu = _fr(md.group("d")), _DIST[md.group("u")], Fraction(minutes, 60), "h"
    else:
        if len(nums) != 2:
            return None
        pair = re.findall(rf"({_NUM})\s*([a-z\u00e1\u00e9\u00ed\u00f3\u00fa]+)", work)
        if len(pair) < 2:
            return None
        dpair = [(n, u) for n, u in pair if u in _DIST]
        tpair = [(n, u) for n, u in pair if u in _TIME]
        if len(dpair) != 1 or len(tpair) != 1:
            return None
        dist, du, t, tu = _fr(dpair[0][0]), _DIST[dpair[0][1]], _fr(tpair[0][0]), _TIME[tpair[0][1]]
    unit = _RATE_UNIT.get((du, tu))
    if unit is None or t == 0 or not _TRAVEL.search(s):
        return None
    for m in _ASKED_UNIT.finditer(s):
        asked = _ASKED_NORM.get(re.sub(r"\s+", " ", m.group(1)))
        if asked and asked != unit:
            return None
    if re.search(r"\b(?:convert|convierte|in\s+terms)\b", s):
        return None
    v = dist / t
    return _mk("speed", [v], [f"{_n(dist)} ÷ {_n(t)} = {_n(v)} {unit}"], unit=unit)


def _sing(w: str) -> str:
    return w[:-1] if w.endswith("s") and len(w) > 3 else w


def _unit_price(s, es, amb):
    cost = r"(?:cost|costs|cuestan|cuesta|sell\s+for|sells\s+for|sold\s+for|are\s+sold\s+for|weigh|weighs|pesan|pesa|is|are|for|por)"
    m = re.fullmatch(rf"(?:a\s+|un\s+|una\s+)?(?:pack\s+of\s+|box\s+of\s+|caja\s+de\s+|paquete\s+de\s+)?(?P<n>{_NUM})\s+(?P<it>[a-z\u00e1\u00e9\u00ed\u00f3\u00fa\u00f1]+)\s+"
                     rf"{cost}\s+(?P<p>{_NUM})(?:\s+[a-z]+)?[.,;]?\s*(?:(?:what|wat)\s+is\s+(?:the\s+)?|how\s+much\s+(?:is|does)\s+|cu[aá]nto\s+(?:cuesta|vale|es)\s+|"
                     rf"cu[aá]l\s+es\s+(?:el\s+)?)?(?:(?:the\s+)?(?:price|cost|weight|precio|costo|peso)\s+(?:of\s+|for\s+|per\s+|de\s+|por\s+)?"
                     rf"(?:one|1|each|a\s+single|a|an|uno|cada|un|una)(?:\s+(?P<it2>[a-z\u00e1\u00e9\u00ed\u00f3\u00fa\u00f1]+))?|"
                     rf"(?:(?:the\s+)?(?:price|cost|weight|precio|costo|peso)\s+)?per\s+(?P<it3>[a-z]+)|"
                     rf"(?:how\s+much\s+(?:does|is)\s+)?(?:one|each|1)\s+(?P<it4>[a-z]+)\s*(?:cost|costs|weigh)?|"
                     rf"cu[aá]nto\s+cuesta\s+(?:uno|cada\s+uno|un[ao]?\s+[a-z]+))", s)
    if m:
        n, p = _fr(m.group("n")), _fr(m.group("p"))
        if n == 0:
            return None
        names = [x for x in (m.group("it"), m.group("it2"), m.group("it3"), m.group("it4")) if x]
        if any(_sing(x) != _sing(m.group("it")) for x in names[1:]) and any(x not in ("one", "each") for x in names[1:]):
            if not all(_sing(x) == _sing(m.group("it")) for x in names[1:]):
                return None
        v = p / n
        return _mk("unit_rate", [v], [f"{_n(p)} ÷ {_n(n)} = {_n(v)}"])
    m = re.fullmatch(rf"if\s+(?P<a>{_NUM})\s+(?P<it>[a-z]+)\s+(?:cost|costs|weigh|weighs|take|takes)\s+(?P<p>{_NUM})(?:\s+[a-z]+)?\s*,?\s*"
                     rf"(?:how\s+much|what)\s+(?:do|does|is|would|will)?\s*(?:the\s+)?(?P<c>{_NUM})\s+(?P<it2>[a-z]+)\s*(?:cost|costs|weigh|weighs|cost\s+in\s+all)?", s)
    if not m:
        m = re.fullmatch(rf"si\s+(?P<a>{_NUM})\s+(?P<it>[a-z\u00e1\u00e9\u00ed\u00f3\u00fa\u00f1]+)\s+(?:cuestan|cuesta|pesan|pesa)\s+(?P<p>{_NUM}),?\s*"
                         rf"(?:cu[aá]nto\s+(?:cuestan|cuesta|pesan|pesa))\s+(?P<c>{_NUM})\s+(?P<it2>[a-z\u00e1\u00e9\u00ed\u00f3\u00fa\u00f1]+)", s)
    if m:
        a, p, c = _fr(m.group("a")), _fr(m.group("p")), _fr(m.group("c"))
        if a == 0 or _sing(m.group("it")) != _sing(m.group("it2")):
            return None
        v = p / a * c
        return _mk("unit_rate", [v], [f"{_n(p)} ÷ {_n(a)} = {_n(p / a)}", f"{_n(p / a)} × {_n(c)} = {_n(v)}"])
    m = re.fullmatch(rf"(?:a\s+|an\s+|un\s+|una\s+)?[a-z\u00e1\u00e9\u00ed\u00f3\u00fa\u00f1]+\s+(?:uses|needs|burns|consumes|eats|usa|necesita|gasta|consume)\s+"
                     rf"(?P<a>{_NUM})\s+(?:[a-z]+\s+)?(?:of\s+|de\s+)?(?P<x>[a-z\u00e1\u00e9\u00ed\u00f3\u00fa\u00f1]+)\s+(?:for|per|to\s+cover|every|para|por|en)\s+(?P<b>{_NUM})\s*"
                     rf"(?P<y>[a-z\u00e1\u00e9\u00ed\u00f3\u00fa\u00f1]+)\s*[.,;]?\s*(?:how\s+much|how\s+many|cu[aá]nto|cu[aá]ntos?)\s+"
                     rf"(?:(?P<x2>[a-z\u00e1\u00e9\u00ed\u00f3\u00fa\u00f1]+)\s+)?(?:for|over|in|para|en|por)\s+(?P<c>{_NUM})\s*(?P<y2>[a-z\u00e1\u00e9\u00ed\u00f3\u00fa\u00f1]+)", s)
    if not m:
        return None
    a, b, c = _fr(m.group("a")), _fr(m.group("b")), _fr(m.group("c"))
    if b == 0 or m.group("y") != m.group("y2") or (m.group("x2") and _sing(m.group("x2")) != _sing(m.group("x"))):
        return None
    v = a * c / b
    return _mk("unit_rate", [v], [f"{_n(a)} ÷ {_n(b)} = {_n(a / b)}", f"{_n(a / b)} × {_n(c)} = {_n(v)}"])


# ---- area and perimeter -------------------------------------------------------------------------------------------------
_UNITS = {"km", "cm", "mm", "m", "metre", "metres", "meter", "meters", "inch", "inches", "in", "ft", "feet", "foot", "yard",
          "yards", "yd", "unit", "units", "cms", "metro", "metros", "pulgada", "pulgadas", "centímetros", "centimetros",
          "centímetro", "centimetro", "mile", "miles"}
_UNIT_CANON = {"metre": "m", "metres": "m", "meter": "m", "meters": "m", "metro": "m", "metros": "m", "cms": "cm",
               "centímetros": "cm", "centimetros": "cm", "centímetro": "cm", "centimetro": "cm", "inches": "in", "inch": "in",
               "pulgada": "in", "pulgadas": "in", "feet": "ft", "foot": "ft", "units": "units", "unit": "units"}
_SHAPE_ALLOW = {
    "what", "wat", "whats", "is", "are", "the", "of", "a", "an", "with", "that", "and", "find", "calculate", "compute", "how",
    "much", "large", "big", "long", "wide", "high", "tall", "side", "sides", "length", "width", "breadth", "height", "base",
    "radius", "diameter", "by", "x", "its", "it", "has", "have", "whose", "measures", "measuring", "dimensions", "units",
    "use", "using", "take", "taking", "value", "pi", "\u03c0", "as", "equal", "to", "parallel", "area", "perimeter",
    "circumference", "rectangle", "square", "triangle", "circle", "parallelogram", "trapezium", "trapezoid", "paralell",
    "total", "distance", "around", "give", "answer", "in", "cm", "m", "mm", "km", "meters", "metres", "metre", "meter", "inch",
    "inches", "ft", "feet", "yards", "tell", "me", "for", "consider", "when", "if", "ya",
    "qu\u00e9", "que", "es", "son", "el", "la", "los", "las", "un", "una", "de", "del", "con", "por", "y", "mide", "miden",
    "largo", "ancho", "alto", "lado", "lados", "altura", "radio", "di\u00e1metro", "diametro", "\u00e1rea", "per\u00edmetro",
    "perimetro", "circunferencia", "rect\u00e1ngulo", "rectangulo", "cuadrado", "tri\u00e1ngulo", "triangulo", "c\u00edrculo",
    "circulo", "paralelogramo", "trapecio", "usa", "considera", "toma", "cu\u00e1l", "cual", "cu\u00e1nto", "cuanto", "tiene",
    "cent\u00edmetros", "centimetros", "metros", "pulgadas", "unidades", "paralelos", "paralelas", "su", "sus", "calcula", "halla",
    "dime", "da", "lo", "al", "cm\u00b2", "se", "llama", "sobre", "medidas", "medida", "dados"}
_NUM_U = rf"(?P<v>{_NUM})\s*(?P<u>[a-z\u00e1\u00e9\u00ed\u00f3\u00fa\u00f1]+)?"


def _pi_value(s: str):
    m = re.search(rf"(?:\bpi\b|\u03c0)\s*(?:=|\u2248|as|is|of|\bes\b|igual\s+a|\bcomo\b)?\s*(?:equal\s+to\s+)?(?P<v>{_NUM}(?:\s*/\s*{_NUM})?)", s)
    if not m:
        m = re.search(rf"(?:use|using|take|taking|usa|usando|considera|toma)\s+(?P<v>{_NUM}(?:\s*/\s*{_NUM})?)\b", s)
        if not m:
            return None, s
    try:
        v = Fraction(re.sub(r"\s+", "", m.group("v")))
    except ZeroDivisionError:
        return None, s
    return v, s[:m.start()] + " " + s[m.end():]


def _shape(s, es, amb):
    asks = set(re.findall(r"\b(area|\u00e1rea|perimeter|per\u00edmetro|perimetro|circumference|circunferencia)\b", s))
    if not asks:
        return None
    kinds = {"area" if a in ("area", "\u00e1rea") else "perim" for a in asks}
    shapes = re.findall(r"\b(rectangle|rect[a\u00e1]ngulo|square|cuadrado|triangle|tri[a\u00e1]ngulo|circle|c[i\u00ed]rculo|circulo|parallelogram|paralelogramo|"
                        r"trapezium|trapezoid|trapecio)\b", s)
    if len(set(shapes)) != 1:
        return None
    shape = shapes[0]
    pi = None
    work = s
    if shape in ("circle", "c\u00edrculo", "circulo"):
        pi, work = _pi_value(s)
        if pi is None or pi <= 0:
            return None
    # leftover words must all be known
    for w in re.findall(r"[a-z\u00e1\u00e9\u00ed\u00f3\u00fa\u00f1\u03c0\u00b2]+", work):
        if w not in _SHAPE_ALLOW:
            return None
    if re.search(r"[+=^*]|\b(?:and\s+)?(?:then|plus|minus)\b", work):
        return None
    dims = [(_fr(m.group("v")), (m.group("u") or "")) for m in re.finditer(_NUM_U, work)]
    units = {_UNIT_CANON.get(u, u) for _, u in dims if u in _UNITS or u in _UNIT_CANON}
    if len(units) > 1:
        return None
    unit = next(iter(units), "")
    vals = [v for v, _ in dims]
    if any(v <= 0 for v in vals):
        return None

    def labelled(label_re):
        m = re.search(rf"(?:{label_re})\D{{0,14}}?(?P<v>{_NUM})", work)
        return _fr(m.group("v")) if m else None

    res, labs, steps = [], [], []
    if shape in ("rectangle", "rect\u00e1ngulo", "rectangulo"):
        if len(vals) != 2:
            return None
        l, w = vals
        if "area" in kinds:
            res.append(l * w); labs.append("area"); steps.append(f"{_n(l)} × {_n(w)} = {_n(l * w)}")
        if "perim" in kinds:
            res.append(2 * (l + w)); labs.append("perimeter"); steps.append(f"2 × ({_n(l)} + {_n(w)}) = {_n(2 * (l + w))}")
    elif shape in ("square", "cuadrado"):
        if len(vals) != 1:
            return None
        a = vals[0]
        if "area" in kinds:
            res.append(a * a); labs.append("area"); steps.append(f"{_n(a)} × {_n(a)} = {_n(a * a)}")
        if "perim" in kinds:
            res.append(4 * a); labs.append("perimeter"); steps.append(f"4 × {_n(a)} = {_n(4 * a)}")
    elif shape in ("triangle", "tri\u00e1ngulo", "triangulo"):
        if kinds == {"area"}:
            b, h = labelled(r"base"), labelled(r"height|altura|alto")
            if b is None or h is None or len(vals) != 2:
                return None
            res.append(b * h / 2); labs.append("area"); steps.append(f"{_n(b)} × {_n(h)} ÷ 2 = {_n(b * h / 2)}")
        elif kinds == {"perim"}:
            if len(vals) != 3 or not re.search(r"\b(?:sides|lados)\b", work) or re.search(r"\b(?:base|height|altura)\b", work):
                return None
            a, b, c = vals
            if a + b <= c or a + c <= b or b + c <= a:
                return None
            res.append(a + b + c); labs.append("perimeter"); steps.append(f"{_n(a)} + {_n(b)} + {_n(c)} = {_n(a + b + c)}")
        else:
            return None
    elif shape in ("circle", "c\u00edrculo", "circulo"):
        if len(vals) != 1:
            return None
        r_ = labelled(r"radius|radio")
        d_ = labelled(r"diameter|di\u00e1metro|diametro")
        if (r_ is None) == (d_ is None):
            return None
        r_ = r_ if r_ is not None else d_ / 2
        if "area" in kinds:
            res.append(pi * r_ * r_); labs.append("area"); steps.append(f"{_n(pi)} × {_n(r_)} × {_n(r_)} = {_n(pi * r_ * r_)}")
        if "perim" in kinds:
            res.append(2 * pi * r_); labs.append("circumference"); steps.append(f"2 × {_n(pi)} × {_n(r_)} = {_n(2 * pi * r_)}")
    elif shape in ("parallelogram", "paralelogramo"):
        if kinds != {"area"}:
            return None
        b, h = labelled(r"base"), labelled(r"height|altura|alto")
        if b is None or h is None or len(vals) != 2:
            return None
        res.append(b * h); labs.append("area"); steps.append(f"{_n(b)} × {_n(h)} = {_n(b * h)}")
    else:                                                    # trapezium
        if kinds != {"area"}:
            return None
        h = labelled(r"height|altura|alto")
        m = re.search(rf"parallel\s+sides?\D{{0,12}}?(?P<a>{_NUM})\D{{1,12}}?(?P<b>{_NUM})|lados\s+paralelos\D{{0,12}}?(?P<a2>{_NUM})\D{{1,12}}?(?P<b2>{_NUM})", work)
        if not m or h is None or len(vals) != 3:
            return None
        a, b = _fr(m.group("a") or m.group("a2")), _fr(m.group("b") or m.group("b2"))
        res.append((a + b) * h / 2); labs.append("area"); steps.append(f"({_n(a)} + {_n(b)}) × {_n(h)} ÷ 2 = {_n((a + b) * h / 2)}")
    u_area = f"{unit}^2" if unit else ""
    if len(res) == 1:
        return _mk("area" if labs[0] == "area" else "perimeter", res, steps, unit=u_area if labs[0] == "area" else unit)
    return _mk("area_perimeter", res, steps, labels=labs)


# ---- mean, median, mode, range -------------------------------------------------------------------------------------------
_LIST = rf"{_SNUM}(?:\s*(?:,|;|,?\s+and|,?\s+y|&)\s*{_SNUM})+"
_STATW = {"mean": "mean", "average": "mean", "avg": "mean", "media": "mean", "promedio": "mean", "median": "median",
          "mediana": "median", "mode": "mode", "moda": "mode", "range": "range", "rango": "range"}


def _stats_value(stat: str, xs: list[Fraction]):
    xs2 = sorted(xs)
    n = len(xs2)
    if stat == "mean":
        return sum(xs2) / n
    if stat == "median":
        return xs2[n // 2] if n % 2 else (xs2[n // 2 - 1] + xs2[n // 2]) / 2
    if stat == "range":
        return xs2[-1] - xs2[0]
    counts: dict[Fraction, int] = {}
    for x in xs2:
        counts[x] = counts.get(x, 0) + 1
    top = max(counts.values())
    winners = [k for k, c in counts.items() if c == top]
    return winners[0] if top > 1 and len(winners) == 1 else None


def _stats(s, es, amb):
    if amb:
        return None
    words = r"(?:mean|average|avg|median|mode|range|media|promedio|mediana|moda|rango)"
    nouns = r"(?:the\s+)?(?:(?:numbers?|data|values?|set|list|scores?|marks?|ages?|heights?|weights?|n[uú]meros|datos|valores|puntajes|notas|edades)\s*(?:set\s+|list\s+)?(?:of\s+|:\s*|de\s+)?)?"
    m = re.fullmatch(rf"(?:{_ASK})?(?:the\s+|el\s+|la\s+)?(?P<st>{words})\s+(?:of|de|del)\s+{nouns}\s*(?P<l>{_LIST})", s)
    if not m:
        m = re.fullmatch(rf"(?:the\s+|los\s+|las\s+)?(?:[a-z\u00e1\u00e9\u00ed\u00f3\u00fa\u00f1]+\s+){{0,2}}(?:are|were|:|son|fueron)\s+(?P<l>{_LIST})\s*[.;]?\s*"
                         rf"(?:{_ASK})?(?:the\s+|el\s+|la\s+)?(?P<st>{words})", s)
    if not m:
        return None
    stat = _STATW[m.group("st")]
    xs = [_fr(x) for x in re.findall(_SNUM, m.group("l"))]
    if not 2 <= len(xs) <= 40:
        return None
    v = _stats_value(stat, xs)
    if v is None:
        return None
    steps = {"mean": [f"({' + '.join(_n(x) for x in xs)}) ÷ {len(xs)} = {_n(v)}"],
             "median": [f"sorted: {', '.join(_n(x) for x in sorted(xs))}", f"median = {_n(v)}"],
             "mode": [f"most frequent: {_n(v)}"], "range": [f"{_n(max(xs))} - {_n(min(xs))} = {_n(v)}"]}[stat]
    return _mk(stat, [v], steps)


_ORD = {"second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
        "segundo": 2, "tercer": 3, "tercero": 3, "cuarto": 4, "quinto": 5, "sexto": 6}


def _mean_needed(s, es, amb):
    if amb or not re.search(r"\b(?:average|mean|promedio|media)\b", s) or \
       not re.search(r"\b(?:need|needs|needed|require[sd]?|must|should|necesit\w*)\b", s):
        return None
    if re.search(r"\b(?:weight\w*|median|mode|drop\w*|lowest|highest|best|worst|out\s+of|percent\w*|%|pesad\w*|ponderad\w*|mediana)\b", s):
        return None
    t = re.search(rf"\b(?:average|mean|promedio|media)\s+(?:of|to\s+be|is|de|=)?\s*(?P<t>{_NUM})", s)
    if not t:
        return None
    rest = s[:t.start()] + " " + s[t.end():]
    ords = [m for m in re.finditer(rf"\b(?:test|exam|quiz|round|game|examen|prueba)\s+(?:number\s+|#\s*)?(?P<n1>\d+)\b|"
                                   rf"\b(?P<n2>\d+)(?:st|nd|rd|th)\s+(?:test|exam|quiz|round|game)|"
                                   rf"\b(?P<w>{'|'.join(_ORD)})\s+(?:test|exam|quiz|round|game|examen|prueba)", rest)]
    if len(ords) != 1:
        return None
    o = ords[0]
    count = int(o.group("n1") or o.group("n2") or _ORD[o.group("w")])
    rest = rest[:o.start()] + " " + rest[o.end():]
    scores = [_fr(x) for x in re.findall(_NUM, rest)]
    if len(scores) + 1 != count or len(scores) < 2:
        return None
    target = _fr(t.group("t"))
    need = target * count - sum(scores)
    if need < 0:
        return None
    return _mk("mean_needed", [need], [f"{_n(target)} × {count} = {_n(target * count)}", f"{_n(target * count)} - {_n(sum(scores))} = {_n(need)}"])


# ---- linear equations ----------------------------------------------------------------------------------------------------
_TERM = re.compile(rf"\s*(?P<sign>[+-])?\s*(?:(?P<c>{_NUM})\s*\*?\s*(?P<v>[a-z])?|(?P<v2>[a-z]))(?:\s*/\s*(?P<d>{_NUM}))?")


def _side(txt: str):
    """(coefficient of the unknown, constant, letter) or None."""
    pos, a, b, letters, first = 0, Fraction(0), Fraction(0), set(), True
    txt = txt.strip()
    if not txt:
        return None
    while pos < len(txt):
        m = _TERM.match(txt, pos)
        if not m or m.end() == pos:
            return None
        if m.group("sign") is None and not first:
            return None
        first = False
        sign = -1 if m.group("sign") == "-" else 1
        v = m.group("v") or m.group("v2")
        c = _fr(m.group("c")) if m.group("c") else Fraction(1)
        if m.group("d"):
            if _fr(m.group("d")) == 0:
                return None
            c = c / _fr(m.group("d"))
        if v:
            letters.add(v)
            a += sign * c
        else:
            b += sign * c
        pos = m.end()
    if len(letters) > 1:
        return None
    return a, b, (next(iter(letters)) if letters else None)


def _equation(s, es, amb):
    t = s
    for _ in range(3):
        t = re.sub(r"^(?:solve|solv|resuelve|resolver|find|halla|calcula|determine|despeja)(?:\s+(?:the\s+|la\s+)?(?:equation|ecuaci[oó]n))?"
                   r"(?:\s+for\s+(?P<l1>[a-z])|\s+para\s+(?P<l2>[a-z])|\s+(?:the\s+value\s+of|el\s+valor\s+de)\s+(?P<l3>[a-z])(?:\s+(?:in|en))?)?[:,\s]+", "", t, count=1) \
            if re.match(r"^(?:solve|solv|resuelve|resolver|find|halla|calcula|determine|despeja)\b", t) else t
        t = re.sub(r"^(?:(?:what|wat)(?:'s|\s+is)?|whats|cu[aá]nto\s+vale|cu[aá]l\s+es\s+el\s+valor\s+de)\s+(?:the\s+value\s+of\s+)?[a-z]\s+(?:if|when|si|cuando)\s+", "", t)
        t = re.sub(r"^(?:if|si)\s+", "", t)
    t = re.sub(r"[,;]?\s*(?:(?:what|wat)(?:'s|\s+is)?|whats|find|solve|halla|cu[aá]nto\s+vale|cu[aá]l\s+es)\s+(?:the\s+value\s+of\s+|el\s+valor\s+de\s+)?[a-z]$", "", t)
    t = re.sub(r"[,;]?\s*[a-z]\s*=\s*\??$", "", t).strip()
    if t.count("=") != 1 or not re.fullmatch(r"[0-9a-z+\-*/.\s=]+", t):
        return None
    left, right = (x.strip() for x in t.split("="))
    sl, sr = _side(left), _side(right)
    if not sl or not sr:
        return None
    (a1, b1, v1), (a2, b2, v2) = sl, sr
    letters = {v for v in (v1, v2) if v}
    if len(letters) != 1:
        return None
    var = next(iter(letters))
    if a1 == a2:
        return None
    if (left == var and re.fullmatch(_NUM, right)) or (right == var and re.fullmatch(_NUM, left)):
        return None                                        # "x = 5" has nothing to solve
    x = (b2 - b1) / (a1 - a2)
    steps = []
    if a2 != 0 or b1 != 0:
        steps.append(f"{_n(a1 - a2)}{var} = {_n(b2 - b1)}")
    steps.append(f"{var} = {_n(b2 - b1)} ÷ {_n(a1 - a2)} = {_n(x)}")
    return _mk("equation", [x], steps, shown=[f"{var} = {_show_fraction(x, True) if x.denominator != 1 else _n(x)}"])


# ---- the four operations in words ---------------------------------------------------------------------------------------
_OPERAND = rf"(?:\d+\s*/\s*\d+|{_NUM})"


def _val(tok: str) -> Fraction:
    return Fraction(re.sub(r"\s+", "", tok))


def _op_words(s, es, amb):
    pats = [
        (rf"(?:{_ASK})?subtract\s+(?P<a>{_OPERAND})\s+from\s+(?P<b>{_OPERAND})", "sub_ba"),
        (rf"(?:{_ASK})?take\s+(?P<a>{_OPERAND})\s+away\s+from\s+(?P<b>{_OPERAND})", "sub_ba"),
        (rf"(?:{_ASK})?resta\s+(?P<a>{_OPERAND})\s+de\s+(?P<b>{_OPERAND})", "sub_ba"),
        (rf"(?:{_ASK})?add\s+(?P<a>{_OPERAND})\s+(?:and|to)\s+(?P<b>{_OPERAND})", "add"),
        (rf"(?:{_ASK})?suma\s+(?P<a>{_OPERAND})\s+(?:y|con|m[aá]s)\s+(?P<b>{_OPERAND})", "add"),
        (rf"(?:{_ASK})?(?:multiply|multiplica)\s+(?P<a>{_OPERAND})\s+(?:by|and|por|y)\s+(?P<b>{_OPERAND})", "mul"),
        (rf"(?:{_ASK})?(?:divide|divide)\s+(?P<a>{_OPERAND})\s+(?:by|entre|por)\s+(?P<b>{_OPERAND})", "div"),
    ]
    for pat, op in pats:
        m = re.fullmatch(pat, s)
        if not m:
            continue
        try:
            a, b = _val(m.group("a")), _val(m.group("b"))
        except ZeroDivisionError:
            return None
        if op == "sub_ba":
            v, sym = b - a, "-"
        elif op == "add":
            v, sym = a + b, "+"
        elif op == "mul":
            v, sym = a * b, "×"
        else:
            if b == 0:
                return None
            v, sym = a / b, "÷"
        frac = "/" in s
        return _mk("operation", [v], [f"{m.group('a') if op != 'sub_ba' else m.group('b')} {sym} "
                                       f"{m.group('b') if op != 'sub_ba' else m.group('a')} = {_show_fraction(v, frac)}"], fraction=frac)
    return None


_SOLVERS = (_percent_of, _fraction_of, _what_percent, _whole_from_percent, _percent_change, _ratio_simplify, _ratio_divide,
            _proportion_eq, _speed, _unit_price, _shape, _stats, _mean_needed, _equation, _op_words, _percent_chain)


def _plain(text: str):
    """The value of a plain sum the arithmetic gate would answer (47 + 38, 1000 minus 467, 3/4 + 1/4)."""
    reply = _plain_sum_reply(text)
    if not reply:
        return None
    first = reply.split("\n", 1)[0]
    if " = " not in first:
        return None
    rhs = first.rsplit(" = ", 1)[1].strip()
    try:
        v = Fraction(rhs)
    except (ValueError, ZeroDivisionError):
        return None
    return _mk("plain", [v], [first], fraction="/" in first)


def compute(text: str | None, language: str | None = None) -> Computed | None:
    """The answer to a school question that is clearly one of the forms above, worked out exactly; None when it is not.
    Never raises. If two forms read the same question and disagree, it is not clear, and the answer is None."""
    try:
        prepped = _prep(cast(str, text))
        if prepped is None:
            return None
        s, es, amb = prepped
        found = []
        for fn in _SOLVERS:
            r = fn(s, es, amb)
            if r is not None:
                found.append(r)
        if not found:
            r = _plain(cast(str, text))
            return r
        if any(f.values != found[0].values for f in found[1:]):
            return None
        return found[0]
    except Exception:  # noqa: BLE001  (a parsing quirk must never cost a child their answer)
        return None


# ---- check a draft reply ----------------------------------------------------------------------------------------------------
_UNI_FR = {"½": "1/2", "⅓": "1/3", "⅔": "2/3", "¼": "1/4", "¾": "3/4", "⅕": "1/5", "⅖": "2/5", "⅗": "3/5", "⅘": "4/5",
           "⅙": "1/6", "⅛": "1/8", "⅜": "3/8", "⅝": "5/8", "⅞": "7/8"}
_EN_UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
             "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
             "seventeen": 17, "eighteen": 18, "nineteen": 19}
_EN_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_ES_UNITS = {"cero": 0, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
             "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
             "dieciséis": 16, "dieciseis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19, "veinte": 20,
             "veintiuno": 21, "veintiún": 21, "veintidós": 22, "veintidos": 22, "veintitrés": 23, "veintitres": 23,
             "veinticuatro": 24, "veinticinco": 25, "veintiséis": 26, "veintiseis": 26, "veintisiete": 27,
             "veintiocho": 28, "veintinueve": 29}
_ES_TENS = {"treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90}


def _word_numbers(text: str) -> list[Fraction]:
    """Number words (English and Spanish, 0 to 100), each counted once: "twenty-four" is 24, not 20 and 4."""
    return [v for _, _, v in _word_number_spans(text)]


def _word_number_spans(text: str):
    low = text.lower()
    out: list[tuple[int, int, Fraction]] = []
    pat = re.compile(
        r"\b(?:(?P<et>twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[\s-]+(?P<eu>one|two|three|four|five|six|seven|eight|nine))?"
        r"|(?P<st>treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa)(?:\s+y\s+(?P<su>uno|un|dos|tres|cuatro|cinco|seis|siete|ocho|nueve))?"
        r"|(?P<w>[a-z\u00e9\u00e1\u00ed\u00f3\u00fa]+))\b")
    for m in pat.finditer(low):
        if m.group("et"):
            out.append((m.start(), m.end(), Fraction(_EN_TENS[m.group("et")] + (_EN_UNITS[m.group("eu")] if m.group("eu") else 0))))
        elif m.group("st"):
            out.append((m.start(), m.end(), Fraction(_ES_TENS[m.group("st")] + (_ES_UNITS[m.group("su")] if m.group("su") else 0))))
        else:
            w = m.group("w")
            if w in _EN_UNITS:
                out.append((m.start(), m.end(), Fraction(_EN_UNITS[w])))
            elif w in _ES_UNITS and w not in ("un", "una"):
                out.append((m.start(), m.end(), Fraction(_ES_UNITS[w])))
            elif w in ("hundred", "cien", "ciento"):
                out.append((m.start(), m.end(), Fraction(100)))
    return out


def _reply_numbers(reply: str):
    """Every number a reply writes: (value, decimal places written or None). Ambiguous commas and points are read both ways."""
    t = reply.replace("−", "-").replace("\u2009", " ").replace("\u00a0", " ")
    for k, v in _UNI_FR.items():
        t = t.replace(k, f" {v} ")
    out: list[tuple[Fraction, int | None]] = []
    t = re.sub(r"\\frac\{(\d+)\}\{(\d+)\}", r" \1/\2 ", t)
    for m in re.finditer(r"(?<![\w.)\]])-(\d+(?:\.\d+)?(?:\s*/\s*\d+)?)(?!\d)", t):     # a minus sign, not a subtraction
        try:
            out.append((-Fraction(re.sub(r"\s+", "", m.group(1))), None))
        except ZeroDivisionError:
            pass
    t = re.sub(r"(?<![\w.)\]])-(\d+(?:\.\d+)?(?:\s*/\s*\d+)?)(?!\d)", lambda m: " " * len(m.group(0)), t)
    t = re.sub(r"\\(?:times|cdot)", " × ", t)
    for m in re.finditer(r"(\d+)\s+(\d+)\s*/\s*(\d+)", t):                    # a mixed number: 3 1/2
        if int(m.group(3)):
            out.append((int(m.group(1)) + Fraction(int(m.group(2)), int(m.group(3))), None))
    for m in re.finditer(r"(?<![\d.,/])(\d+)\s*/\s*(\d+)(?![\d/])", t):
        if int(m.group(2)):
            out.append((Fraction(int(m.group(1)), int(m.group(2))), None))
    for m in re.finditer(r"(?<![\w.,])(\d{1,3}(?:,\d{3})+)(?![\d,])", t):      # 9,680
        out.append((Fraction(m.group(1).replace(",", "")), 0))
    for m in re.finditer(r"(?<![\w.])(\d+),(\d{1,2})(?!\d)", t):                # 2,5 (a decimal comma)
        out.append((Fraction(f"{m.group(1)}.{m.group(2)}"), len(m.group(2))))
    for m in re.finditer(r"(?<![\w.])(\d+)\.(\d{3})(?!\d)", t):                 # 1.500 read as a thousand and a half
        out.append((Fraction(m.group(1) + m.group(2)), 0))
    for m in re.finditer(r"\d+(?:\.\d+)?", t):
        txt = m.group(0)
        out.append((Fraction(txt), len(txt.split(".")[1]) if "." in txt else None))
    for wn in _word_numbers(t):
        out.append((wn, None))
    return out


def _decimals_of(v: Fraction) -> int | None:
    d = v.denominator
    for p in range(0, 10):
        if (10 ** p) % d == 0:
            return p
    return None


_ROUNDING = re.compile(r"≈|~|\babout\b|\bapprox|\baprox|\bround|\baproximad|\bcerca\s+de\b|\baround\b", _I)


def _present(v: Fraction, nums, loose: bool = False) -> bool:
    own = _decimals_of(v)
    for s, places in nums:
        if s == v:
            return True
        if loose and places is None and s.denominator == 1 and v.denominator != 1 and abs(s - v) <= Fraction(1, 2):
            return True                                   # "about 7" for 20/3
        if places is not None and (own is None or own > places) and abs(s - v) <= Fraction(5, 10 ** (places + 1)):
            return True
        if places is not None and places == 0 and own is not None and own > 0 and abs(s - v) < Fraction(1, 2):
            return True
    return False


_CLAIM = re.compile(
    r"(?:=|\u2248|\bis\b|\bare\b|\bequals?\b|\bes\b|\bson\b|\bigual\s+a\b|\banswer\b|\brespuesta\b|\bresult\w*\b|\btotal\b|\bgives?\b|"
    r"\bmakes?\b|\bcosts?\b|\bcuest(?:a|an)\b|\bweighs?\b|\bpes(?:a|an)\b|\bwe\s+get\b|\bobtenemos\b|\bqueda\b|\bgets?\b|\bsimplif\w+\b|\bhence\b|\btherefore\b|\bso\b|\bentonces\b|"
    r"\bpor\s+lo\s+tanto\b|\b[a-z]\s*=)"
    r"[^\d\n]{0,40}?(?P<n>\d+\s+\d+\s*/\s*\d+|\d+\s*/\s*\d+|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)", _I)


def _claims(reply: str) -> list[str]:
    t = re.sub(r"\\frac\{(\d+)\}\{(\d+)\}", r"\1/\2", reply.replace("−", "-"))
    out = []
    for m in _CLAIM.finditer(t):
        out.append(re.sub(r"\s+", " ", m.group("n")).strip())
    return out


def _claim_value(c: str):
    try:
        c2 = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", c).replace(",", ".")
        if " " in c2 and "/" in c2:
            w, f = c2.split(" ", 1)
            return Fraction(int(w)) + Fraction(f.replace(" ", ""))
        return Fraction(c2.replace(" ", ""))
    except (ValueError, ZeroDivisionError):
        return None


_NUMTOK = r"\d+\s+\d+\s*/\s*\d+|\d+\s*/\s*\d+|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?"
_FINAL_COMMON = r"final\s+answer|the\s+answer|answer|result|respuesta(?:\s+final)?|resultado"
_FINAL_NOUNS = {
    "median": r"median|mediana", "mean": r"mean|average|media|promedio", "mode": r"mode|moda", "range": r"range|rango",
    "area": r"area|área", "perimeter": r"perimeter|perímetro|circumference|circunferencia",
    "speed": r"speed|velocity|velocidad(?:\s+media)?|rapidez", "percent_chain": r"final\s+price|new\s+price|total|precio\s+final",
    "mean_needed": r"score|needs?",
}
_CONNECT = r"\s*(?:is|are|es|equals?|will\s+be|would\s+be|comes?\s+to|=|:)\s*(?:about|approximately|around|aprox\.?|aproximadamente|=|\$)*\s*"


def _final_statement(comp: Computed, reply: str):
    """The number in the reply's LAST explicit final statement ("the answer is X", "the median is X"), or None. Only a number
    that stands alone counts: "Area = 12 × 8 = 96" is working, not a final statement, and is skipped."""
    nouns = _FINAL_COMMON + (("|" + _FINAL_NOUNS[comp.kind]) if comp.kind in _FINAL_NOUNS else "")
    t = re.sub(r"\\frac\{(\d+)\}\{(\d+)\}", r"\1/\2", reply.replace("−", "-"))
    last = None
    for m in re.finditer(rf"\b(?:{nouns})\b{_CONNECT}(?P<n>{_NUMTOK})(?!\s*[×x*+\-÷/^])(?![\d])", t, _I):
        last = m.group("n")
    return last


_SINGLE = re.compile(r"-?(?:\d+\s+\d+\s*/\s*\d+|\d+\s*/\s*\d+|\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)")
_UNIT_EXP = re.compile(r"(?<=[a-z])\^?[23](?![\d])|\^\s*-?\d+|[²³]", _I)


_WORD_REPLY = re.compile(
    r"(?:(?:it\s+is|it's|that\s+is|that's|the\s+answer\s+is|the\s+result\s+is|answer|result|respuesta|resultado|es|son|"
    r"x\s*=|=)\s*[:=]?\s*)?(?:about|approximately|aproximadamente|aprox\.?|around)?\s*[.!?]*")


def _single_number(reply: str):
    """When a short reply (15 words or fewer) contains exactly one number, that number and its readings: a bare "24", "Answer: 24",
    "It is 24.", "Es 35.", "24 cm²", "x = -5". None when there are none or several."""
    t = reply.strip()
    if len(t.split()) > 15:
        return None
    t = re.sub(r"\\frac\{(\d+)\}\{(\d+)\}", r"\1/\2", t.replace("−", "-"))
    for k, v in _UNI_FR.items():
        t = t.replace(k, v)
    t = _UNIT_EXP.sub(" ", t)
    digit_tokens = _SINGLE.findall(t)
    spans = _word_number_spans(t)
    if len(digit_tokens) + len(spans) != 1:
        return None
    if spans:                                              # a number WORD is idiomatic ("per hundred"): it must be the whole reply
        a, b, _ = spans[0]
        rest = (t.lower()[:a] + " " + t.lower()[b:]).strip()
        if not _WORD_REPLY.fullmatch(rest):
            return None
    return _reply_numbers(t)


def check_reply(question: str | None, reply: str | None, language: str | None = None) -> Mismatch | None:
    """A Mismatch when `question` is one the code computes, the reply states numbers, and the computed answer is nowhere in
    them (rounding, thousands commas, decimal commas, fractions, number words and 25% for 0.25 all count as present).
    None in every other case: not a computed question, a reply with no numbers, or a reply that contains the answer.
    A reply that states the right answer and then another number is not touched: only a missing answer is reported."""
    try:
        if not isinstance(reply, str) or not reply.strip():
            return None
        comp = compute(question, language)
        if comp is None:
            return None
        es = bool(_SPANISH_MARK.search((question or "").lower()))
        loose = bool(_ROUNDING.search(reply))
        if comp.ordered is None and len(comp.values) == 1 and not comp.labels:
            lone = _single_number(reply)                      # a short reply that is nothing but the answer
            if lone:
                if _present(comp.values[0], lone, loose) or any(_present(a, lone, loose) for a in comp.also):
                    return None
                return _report(comp, (_lone_text(reply),), es)
        claims = _claims(reply)
        if not claims:
            return None
        nums = _reply_numbers(reply)
        if comp.ordered is not None:
            pat = r"\s*(?::|/|\bto\b|\ba\b)\s*".join(re.escape(x) for x in comp.ordered.split(":"))
            low = reply.lower()
            if re.search(rf"(?<!\d){pat}(?!\d|\.\d)", low):
                return None
            written = re.findall(r"\d+\s*(?::|\bto\b|\ba\b)\s*\d+", low)
            if not written:
                return None                                      # the reply writes no ratio at all: nothing to contradict
            return _report(comp, tuple(re.sub(r"\s+", "", w) for w in written), es)
        missing = []
        for i, v in enumerate(comp.values):
            ok = _present(v, nums, loose) or any(_present(a, nums, loose) for a in comp.also if len(comp.values) == 1)
            if not ok:
                missing.append(i)
        if not missing:
            if len(comp.values) == 1 and not comp.labels:
                final = _final_statement(comp, reply)
                if final is not None:
                    fn = _reply_numbers(final)
                    if fn and not (_present(comp.values[0], fn) or any(_present(a, fn) for a in comp.also)):
                        return _report(comp, (re.sub(r"\s+", " ", final),), es)
            return None
        if comp.labels:
            bad = []
            for i in missing:
                lab = comp.labels[i]
                lm = re.search(rf"\b{lab}\b[^\d\n]{{0,40}}?(?:=|:|\bis\b|\bes\b)?\s*(?P<n>\d+(?:[.,]\d+)?(?:\s*/\s*\d+)?)", reply.lower().replace("circumference", "perimeter") if lab == "perimeter" else reply.lower())
                if lm:
                    bad.append(lm.group("n"))
            if not bad:
                return None
            return _report(comp, tuple(bad), es)
        return _report(comp, claims, es)
    except Exception:  # noqa: BLE001
        return None


def _lone_text(reply: str) -> str:
    m = _SINGLE.search(reply.replace("−", "-"))
    return re.sub(r"\s+", " ", m.group(0)).strip() if m else reply.strip()[:40]


def _report(comp: Computed, claims, es: bool) -> Mismatch:
    stated = tuple(claims[-3:])
    if es:
        msg = f"La respuesta calculada es {comp.answer}, pero la respuesta dice {', '.join(stated)}."
    else:
        msg = f"The computed answer is {comp.answer}, but the reply states {', '.join(stated)}."
    return Mismatch(comp, stated, msg)


# =====================================================================================================================
# ACC-3: the computed answer as a reply for the chat route, before any model call (wired in app/main.py,
# _chat_early_verdict, after the plain-sum and special-angle gates and after every crisis check). The reply is the answer
# and the working, in the student's language, with the same "Computed exactly" badge as the other computed gates.
# Fail-safe: any refusal or error returns None and the tutor answers as before. Switch off with OKAE_COMPUTED_ANSWER_GATE=0.
# =====================================================================================================================
from app.services.arith_gate import _is_spanish_profile

_ES_STEP = ((re.compile(r"\bgcd\("), "mcd("), (re.compile(r"\bparts\b"), "partes"),
            (re.compile(r"^cross-multiply:"), "multiplica en cruz:"), (re.compile(r"^sorted:"), "ordenados:"),
            (re.compile(r"^median ="), "mediana ="), (re.compile(r"^most frequent:"), "el más frecuente:"))
_LABELS = {"area": ("Area", "Área"), "perimeter": ("Perimeter", "Perímetro"),
           "circumference": ("Circumference", "Circunferencia")}


# ---- ACC-3 round 2 (referee L): role accounting. The gate answers only when the question is ONE full template and every
# number in it has a role in the working. A question that GIVES an area or perimeter, asks for a side, names a second
# shape, a hole, a rate given, or adds a clause that changes the question is refused here and the tutor answers.
_MEASURE_W = r"(?:area|perimeter|circumference|volume|diagonal|hypotenuse|área|perímetro|perimetro|circunferencia|volumen|hipotenusa)"
_DIM_W = (r"(?:sides?|length|width|breadth|height|base|radius|diameter|lado|lados|largo|ancho|altura|alto|radio|"
          r"diámetro|diametro)")
_CUE = (r"\b(?:what|wat|whats|find|calculate|compute|work\s+out|how|give|tell|determine|cuál|cual|cuánto|cuanto|"
        r"cuánta|cuanta|qué|halla|calcula|encuentra|determina|dime)\b")
_GIVEN_MEASURE = re.compile(
    rf"\b{_MEASURE_W}(?:\s+(?:of|is|was|equals?|measures?|de|es|mide|igual|a|an|un|una|its|su|the|el|la|total|to|that|que))*"
    rf"\s*[:=]?\s*-?\d")
_SQUARE_UNIT = re.compile(r"\d\s*(?:[a-z]+\s*)?(?:²|\^\s*2|\bsquared\b|\bsq\b)|\bsquare\s+(?:cm|m|mm|km|units?|met|cent|in|f)|"
                          r"\b(?:cm|mm|m|km|in|ft)2\b|\b(?:cm|mm|m|km|metros?|cent\w+|mil\w+|kil\w+|unidades)\s+cuadrad[oa]s?\b")
_ASKS_DIM = re.compile(rf"(?:{_CUE}(?:\s+(?:is|are|was|es|son|mide|miden|the|its|el|la|su|of|de|one|each|a|an|un|una|"
                       rf"length\s+of|long))*\s+{_DIM_W}\b|\bhow\s+(?:long|wide|tall|high|far)\b|\bfind\s+{_DIM_W}\b)")
_SHAPE_REFUSE = re.compile(r"\b(?:volume|diagonal|hypotenuse|cube|cuboid|prism|cylinder|sphere|cone|pyramid|diameter|"
                           r"two|both|total|inside|border|path|frame|half|hole|removed|cut|composite|minus|left|remaining|shaded|"
                           r"volumen|cubo|prisma|cilindro|esfera|cono|pirámide|diámetro|diametro|dos|ambos|mitad|agujero|"
                           r"quita\w*|sombreada|restante)\b")
_CHANGE = re.compile(r"\b(?:then|after|afterwards|plus|minus|twice|double|doubled|triple|half|again|older|younger|"
                     r"remaining|left|removed|hole|composite|except|without|discount\w*|tax|change|added|add|adds|top|largest|"
                     r"larger|smaller|smallest|bigger|biggest|luego|después|despues|más|mas|menos|doble|mitad|quedan?|"
                     r"restante|agujero|quita\w*|añad\w*|anad\w*|suma|descuento|impuesto)\b")
_CHANGE_OK = {"percent_chain": None, "operation": {"plus", "minus", "más", "mas", "menos", "add", "added", "suma", "twice",
                                                    "double", "triple", "half", "mitad", "doble"},
              "plain": {"plus", "minus", "más", "mas", "menos", "add", "suma"}, "fraction_of": {"half", "mitad"}}
_RATE_GIVEN = re.compile(r"\d\s*(?:km/h|kph|kmph|mph|m/s|mi/h|km\s+(?:per|an|a|por)\s+h|miles?\s+per|met(?:er|re)s?\s+per|"
                         r"metros?\s+por|kilómetros?\s+por)\b")
_ASKS_OTHER_THAN_SPEED = re.compile(r"\b(?:how\s+far|how\s+long|distance|time|distancia|tiempo|tarda\w*|qué\s+distancia)\b")
_STATS_KINDS = {"mean", "median", "mode", "range"}
_EQUATION_KINDS = {"equation", "proportion"}
_ROLE_NUM = re.compile(r"\d+(?:\.\d+)?")
_LIST_SPAN = re.compile(r"-?\d+(?:\.\d+)?(?:\s*(?:,|;|\band\b|\by\b)\s*-?\d+(?:\.\d+)?)+")
_EQ_SPAN = re.compile(r"(?:[-+*/()\d.\s]|(?<![a-z])[a-z](?![a-z]))+=(?:[-+*/()\d.\s]|(?<![a-z])[a-z](?![a-z]))+")


def _measure_set(text: str) -> set[str]:
    out = set()
    for w in re.findall(rf"\b{_MEASURE_W}\b", text):
        out.add("area" if w in ("area", "área") else "perimeter" if w in (
            "perimeter", "perímetro", "perimetro", "circumference", "circunferencia") else w)
    return out


def _roles_ok(text: str | None, comp: Computed) -> bool:
    """True only when every number in `text` has a role in `comp`'s working and the asked measure is the computed one."""
    prepped = _prep(cast(str, text))
    if prepped is None:
        return False
    s = prepped[0]
    kind = comp.kind
    # (3) a clause that changes the question
    allowed = _CHANGE_OK.get(kind, set())
    if allowed is not None:
        for m in _CHANGE.finditer(s):
            if m.group(0) not in allowed:
                return False
    if re.search(r"\b(?:if|when|si|cuando)\b", s) and kind not in ("unit_rate", "equation", "proportion"):
        return False
    # (1) and (2) shapes: the given numbers are dimensions only, and the asked measure is the computed one
    if kind in ("area", "perimeter", "area_perimeter"):
        if _GIVEN_MEASURE.search(s) or _SQUARE_UNIT.search(s) or _ASKS_DIM.search(s) or _SHAPE_REFUSE.search(s):
            return False
        clauses = [c for c in re.split(r"[.?;!:]\s+|\?\s*", s) if c.strip()]
        asked = [c for c in clauses if re.search(_CUE, c)] or clauses
        given = [c for c in clauses if c not in asked]
        if any(_measure_set(c) for c in given):
            return False
        want = set()
        for c in asked:
            want |= _measure_set(c)
        got = {"area" if lab == "area" else "perimeter" for lab in comp.labels} if comp.labels else \
              {"area" if kind == "area" else "perimeter"}
        if want != got:
            return False
    if kind == "speed" and (_RATE_GIVEN.search(s) or _ASKS_OTHER_THAN_SPEED.search(s)):
        return False
    # every number has a role
    t = re.sub(r"(?<=[a-z])\s*(?:\^\s*[23]|[²³])", " ", s)
    t = re.sub(r"\b(?:cm|mm|m|km|in|ft)[23]\b", " ", t)
    if kind in _EQUATION_KINDS:
        if t.count("=") != 1:
            return False
        eq = _EQ_SPAN.search(t)
        if not eq or _ROLE_NUM.search(t[:eq.start()] + " " + t[eq.end():]):
            return False
        if len(set(re.findall(r"(?<![a-z])[a-z](?![a-z])", eq.group(0)))) != 1:
            return False
        return True
    if kind in _STATS_KINDS:
        spans = list(_LIST_SPAN.finditer(t))
        if len(spans) != 1:
            return False
        t = t[:spans[0].start()] + " " + t[spans[0].end():]
        return not _ROLE_NUM.search(t)
    if kind == "mean_needed":
        spans = sorted(_LIST_SPAN.finditer(t), key=lambda m: len(m.group(0)))
        if spans:
            t = t[:spans[-1].start()] + " " + t[spans[-1].end():]
    operands = set()
    for st in comp.steps:
        lhs = st.rsplit("=", 1)[0] if "=" in st else st
        for tok in re.findall(r"\d+(?:\.\d+)?(?:/\d+)?", lhs):      # compared as Fractions: 2.5 in the question is 5/2 here
            operands.add(Fraction(tok))
            operands |= {Fraction(x) for x in _ROLE_NUM.findall(tok)}
    return all(Fraction(x) in operands for x in _ROLE_NUM.findall(t))


# ---- ACC-3 round 3 (PM1 stopping rule): the WHOLE question must match ONE template of a kept family, with plain digits only.
# Kept: percent of, what percent, ratio (simplify, share), mean, median, mode, linear equations, and the price of ONE item.
# Gone from the gate (compute() still reads them for check_reply): area, perimeter, speed and every rate, scaled unit price,
# fractions of a quantity, percent change and chains, range, mean needed, word operations. Any magnitude word or suffix and
# any number word refuses.
_GATE_KINDS = {"percent_of", "what_percent", "ratio", "ratio_divide", "mean", "median", "mode", "equation", "unit_rate"}
_T_N = r"\d+(?:\.\d+)?"
_T_SN = r"-?\d+(?:\.\d+)?"
_T_ASK = (r"(?:(?:what|whats|what's)(?:\s+is)?\s+|calculate\s+|compute\s+|find\s+|work\s+out\s+|cuál\s+es\s+|cual\s+es\s+|"
          r"cuánto\s+es\s+|cuanto\s+es\s+|calcula\s+|halla\s+|encuentra\s+)?")
_T_PCT = r"(?:\s*%|\s+percent|\s+per\s?cent|\s+por\s?ciento)"
_T_LIST = rf"{_T_SN}(?:\s*[,;]\s*{_T_SN})*(?:\s*[,;]?\s*(?:and|y)\s+{_T_SN})?"
_T_STAT = {"mean": "mean|average|media|promedio", "median": "median|mediana", "mode": "mode|moda"}
_TEMPLATES = {
    "percent_of": [rf"{_T_ASK}(?:the\s+|el\s+)?{_T_N}{_T_PCT}\s+(?:of|de|del)\s+{_T_N}"],
    "what_percent": [rf"(?:what|qué|que)\s+(?:percent|percentage|porcentaje)\s+(?:is\s+{_T_N}\s+of\s+{_T_N}|of\s+{_T_N}\s+is\s+{_T_N}|"
                     rf"es\s+{_T_N}\s+de\s+{_T_N}|de\s+{_T_N}\s+es\s+{_T_N})",
                     rf"{_T_N}\s+(?:is|es)\s+(?:what|qué|que)\s+(?:percent|percentage|porcentaje)\s+(?:of|de)\s+{_T_N}"],
    "ratio": [rf"(?:simplify|simplifica|reduce|reduzca)\s+(?:the\s+|la\s+)?(?:ratio\s+|razón\s+|razon\s+)?{_T_N}(?:\s*:\s*{_T_N})+",
              rf"{_T_ASK}(?:the\s+)?ratio\s+(?:of\s+)?{_T_N}\s+to\s+{_T_N}\s+in\s+(?:its\s+)?simplest\s+form"],
    "ratio_divide": [rf"(?:share|divide|split|reparte|distribuye)\s+{_T_N}\s+(?:in|into|en)\s+(?:the\s+|la\s+)?"
                     rf"(?:ratio|razón|razon|proporción|proporcion)\s+{_T_N}(?:\s*:\s*{_T_N})+"],
    "equation": [r"(?:(?:solve|resuelve)(?:\s+for\s+(?P<v1>[a-z])|\s+para\s+(?P<v2>[a-z]))?\s*:?\s*|"
                 r"(?:what\s+is|find|halla|cuánto\s+vale|cuanto\s+vale)\s+(?P<v3>[a-z])\s+(?:if|si)\s+)?"
                 r"(?P<eq>[-+*/()\d.\sa-z]+=[-+*/()\d.\sa-z]+)"],
    "unit_rate": [rf"(?:if\s+)?{_T_N}\s+(?P<it>[a-z]+)\s+(?:cost|costs)\s+{_T_N}(?:\s+(?:dollars?|pesos?|euros?|rupees?))?\s*[.,]?\s*"
                  rf"(?:what\s+is\s+the\s+(?:price|cost)\s+of\s+(?:one|1|a|an|each)\s+(?P<it2>[a-z]+)|"
                  rf"how\s+much\s+(?:does|is)\s+(?:one|1|a|an|each)\s+(?P<it3>[a-z]+)(?:\s+cost)?)"],
}
for _k, _w in _T_STAT.items():
    _TEMPLATES[_k] = [rf"{_T_ASK}(?:the\s+|el\s+|la\s+)?(?:{_w})\s+(?:of|de|del)\s+(?:the\s+numbers\s+|los\s+números\s+)?{_T_LIST}"]
_MAGNITUDE = re.compile(r"\b(?:thousands?|millions?|billions?|trillions?|lakhs?|crores?|hundreds?|dozens?|grosse?|score|mil|miles|"
                        r"millón|millon|millones|billones?|mille|centenas?|docenas?|k|m|bn)\b|\d\s*(?:k|m|bn)\b")


def _whole_template_ok(text: str | None, comp: Computed) -> bool:
    """True only when the whole question is one template of a kept family, with plain digits and no other words."""
    if comp.kind not in _GATE_KINDS:
        return False
    prepped = _prep(cast(str, text))
    if prepped is None:
        return False
    s = prepped[0]
    if _MAGNITUDE.search(s):
        return False
    for pat in _TEMPLATES.get(comp.kind, ()):
        m = re.fullmatch(pat, s)
        if not m:
            continue
        rest = s
        if comp.kind == "unit_rate":
            names = [x for x in (m.group("it"), m.group("it2"), m.group("it3")) if x]
            if len({_sing(x) for x in names}) != 1:
                return False
            rest = re.sub(r"\b(?:one|a|an|each)\s+[a-z]+\b", " ", s)       # the per-one ask is not a number word
        if [w for w in _word_number_spans(rest) if True]:
            return False
        if comp.kind == "equation":
            eq = m.group("eq")
            letters = re.findall(r"[a-z]+", eq)
            want = m.group("v1") or m.group("v2") or m.group("v3")
            if not letters or len(set(letters)) != 1 or len(letters[0]) != 1 or (want and want != letters[0]):
                return False
            if re.search(r"\d\s+[a-z]\s+\d|[a-z]\s+\d|[a-z]\s*\(", eq):      # "3 x 4" (times) or "x 4": not a clear equation
                return False
            if eq.count("=") != 1:
                return False
        return True
    return False


_CURRENCY_WORDS = {"dollar", "dollars", "peso", "pesos", "euro", "euros", "rupee", "rupees", "cent", "cents", "pound",
                   "pounds", "dólares", "dolares", "dólar", "dolar", "rupias", "centavos"}


def _answer_unit(text: str, comp: Computed) -> tuple[str, str]:
    """(prefix, suffix) for the answer of a unit-rate question: the currency or unit the question uses for the scaled amount."""
    if comp.kind != "unit_rate" or not comp.steps:
        return "", ""
    first = _ROLE_NUM.search(comp.steps[0])
    if not first:
        return "", ""
    p = re.escape(first.group(0))
    sym = re.search(rf"([$€£₹])\s*{p}(?!\d|\.\d)", text)
    if sym:
        return sym.group(1), ""
    word = re.search(rf"(?<![\d.]){p}\s+([a-záéíóúñ]+)", text.lower())
    if word and (word.group(1) in _CURRENCY_WORDS or word.group(1) in _MEASURE):
        return "", " " + word.group(1)
    return "", ""


def _linear_unit(text: str) -> str:
    units = {_UNIT_CANON.get(u, u) for u in re.findall(r"\d\s*(cm|mm|m|km|in|ft|metres?|meters?|metros?|centímetros?|centimetros?)\b",
                                                     text.lower())}
    return next(iter(units)) if len(units) == 1 else ""


def _answer_enabled() -> bool:
    # DEFAULT OFF (PM1 stopping rule, referee L round 2): the gate runs only when OKAE_COMPUTED_ANSWER_GATE is exactly "1".
    return os.environ.get("OKAE_COMPUTED_ANSWER_GATE", "0").strip() == "1"


def _unit_text(unit: str) -> str:
    return unit.replace("^2", "²").replace("^3", "³")


def answer_reply(text: str | None, student_language: str | None = None) -> str | None:
    """The reply for a question compute() reads with certainty: "Answer: ..." and the working, English or Spanish. None
    otherwise. Spanish when the message reads Spanish or the student's profile language is Spanish (as the plain-sum gate)."""
    comp = compute(text, student_language)
    if comp is None or not comp.shown or not _whole_template_ok(text, comp) or not _roles_ok(text, comp):
        return None
    es = bool(_SPANISH_MARK.search(cast(str, text).lower())) or _is_spanish_profile(student_language)
    if comp.labels:
        lu = _linear_unit(cast(str, text))
        head = "\n".join(f"{_LABELS.get(lab, (lab.title(), lab.title()))[1 if es else 0]}: {shown}"
                         + ((f" {lu}²" if lab == "area" else f" {lu}") if lu else "")
                         for lab, shown in zip(comp.labels, comp.shown))
    elif comp.ordered is not None:
        head = comp.ordered
    elif len(comp.shown) > 1:
        head = (" y " if es else " and ").join(comp.shown)
    else:
        unit = _unit_text(comp.unit)
        pre, suf = _answer_unit(cast(str, text), comp) if not unit else ("", "")
        head = pre + comp.shown[0] + (unit if unit == "%" else (f" {unit}" if unit else suf))
    head = f"{'Respuesta' if es else 'Answer'}:{chr(10) if comp.labels else ' '}{head}"
    steps = []
    for st in comp.steps:
        st = re.sub(r"^1([a-z]) = ", r"\1 = ", st)                    # "1x = 5" is written "x = 5"
        if re.fullmatch(r"[a-z] = (-?[\d./]+) ÷ 1 = \1", st):         # "x = 5 ÷ 1 = 5" adds nothing
            continue
        st = _unit_text(st)
        if es:
            for pat, rep in _ES_STEP:
                st = pat.sub(rep, st)
        if st not in steps and st not in comp.shown:                 # never repeat the answer line as a step
            steps.append(st)
    if not steps:
        return head
    title = "Paso a paso:" if es else "Step by step:"
    return head + "\n\n" + title + "\n" + "\n".join(f"{i}. {st}" for i, st in enumerate(steps, 1))


def answer_verdict(text: str | None, student_language: str | None = None):
    """A not-ok SafetyVerdict carrying the computed reply (action_taken "computed_answer_gate"), or None. Never raises."""
    if not _answer_enabled():
        return None
    try:
        reply = answer_reply(text, student_language)
    except Exception:  # noqa: BLE001  (a parsing quirk must never cost a child their answer: the tutor replies)
        return None
    if not reply:
        return None
    return SafetyVerdict(ok=False, reply=reply, event_type=None, severity="low", source="input",
                         trigger_text=None, action_taken="computed_answer_gate")
