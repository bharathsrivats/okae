"""Quiz questions a child cannot answer because of their shape are dropped; a leaked answer key
is cut. Every string here is a question the 2B model wrote on Box 2 (2026-11-05/06)."""
import json

from app.services.quiz_check import clean_question, question_defect

TABLE = ("Consider the addition table of 1: \n\n1 + 0 = 1\n1 + 1 = 2\n1 + 2 = 3\n1 + 3 = 4\n"
         "1 + 4 = 5\n1 + 5 = 6")
GOOD = [
    "Use a unit square to find the product of the fractions 1/3 and 1/5. Show your work.",
    "A pizza is divided into 18 equal slices. If 12 friends share the pizza equally, what fraction does each get?",
    "Create your own multiplication story using the numbers 8 and 20. Then calculate the product.",
    "Complete the following multiplication story problems and find their products:\n\na) 34 × 3 = \n\nb) 75 × 5 = \n\nc) 46 × 6 = ",
    "Consider the following chemical reaction: HCl(aq) + NaOH(aq) → NaCl(aq) + H2O(l). Write a verbal description of this reaction.",
    "Suma las siguientes fracciones: ((1)/(4) + (3)/(4)).",
    "Calcula la suma de las fracciones ((3)/(4)) y ((1)/(2)).",
    "Si ((3)/(4)) de un número es 27 y ((1)/(2)) de ese mismo número es 18, ¿cuál es el número total?",
    "Write your answer: 6 × 7 = ___",
]


def test_real_good_questions_are_kept():
    for q in GOOD:
        assert question_defect(clean_question(q)) is None, q


def test_real_broken_questions_are_dropped():
    assert question_defect(TABLE) == "copied_table"
    assert question_defect("Explain the role of the single and double slash symbols () in chemical "
                           "equations. Provide examples for both.") == "empty_brackets"
    assert question_defect("The area of a rectangle with sides 3 cm and 4 cm.") == "nothing_asked"
    assert question_defect("  ") == "empty"


def test_leaked_answer_key_and_concept_tag_are_cut():
    q = ("Simplify the following fractions: \n(a) 3/4 × 1/2\n(b) 5/6 × 3/4\n"
         "Expected: Correct simplification of each fraction")
    assert clean_question(q) == "Simplify the following fractions: \n(a) 3/4 × 1/2\n(b) 5/6 × 3/4"
    assert clean_question("Make up your own multiplication story for 46 × 6: \n\n(Concept: Conceptual "
                          "Explanation, Multiplication)") == "Make up your own multiplication story for 46 × 6:"
    assert clean_question("Write your answer: 6 × 7 = ___") == "Write your answer: 6 × 7 = ___"


def test_quiz_generation_drops_and_cleans(monkeypatch):
    from app.services import exams
    qs = [{"question": TABLE, "expected": "pattern", "points": 10, "concept": "x"},
          {"question": "What is 6 × 7?\nExpected: 42", "expected": "42", "points": 10, "concept": "x"},
          {"question": "Explain the slash symbols () in equations.", "expected": "-", "points": 10, "concept": "x"}]
    monkeypatch.setattr(exams, "retrieve", lambda q, **k: {})
    monkeypatch.setattr(exams, "llm_chat", lambda *a, **k: json.dumps(qs))
    out = exams.generate_questions("multiplication", "Grade 4", n=3)
    assert [q["question"] for q in out] == ["What is 6 × 7?"]


def test_quiz_prompt_carries_the_question_rules():
    from app.services.exams import QUESTION_GEN_PROMPT
    p = QUESTION_GEN_PROMPT.format(n=3, topic="multiplication", grade="Grade 4", rag_context="-")
    assert 'need "multiplication" to answer it' in p and "never build a question on a false statement" in p


def test_questions_pointing_at_material_the_child_never_sees_are_dropped():
    for q in ("Compare lung, heart muscle, and skeletal muscle cells using a given table (or draw based on "
              "microscopic observation). Identify two differences.",
              "Using a microscopic observation slide, identify and label the nucleus in a lung cell.",
              "Given the table comparing different kinds of cells, select two cell types that are similar.",
              "In a diagram, label the stages where light energy is captured during photosynthesis.",
              "Draw a simple diagram of a tomato plant and label its main parts. What are they?",
              "Dibuja el ciclo del agua utilizando las etiquetas y las palabras dadas en la figura."):
        assert question_defect(q) in ("refers_to_missing_material", "asks_for_drawing"), q


