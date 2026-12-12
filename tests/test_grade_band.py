"""Grade-aware quiz search: a Grade 6 fractions quiz must not be built from calculus books.

Regression (Box 2, 2026-11-05): the quiz retrieval for "suma de fracciones" / "fractions"
returned OpenStax Calculus chunks, and the generated Grade 6 quiz asked about partial
fractions and Riemann sums.
"""
from app.services.grade_band import allowed_for_grade, grade_band, parse_grade


def test_parse_grade_shapes_seen_in_student_records():
    assert parse_grade("Grade 8") == 8
    assert parse_grade("Class 7") == 7
    assert parse_grade("6") == 6 and parse_grade(6) == 6
    assert parse_grade("K") == 0
    assert parse_grade("") is None and parse_grade(None) is None and parse_grade("appropriate level") is None


def test_bands_for_real_source_names():
    # Names and fields exactly as Box 2's library catalogue holds them.
    assert grade_band("Calculus Volume 1", "", "OpenStax") == (12, 16)
    assert grade_band("Cálculo volumen 2", "", "OpenStax") == (12, 16)
    assert grade_band("Prealgebra 2e", "", "OpenStax") == (6, 8)
    assert grade_band("Elementary Algebra 2e", "", "OpenStax") == (8, 9)
    assert grade_band("College Physics For AP® Courses 2e", "", "OpenStax") == (11, 12)
    assert grade_band("Physics", "", "OpenStax") == (9, 12)
    assert grade_band("Medical-Surgical Nursing", "", "OpenStax") == (13, 16)
    assert grade_band("Contemporary Mathematics", "", "OpenStax") == (13, 16)
    assert grade_band("kech106", "", "Local") == (11, 11)        # NCERT Class 11 chemistry
    assert grade_band("iesc104", "", "Local") == (9, 9)          # NCERT Class 9 science
    assert grade_band("NCERT Maths Class 6", "Class 6", "NCERT") == (6, 6)
    assert grade_band("CK-12 Chemistry", "High School", "CK-12 Foundation") == (9, 12)
    assert grade_band("CK-12 Life Science", "Middle School", "CK-12 Foundation") == (6, 8)
    assert grade_band("Wikipedia Medicine (English)", "", "Kiwix") == (11, 16)


def test_unknown_sources_are_never_filtered():
    # Literature and the simple encyclopedia carry no level: they stay searchable.
    assert grade_band("Wikipedia (Simple English)", "", "Kiwix") is None
    assert grade_band("Pride and Prejudice", "", "Project Gutenberg") is None
    # Title rules only apply to the collections that need them: a novel with "History"
    # in its name is not a college history book.
    assert grade_band("The History of Tom Jones, a Foundling", "", "Project Gutenberg") is None
    assert allowed_for_grade(6, "Pride and Prejudice", "", "Project Gutenberg")


def test_grade_6_quiz_shelf():
    assert not allowed_for_grade(6, "Calculus Volume 2", "", "OpenStax")
    assert not allowed_for_grade(6, "CK-12 Algebra I", "High School", "CK-12 Foundation")
    assert not allowed_for_grade(6, "NCERT Maths Class 8", "Class 8", "NCERT")
    assert allowed_for_grade(6, "NCERT Maths Class 7", "Class 7", "NCERT")   # one grade of reach
    assert allowed_for_grade(6, "Prealgebra 2e", "", "OpenStax")
    assert allowed_for_grade(6, "NCERT Maths Class 3", "Class 3", "NCERT")


def test_no_grade_means_no_filter():
    assert allowed_for_grade(None, "Calculus Volume 2", "", "OpenStax")


def test_older_students_reach_the_harder_books():
    assert allowed_for_grade(11, "Calculus Volume 1", "", "OpenStax")
    assert allowed_for_grade(12, "Chemistry 2e", "", "OpenStax")
    assert not allowed_for_grade(10, "Calculus Volume 1", "", "OpenStax")


# --- Through retrieval itself -------------------------------------------------------------

_CALC = "Partial fractions decompose a rational function. A Riemann sum approximates the area under a curve. " * 3
_FRAC = "To add fractions with different denominators, find a common denominator: 1/2 + 1/3 = 3/6 + 2/6 = 5/6. " * 3


class _Collection:
    """Calculus chunks are nearest (as observed on Box 2); the Grade 6 chunk is further away."""
    def __init__(self):
        self.n_results = None

    def count(self):
        return 3

    def query(self, query_texts, n_results, **_):
        self.n_results = n_results
        docs = [_CALC, _CALC.replace("area", "region"), _FRAC]
        metas = [{"source": "Calculus Volume 2", "page": 210, "provider": "OpenStax"},
                 {"source": "Calculus Volume 1", "page": 455, "provider": "OpenStax"},
                 {"source": "NCERT Maths Class 6", "page": 140, "provider": "NCERT", "class_level": "Class 6"}]
        n = len(query_texts)
        return {"documents": [docs] * n, "metadatas": [metas] * n, "distances": [[0.20, 0.21, 0.27]] * n}


