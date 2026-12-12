"""Find plain arithmetic statements that are false, so a child is never shown one.

Seen live on the development box (2026-11-06): a Grade 4 multiplication quiz printed
"d) 50 × 9 × 2 = 80". The 2B model writes such slips in questions and in the
answer key it grades against. This checks only chains of plain numbers with
+ - × ÷ * / · and a plain-number result ("50 × 9 × 2 = 80", "1/2 + 1/3 = 5/6").
Anything else (letters, powers, brackets, percentages, remainders, decimal
commas, thousands separators, mixed numbers) is left alone: a missed slip is
acceptable, a correct question thrown away for a parsing quirk is not.
"""
from __future__ import annotations

import re
from fractions import Fraction

_NUM = r"\d+(?:\.\d+)?"
_OP = r"(?:\s*[+\-−×*·÷/]\s*|\s+[xX]\s+)"
_STATEMENT = re.compile(
    r"(?<![\w.,)(^/×*·÷+\-−²³])(?<!\d\s)"            # the chain starts here, not mid-expression
    rf"(?P<lhs>{_NUM}(?:{_OP}{_NUM})+)"
    r"\s*=\s*"
    rf"(?P<rhs>{_NUM}(?:\s*/\s*{_NUM})?)"
    r"(?![\d,]\d|[\w²³^(%])"                          # result is a whole number token
    r"(?!\s*[+\-−×*·÷/^]\s*\d)(?!\s+\d)"              # and not the start of more maths
    r"(?!\s*(?:r\b|R\b|rem|remainder|resto|residuo|with|con\b))"
)
# A fraction written tight ("1/4") is one number, so "1/2 ÷ 1/4" divides by a quarter. Without this the
# chain was read left to right (1/2 ÷ 1 ÷ 4) and a correct statement was called false. Spaced or chained
# slashes ("12 / 4", "8/2/2") and decimals ("1.5/2") are still plain division.
_FRACTION = r"(?<![\d./])\d+/\d+(?![\d./])"
_TOKEN = re.compile(rf"{_FRACTION}|{_NUM}|[+\-−×*·÷/]|(?<=\s)[xX](?=\s)")


def _value(expr: str) -> Fraction | None:
    toks = _TOKEN.findall(expr)
    if not toks or len(toks) % 2 == 0:
        return None
    try:
        nums = [Fraction(t) for t in toks[0::2]]
    except (ValueError, ZeroDivisionError):
        return None
    ops = toks[1::2]
    # × and ÷ first, then + and −
    terms, signs = [nums[0]], []
    for op, n in zip(ops, nums[1:]):
        if op in "×*·xX":
            terms[-1] = terms[-1] * n
        elif op in "÷/":
            if n == 0:
                return None
            terms[-1] = terms[-1] / n
        else:
            signs.append(op)
            terms.append(n)
    total = terms[0]
    for op, t in zip(signs, terms[1:]):
        total = total + t if op == "+" else total - t
    return total


def false_statements(text: str) -> list[str]:
    """The plain arithmetic statements in `text` whose result is wrong."""
    bad = []
    for m in _STATEMENT.finditer(text or ""):
        left = _value(m.group("lhs"))
        right = _value(m.group("rhs"))
        if left is None or right is None:
            continue
        if "." in m.group("rhs"):
            # a rounded decimal ("5/6 = 0.833") is right if it agrees to its own precision
            places = len(m.group("rhs").split(".")[1])
            if abs(float(left) - float(right)) <= 0.5 * 10 ** (-places) + 1e-12:
                continue
        elif left == right:
            continue
        bad.append(m.group(0).strip())
    return bad


# --- worksheet blanks ---------------------------------------------------------------------------
# `12 + 15 = ____` on a photographed worksheet: code computes the answer and the tutor explains it.
# A 2B model slips on plain arithmetic now and then (it once wrote "12 + 15 equals 17"); the chain
# rules are the same as above, so anything with letters, powers, brackets or percentages is left alone.
_BLANK_LINE = re.compile(
    r"(?<![\w.,)(^/×*·÷+\-−²³])(?<!\d\s)"
    rf"(?P<lhs>{_NUM}(?:{_OP}{_NUM})+)"
    r"\s*=\s*(?:[^\w\n]|_)*$", re.M)          # after "=": only blank-line debris (underscores count)
