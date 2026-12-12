"""Opening lines that talk ABOUT the student instead of TO the student are removed in code.

The prompt tells the tutor who the student is. A 2B model sometimes echoes that header as its first sentence:
"Nakato Achieng, learning from real-life examples like the tomato plant ..., would be fascinated by how plants grow."
(the development box hand test, 2026-11-15) or "Let's consider Emma's question ..." (2026-11-12). The rest of the answer is fine.
The model does not follow an instruction not to, so the sentence is fixed after the answer is complete:

- the first sentence uses the student's name in the third person ("Emma's question", "Nakato ... would be fascinated"):
  it is about the student, so it is dropped;
- a plain greeting followed by the answer ("Emma, gravity is ..."): only the name is taken off;
- a greeting that speaks to the student ("Great question, Emma!", "Nakato, you will love this") is kept, and a greeting with
  the full name keeps only the first name ("Nakato Achieng, learning about plants is ..." becomes "Nakato, learning ...");
- nothing changes when the rest would be too short to stand as an answer.
Switch off with OKAE_POLISH_NAME_OPENER=0."""
from __future__ import annotations

import os
import re
from collections.abc import Callable

_SECOND_PERSON = re.compile(r"\b(?:you|your|yours|you're|yourself|you'll|you've|you'd)\b", re.IGNORECASE)
_SENTENCE_END = re.compile(r"(?<=[.!?])[\"')\]]*\s+|\n+")
_MIN_REST = 40


def _first_sentence(text: str) -> tuple[str, str]:
    m = _SENTENCE_END.search(text)
    if not m:
        return text, ""
    return text[:m.start()], text[m.end():]


def fix_name_opener(text: str, student_name: str | None) -> str:
    """The reply without an opening sentence that describes the student in the third person."""
    if not text or not student_name or os.environ.get("OKAE_POLISH_NAME_OPENER", "1") == "0":
        return text
    tokens = [t for t in re.findall(r"[^\W\d_]{2,}", student_name, flags=re.UNICODE)]
    if not tokens:
        return text
    lead = len(text) - len(text.lstrip())
    body = text[lead:]
    first, rest = _first_sentence(body)
    name_pat = r"(?:" + "|".join(re.escape(t) for t in tokens) + r")"
    names = r"\b" + name_pat + r"(?:\s+" + name_pat + r")*\b"
    if not re.search(names, first, re.IGNORECASE):
        return text
    possessive = re.search(names + r"['’]s\b", first, re.IGNORECASE)
    third = re.match(r"\s*" + names + r"\s*(?:,[^,]{1,240},)?\s*(?:would|will|might|may|could|can|is|was|has|loves|likes|"
                     r"enjoys|learns|wants|prefers|needs|seems)\b", first, re.IGNORECASE)
    if possessive or third:
        if len(rest.strip()) < _MIN_REST:
            return text
        return text[:lead] + rest.lstrip()
    full = re.match(r"(\s*(?:(?:hi|hello|hey|dear)\s+)?)(" + names + r")(\s*[,!:])", body, re.IGNORECASE)
    if full and len(full.group(2).split()) > 1:
        # A greeting with the full name ("Nakato Achieng, learning about plants is ..."): a tutor says the first name.
        first_name = full.group(2).split()[0]
        return text[:lead] + full.group(1) + first_name + body[full.end(2):]
    if _SECOND_PERSON.search(first):
        return text
    greet = re.match(r"\s*(?:(?:hi|hello|hey|dear)\s+)?" + names + r"\s*[,!:]\s+([^\W\d_][\w'-]*)", first, re.IGNORECASE)
    if greet and not greet.group(1).lower().endswith("ing"):
        # A greeting followed by the answer itself: keep the sentence, drop the name.
        kept = first[greet.start(1):]
        sep = body[len(first):len(body) - len(rest)]
        return text[:lead] + kept[0].upper() + kept[1:] + sep + rest
    return text


