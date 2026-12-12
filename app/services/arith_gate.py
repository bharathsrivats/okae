"""A plain sum typed into the chat is worked out by code, not by the model.

Seen on the development box (2026-11-11): "#fast What is 3/4 + 1/4? Answer with the number first." was answered with a
wrong method ("1 * 4 = 4") and never said 1. A 2B model slips on plain arithmetic and cannot be told not
to (see arith_check and the camera path), so a message that is ONLY a sum of plain numbers gets a worked
answer written here, before any model call. Every number in the reply is computed with exact fractions.

Narrow on purpose. Gated: an optional asking phrase ("what is", "calculate", "cuánto es"), then two to six
plain numbers or simple fractions joined by + - × ÷ (or plus, minus, times, divided by, más, menos, por,
entre), then at most a short polite tail ("please", "show your work"). Everything else goes to the tutor
as before: a how-to in words, letters, brackets, powers, percentages, mixed numbers, thousands separators,
a student's own "= answer", or any other content. Not a safety event: no safety row is written.

Switch off with OKAE_ARITH_GATE=0."""
from __future__ import annotations

import os
import re
from fractions import Fraction
from math import lcm

from app.services.safety import SafetyVerdict

_I = re.IGNORECASE
_MAX_CHARS = 160
_MAX_ATOMS = 6
_MAX_DIGITS = 15

_FAST = re.compile(r"#fast\b[ :]*", _I)
_ATOM = r"(?:[0-9]{1,12}/[0-9]{1,12}|[0-9]{1,12}(?:\.[0-9]{1,6})?)"
_OP_WORD_EN = r"plus|minus|times|multiplied\s+by|divided\s+by"
_OP_WORD_ES = r"m[aá]s|menos|multiplicado\s+por|dividido\s+(?:entre|por)|por|entre"
_OP = (r"(?:\s*[+×*·÷−-]\s*|\s+[xX]\s+|\s+/\s+|\s+(?:" + _OP_WORD_EN + "|" + _OP_WORD_ES + r")\s+)")
_EXPR = _ATOM + "(?:" + _OP + _ATOM + "){1," + str(_MAX_ATOMS - 1) + "}"

_PRE = r"(?:(?:and|so|ok|okay|hey|hi|hello|please|now|y|oye|hola)[,\s]+)*"
_ASK_EN = (r"what\s+about|how\s+about|what\s+is|what['’]?s|what\s+does|how\s+much\s+is|calculate|compute|solve|"
           r"work\s+out|evaluate|(?:can|could)\s+you\s+(?:please\s+)?(?:calculate|compute|solve|work\s+out|tell\s+me)|"
           r"tell\s+me")
_ASK_ES = (r"qu[eé]\s+tal|cu[aá]nto\s+(?:es|son|da)|cu[aá]l\s+es\s+el\s+resultado\s+de|qu[eé]\s+es|calcula|"
           r"calcular|resuelve|resolver")
_EQ = r"=|equals?(?:\s+to)?|is\s+equal\s+to|es\s+igual\s+a|igual\s+a"
_MESSAGE = re.compile(
    r"^[¿¡\s]*" + _PRE + r"(?P<lead>" + _ASK_EN + "|" + _ASK_ES + r")?[:,\s]*"
    r"(?P<expr>" + _EXPR + r")"
    r"\s*(?P<eq>" + _EQ + r")?\s*[?¿.!]*\s*"
    r"(?P<tail>(?:[a-záéíóúñü]+[,\s]*){0,8})[?.!\s]*$", _I)
_TOKEN = re.compile(r"(?P<atom>" + _ATOM + r")|(?P<op>[+×*·÷−/xX-]|" + _OP_WORD_EN + "|" + _OP_WORD_ES + ")", _I)

# Words allowed after the sum. Anything else ("why", "as a decimal", "my teacher says") is other content.
_TAIL_EN = {"answer", "with", "the", "number", "first", "please", "show", "your", "work", "working", "steps",
            "step", "by", "me", "thanks", "thank", "you", "just", "only", "give", "tell", "result", "explain", "it"}
_TAIL_ES = {"por", "favor", "gracias", "responde", "con", "el", "número", "numero", "primero", "muestra", "los",
            "pasos", "paso", "a", "solo", "dame", "resultado", "la", "respuesta", "explica", "explícame"}
_SPANISH_MARK = re.compile(r"[¿¡]|\b(?:cu[aá]nto|cu[aá]l|qu[eé]|calcula|calcular|resuelve|resolver|m[aá]s|menos|"
                           r"por|entre|dividido|multiplicado|igual)\b", _I)