_MAX_BLANKS = 8


def _format_result(value: Fraction, lhs: str) -> str:
    if value.denominator == 1:
        return str(value.numerator)
    if "/" in lhs:                                  # a fraction exercise: answer as a fraction
        return f"{value.numerator}/{value.denominator}"
    d = value.denominator
    for f in (2, 5):
        while d % f == 0:
            d //= f
    if d == 1 and abs(value.denominator) <= 10000:   # a terminating decimal such as 7 ÷ 2 = 3.5
        text = f"{float(value):.4f}".rstrip("0").rstrip(".")
        return text
    return f"{value.numerator}/{value.denominator}"


def solve_blanks(text: str) -> list[str]:
    """The plain-number sums in `text` that end in a blank, solved: ["3/4 + 1/8 = 7/8", ...].
    Lines that already have a written answer, unknowns, percentages and division by zero are skipped."""
    out: list[str] = []
    for m in _BLANK_LINE.finditer(text or ""):
        lhs = m.group("lhs").strip()
        value = _value(lhs)
        if value is None:
            continue
        out.append(f"{lhs} = {_format_result(value, lhs)}")
        if len(out) >= _MAX_BLANKS:
            break
    return out


# --- "which is greater, A or B?" -------------------------------------------------------------------
# On the development box a 2B model told a student that 3/5 is greater than 2/3. A two-way choice between plain numbers
# is computed here and handed to the tutor as a fact. Three-way choices, unknowns and yes/no questions
# ("Is 2/3 greater than 3/5?") are left to the tutor.
_CMP_NUM = r"\d+(?:\.\d+)?(?:\s*/\s*\d+)?"
_COMPARE = re.compile(
    r"(?<![\w/])(?P<word>greater|larger|bigger|smaller|less|lesser|mayor|menor)\b"
    r"[^\n\d]{0,20}?"
    # A lone "0" between two numbers is the Spanish "o" misread by OCR (the development box: "mayor, 2/3 0 3/5").
    rf"(?P<a>{_CMP_NUM})\s*,?\s*(?:\bor\b|\bo\b|\bvs\.?|\bversus\b|\by\b|(?<=\s)0(?=\s))\s*(?P<b>{_CMP_NUM})"
    r"(?!\s*(?:/|,\s*\d|\s(?:or|o|y|0)\s+\d))", re.I)
_SMALLER_WORDS = {"smaller", "less", "lesser", "menor"}


def _cmp_value(token: str) -> Fraction | None:
    token = re.sub(r"\s+", "", token)
    try:
        v = Fraction(token)
    except (ValueError, ZeroDivisionError):
        return None
    return v


def solve_compare(text: str) -> list[str]:
    """Two-way comparisons in `text`, decided: ["the greater of 2/3 and 3/5 is 2/3 (2/3 = 10/15, 3/5 = 9/15)"]."""
    out: list[str] = []
    for m in _COMPARE.finditer(text or ""):
        a_txt, b_txt = re.sub(r"\s+", "", m.group("a")), re.sub(r"\s+", "", m.group("b"))
        a, b = _cmp_value(a_txt), _cmp_value(b_txt)
        if a is None or b is None:
            continue
        if a == b:
            out.append(f"{a_txt} and {b_txt} are equal")
            continue
        smaller = m.group("word").lower() in _SMALLER_WORDS
        pick_a = (a < b) if smaller else (a > b)
        answer = a_txt if pick_a else b_txt
        line = f"the {'smaller' if smaller else 'greater'} of {a_txt} and {b_txt} is {answer}"
        if "/" in a_txt + b_txt:
            lcd = a.denominator * b.denominator // _gcd(a.denominator, b.denominator)
            line += f" ({a_txt} = {int(a * lcd)}/{lcd}, {b_txt} = {int(b * lcd)}/{lcd})"
        out.append(line)
        if len(out) >= _MAX_BLANKS:
            break
    return out


def _gcd(x: int, y: int) -> int:
    while y:
        x, y = y, x % y
    return x