# ---------------------------------------------------------------- verdict word and remarks about the question
# A 2B model's leading "Yes" cannot be trusted (measured 2026-12-10: 7 of 9 were wrong, usually "Yes," followed by the
# fact that says no). The fact that follows is what teaches, so on a yes/no question the verdict word is taken off.
# "No" is left alone. Remarks that open with "I notice ..." talk about the question instead of answering it.
# Switch both off with OKAE_POLISH_OPENERS=0.
_YES_NO_Q = re.compile(
    r"^\W*(?:is|are|am|was|were|do|does|did|can|could|will|would|should|has|have|if|must|may)\b|"
    r"(?:,\s*(?:right|correct|true|verdad|cierto|no)\s*\?\s*$)|"
    r"(?:\b(?:verdad|cierto)\s*\??\s*$)|^\W*(?:es|son|está|puede|se puede|tiene|hay)\b|^\s*¿\s*(?:es|son|está|puede|"
    r"se puede|tiene|hay|mi|el|la)\b", re.IGNORECASE)
_YES_LEAD = re.compile(r"^(\s*)(?:\*\*)?(?:yes|sí)(?:\*\*)?\s*(?:[,.:;!]|—|–)\s*", re.IGNORECASE)
_META_LEAD = re.compile(r"^\s*I (?:notice|see) (?:that )?(?:the|your|this) (?:question|curriculum|context)", re.IGNORECASE)


def _openers_on() -> bool:
    return os.environ.get("OKAE_POLISH_OPENERS", "1") != "0"


def fix_verdict_opener(question: str, text: str) -> str:
    """The reply without a leading "Yes"/"Sí" on a yes/no question, when a full statement follows it."""
    if not text or not question or not _openers_on() or not _YES_NO_Q.search(question.strip()):
        return text
    m = _YES_LEAD.match(text)
    if not m:
        return text
    rest = text[m.end():].lstrip()
    first, _ = _first_sentence(rest)
    if len(first.strip()) < 25 or re.match(r"(?:\*\*)?(?:why|because|step|porque|paso|por qué)\b", first, re.IGNORECASE):
        return text
    return rest[0].upper() + rest[1:]


def fix_meta_opener(text: str) -> str:
    """The reply without a first sentence that remarks on the question, when an answer follows it."""
    if not text or not _openers_on() or not _META_LEAD.match(text):
        return text
    _, rest = _first_sentence(text.lstrip())
    return rest.lstrip() if len(rest.strip()) >= _MIN_REST else text


# ---------------------------------------------------------------- talk about the task, add-ons, and retrieval jargon
# Sealed set, 2026-12-11 (200 questions, edition C1): 29 of 55 major errors were a right answer spoiled by an added
# practice problem, offer or check; many replies opened by narrating the task ("I notice you asked in Spanish", "Based
# on the curriculum context") or named the retrieval ("curriculum chunks"). The 3B model does not follow an
# instruction not to, so the finished reply is cleaned in code. Switch off with OKAE_POLISH_ADDONS=0.
_TASK_TALK = re.compile(
    r"^\s*(?:"
    r"I (?:notice|see) (?:that )?(?:the|your|this|you)\b|"
    r"(?:(?:First|Then|Next|Now),? )?I(?:'|’)ll (?:answer|explain|respond|keep|give|walk|follow|break|use|provide|reply|write|"
    r"state)\b|"
    r"(?:(?:First|Then|Next|Now),? )?I will (?:answer|explain|respond|keep|give|provide|reply|state)\b|"
    r"(?:First,? )?I need to check\b|"
    r"The question (?:asks|is asking|is about)\b|"
    r"(?:Based on|According to|Using|From) the (?:provided |given |retrieved )?curriculum\b|"
    r"The answer comes (?:directly )?from the curriculum\b|"
    r"Since the curriculum (?:context|chunks?|material)\b|"
    r"Your student profile\b|"
    r"Here is (?:the|a) (?:factual|clear|simple) answer\b"
    r")", re.IGNORECASE)