_PLUS, _MINUS, _TIMES, _DIVIDE = "+", "-", "×", "÷"


class _DivideByZero(Exception):
    pass


def _enabled() -> bool:
    return os.environ.get("OKAE_ARITH_GATE", "1") != "0"


def _op_symbol(raw: str) -> str:
    w = re.sub(r"\s+", " ", raw.strip().lower())
    if w in ("+", "plus", "más", "mas"):
        return _PLUS
    if w in ("-", "−", "minus", "menos"):
        return _MINUS
    if w in ("×", "*", "·", "x", "times", "multiplied by", "por", "multiplicado por"):
        return _TIMES
    return _DIVIDE


def _atom_value(text: str) -> Fraction:
    if "/" in text:
        n, d = text.split("/")
        if int(d) == 0:
            raise _DivideByZero
        return Fraction(int(n), int(d))
    return Fraction(text)


def _decimal(v: Fraction) -> str | None:
    """`v` as an exact decimal with at most six places, or None when it does not terminate that soon."""
    for places in range(0, 7):
        if (10 ** places) % v.denominator == 0:
            scaled = abs(v.numerator) * (10 ** places) // v.denominator
            digits = str(scaled).rjust(places + 1, "0")
            whole, frac = (digits[:-places], digits[-places:]) if places else (digits, "")
            text = whole + ("." + frac if frac.strip("0") else "")
            if "." in text:
                text = text.rstrip("0")
            return ("-" if v < 0 else "") + text
    return None


def _show(v: Fraction, as_fraction: bool) -> str:
    if v.denominator == 1:
        return str(v.numerator)
    if not as_fraction:
        d = _decimal(v)
        if d is not None:
            return d
    return f"{v.numerator}/{v.denominator}"


def _too_big(*values: Fraction) -> bool:
    return any(len(str(abs(v.numerator))) > _MAX_DIGITS or len(str(v.denominator)) > _MAX_DIGITS for v in values)


# ---- wording ------------------------------------------------------------------------------------
_T = {
    "en": {
        "steps": "Step by step:",
        "same_add": "The denominators are the same ({d}), so add the numerators: {a} + {b} = {n}.",
        "same_sub": "The denominators are the same ({d}), so subtract the numerators: {a} - {b} = {n}.",
        "keep": "Keep the denominator: {f}.",
        "common": "Find a common denominator for {b} and {d}: {L}.",
        "rewrite": "Rewrite with that denominator: {parts}.",
        "add_num": "Add the numerators: {a} + {b} = {n}, which gives {f}.",
        "sub_num": "Subtract the numerators: {a} - {b} = {n}, which gives {f}.",
        "simplify": "Simplify: {f} is the same as {r}.",
        "mixed": "As a mixed number, {f} is {m}.",
        "recip": "Dividing by {b} is the same as multiplying by its reciprocal, {y}. So work out {x} × {y}.",
        "whole": "Write the whole number {w} as a fraction with denominator {L}: {w} = {f}.",
        "as_decimal": "As a decimal, {f} is {x}.",
        "mul_num": "Multiply the numerators: {a} × {b} = {n}.",
        "mul_den": "Multiply the denominators: {a} × {b} = {n}.",
        "gives": "That gives {f}.",
        "order": "Multiply and divide first, then add and subtract.",
        "check": "Check: {s}.",
        "check_rem": "Check: {b} × {q} = {p}, and {p} + {r} = {a}.",
        "about": "{f} is about {x}.",
        "zero": ("You can't divide by zero, so this has no answer. Division asks how many groups of a certain "
                 "size fit into a number, and no number of groups of size zero ever adds up to it. Check the "
                 "numbers and ask me again."),
        "and": " and ",
    },
    "es": {
        "steps": "Paso a paso:",
        "same_add": "Los denominadores son iguales ({d}), así que suma los numeradores: {a} + {b} = {n}.",
        "same_sub": "Los denominadores son iguales ({d}), así que resta los numeradores: {a} - {b} = {n}.",
        "keep": "Conserva el denominador: {f}.",
        "common": "Busca un denominador común para {b} y {d}: {L}.",
        "rewrite": "Escribe las fracciones con ese denominador: {parts}.",
        "add_num": "Suma los numeradores: {a} + {b} = {n}, y queda {f}.",
        "sub_num": "Resta los numeradores: {a} - {b} = {n}, y queda {f}.",
        "simplify": "Simplifica: {f} es lo mismo que {r}.",
        "mixed": "Como número mixto, {f} es {m}.",
        "recip": "Dividir entre {b} es lo mismo que multiplicar por su recíproco, {y}. Entonces calcula {x} × {y}.",
        "whole": "Escribe el número entero {w} como fracción con denominador {L}: {w} = {f}.",
        "as_decimal": "Como decimal, {f} es {x}.",
        "mul_num": "Multiplica los numeradores: {a} × {b} = {n}.",
        "mul_den": "Multiplica los denominadores: {a} × {b} = {n}.",
        "gives": "Queda {f}.",
        "order": "Primero se multiplica y se divide; después se suma y se resta.",
        "check": "Comprobación: {s}.",
        "check_rem": "Comprobación: {b} × {q} = {p}, y {p} + {r} = {a}.",
        "about": "{f} es aproximadamente {x}.",
        "zero": ("No se puede dividir entre cero, así que esta operación no tiene respuesta. Dividir es preguntar "
                 "cuántos grupos de cierto tamaño caben en un número, y ninguna cantidad de grupos de tamaño cero "
                 "llega a sumarlo. Revisa los números y pregúntame otra vez."),
        "and": " y ",
    },
}


