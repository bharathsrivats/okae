"""Grade band of a curriculum source, for grade-aware quiz search.

A Grade 6 fractions quiz was built from calculus textbooks (partial fractions,
Riemann sums), because the nearest chunks to "fractions" in a 916K-chunk store
include college mathematics. Quiz generation now searches only the books meant
for the student's grade or below (plus one grade of reach), so the questions
come from the right shelf.

The band comes from, in order:
  1. the chunk's own `class_level` metadata (NCERT "Class 7", CK-12 "High School");
  2. an NCERT file code used as the source name ("kech106" = Class 11 chemistry);
  3. title rules for the collections that carry no level (OpenStax, the large
     Kiwix encyclopedias). These are a judgment from each book's stated audience,
     kept in one table so a deployer can read and change them;
  4. otherwise unknown, and an unknown source is never filtered out
     (Simple English Wikipedia, Gutenberg literature, a teacher's own upload).

Only quiz and exam generation use this. The chat answer path is unchanged.
"""
from __future__ import annotations

import re

# NCERT file codes: first letter is the class (a = Class 1 ... l = Class 12), then a
# subject code, then a chapter number. Example: "iesc104" = Class 9 science, chapter 4.
_NCERT_CODE = re.compile(r"^([a-l])[a-z]{2,4}\d{3}$")

# Collections whose books carry no class level in their metadata.
_TITLE_RULE_PROVIDERS = frozenset({"openstax", "kiwix"})

# (pattern on the lower-cased title, lowest grade, highest grade). First match wins,
# so the specific school-level titles come before the broad college rule.
_TITLE_RULES: tuple[tuple[re.Pattern, int, int], ...] = tuple(
    (re.compile(p), lo, hi) for p, lo, hi in (
        (r"\bfor ap\b|for ap®", 11, 12),
        (r"\bprealgebra\b", 6, 8),
        (r"\belementary algebra\b|\balgebra 1\b|\balgebra i\b", 8, 9),
        (r"\bintermediate algebra\b", 9, 11),
        (r"^physics$", 9, 12),     # the OpenStax high-school physics book
        (r"^statistics$", 9, 12),  # the OpenStax high-school statistics book
        (r"precalculus|prec[aá]lculo|trigonometry|college algebra", 11, 12),
        (r"calculus|c[aá]lculo", 12, 16),
        (r"wikipedia (medicine|chemistry|climate)", 11, 16),
        (r"universit|organic chemistry|nursing|pharmacolog|medical|organizational|"
         r"clinical|maternal|psychiatric|nutrition for|population health|business|"
         r"accounting|management|marketing|entrepreneur|finance|econom|sociology|"
         r"anthropolog|philosophy|psycholog|neuroscience|lifespan|political science|"
         r"government|\blaw\b|intellectual property|data science|computer science|python|"
         r"information systems|workplace software|additive manufacturing|college|"
         r"statistic|estad[ií]stica|"
         r"contemporary mathematics|microbiology|anatomy|astronomy|chemistry|qu[ií]mica|"
         r"biology|history|writing guide|f[ií]sica", 13, 16),
    )
)

_LEVEL_WORDS = {
    "primary school": (1, 5), "elementary school": (1, 5),
    "middle school": (6, 8), "junior high": (6, 8),
    "high school": (9, 12), "secondary school": (9, 12),
}


def parse_grade(value) -> int | None:
    """'Grade 8', 'Class 7', '7', 7, 'K' -> an integer grade (K = 0). None if unknown."""
    if value is None:
        return None
    if isinstance(value, int):
        return value if 0 <= value <= 16 else None
    s = str(value).strip().lower()
    if not s:
        return None
    if s in ("k", "kg", "kindergarten"):
        return 0
    m = re.search(r"\d{1,2}", s)
    if not m:
        return None
    g = int(m.group(0))
    return g if 0 <= g <= 16 else None


def grade_band(source: str, class_level: str = "", provider: str = "") -> tuple[int, int] | None:
    """The (lowest, highest) grade a source is written for, or None if unknown."""
    cl = (class_level or "").strip().lower()
    if cl:
        if cl in _LEVEL_WORDS:
            return _LEVEL_WORDS[cl]
        g = parse_grade(cl)
        if g is not None:
            return (g, g)
    name = (source or "").strip().lower()
    m = _NCERT_CODE.match(name)
    if m:
        g = ord(m.group(1)) - ord("a") + 1
        return (g, g)
    if (provider or "").strip().lower() in _TITLE_RULE_PROVIDERS:
        for pat, lo, hi in _TITLE_RULES:
            if pat.search(name):
                return (lo, hi)
    return None


def allowed_for_grade(student_grade: int | None, source: str, class_level: str = "",
                      provider: str = "", reach: int = 1) -> bool:
    """True if a quiz for `student_grade` may draw on this source: its lowest grade is at
    most `reach` above the student's. Unknown grade or unknown band: allowed."""
    if student_grade is None:
        return True
    band = grade_band(source, class_level, provider)
    if band is None:
        return True
    return band[0] <= student_grade + reach