_JARGON: list[tuple[re.Pattern[str], str | Callable[[re.Match[str]], str]]] = [
    (re.compile(r"\b(?:curriculum )?chunks? c\d{1,2}(?:(?:, | and | & | y )c\d{1,2})+\b", re.I), "the textbook"),
    (re.compile(r"(?m)(^[-*\s]*|[.:]\s+)(?:curriculum )?chunk c?\d{1,2}\b"), lambda m: m.group(1) + "The textbook"),
    (re.compile(r"(?m)(^[-*\s]*|[.:]\s+)(?:Curriculum )?Chunk c?\d{1,2}\b"), lambda m: m.group(1) + "The textbook"),
    (re.compile(r"\b(?:curriculum )?chunk c\d{1,2}\b", re.I), "the textbook"),
    (re.compile(r"\s*\((?:as )?(?:described|stated|mentioned|noted|given) in (?:your |the )?(?:curriculum(?: (?:chunks?|context|"
                r"passages?|excerpts?|material))?|(?:given |provided )?(?:passages?|chunks?|excerpts?))\)", re.I), ""),
    (re.compile(r"\bthe curriculum[- ]grounded source\b", re.I), "the textbook"),
    (re.compile(r"\bthe curriculum (?:chunks?|context|passages?|excerpts?)(?: you provided| provided)?\b", re.I), "the textbook"),
    (re.compile(r"\bcurriculum[- ]grounded\b", re.I), "textbook"),
    (re.compile(r"\s*\((?:see |as described in |like those described in )?c\d{1,2}\)", re.I), ""),
    (re.compile(r"\b(?:like|as) those described in c\d{1,2}\b", re.I), ""),
]
# a closing paragraph that only describes the reply's own sources
_SELF_TALK = re.compile(r"^\s*(?:\*\*)?(?:this|these|the (?:above )?(?:answer|explanation|summary)|all of this)\b[^\n]{0,80}?"
                        r"\b(?:(?:given|provided|retrieved) (?:passages?|chunks?|excerpts?|context)|curriculum (?:chunks?|context)|"
                        r"(?:figure|image|table|diagram|text) provided|"
                        r"no invented (?:details|facts))\b", re.IGNORECASE)
_ADDON_PARA = re.compile(
    r"^\s*(?:\*\*|#+\s*)?(?:would you like|do you want|want to try|shall we|if you(?:'|’)d like|if you want to practi[cs]e|"
    r"(?:similar )?practice (?:problem|question|exercise)|try this|your turn|now you try|quick practice|"
    r"follow[- ]up (?:question|problem)|"
    r"¿quieres|¿te gustaría|si quieres practicar|problema de práctica|ejercicio de práctica|práctica similar|"
    r"(?:ejercicio|problema) similar|ahora intenta)", re.IGNORECASE)
_CHECK_LINE = re.compile(r"^\s*\(?(?:\*\*)?(?:sanity check|check|quick check|plug back in|verification|verify|comprobación|"
                         r"comprobar|verificación)(?:\*\*)?\s*[:：]", re.IGNORECASE)
# Graded run, 8 GB model settings, 2026-12-11: replies carried the model's own working notes. Each rule below is general; the
# cases are in tests/test_answer_text_cleanup_1211.py.
# a check line that only says the reply matches its sources ("coincide con los textos de la curriculo chunk c01")
_SOURCE_CHECK = re.compile(r"\b(?:textbooks?|libros? de texto|textos?|curricul\w*|currícul\w*|chunks?|c\d{2}|"
                           r"source|fuentes?|material de estudio)\b", re.IGNORECASE)
# an echo of the instruction appended to the student's turn, or a line that names the prompt's own sections
_INSTR_LINE = re.compile(
    r"^\s*[(*_]*\s*(?:respond[ae]?|responder|answer|reply)\s+(?:solo|sólo|only)\s+(?:en|in)\s+"
    r"(?:español|spanish|english|inglés)\s*\.?\s*[)*_]*\s*$", re.IGNORECASE)
_PROMPT_NAMING = re.compile(r"\bMODE (?:instructions?|requirements?|rules?)\b|\bANSWER RULES\b|"
                            r"\bas required by the (?:mode|instructions|rules)\b", re.IGNORECASE)
