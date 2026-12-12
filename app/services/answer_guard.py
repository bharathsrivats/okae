"""Answer guard (ACC-1; DS-5 lever 1, build slice 1): remove single add-on sentences that the tutor's own
system prompt asks the 2B model to write, and never the answer.

Why: DS-5 (accuracy/DEEP_SOLVE_DS5.md) and its hostile review found that 51 of 82 failed English answers had a
right, complete direct answer and failed on a false sentence in a later add-on (analogy, local example or colour,
self-check, worked example, unasked fact). The project rule for a small model is to handle this in code, never by
another prompt instruction.

Contract v3 (after referee E round 2, 2026-11-22): QUESTION-AWARE.
  * a request detector over the question disables the matching add-on kind for that reply: example (example, give
    one, dame uno, such as, list, name, nómbralos), method (how do I, steps, cómo encuentro: keeps example-shaped
    steps), extra (fun fact, interesting, too, also, también, dato curioso), analogy (analogy, compare, story, like
    I'm five, como si), local (in my village, for me, a capitalised name in the question), open questions (tell me
    about, háblame de: keep example, extra and local);
  * keep when in doubt: a marker sentence that shares a content word or a number with the question is kept, unless
    that word is the subject of a comparison ("a cell is like ...", "es como");
  * two-part questions ("and when", "y en qué año", "and where", "and how tall"): a sentence carrying the shape of a
    later part (a year, a number, a capitalised name) is kept;
  * a question-back sentence must contain "?" ("Puedes ver ..." is a statement);
  * a numeric question counts as answered once a sentence states a result or a number the question did not contain.
Contract v2 rules below still hold except where v3 overrides them (definition protection is now the overlap rule).
Pure: no I/O, no model, standard library only.
  * guard_reply(reply, question="", local_terms=()) -> GuardResult(text, removed)
  * removal is SENTENCE-LEVEL only: a marker sentence goes, nothing after it goes with it;
  * PROTECTED sentences are never removed:
      - the first substantive sentence (greetings such as "Hello Aanya!" or "¡Hola Sofía!" do not count), and, in a
        definition question, the next sentence too when that first one is a definition of six words or fewer
        ("An ecosystem is a community.": the direct answer continues);
      - a sentence that states a result or formula: "= <number>", "x = ...", "the answer is", "so/therefore ...
        <number>", inline or display maths;
      - in a "what is / what does / difference between / qué es" question, a sentence in which a content word of
        the question comes before a defining verb (is, are, means, refers to, responsible for, es, significa ...),
        unless the verb only introduces a comparison ("is like", "es como");
      - every sentence inside a list item or numbered step;
  * a self-check or question-back sentence is removed only after an answer was already given (for a numeric
    question: an earlier kept sentence that states a result);
  * "for example" / "por ejemplo" counts only at the start of a sentence; mid-sentence, only "X is an example of";
  * a flourish the question asked for stays (an example, an analogy, a check, a place it names);
  * never returns empty; idempotent; returns the input byte-for-byte when nothing is removed;
  * code fences, $$...$$ and \\[...\\] are never split or removed; every removal is reported for the audit log.

Marker provenance. P = the add-on directive in app/services/prompt.py at 2dcabd5 that asks for the sentence;
E = ordinary English or Spanish wording of that directive's add-on, not in prompt.py (referee E: 33 of the 46 markers
that fire are E); none is taken from a single recorded failure. Dropped in v2 as fitted to recorded failures
(referee E): "let's break this down with", "let's understand this with", "let's check our understanding",
"in your village" / "en tu aldea", "check your work / answer".
  analogy   P: "Use everyday analogies" (151, 275), "a worked example or analogy" (286), "example, analogy" (608);
            E: think of, imagine (P: GUIDE/real-life mode texts 1337 "Imagine a builder"), picture, it's like, this is
            like, just like/as, much like, like how, similarly, in a similar way, in simpler terms, to put it simply,
            a good analogy/comparison, piensa en, es como, al igual que, de manera similar, como cuando, analogía.
  example   P: "a worked example" (286), "give a concrete example before the general rule" (583), "Whenever you give
            an example" (598, 607); E: for example, for instance, e.g., example:, here's an example, as an example,
            a common/good/classic ... example, X is an example of, to illustrate, let's consider/look at/take/
            illustrate/explore, consider a/the, por ejemplo, un ejemplo, consideremos, veamos un, para ilustrar.
  self_check P: "End with a one-line verification ('Plug back in: …' or 'Sanity check: …')" (274), "a one-line
            'quick check'" (286), "Quick check: <question>" and "check-for-understanding question" (944, 943);
            E: let's verify/check/confirm, to verify/check this, verification:, check your understanding (943),
            self-check, comprobación/verificación rápida, verifiquemos, comprobemos, revisemos, para comprobar.
  question_back P: "ask comprehension questions back" (152, 275), "ask 'what do you think comes next?'" (273),
            "'Does that make sense so far?', 'Can you see why?'" (818); E: would you like, do you want, any
            questions, your turn, ¿tiene sentido?, ¿te gustaría?, ¿qué crees?, ¿quieres ...?
  extra     P (weak): "offer adjacent context you DO know" (269); E: fun fact, did you know, interestingly,
            dato curioso, ¿sabías que?, curiosamente.
  local     P: LOCALIZE "a child in {loc} would recognize ... currency (₹/local)" (607-611): the profile's own
            geo_country / geo_region terms, ₹, "in your city/town/community/country/state/region/area",
            "en tu ciudad/pueblo/comunidad/país/región/estado/barrio/zona".
Sentence splitter: a single capital letter before a full stop is an initial, not a sentence end ("J. K.",
"Francisco I. Madero"); written for the Spanish fixture, kept because it only ever splits less.

Not covered by design: unasked extra facts with no marker, false details inside the direct answer, a wrong direct
answer, the rest of a multi-sentence analogy after its marker sentence. Not wired into app/main.py: that ships only
after the fresh blind test E1 and the owner's word.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

__all__ = ["Removed", "GuardResult", "guard_reply", "KINDS"]

KINDS = ("self_check", "question_back", "extra", "analogy", "example", "local")
_ANSWER_GATED = {"self_check", "question_back"}


@dataclass(frozen=True)
class Removed:
    kind: str     # one of KINDS
    marker: str   # the words that triggered the removal
    text: str     # the removed sentence, as written


@dataclass(frozen=True)
class GuardResult:
    text: str
    removed: tuple[Removed, ...] = ()

    @property
    def changed(self) -> bool:
        return bool(self.removed)


_I = re.I | re.U

# ------------------------------------------------------------------ markers (provenance in the module docstring)

_SELF_CHECK = re.compile(
    r"(?:quick (?:check|question|quiz)|plug(?:ging)? (?:it |them |this |that |these )?back in|sanity check|"
    r"let'?s (?:verify|check|double[- ]check|confirm|test)\b|"
    r"to (?:verify|check|double[- ]check|confirm)(?:\s*[,:]|\s+(?:our|your|this|that|it)\b|\s+the (?:answer|result|calculation|solution)\b)|"
    r"verification\b|check\s*:|check your understanding|self[- ]check|"
    r"comprobaci[oó]n r[aá]pida|verificaci[oó]n r[aá]pida|pregunta r[aá]pida|verifiquemos|comprobemos|revisemos|"
    r"para (?:verificar|comprobar)\b|verificaci[oó]n\b|comprobaci[oó]n\b)", _I)

_QUESTION_BACK = re.compile(
    r"(?:does (?:that|this|it) make sense|can you (?:think|name|guess|tell me|try|see why|figure|find|spot|work out|come up)|"
    r"what do you think|would you like|do you want (?:to|me)\b|is there anything else|any (?:other |more )?questions|"
    r"(?:now )?it'?s your turn|your turn\b|try (?:it|this|one) (?:yourself|on your own)|how about you try|"
    r"tiene sentido|puedes (?:pensar|nombrar|adivinar|decirme|intentar|ver)|qu[eé] (?:crees|piensas)|te gustar[ií]a|"
    r"quieres (?:que|saber|intentar|probar)|hay algo m[aá]s|alguna (?:otra )?pregunta|ahora (?:es )?tu turno)", _I)

_EXTRA = re.compile(
    r"(?:fun fact|did you know|interestingly|an interesting fact|here'?s (?:a fun|an interesting) fact|"
    r"dato curioso|sab[ií]as que|curiosamente|un dato interesante)", _I)

_ANALOGY_START = re.compile(
    r"(?:think of (?:it|this|that|them|these|the|a|an|your|how|its)\b|think about it\b|imagine\b|imag[ií]nate\b|imagina\b|"
    r"picture (?:this|it|a|an|the|yourself|your)\b|it'?s (?:a bit |kind of |sort of |just |much |almost )?like\b|"
    r"this is (?:a bit |kind of |sort of |just |much )?like\b|that'?s (?:a bit |kind of |just )?like\b|just (?:like|as)\b|"
    r"much like\b|like how\b|similarly\b|in a similar way\b|in simpler terms\b|to put it simply\b|"
    r"an? (?:good |simple |easy |helpful |fun |everyday |useful )?(?:analogy|comparison)\b|"
    r"a (?:good|simple|easy|helpful|fun) way to (?:think|picture|remember|understand)\b|"
    r"piensa (?:en|que)\b|es como\b|esto es como\b|es parecido a\b|al igual que\b|igual que\b|de (?:manera|forma) similar\b|"
    r"como cuando\b|en t[eé]rminos (?:m[aá]s )?simples\b|una (?:buena |simple )?(?:analog[ií]a|comparaci[oó]n)\b)", _I)
_ANALOGY_ANY = re.compile(r"\b(?:imagine|imagina|imag[ií]nate|analog(?:y|ies)|analog[ií]a)\b|\bthink of (?:it|this|them) (?:as|like)\b|"
                          r"\b(?:is|are|works) (?:just |a bit |kind of |sort of |much )?like (?:a|an|the|your)\b|"
                          r"\b(?:es|son|funciona) como (?:un|una|el|la|tu)\b", _I)

_EXAMPLE_START = re.compile(
    r"(?:for example\b|for instance\b|e\.g\.|example\s*:|here'?s an example\b|as an example\b|to illustrate\b|"
    r"an? (?:common|good|great|classic|well-known|famous|simple|everyday|real-life|real-world|perfect|typical) example\b|"
    r"to make (?:it|this) (?:even )?clearer\b|let'?s (?:consider|look at|take|illustrate|imagine|explore|see (?:an|how)|"
    r"try an example|think about)\b|let us consider\b|"
    r"consider (?:a|an|the|this|how|what)\b|por ejemplo\b|un ejemplo\b|ejemplo\s*:|otro ejemplo\b|como ejemplo\b|"
    r"para ilustrar\b|para que quede (?:m[aá]s )?claro\b|consideremos\b|veamos (?:un|c[oó]mo)\b|tomemos\b|pensemos en\b)", _I)
_EXAMPLE_MID = re.compile(r"\b(?:is|are|es|son)\s+(?:an?|un|una|another|otro)\s+(?:[\w-]+\s+){0,2}(?:examples?|ejemplos?)\s+(?:of|de)\b", _I)

_LOCALITY = re.compile(
    r"\bin your (?:city|town|community|country|state|region|neighbou?rhood|area)\b|"
    r"\b(?:a|your|the) local (?:market|shop|store|festival|dish|farm|field|bazaar)\b|"
    r"\ben tu (?:ciudad|pueblo|comunidad|pa[ií]s|regi[oó]n|estado|barrio|zona)\b|\bmercado local\b", _I)

# ------------------------------------------------------------------ what the question asks

# Request detector over the QUESTION (v3, referee E round 2): an add-on kind the student asked for is not removed.
_ASKS_EXAMPLE = re.compile(
    r"\b(?:examples?|ejemplos?|instances?|illustrat\w*|ilustra\w*|such as|show me|list|enumera\w*|menciona\w*|n[oó]mbra\w*)\b|"
    r"\b(?:give|name|tell) (?:me )?(?:one|an?|some|two|three|\d+)\b|\bdame (?:uno|una|unos|unas|dos|tres|\d+)\b", _I)
_ASKS_METHOD = re.compile(
    r"\bhow (?:do|can|would|should|did) (?:i|you|we)\b|\bhow to\b|\bsteps?\b|\bmethod\b|\bprocedure\b|\bpasos?\b|"
    r"\bc[oó]mo (?:se|puedo|encuentro|hago|calculo|resuelvo|encontrar|hacer)\b", _I)
_ASKS_EXTRA = re.compile(
    r"\b(?:fun fact|interesting|curious|trivia|tell me more|something else|more about|too|also|"
    r"dato curioso|curios\w*|interesante|adem[aá]s|tambi[eé]n)\b", _I)
_ASKS_ANALOGY = re.compile(
    r"\b(?:analog\w*|compar\w*|contrast\w*|similarit\w*|like i'?m \w+|as if i\b|stor(?:y|ies)|cuento|historia|como si|"
    r"simple terms|explain (?:it )?simply|como a un niñ[oa])", _I)
_ASKS_LOCAL = re.compile(
    r"\b(?:in|from|around) (?:my|our) (?:village|town|city|area|country|state|region|community)\b|\bfor me\b|\bnear me\b|"
    r"\bwhere i live\b|\ben mi (?:pueblo|ciudad|comunidad|pa[ií]s|regi[oó]n|aldea)\b|\bpara m[ií]\b|\bdonde vivo\b", _I)
_OPEN = re.compile(r"\b(?:tell me about|describe|what do you know about|h[aá]blame (?:de|sobre)|cu[eé]ntame (?:de|sobre)|describe)\b", _I)
_PART_SPLIT = re.compile(
    r"(?:,?\s+and\s+|,?\s+y\s+|;\s*|\?\s+)(?=(?:when|where|who|why|how|what|which|in what|cu[aá]ndo|d[oó]nde|qui[eé]n|"
    r"por qu[eé]|c[oó]mo|qu[eé]|cu[aá]nt|en qu[eé])\b)", _I)
_SHAPE_YEAR = re.compile(r"\b(?:when|what year|which year|cu[aá]ndo|qu[eé] a[ñn]o)\b", _I)
_SHAPE_NUMBER = re.compile(r"\b(?:how (?:many|much|tall|far|old|long|big|deep|high)|population|cu[aá]nt[oa]s?|qu[eé] tan)\b", _I)
_SHAPE_PLACE_PERSON = re.compile(r"\b(?:where|who|d[oó]nde|qui[eé]n)\b", _I)
_ASKS_CHECK = re.compile(r"\b(?:check|verify|confirm|prove|comprueba\w*|verifica\w*|demuestra\w*)\b", _I)
_ASKS_DEFINITION = re.compile(
    r"\b(?:what (?:is|are|was|were|does|do)\b|what'?s\b|define|definition|meaning|mean\b|difference between|"
    r"qu[eé] (?:es|son|fue|fueron|significa|hace|hacen)\b|diferencia entre|significado)", _I)
_ASKS_NUMBER = re.compile(r"\d|\bhow (?:much|many)\b|\bcalculate\b|\bsolve\b|cu[aá]nt[oa]s?\b|\bcalcula\b|\bresuelve\b", _I)
_STOP = {"what", "which", "does", "there", "their", "about", "explain", "difference", "between", "main", "each", "give",
         "example", "examples", "with", "using", "from", "that", "this", "these", "those", "have", "when", "where", "your",
         "tell", "please", "fast", "whom", "whose", "were", "also", "make", "made", "take", "takes", "find", "know", "mean",
         "means", "many", "much", "some", "more", "most", "other", "into", "mine", "like", "just", "very", "steps", "step",
         "fact", "interesting", "something", "story", "compare", "used", "uses", "would", "could", "should", "will", "after",
         "before", "then", "them", "they", "name", "list", "show", "three", "four", "five", "first", "second", "happen",
         "happens", "work", "works", "called", "cuál", "cual", "cuáles", "cuándo", "cuando", "dónde", "donde", "quién",
         "quien", "entre", "diferencia", "para", "como", "cómo", "sobre", "dame", "explica", "explícame", "háblame",
         "cuéntame", "también", "además", "ejemplo", "ejemplos", "dato", "curioso", "cuántos", "cuántas", "cuánto", "tiene",
         "tienen", "hace", "hacen", "pasa", "pasaría", "unos", "unas", "este", "esta", "esto", "estos", "muy", "menos",
         "encuentro", "nómbralos", "compara", "porque", "qué"}

# ------------------------------------------------------------------ protections

_RESULT = re.compile(
    r"=\s*[-−]?[\d$\\(]|\b[a-z]\s*=\s*\S|\bthe answer is\b|\banswer\s*:|\bla respuesta es\b|\brespuesta\s*:|"
    r"\b(?:so|therefore|thus|hence|in total|entonces|por lo tanto|as[ií] que|en total)\b[^.!?]*\d|"
    r"\$[^$\n]+\$|\\\(", _I)
_DEF_VERB = r"(?:is|are|was|were|means|refers to|describes|stands for|is called|responsible for|produces?|generates?|converts?|" \
            r"es|son|fue|significa|se refiere|se llama|produce|genera|convierte)"
# "A cell is like a tiny city": the asked word is the subject of a comparison, so the overlap does not make it needed.
_COMPARE_AFTER = re.compile(r"^[\w']*\s+(?:is|are|es|son|works|funciona)\s+(?:just |a bit |kind of |sort of |much )?"
                            r"(?:like|similar|como|parecid)", _I)

_GREETING = re.compile(
    r"^(?:(?:hi|hello|hey|hola|dear|greetings)\b|"
    r"(?:what an? |that'?s an? |such an? |qu[eé] |una |muy )?(?:great|good|excellent|wonderful|fantastic|awesome|"
    r"interesting|buena|buen[ií]sima|excelente|gran|interesante)\s+(?:question|pregunta)\b|"
    r"(?:sure|of course|absolutely|certainly|claro(?: que s[ií])?|por supuesto)\b[^.!?]{0,30}[.!?]?$)", _I)

_LEAD = re.compile(r"^(?:(?:so|now|and|also|here|well|then|but|ahora|entonces|as[ií] que|y|tambi[eé]n|bueno|pues|pero)\s*,?\s+)", _I)
_PREFIX = re.compile(r"^[\s>#]*(?:(?:[-*•+]|\d{1,3}[.)]|[a-zA-Z][.)])\s+)?[\"'“‘(\[]*[¿¡]?\s*")
_LIST_MARK = re.compile(r"^(\s*(?:[-*•+]|\d{1,3}[.)]|[a-zA-Z][.)])[ \t]+)")

# ------------------------------------------------------------------ structure

_PROTECT = re.compile(r"```.*?(?:```|\Z)|\$\$.*?(?:\$\$|\Z)|\\\[.*?(?:\\\]|\Z)", re.S)
_PH_OPEN, _PH_CLOSE = "", ""
_PH = re.compile(_PH_OPEN + r"(\d+)" + _PH_CLOSE)
_SEP = re.compile(
    r"(\n[ \t]*\n\s*"                                                   # blank line: new paragraph
    r"|\n(?=[ \t]*(?:[-*•+]|\d{1,3}[.)]|[a-zA-Z][.)])[ \t]+)"           # list item
    r"|\n(?=[ \t]*" + _PH_OPEN + r")"                                   # protected block starts
    r"|(?<=" + _PH_CLOSE + r")[ \t]*\n)")                              # protected block ends
_END = re.compile(r"[.!?…]+[\"'”’)\]*_`]*(?=\s|$)")
_ABBR = {"e.g", "i.e", "etc", "vs", "dr", "mr", "mrs", "ms", "st", "approx", "aprox", "p.ej", "sr", "sra", "no",
         "fig", "eq", "cf", "ca", "pág", "pag", "núm", "ej"}
_NEXT_OK = re.compile(r"\s*(?:$|[A-ZÁÉÍÓÚÑÜ0-9¿¡*_\"'“‘(\[$\\" + _PH_OPEN + r"])")


def _sentences(body: str) -> list[str]:
    """Split one block into sentences; the pieces concatenate back to the block exactly."""
    out, last = [], 0
    for m in _END.finditer(body):
        end = m.end()
        word = re.search(r"([\wáéíóúñü.]+)\.+$", body[last:m.start() + 1].rstrip("\"'”’)]*_`"))
        if m.group().startswith(".") and word:
            w = word.group(1).lower().rstrip(".")
            if w in _ABBR or (len(w) == 1 and w.isalpha()):
                continue
        if not _NEXT_OK.match(body[end:]):
            continue
        out.append(body[last:end])
        last = end
    if body[last:]:
        out.append(body[last:])
    return out


def _norm(s: str) -> str:
    t = re.sub(r"\*\*|__", "", s).replace("’", "'")
    t = _PREFIX.sub("", t, count=1)
    return _LEAD.sub("", t, count=1)


def _words(s: str) -> list[str]:
    return re.findall(r"[^\W\d_]+", s)


def _substantive(s: str) -> bool:
    t = re.sub(r"\*\*|__", "", s).strip()
    if not t or t.startswith("#"):
        return False
    if _PH.search(t) or re.search(r"\d", t):
        return True
    n = _norm(t)
    if _GREETING.match(n):
        return False
    return len(_words(n)) >= 2


def _needed(s: str, ctx: dict) -> bool:
    """Keep-when-in-doubt: the sentence may answer part of the question."""
    t = s.replace("’", "'")
    rx = ctx["content_rx"]
    if rx is not None:
        for m in rx.finditer(t):
            if not _COMPARE_AFTER.match(t[m.start():]):
                return True
    for n in ctx["q_numbers"]:
        if re.search(r"(?<![\d.,])" + re.escape(n) + r"(?![\d])", t):
            return True
    if ctx["multipart"]:
        if ctx["shape_year"] and re.search(r"\b(?:1\d{3}|20\d{2})\b", t):
            return True
        if ctx["shape_number"] and re.search(r"\d", t):
            return True
        if ctx["shape_name"] and re.search(r"(?<![.!?]\s)(?<!^)\b[A-ZÁÉÍÓÚÑ][\wáéíóúñ]+", t):
            return True
    return False


def _states_result(s: str, ctx: dict) -> bool:
    """A result: a formula or result phrase, or a number the question did not contain."""
    if _RESULT.search(s.replace("’", "'")):
        return True
    return any(n not in ctx["q_numbers"] for n in re.findall(r"\d+(?:[.,]\d+)?", s))


def _protected(s: str, ctx: dict) -> bool:
    return bool(_PH.search(s) or _RESULT.search(s.replace("’", "'")))


def _classify(s: str, ctx: dict) -> tuple[str, str] | None:
    n = _norm(s)
    if not re.search(r"\w", n):
        return None
    for kind, start_rx, any_rx in (("self_check", _SELF_CHECK, None), ("question_back", _QUESTION_BACK, None),
                                   ("extra", _EXTRA, None), ("analogy", _ANALOGY_START, _ANALOGY_ANY),
                                   ("example", _EXAMPLE_START, _EXAMPLE_MID)):
        if kind in ctx["keep"]:
            continue
        m = start_rx.match(n) or (any_rx.search(n) if any_rx else None)
        if m and kind == "question_back" and "?" not in s:
            continue                                   # a question back is a question: "Puedes ver ..." is a statement
        if m:
            return kind, m.group(0)
    if "local" not in ctx["keep"]:
        rx = ctx["local_rx"]
        m = (rx.search(s) if rx else None) or (None if _LOCALITY.search(ctx["q"]) else _LOCALITY.search(s))
        if not m and ctx["rupee"]:
            m = re.search(r"₹", s)
        if m:
            return "local", m.group(0)
    return None


def _context(q: str, local_terms: Iterable[str]) -> dict:
    keep = set()
    open_q = bool(_OPEN.search(q))
    named = bool(re.search(r"(?<=[\w,;:] )[A-ZÁÉÍÓÚÑ][\wáéíóúñ]+", q))      # a capitalised word after the first
    if _ASKS_EXAMPLE.search(q) or _ASKS_METHOD.search(q) or open_q:
        keep |= {"example"}
    if _ASKS_EXAMPLE.search(q):
        keep |= {"analogy", "local"}
    if _ASKS_ANALOGY.search(q):
        keep.add("analogy")
    if _ASKS_EXTRA.search(q) or open_q:
        keep.add("extra")
    if _ASKS_LOCAL.search(q) or named or open_q:
        keep.add("local")
    if _ASKS_CHECK.search(q):
        keep.add("self_check")
    ql = q.lower()
    terms = sorted({t.strip() for t in (local_terms or ()) if isinstance(t, str) and len(t.strip()) >= 3
                    and t.strip().lower() not in ql}, key=len, reverse=True)
    local_rx = re.compile(r"\b(?:" + "|".join(re.escape(t) for t in terms) + r")\w*", _I) if terms else None
    stems = set()
    for w in _words(ql):
        if len(w) < 4 or w in _STOP:
            continue
        stems.add(w[:-1] if len(w) > 4 and w.endswith("s") else w)
    content_rx = re.compile(r"\b(?:" + "|".join(sorted((re.escape(x) for x in stems), key=len, reverse=True)) + r")[\w']*",
                            _I) if stems else None
    parts = [x for x in _PART_SPLIT.split(q) if x.strip()]
    later = " ".join(parts[1:])
    return {"keep": keep, "local_rx": local_rx, "content_rx": content_rx, "q": q,
            "def_q": bool(_ASKS_DEFINITION.search(q)),
            "q_numbers": set(re.findall(r"\d+(?:[.,]\d+)?", q)),
            "multipart": len(parts) >= 2,
            "shape_year": bool(_SHAPE_YEAR.search(later)), "shape_number": bool(_SHAPE_NUMBER.search(later)),
            "shape_name": bool(_SHAPE_PLACE_PERSON.search(later)),
            "rupee": "₹" not in q and "rupee" not in ql, "numeric": bool(_ASKS_NUMBER.search(q))}


def guard_reply(reply: str, question: str = "", local_terms: Iterable[str] = ()) -> GuardResult:
    """Remove prompt-requested add-on sentences from a model reply. See the module docstring."""
    if not isinstance(reply, str):
        raise TypeError("reply must be a str")
    if not reply.strip():
        return GuardResult(reply, ())
    q = question if isinstance(question, str) else ""
    ctx = _context(q, local_terms)

    protected: list[str] = []

    def _stash(m: re.Match[str]) -> str:
        protected.append(m.group(0))
        return f"{_PH_OPEN}{len(protected) - 1}{_PH_CLOSE}"

    def _restore(t: str) -> str:
        return _PH.sub(lambda m: protected[int(m.group(1))], t)

    work = _PROTECT.sub(_stash, reply)
    pieces = _SEP.split(work)
    out: list[str] = []
    removed: list[Removed] = []
    seen = False          # the first substantive sentence has been kept
    protect_next = False  # that first sentence was short: the next one is part of the direct answer
    answered = False      # an answer has been given (gates self-check and question-back removal)
    for idx in range(0, len(pieces), 2):
        block = pieces[idx]
        sep = pieces[idx - 1] if idx else ""
        if not block.strip() or _PH.fullmatch(block.strip()):
            out.append(sep + block)
            if block.strip():
                seen = answered = True
            continue
        lm = _LIST_MARK.match(block)
        prefix = lm.group(1) if lm else ""
        kept: list[str] = []
        dropped = False
        for s in _sentences(block[len(prefix):]):
            hit = None
            if seen and not protect_next and not lm and not _protected(s, ctx):
                hit = _classify(s, ctx)
                if hit and hit[0] in _ANSWER_GATED and not answered:
                    hit = None
                if hit and hit[0] != "question_back" and _needed(s, ctx):
                    hit = None                         # keep when in doubt: it may answer part of the question
            if hit:
                removed.append(Removed(hit[0], hit[1], _restore(s).strip()))
                dropped = True
                continue
            kept.append(s)
            if not s.strip():
                continue
            if not seen:
                if _substantive(s):
                    seen = True
                    protect_next = (ctx["def_q"] and len(_words(_norm(s))) <= 6
                                    and bool(re.search(r"\b" + _DEF_VERB + r"\b", s, _I)))
                    answered = answered or not ctx["numeric"] or _states_result(s, ctx)
            else:
                protect_next = False
                if not ctx["numeric"] or _states_result(s, ctx) or _PH.search(s):
                    answered = True
        if not dropped:
            out.append(sep + block)
            continue
        text = "".join(kept).strip()
        if text:
            out.append(sep + prefix + text)

    if not removed:
        return GuardResult(reply, ())
    result = re.sub(r"\n{3,}", "\n\n", "".join(out)).strip()
    result = _restore(result)
    if not re.search(r"[^\W_]", result):
        return GuardResult(reply, ())
    return GuardResult(result, tuple(removed))