def _setup(monkeypatch):
    import app.config as cfg
    from app.services import rag
    monkeypatch.setattr(cfg, "RAG_GROUNDING_MODE", "legacy", raising=False)
    monkeypatch.setattr(cfg, "RAG_MIN_CHUNK_CHARS", 0, raising=False)
    monkeypatch.setattr(cfg, "RAG_POOL_MIN", 0, raising=False)
    col = _Collection()
    monkeypatch.setattr(rag, "get_collection", lambda: col)
    monkeypatch.setattr(rag, "_cached_pack_filter", lambda: None)
    monkeypatch.setattr(rag, "_blocked_sources_for", lambda viewer: set())
    monkeypatch.setattr(rag, "_pdf_available_cached", lambda src: True)
    return rag, col


def test_grade_6_retrieval_drops_calculus(monkeypatch):
    rag, col = _setup(monkeypatch)
    out = rag.retrieve("fractions", grade="Grade 6")
    names = [s["source"] for s in out["sources"]]
    assert names == ["NCERT Maths Class 6"]
    assert "Riemann" not in out["context"] and "5/6" in out["context"]
    assert col.n_results >= 200   # the pool widens so grade-level chunks survive the filter


def test_chat_retrieval_is_unchanged_without_a_grade(monkeypatch):
    rag, col = _setup(monkeypatch)
    out = rag.retrieve("fractions")
    assert [s["source"] for s in out["sources"]][:2] == ["Calculus Volume 2", "Calculus Volume 1"]
    assert col.n_results == max(rag.MAX_RAG_CHUNKS * 4, 12)   # benchmarked pool width


def test_quiz_generation_passes_the_students_grade(monkeypatch):
    from app.services import exams
    seen = {}
    monkeypatch.setattr(exams, "retrieve", lambda q, lang=None, grade=None, **k: seen.update(grade=grade) or {})
    monkeypatch.setattr(exams, "llm_chat", lambda *a, **k: "[]")
    exams.generate_questions("fractions — at easy (basic application) difficulty", "Grade 6", n=3)
    assert seen["grade"] == "Grade 6"


# --- Spanish quiz topics without accents, and false sums -----------------------------------

def test_spanish_quiz_topic_is_always_translated(monkeypatch):
    rag, col = _setup(monkeypatch)
    calls = []
    monkeypatch.setattr(rag, "_translate_query_to_english", lambda q, **kw: calls.append(q) or "adding fractions")
    rag.retrieve("fracciones", lang="Spanish", grade="Grade 6", translate=True)
    assert calls == ["fracciones"]
    calls.clear()
    rag.retrieve("fracciones", lang="en", grade="Grade 6", translate=True)   # English profile: never
    assert calls == []


def test_suma_de_fracciones_reads_as_spanish():
    from app.services.rag import _is_likely_non_english
    assert _is_likely_non_english("suma de fracciones")
    assert _is_likely_non_english("fracciones")


def test_quiz_generation_translates_for_a_spanish_quiz(monkeypatch):
    from app.services import exams
    seen = {}
    monkeypatch.setattr(exams, "retrieve", lambda q, **k: seen.update(k) or {})
    monkeypatch.setattr(exams, "llm_chat", lambda *a, **k: "[]")
    exams.generate_questions("suma de fracciones", "Grade 6", n=3, language="es")
    assert seen.get("translate") is True and seen.get("lang") == "Spanish"
    exams.generate_questions("fractions", "Grade 6", n=3)
    assert seen.get("translate") is None


def test_quiz_drops_a_question_with_a_false_sum(monkeypatch):
    import json as _j

    from app.services import exams
    qs = [{"question": "d) 50 × 9 × 2 = 80. Is that right? Explain.", "expected": "900", "points": 10, "concept": "x"},
          {"question": "What is 34 × 3?", "expected": "34 × 3 = 102", "points": 10, "concept": "x"},
          {"question": "What is 6 × 7?", "expected": "6 × 7 = 41", "points": 10, "concept": "x"}]
    monkeypatch.setattr(exams, "retrieve", lambda q, **k: {})
    monkeypatch.setattr(exams, "llm_chat", lambda *a, **k: _j.dumps(qs))
    out = exams.generate_questions("multiplication", "Grade 4", n=3)
    assert [q["question"] for q in out] == ["What is 34 × 3?"]


# --- Chat: a Spanish student's accent-free question still reaches the English textbooks ----

def test_spanish_student_accent_free_question_is_translated(monkeypatch):
    rag, col = _setup(monkeypatch)
    calls = []
    monkeypatch.setattr(rag, "_translate_query_to_english", lambda q, **kw: calls.append(q) or "solar system")
    for q in ("sistema solar", "mitocondria", "ciclo do agua"):
        rag.retrieve(q, lang="Spanish")          # chat path: no grade, no translate flag
    assert calls == ["sistema solar", "mitocondria", "ciclo do agua"]


def test_spanish_student_english_question_skips_the_model_call(monkeypatch):
    rag, col = _setup(monkeypatch)
    calls = []
    monkeypatch.setattr(rag, "_translate_query_to_english", lambda q, **kw: calls.append(q) or q)
    rag.retrieve("what is the solar system", lang="Spanish")
    rag.retrieve("sistema solar", lang="English")   # English profile: never translated
    rag.retrieve("sistema solar")
    assert calls == []