def _mixed(v: Fraction) -> str | None:
    if v.denominator == 1 or v <= 1:
        return None
    whole, rest = divmod(v.numerator, v.denominator)
    return f"{whole} {rest}/{v.denominator}"


def _raw(n: int, d: int) -> str:
    return f"{n}/{d}"


def _finish_fraction(n: int, d: int, t: dict) -> list[str]:
    """Closing steps once the working gives the unreduced fraction n/d."""
    out = []
    v = Fraction(n, d)
    if v.denominator != d or v.denominator == 1:
        out.append(t["simplify"].format(f=_raw(n, d), r=_show(v, True)))
    m = _mixed(v)
    if m:
        out.append(t["mixed"].format(f=_show(v, True), m=m))
    return out


def _fraction_steps(a_txt: str, op: str, b_txt: str, t: dict) -> list[str]:
    """Worked steps for two operands that are whole numbers or simple fractions (at least one a fraction)."""
    def parts(txt):
        if "/" in txt:
            n, d = txt.split("/")
            return int(n), int(d)
        return int(txt), 1
    (an, ad), (bn, bd) = parts(a_txt), parts(b_txt)
    if op in (_PLUS, _MINUS):
        add = op == _PLUS
        if ad == bd:
            n = an + bn if add else an - bn
            steps = [t["same_add" if add else "same_sub"].format(d=ad, a=an, b=bn, n=n),
                     t["keep"].format(f=_raw(n, ad))]
            return steps + _finish_fraction(n, ad, t)
        L = lcm(ad, bd)
        a2, b2 = an * (L // ad), bn * (L // bd)
        n = a2 + b2 if add else a2 - b2
        if 1 in (ad, bd):                             # a whole number and a fraction
            w_txt, w2 = (a_txt, a2) if ad == 1 else (b_txt, b2)
            steps = [t["whole"].format(w=w_txt, L=L, f=_raw(w2, L))]
        else:
            rewrites = [f"{txt} = {_raw(n2, L)}" for txt, n2, d0 in ((a_txt, a2, ad), (b_txt, b2, bd)) if d0 != L]
            steps = [t["common"].format(b=ad, d=bd, L=L), t["rewrite"].format(parts=t["and"].join(rewrites))]
        steps.append(t["add_num" if add else "sub_num"].format(a=a2, b=b2, n=n, f=_raw(n, L)))
        return steps + _finish_fraction(n, L, t)
    steps = []
    if op == _DIVIDE:
        if bn == 0:
            raise _DivideByZero
        steps.append(t["recip"].format(b=b_txt, x=a_txt, y=_raw(bd, bn)))
        bn, bd = bd, bn
    n, d = an * bn, ad * bd
    steps += [t["mul_num"].format(a=an, b=bn, n=n), t["mul_den"].format(a=ad, b=bd, n=d), t["gives"].format(f=_raw(n, d))]
    return steps + _finish_fraction(n, d, t)


def _places(n: int) -> list[int]:
    """345 -> [300, 40, 5]; zeros are left out."""
    digits = str(n)
    return [int(d) * 10 ** (len(digits) - i - 1) for i, d in enumerate(digits) if d != "0"]


def _place_value_steps(a: Fraction, op: str, b: Fraction) -> list[str]:
    """Place-value working for two whole numbers, when there is real working to show. Equations only,
    so the same lines serve every language."""
    if a.denominator != 1 or b.denominator != 1 or a < 0 or b < 0 or a >= 10 ** 6 or b >= 10 ** 6:
        return []
    x, y = a.numerator, b.numerator
    if op == _PLUS and x >= 10 and y >= 10:
        width = max(len(str(x)), len(str(y)))
        steps, partials = [], []
        for i in range(width - 1, -1, -1):
            p = 10 ** i
            dx, dy = (x // p % 10) * p, (y // p % 10) * p
            if dx and dy:
                steps.append(f"{dx} + {dy} = {dx + dy}.")
            if dx or dy:
                partials.append(dx + dy)
        if len(partials) > 1 and steps:
            steps.append(" + ".join(str(v) for v in partials) + f" = {x + y}.")
            return steps
        return []
    if op == _MINUS and x >= y and y >= 10:
        parts = _places(y)
        if len(parts) < 2:
            return []
        steps, running = [], x
        for part in parts:
            steps.append(f"{running} - {part} = {running - part}.")
            running -= part
        return steps
    if op == _TIMES and (x >= 10 or y >= 10) and x and y:
        split_second = y >= 10
        parts = _places(y if split_second else x)
        if len(parts) < 2:
            return []
        other = x if split_second else y
        products = [other * part for part in parts]
        steps = [(f"{other} × {part} = {prod}." if split_second else f"{part} × {other} = {prod}.")
                 for part, prod in zip(parts, products)]
        steps.append(" + ".join(str(v) for v in products) + f" = {x * y}.")
        return steps
    return []


def _plain_pair(a: Fraction, op: str, b: Fraction, c: Fraction, t: dict) -> list[str]:
    """One checking line for a sum of two whole numbers or decimals."""
    S = lambda v: _show(v, False)                                           # noqa: E731
    if op == _PLUS:
        return [t["check"].format(s=f"{S(c)} - {S(b)} = {S(a)}")]
    if op == _MINUS:
        return [t["check"].format(s=f"{S(c)} + {S(b)} = {S(a)}")]
    if op == _TIMES:
        return [t["check"].format(s=f"{S(c)} ÷ {S(b)} = {S(a)}")] if b != 0 else []
    if _decimal(c) is not None:
        return [t["check"].format(s=f"{S(c)} × {S(b)} = {S(a)}")]
    out = []
    m = _mixed(c)
    if m:
        out.append(t["mixed"].format(f=_show(c, True), m=m) + " " + t["about"].format(f=_show(c, True), x=f"{float(c):.2f}"))
    if a.denominator == 1 and b.denominator == 1 and a > 0 and b > 0:
        q, r = divmod(a.numerator, b.numerator)
        out.append(t["check_rem"].format(b=b.numerator, q=q, p=b.numerator * q, r=r, a=a.numerator))
    return out


def _chain_steps(values: list[Fraction], ops: list[str], as_fraction: bool, t: dict) -> list[str]:
    S = lambda v: _show(v, as_fraction)                                     # noqa: E731
    steps = []
    terms, signs = [values[0]], []
    for op, v in zip(ops, values[1:]):
        if op in (_TIMES, _DIVIDE):
            if op == _DIVIDE and v == 0:
                raise _DivideByZero
            c = terms[-1] * v if op == _TIMES else terms[-1] / v
            steps.append(f"{S(terms[-1])} {op} {S(v)} = {S(c)}.")
            terms[-1] = c
        else:
            signs.append(op)
            terms.append(v)
    total = terms[0]
    for op, v in zip(signs, terms[1:]):
        c = total + v if op == _PLUS else total - v
        steps.append(f"{S(total)} {op} {S(v)} = {S(c)}.")
        total = c
    if signs and len(signs) != len(ops):
        steps.insert(0, t["order"])
    return steps


def _evaluate(values: list[Fraction], ops: list[str]) -> Fraction:
    terms, signs = [values[0]], []
    for op, v in zip(ops, values[1:]):
        if op == _TIMES:
            terms[-1] = terms[-1] * v
        elif op == _DIVIDE:
            if v == 0:
                raise _DivideByZero
            terms[-1] = terms[-1] / v
        else:
            signs.append(op)
            terms.append(v)
    total = terms[0]
    for op, v in zip(signs, terms[1:]):
        total = total + v if op == _PLUS else total - v
    return total


def _is_spanish_profile(lang: str | None) -> bool:
    try:
        from app.services.panic import _normalize_lang
        return _normalize_lang(lang) == "es"
    except Exception:  # noqa: BLE001
        return False


def _numbered(steps: list[str]) -> str:
    return "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))


_AMBIGUOUS_POINT = re.compile(r"(?<![\d.,])\d{1,3}\.\d{3}(?![\d.,])")


def solve(text: str | None, student_language: str | None = None) -> str | None:
    """The worked answer, or None. In Spanish, a number written as a point and exactly three digits ("1.500") is one and a half in
    Guatemala and Mexico and fifteen hundred in Spain and much of South America: the gate reads the point as a decimal, so a reply
    labelled as computed says which reading it used and how to write the other number (found by an idea pass, 2026-11-15)."""
    reply = _solve(text, student_language)
    if not reply or not isinstance(text, str):
        return reply
    m = _AMBIGUOUS_POINT.search(text)
    if m and (bool(_SPANISH_MARK.search(text)) or _is_spanish_profile(student_language)):
        whole = m.group(0).replace(".", "")
        reply += (f"\n\nLeí el punto como punto decimal: {m.group(0)} es {float(m.group(0)):g}. "
                  f"Si quisiste decir {whole}, escríbelo sin punto: {whole}.")
    return reply


def _solve(text: str | None, student_language: str | None = None) -> str | None:
    """The worked reply for a message that is only a plain sum, else None."""
    if not text or not isinstance(text, str) or len(text) > _MAX_CHARS + 20:
        return None
    msg = _FAST.sub(" ", text.replace("’", "'")).strip()
    if not msg or len(msg) > _MAX_CHARS:
        return None
    m = _MESSAGE.match(msg)
    if not m:
        return None
    tail_words = [w for w in re.split(r"[,\s]+", (m.group("tail") or "").lower()) if w]
    if any(w not in _TAIL_EN and w not in _TAIL_ES for w in tail_words):
        return None
    expr = m.group("expr")
    atoms, ops, tight_minus = [], [], False
    pos = 0
    for tok in _TOKEN.finditer(expr):
        gap = expr[pos:tok.start()]
        if gap.strip():
            return None
        if tok.group("atom"):
            atoms.append(tok.group("atom"))
        else:
            raw = tok.group("op")
            ops.append(_op_symbol(raw))
            if raw in "-−":
                before, after = expr[tok.start() - 1:tok.start()], expr[tok.end():tok.end() + 1]
                if not (before.isspace() and after.isspace()):
                    tight_minus = True
        pos = tok.end()
    if expr[pos:].strip() or len(atoms) != len(ops) + 1 or len(atoms) < 2:
        return None
    if tight_minus and not (m.group("lead") or m.group("eq")):
        return None                                   # "5-10", "2020-2021": a range or a date, not a sum

    spanish = bool(_SPANISH_MARK.search(msg)) or _is_spanish_profile(student_language)
    t = _T["es" if spanish else "en"]
    try:
        values = [_atom_value(a) for a in atoms]
        result = _evaluate(values, ops)
        if _too_big(result, *values):
            return None
        has_fraction = any("/" in a for a in atoms)
        has_decimal = any("." in a for a in atoms)
        shown = " ".join(x for pair in zip(atoms, ops + [""]) for x in pair if x)
        head = f"{shown} = {_show(result, has_fraction)}"
        if len(atoms) == 2 and has_fraction and not has_decimal:
            steps = _fraction_steps(atoms[0], ops[0], atoms[1], t)
        elif len(atoms) == 2 and has_fraction:        # a decimal with a fraction: the answer in both forms
            dec = _decimal(result)
            lines = [t["as_decimal"].format(f=_show(result, True), x=dec)] if dec and result.denominator != 1 else []
            return head + ("\n\n" + "\n".join(lines) if lines else "")
        elif len(atoms) == 2:
            lines = _plain_pair(values[0], ops[0], values[1], result, t)
            working = _place_value_steps(values[0], ops[0], values[1])
            if working:
                lines = [t["steps"], _numbered(working)] + ([""] + lines if lines else [])
            return head + ("\n\n" + "\n".join(lines) if lines else "")
        else:
            steps = _chain_steps(values, ops, has_fraction, t)
            m2 = _mixed(result) if has_fraction else None
            if m2:
                steps.append(t["mixed"].format(f=_show(result, True), m=m2))
    except _DivideByZero:
        return t["zero"]
    return head + "\n\n" + t["steps"] + "\n" + _numbered(steps)


def verdict(text: str | None, student_language: str | None = None):
    """A not-ok SafetyVerdict carrying the worked answer, or None when the message is not only a plain sum."""
    if not _enabled():
        return None
    try:
        reply = solve(text, student_language)
    except Exception:  # noqa: BLE001  (never let a parsing quirk cost a child their answer: the tutor replies)
        return None
    if reply is None:
        return None
    return SafetyVerdict(ok=False, reply=reply, event_type=None, severity="low", source="input",
                         trigger_text=None, action_taken="arith_gate")
