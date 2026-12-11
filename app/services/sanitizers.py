"""Shared, dependency-free sanitizers used across services.

v4.2.5 round-26 audit R26#1 MED — extracted from `app/services/exams.py`
so the safety-critical sentinel-stripper has ZERO dependencies on
other services. Pre-fix `teacher_notes`, `auth`, `weekly_report`,
and `exams` itself imported `_strip_sentinels` from `exams.py` inside
a try/except that fell back to a NO-OP lambda on import failure.
That lambda silently bypassed the wrapper-sentinel filter — a
compromised admin token planting `<<end_accommodations>>` in a
teacher note (or a `<<end_student_answer>>` in an exam answer)
could break out of the system-prompt wrapper any time the import
transiently failed (circular-import during partial deploy, half-
written .py during git pull, etc.). With this module the import
is unconditional — if `sanitizers` itself fails to load, the whole
service tree fails LOUDLY at boot, which is the correct shape for
a safety filter.

This module imports ONLY from the standard library. Do not add
imports of anything else; the whole point is dependency-freedom.
"""
from __future__ import annotations

import re as _re

# Wrapper sentinels used by `prompt.build_messages` to delimit user-
# supplied content blocks. Anything matching this pattern in user
# input would otherwise close the wrapper and let the next line of
# user text be interpreted as a system instruction.
_SENTINEL_RE = _re.compile(
    r"<<\s*/?\s*(?:end[_-])?(?:student_answer|curriculum_chunk|"
    r"accommodations|lesson_plan|project_context|dialog|student_text)\s*"
    r"(?:\s+[a-z]+\s*=\s*\"[^\"]*\")*\s*>>",
    _re.IGNORECASE,
)


# Section-fence shape (`=== CURRICULUM CONTEXT ===`, `=== SYSTEM ===`, etc.)
# used as trust boundaries in the assembled prompt. A poisoned curriculum
# chunk, OCR'd worksheet, or teacher-field value could embed a fake
# `=== END CURRICULUM CONTEXT ===` line to try to break out of its wrapped
# block, so any whole line that is an `=`-fence (with optional label) is
# defanged by collapsing the fences to `#`. Real prose almost never fences a
# whole line in `=`; the injection risk far outweighs a cosmetic false strip.
_FENCE_LINE_RE = _re.compile(r"(?m)^([ \t]*)={2,}([^\n]*?)={2,}([ \t]*)$")


def strip_sentinels(text: str) -> str:
    """Replace any wrapper-shaped delimiter in user-supplied text with
    `[SENTINEL_STRIPPED]`, and defang `===`-fence trust boundaries, so the
    prompt wrapping is unambiguous and cannot be closed from inside the data."""
    if not text:
        return text
    out = _SENTINEL_RE.sub("[SENTINEL_STRIPPED]", text)
    out = _FENCE_LINE_RE.sub(lambda m: f"{m.group(1)}##{m.group(2)}##{m.group(3)}", out)
    return out