# a closing section in which the reply grades itself ("Why this works:", then bullets about the student and the rules)
_META_SECTION = re.compile(r"^\s*[*_#\s]*(?:why this (?:works|answer works|is a good answer)|how this answer|"
                           r"notes? (?:on|about) (?:this|the) answer|por qué (?:esto )?funciona)\b", re.IGNORECASE)
# ... only when it talks about the reply, the student or the rules ("Why this works: it reflects how ..." is content)
_SECTION_META = re.compile(r"\bstudents?\b|\binvented\b|commentary|directly answers|disallowed|\bMODE\b|estudiante")
# a whole paragraph that is a Note about the sources, the student profile or the reply itself (a safety note is kept)
_NOTE_PARA = re.compile(r"^\s*[*_(]*\s*(?:note|nota)\s*[:：]", re.IGNORECASE)
_NOTE_META = re.compile(r"textbook|libro de texto|\btextos?\b|curricul|currícul|provided (?:text|passages?|excerpts?|context)|"
                        r"\b(?:the|this) answer\b|\bassum|\bI(?:'|’)m\b|\bI am\b|\bI(?:'|’)ll\b|age[- ]appropriate|"
                        r"\bgrade \d|\bgrado \d|California|estudiante de|en la práctica|se usarán", re.IGNORECASE)
# step lines that are the model's plan, not the answer ("Step 1: Explain the basic biology – when cells ...",
# "*Paso 1:* Definir qué es un impuesto según la cita del texto.", a closing "Step 4: Verify the facts.")
_PLAN_VERB = (r"(?:define|explain|identify|describe|state|connect|summari[sz]e|mention|list|cite|definir|explicar|"
              r"identificar|describir|mencionar|resumir|citar|conectar|relacionar)")
_STEP_HEAD = r"[*_]*(?:step|paso)\s*\d+\s*[:.]\s*[*_]*\s*"
_PLAN_DASH = re.compile(r"(?im)^([ \t]*)[*_]?" + _STEP_HEAD + _PLAN_VERB + r"\b[^–—\n]{0,60}?\s[–—]\s+([^\n]+?)[*_]?([ \t]*)$")
_PLAN_ONLY = re.compile(r"^\s*" + _STEP_HEAD + _PLAN_VERB + r"\b[^\n\d=]*$", re.IGNORECASE)
_DANGLING_STEP = re.compile(r"^\s*" + _STEP_HEAD + r"(?:verify|check|confirm|review|double[- ]check|verificar|comprobar|"
                            r"revisar|verifica|comprueba)\b[^\n\d=]{0,40}$", re.IGNORECASE)


_MIN_ANSWER = 12                                     # "Lima." alone is too short; "La capital de Perú es Lima." is an answer


def _addons_on() -> bool:
    return os.environ.get("OKAE_POLISH_ADDONS", "1") != "0"