def test_good_questions_with_similar_words_are_kept():
    for q in ("Explain how you would add the fractions 5/6 and 2/4 using a number line.",
              "What does a table of values for y = 2x show when x is 3?",
              "Explain the water cycle in your own words.",
              "Label the parts of a plant: roots, stems, leaves. Which part makes food?",
              "Escribe la tabla del 3 hasta el 30 y explica el patrón.",
              "Write a short paragraph about the text you read in class today."):
        assert question_defect(q) is None, q
    pasted = "Read the table:\nx | y\n1 | 2\n2 | 4\nWhat is y when x is 3?"
    assert question_defect(pasted) is None


def test_spanish_quiz_is_requested_in_spanish_and_drops_english_questions(monkeypatch):
    """Box 2, 2026-11-07: Sofia's "suma de fracciones" quiz came back in English."""
    import json as _j

    from app.services import exams
    seen = {}
    qs = [{"question": "Find the sum of the fractions 3/4 and 1/2.", "expected": "5/4", "points": 10,
           "concept": "suma de fracciones — at medium (multi-step reasoning) difficulty"},
          {"question": "¿Cuánto es 1/4 + 2/4?", "expected": "3/4", "points": 10,
           "concept": "suma de fracciones — at medium (multi-step reasoning) difficulty"}]
    monkeypatch.setattr(exams, "retrieve", lambda q, **k: {})
    monkeypatch.setattr(exams, "llm_chat", lambda msgs, **k: seen.update(msgs=msgs) or _j.dumps(qs))
    out = exams.generate_questions("suma de fracciones — at medium (multi-step reasoning) difficulty", "Grade 6", n=2, language="es")
    assert [q["question"] for q in out] == ["¿Cuánto es 1/4 + 2/4?"]
    assert out[0]["concept"] == "suma de fracciones"                     # no English difficulty tag
    assert seen["msgs"][0]["content"].startswith("LANGUAGE: write every question")
    assert "en español" in seen["msgs"][1]["content"]
    # an English quiz is untouched
    out_en = exams.generate_questions("fractions", "Grade 6", n=2)
    assert len(out_en) == 2 and seen["msgs"][1]["content"] == "Write the exam now."


# ---- cross-references to parts the child never sees (Box 2, 2026-11-06, quiz_a2) ------------------
# Each quiz question is shown alone, so "from part (a)" or "the table above" points at nothing.
CROSS_REFS = [
    "Using the story pattern from part (a), create a multiplication problem and find its product: 75 × 5",
    "Look at the addition table of 1 above and complete the following pattern: (12345) + 6 = _______",
    "Using your answer to the previous question, find 3/4 of 20.",
    "Repeat the last problem with 7 instead of 5. What changes?",
    "In part b, explain why the product is smaller than both fractions.",
    "Con el resultado del inciso (a), calcula el doble.",
    "Usando la respuesta de la pregunta anterior, ¿cuánto es 3/4 de 20?",
]
CROSS_REF_LOOKALIKES = [
    "Multiply the following fractions using a unit square: (a) 1/3 × 1/5, (b) 1/4 × 1/3. Show your workings.",
    "Water boils above 100 degrees at high pressure. Why?",
    "A bird flies 30 m above a tree. How high is it if the tree is 12 m tall?",
    "What part of the plant makes food?",
    "Which part of a fraction is the denominator?",
    "¿Qué parte de la planta produce el alimento?",
    "Name the last planet in the solar system.",
]


def test_questions_that_point_at_another_part_are_dropped():
    for q in CROSS_REFS:
        assert question_defect(q) == "refers_to_missing_material", q


def test_lookalikes_are_kept():
    for q in CROSS_REF_LOOKALIKES:
        assert question_defect(q) is None, q


# ---- stray labels (Box 2, 2026-11-06, quiz "las plantas"; recovered from the session record 2026-11-11) ----
# A lettered label that names nothing in the text is a callout to a figure the child never sees. A label
# that starts an item ("(a) 1/3 × 1/5, (b) ...") is a list and stays. REAL = written by the 2B model on Box 2.
REAL_CALLOUT_1 = ("Identifica y escribe el nombre del órgano reproductor de la planta brinjal (a) y explica "
                  "brevemente su función en la reproducción de esta especie. (Find, Explain)")
# The surviving copy of this one is cut after "agua y"; the first sentence, which holds the labels, is whole.
REAL_CALLOUT_2 = ("En una planta de valle de Campos, se han observado dos tipos diferentes de hojas: largas y "
                  "estrechas (a) y pequeñas y redondeadas (b). Diferencia sus características físicas.")
