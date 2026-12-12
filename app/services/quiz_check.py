"""Drop quiz questions a child cannot answer because of their shape, not their content.

Seen on the development box (2026-11-06) from the 2B model:
- "Consider the addition table of 1: 1 + 0 = 1 / 1 + 1 = 2 / ..." (a table copied from the
  textbook, under a multiplication quiz, with nothing asked);
- "Explain the role of the single and double slash symbols () in chemical equations"
  (an empty bracket where a symbol was lost).

Each rule is narrow on purpose: a dropped good question costs the child a shorter quiz or a
regeneration, so only shapes that are never a usable question are caught. Content errors
(false premises) are the prompt's job; false arithmetic is arith_check's.
"""
from __future__ import annotations

import re

_TABLE_LINE = re.compile(r"^\s*[-*•]?\s*\(?\d+\)?\s*[+\-−×xX*·÷/]\s*\d+\s*=\s*\d*\s*$")
_EMPTY_PARENS = re.compile(r"\(\s*\)")
# Words that make a sentence ask for something, in English and Spanish. Matched anywhere, so a
# word problem that ends in a statement but says "find" or "how many" still counts.
_ASK_WORDS = frozenset("""
what how why which who whom whose when where find write explain solve calculate compute show
draw describe name list compare give complete fill use make identify convert simplify add
subtract multiply divide estimate predict classify label match choose circle tell state define
round order arrange measure count check prove justify sort select
qué que cómo como cuál cual cuáles cuánto cuanto cuántos cuantos cuánta cuántas dónde donde
cuándo cuando quién quien porqué calcula calcular suma sumar resta restar multiplica
multiplicar divide dividir escribe escribir explica explicar resuelve resolver encuentra halla
dibuja describe nombra compara da completa usa haz identifica convierte simplifica menciona
indica define elige di justifica ordena mide cuenta comprueba selecciona redondea estima
""".split())


# The answer key or the concept tag written into the question itself ("...(b) 5/6 x 3/4
# \nExpected: Correct simplification of each fraction", "(Concept: Multiplication)"), seen on
# The development box: the child would read the rubric. Cut at a line that starts the key; never mid-line,
# so "Write your answer: ___" is untouched.
_KEY_LEAK = re.compile(r"\n\s*(?:Expected(?:\s+answer)?|Answer\s+key|Rubric|Respuesta(?:\s+esperada)?)\s*:.*\Z",
                       re.S | re.I)
_CONCEPT_TAG = re.compile(r"\s*\((?:Concepts?|Conceptos?)\s*:[^)]*\)", re.I)


# The model's own note of what the question tests, left at the very end ("... (Find, Explain)", the development box,
# 2026-11-06). Only a parenthesis made of two or more task verbs is cut: a single "(Explain)" is an
# instruction to the child, and "(Jupiter, Saturn)" or "(Hint: ...)" carry content.
_TASK_VERBS = (r"(?:find|explain|identify|describe|calculate|compare|apply|analy[sz]e|recall|remember|understand|"
               r"evaluate|create|solve|define|list|name|encontrar|explicar|identificar|describir|calcular|comparar|"
               r"aplicar|analizar|recordar|comprender|evaluar|crear|resolver|definir|nombrar)")
_TASK_TAG = re.compile(r"\s*\(" + _TASK_VERBS + r"(?:\s*,\s*" + _TASK_VERBS + r")+\)\s*\Z", re.I)
# One part of a multi-part exercise copied on its own keeps its label ("(b) Explain why ..."). The label
# is cut only when no other label follows, so a real list ("(a) ... (b) ...", "a) ...\nb) ...") is untouched.
_LEAD_LABEL = re.compile(r"\A\s*(?:\([a-h]\)|[a-h]\))\s+")
_OTHER_LABEL = re.compile(r"(?<![\w(])\([a-h]\)|(?<![\w(])[a-h]\)(?=\s|\Z)")


def clean_question(text: str) -> str:
    """The question without a leaked answer key, concept or task tag, or a lone leading part label."""
    t = _KEY_LEAK.sub("", _CONCEPT_TAG.sub("", text or "")).strip()
    t = _TASK_TAG.sub("", t).strip()
    m = _LEAD_LABEL.match(t)
    if m and not _OTHER_LABEL.search(t, m.end()):
        t = t[m.end():].strip()
    return t