def strip_addons(question: str, text: str, *, keep_checks: bool) -> str:
    """The reply without opening task talk, trailing offers and practice items, retrieval jargon, and (unless
    keep_checks) check lines. If cleaning would leave under 12 characters, the original is returned."""
    if not text or not _addons_on():
        return text
    out = text
    for _ in range(2):                                     # at most two narrating sentences at the start
        if not _TASK_TALK.match(out):
            break
        first, rest = _first_sentence(out.lstrip())
        if len(rest.strip()) < _MIN_ANSWER:
            break
        out = rest.lstrip()
    # lines: instruction echoes, lines naming the prompt, check lines that only cite the sources (before the jargon
    # rewrite turns "chunk c01" into "the textbook")
    out = "\n".join(ln for ln in out.split("\n")
                    if not (_INSTR_LINE.match(ln) or (len(ln) <= 200 and _PROMPT_NAMING.search(ln))
                            or (_CHECK_LINE.match(ln) and _SOURCE_CHECK.search(ln))))
    out = _PLAN_DASH.sub(lambda m: m.group(1) + m.group(2)[:1].upper() + m.group(2)[1:] + m.group(3), out)
    for pat, rep in _JARGON:
        out = pat.sub(rep, out)
    paras = re.split(r"\n[ \t]*\n", out)
    # a self-grading section takes everything after it
    for i in range(1, len(paras)):
        if _META_SECTION.match(paras[i]) and (_NOTE_META.search(paras[i]) or _SECTION_META.search(paras[i])):
            paras = paras[:i]
            break
    paras = [p for i, p in enumerate(paras)
             if i == 0 or not (
                 (_NOTE_PARA.match(p) and _NOTE_META.search(p))
                 or all(_PLAN_ONLY.match(ln) for ln in p.split("\n") if ln.strip()))]
    while len(paras) > 1 and (_ADDON_PARA.match(paras[-1]) or _SELF_TALK.match(paras[-1]) or _DANGLING_STEP.match(paras[-1])):
        paras.pop()
    # an add-on paragraph in the middle takes everything after it with it (practice item, its working, the offer)
    for i in range(1, len(paras)):
        if re.match(r"^\s*(?:\*\*)?(?:(?:similar )?practice (?:problem|question)|try this|your turn|problema de práctica|"
                    r"práctica similar)", paras[i], re.I):
            paras = paras[:i]
            break
    out = "\n\n".join(paras)
    if not keep_checks:
        out = "\n".join(ln for ln in out.split("\n") if not _CHECK_LINE.match(ln))
    # a final sentence that is only an offer ("Would you like ...?") on the last paragraph
    out = re.sub(r"(?:(?<=[.!])|(?<=\n))\s*(?:Would you like|Do you want|¿Quieres|¿Te gustaría)[^.!?\n]*\?\s*$", "", out.rstrip())
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    return out if len(out) >= _MIN_ANSWER else text


# A result-first headline that contradicts its own working (profile run 2026-12-11, P036: "**Respuesta:** 3.45 gramos."
# over working that ends "0.5 × 58.5 = 29.25 g"). The model wrote the line before computing it. When the headline is a
# short first line with exactly one number, that number appears nowhere in the working, and the working's last "= N"
# outside a check line is a different number, the headline takes N. Anything less clear is left as it is.
_HEADLINE_NUM = re.compile(r"(?<![\w.])-?\d+(?:[.,]\d+)?(?![\w.]*\d)")
_EQ_RESULT = re.compile(r"=\s*(-?\d+(?:[.,]\d+)?)(?![\d.,]*\d)")
_HEADLINE_CHECK_LINE = re.compile(r"^\W*(?:check|verify|verification|comprobaci[oó]n|verificaci[oó]n|comprueba|verifica)\b",
                         re.IGNORECASE)
_HEADLINE_MAX = 100


def _as_float(s: str):
    try:
        return float(s.replace(",", "."))
    except ValueError:
        return None


def fix_headline_number(text: str) -> str:
    """The reply with its first-line number replaced by the working's final "= N" when the two disagree (see above).
    Pure; returns the text unchanged on any doubt."""
    if not text or not text.strip():
        return text
    lines = text.split("\n")
    first_i = next((i for i, ln in enumerate(lines) if ln.strip()), None)
    if first_i is None:
        return text
    head = lines[first_i]
    if len(head.strip()) > _HEADLINE_MAX:
        return text
    nums = _HEADLINE_NUM.findall(head)
    if len(nums) != 1:
        return text
    rest_lines = lines[first_i + 1:]
    working = [ln for ln in rest_lines if not _HEADLINE_CHECK_LINE.match(ln.strip())]
    results = _EQ_RESULT.findall("\n".join(working))
    if not results:
        return text
    final, h = results[-1], nums[0]
    hv, fv = _as_float(h), _as_float(final)
    if hv is None or fv is None or abs(hv - fv) < 1e-9:
        return text
    rest = "\n".join(rest_lines)
    if re.search(r"(?<![\d.,])" + re.escape(h) + r"(?![\d]|[.,]\d)", rest):
        return text                       # the headline number is in the working: not clearly a contradiction
    lines[first_i] = _HEADLINE_NUM.sub(final, head, count=1)
    return "\n".join(lines)