FIGURE_CALLOUTS = [
    REAL_CALLOUT_1,
    REAL_CALLOUT_2,
    "What is the name of the part labelled (a)?",                       # constructed
    "Which is larger, (a) or (b)?",                                      # constructed
    "Name the bones marked (a), (b) and (c).",                           # constructed
    "¿Cómo se llama la parte señalada con (b)?",                         # constructed
]
CALLOUT_LOOKALIKES = [
    "Multiply the following fractions using a unit square: (a) 1/3 × 1/5, (b) 1/4 × 1/3, (c) 1/5 × 1/2, "
    "(d) 1/6 × 1/5. Show your workings.",                                # REAL (quiz_a2)
    "Use a unit square to find the product of the following fractions: (a) 1/3 × 1/4\n(b) 2/5 × 1/3",   # REAL
    "Identify whether the following reaction is a single displacement or double displacement reaction: "
    "Fe(s) + HCl(aq) → FeCl2(aq) + H2(g).",                              # REAL
    "Find f(a) when f(x) = 2x + 1 and a = 3.",
    "Is water (a) an element, (b) a compound or (c) a mixture? Explain your choice.",
    "¿El agua es (a) un elemento, (b) un compuesto o (c) una mezcla? Explica.",
    "El maestro(a) reparte 12 lápices entre 4 alumnos(as). ¿Cuántos recibe cada uno?",
    "What gas is released, CO2 (g) or O2 (g), when baking soda meets vinegar?",
    "If a = 3 and b = 4, find (a) + (b).",
    "Simplify (a + b)(a - b) when a = 5 and b = 2.",
    "Which line is steeper: (a) y = 2x or (b) y = 3x?",                 # "y" is also the Spanish "and"
    "Is 7 a prime number? (Explain)",                                    # one verb is an instruction, not a tag
]


def test_figure_callout_labels_point_at_nothing_and_are_dropped():
    for q in FIGURE_CALLOUTS:
        assert question_defect(clean_question(q)) == "refers_to_missing_material", q


def test_lists_function_notation_and_chemistry_are_kept():
    for q in CALLOUT_LOOKALIKES:
        assert question_defect(clean_question(q)) is None, q


def test_a_lone_leading_part_label_is_removed_and_a_real_list_is_untouched():
    assert clean_question("(a) Simplify 4/8 to its lowest terms.") == "Simplify 4/8 to its lowest terms."
    assert clean_question("b) What is the capital of Guatemala?") == "What is the capital of Guatemala?"
    assert question_defect(clean_question("(c) Explain why ice floats on water.")) is None
    both = "(a) Simplify 4/8. (b) Simplify 6/9."
    assert clean_question(both) == both
    listed = "Complete the following:\n\na) 34 × 3 = \n\nb) 75 × 5 = "
    assert clean_question(listed) == listed.strip()    # only the trailing space goes, as before
    assert clean_question("a) 34 × 3 = \nb) 75 × 5 = ") == "a) 34 × 3 = \nb) 75 × 5 ="


def test_a_trailing_task_verb_tag_is_removed():
    assert clean_question("Describe how a seed grows into a plant. (Find, Explain)") == \
        "Describe how a seed grows into a plant."
    assert clean_question("Explica el ciclo del agua. (Explicar, Analizar)") == "Explica el ciclo del agua."
    # a parenthesis that carries content is never a tag
    for keep in ("Is 7 a prime number? (Explain)",
                 "What is the capital of Guatemala? (Hint: it shares the country's name)",
                 "Calculate the force on a 1500 kg car (deceleration)",
                 "Name the largest planet. (Jupiter, Saturn)",
                 "¿Cuál es la capital de Guatemala (Centroamérica)?"):
        assert clean_question(keep) == keep, keep


def test_quiz_generation_handles_stray_labels(monkeypatch):
    from app.services import exams
    qs = [{"question": REAL_CALLOUT_1, "expected": "-", "points": 10, "concept": "x"},
          {"question": "(b) Explain why a seed needs water to grow.", "expected": "-", "points": 10, "concept": "x"},
          {"question": "Name two parts of a flower. (Find, Explain)", "expected": "-", "points": 10, "concept": "x"}]
    monkeypatch.setattr(exams, "retrieve", lambda q, **k: {})
    monkeypatch.setattr(exams, "llm_chat", lambda *a, **k: json.dumps(qs))
    out = exams.generate_questions("plants", "Grade 4", n=3)
    assert [q["question"] for q in out] == ["Explain why a seed needs water to grow.", "Name two parts of a flower."]
