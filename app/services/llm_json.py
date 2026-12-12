"""Shared JSON-from-LLM-output sanitization.

A small model asked to emit JSON containing math routinely writes raw LaTeX
inside a string field: `{"feedback": "The answer is \\frac{1}{8}"}`. `\\f` is
a legal JSON escape (form-feed), so `json.loads` silently swallows it —
`\\frac{1}{8}` becomes a form-feed control character followed by the literal
text `rac{1}{8}`. The student sees garbled feedback with no error raised
anywhere; this reproduces on any grading or generation path that both emits
JSON and asks the model to include mathematical notation (quiz answer
evaluation, exam per-question grading, lesson-plan generation).

Root cause is a single-character parsing ambiguity, not per-caller logic, so
it is fixed once here rather than three times at each call site.
"""
from __future__ import annotations

import json

# Deliberately NOT the full JSON escape set. \b \f \n \r \t are each both a
# legal single-character JSON escape AND the opening letter of a common
# LaTeX command a K-12 math model actually emits: \bar \beta, \frac
# \forall, \nabla \neq \newcommand, \rightarrow, \tan \theta \times. There
# is no way to tell intent from the bare text, and unlike JSON-encoding
# tools the small models producing this output frequently do NOT double
# their backslashes for literal LaTeX. Given that ambiguity, treating only
# the unambiguous escapes as safe corrupts at worst a literal "\n" in a
# short feedback string into visible "\n" text (cosmetic); treating \f as
# safe corrupts every fraction a student is graded on (a wrong answer).
_VALID_JSON_ESCAPES = set('"\\/u')


def escape_bad_backslashes(raw: str) -> str:
    """Double any backslash inside the string that isn't a real JSON escape.

    Walks the same in-string/escape state machine a JSON parser would, so it
    only touches backslashes that are inside a string literal and not part
    of a legitimate ``\\n``/``\\t``/``\\uXXXX``/etc. escape sequence.
    """
    out: list[str] = []
    in_str = False
    i = 0
    n = len(raw)
    while i < n:
        c = raw[i]
        if not in_str:
            if c == '"':
                in_str = True
            out.append(c)
            i += 1
            continue
        # in_str
        if c == '"':
            in_str = False
            out.append(c)
            i += 1
            continue
        if c == "\\":
            nxt = raw[i + 1] if i + 1 < n else ""
            if nxt in _VALID_JSON_ESCAPES:
                out.append(c)
                out.append(nxt)
                i += 2
                continue
            # Not a real JSON escape (e.g. \f in \frac, \t in \times,
            # \s in \sqrt) — escape the backslash itself so the parser
            # reads it as a literal backslash instead of consuming the
            # next character as a control code.
            out.append("\\\\")
            i += 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


def loads_lenient(raw: str) -> dict | None:
    """`json.loads` that tolerates raw LaTeX/backslashes in string values.

    Cannot try a direct parse first and fall back on failure: `\\f`, `\\t`,
    `\\n` are all VALID JSON escapes, so `\\frac`/`\\times`/`\\newcommand`
    parse without error and silently corrupt — there is no exception to
    catch. The backslash walk must run unconditionally, before parsing.
    """
    if not raw:
        return None
    raw = raw.strip()
    try:
        return json.loads(escape_bad_backslashes(raw))
    except ValueError:
        return None