# A question that points at material the child is never shown ("the given table", "in the
# figure", "using a microscopic slide") or asks for a drawing in a text-answer quiz. The 2B model
# copies these from the textbook's exercise pages (the development box, 2026-11-06: 7 of 35 questions). A
# figure or table that is pasted into the question (several lines) is fine.
_MISSING_MATERIAL = re.compile(
    # "the table of 3" / "la tabla del 3" is a times table, not a pointer: a bare "the/la table"
    # only counts when it is not followed by of / de / del.
    r"\b(given|above|below|following|this|these)\s+(given\s+)?(figure|diagram|table|picture|chart|graph|image|"
    r"illustration|photo|photograph|map|slide|passage|text)s?\b|"
    r"\bthe\s+(figure|diagram|picture|chart|graph|image|illustration|photo|photograph|map|slide|passage)s?\b|"
    r"\bthe\s+table\b(?!\s+of\b)|"
    r"\b(in|from|using|see|refer to|according to)\s+(a\s+)?(figure|diagram|table|picture|chart|graph|map|"
    r"microscop\w+ (slide|observation))\b|"
    r"\b(la|las|el|en la|en el|de la|de el|seg[uú]n la|usando la|utilizando la)\s+(figura|diagrama|imagen|"
    r"gr[aá]fico|mapa|ilustraci[oó]n|fotograf[ií]a)s?\b|\b(la|en la|seg[uú]n la|usando la)\s+tabla\b(?!\s+(de|del)\b)|"
    r"\bpalabras dadas\b|\bfigura\b",
    re.I)
# A pointer at another part of the worksheet: each quiz question is shown alone, so "from part (a)",
# "the previous question" or "the table above" points at nothing (the development box, 2026-11-06). Narrow on
# purpose: "above 100 degrees", "what part of the plant", "the last planet" are real questions.
_CROSS_REF = re.compile(
    r"\bparts?\b\s*\(?[a-h]\)?(?=[\s,.;:)]|$)|"
    r"\b(previous|preceding|last|earlier|above)\s+(question|problem|exercise|part|answer|example)s?\b|"
    r"\b(table|figure|diagram|example|story|pattern|passage|list|problem|question|exercise|graph|chart)s?\b"
    r"[^.?!\n]{0,30}\babove\b(?!\s+(?:the\s+)?\d)|"
    r"\b(inciso|apartado|parte)\s*\(?[a-h]\)(?=[\s,.;:]|$)|"
    r"\b(pregunta|problema|ejercicio|inciso|ejemplo|tabla|figura)\s+anterior(es)?\b",
    re.I)
_DRAW = re.compile(r"^\s*(draw|sketch|trace|dibuja|dibujar|traza)\b", re.I)
# A lettered label that names nothing: "the brinjal plant (a) and explain", "long and narrow (a) and small and
# round (b)" (the development box, 2026-11-06). It is a callout to a figure the child never sees. A label that starts an
# item ("(a) 1/3 x 1/5, (b) ...", "(a) an element, (b) a compound") is a list and is fine, so the question is
# dropped only when every label is followed by punctuation, the end, or a joining word. Labels attached to a
# word are never labels: f(a), maestro(a), H2(g). "(a) y = 2x" is an item, not the Spanish "y".
_PAREN_LABEL = re.compile(r"(?<![\w(])\([a-e]\)")
_CALLOUT_NEXT = re.compile(r"\s*(?:\Z|[,.;:?!)]|(?:y|e|o|u|ni|and|or|nor)\s+(?![=+\-−×*/÷<>^]))", re.I)


def _only_callout_labels(t: str) -> bool:
    labels = list(_PAREN_LABEL.finditer(t))
    return bool(labels) and all(_CALLOUT_NEXT.match(t, m.end()) for m in labels)


def question_defect(text: str) -> str | None:
    """Why this question cannot be used, or None if its shape is fine."""
    t = (text or "").strip()
    if len(t) < 12:
        return "empty"
    if sum(1 for line in t.splitlines() if _TABLE_LINE.match(line)) >= 3:
        return "copied_table"
    if _EMPTY_PARENS.search(t):
        return "empty_brackets"
    if _DRAW.search(t):
        return "asks_for_drawing"
    if t.count("\n") < 2 and _MISSING_MATERIAL.search(t):
        return "refers_to_missing_material"
    if _CROSS_REF.search(t):
        return "refers_to_missing_material"
    if _only_callout_labels(t):
        return "refers_to_missing_material"
    if "?" not in t and "¿" not in t:
        words = set(re.findall(r"[a-záéíóúñü]+", t.lower()))
        if not words & _ASK_WORDS:
            return "nothing_asked"
    return None
