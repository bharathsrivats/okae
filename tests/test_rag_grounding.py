from app.services.rag import _lexical_support, _stem


def test_stem_keeps_short_words_and_strips_endings():
    assert _stem("cells") == "cell"
    assert _stem("dna") == "dna"
    assert _stem("running") == "runn" or _stem("running").startswith("run")


def test_on_topic_question_is_supported_by_its_excerpt():
    sup, n = _lexical_support("What is the powerhouse of the cell?",
                              "Mitochondria are the powerhouse of the cell and make ATP.")
    assert n >= 2 and sup >= 0.99


def test_joke_about_cats_is_not_supported_by_a_chemistry_excerpt():
    sup, n = _lexical_support("Tell me a joke about cats",
                              "An acid reacts with a base to form a salt and water.")
    assert n >= 2 and sup < 0.5


def test_three_letter_subject_words_count():
    sup, n = _lexical_support("What is DNA?", "DNA carries genetic information in cells.")
    assert n == 1 and sup == 1.0


def test_all_stopword_question_has_no_content_words():
    assert _lexical_support("What is the way you tell?", "anything") == (0.0, 0)


def test_light_ground_keeps_first_chunk_and_source():
    from app.services.rag import light_ground
    res = {"matched": True, "tightly_grounded": True,
           "context": "<<curriculum_chunk id=\"c00\">>\nAAA\n<<end>>\n---\n<<curriculum_chunk id=\"c01\">>\nBBB\n<<end>>",
           "sources": [{"source": "Book A", "page": 3}, {"source": "Book B", "page": 9}]}
    out = light_ground(res, 1)
    assert out["tightly_grounded"] and "AAA" in out["context"] and "BBB" not in out["context"]
    assert out["sources"] == [{"source": "Book A", "page": 3}]


def test_light_ground_empty_when_not_grounded_or_off():
    from app.services.rag import light_ground
    res = {"matched": True, "tightly_grounded": False, "context": "x", "sources": [{"source": "A"}]}
    assert light_ground(res, 1) == {"matched": False, "tightly_grounded": False, "context": "", "sources": []}
    assert light_ground({"tightly_grounded": True, "context": "x", "sources": [{}]}, 0)["context"] == ""


# --- Spanish (any non-English) question against English textbooks, lexical mode ------------
# Regression: the lexical check compared "fotosíntesis" with "photosynthesis" word by word, so
# every Spanish question came back ungrounded and lost its textbook source.
_PHOTO = ("Photosynthesis is the process by which green plants use sunlight, water and carbon "
          "dioxide to make glucose. Chlorophyll in the leaves absorbs the light energy. " * 3)


class _FakeCollection:
    def count(self):
        return 1

    def query(self, query_texts, n_results, **_):
        n = len(query_texts)
        return {"documents": [[_PHOTO]] * n,
                "metadatas": [[{"source": "Biology 2e", "page": 12, "provider": "OpenStax"}]] * n,
                "distances": [[0.22]] * n}


def _spanish_setup(monkeypatch, translation):
    import app.config as cfg
    from app.services import rag
    monkeypatch.setattr(cfg, "RAG_GROUNDING_MODE", "lexical", raising=False)
    monkeypatch.setattr(cfg, "RAG_MIN_CHUNK_CHARS", 0, raising=False)
    monkeypatch.setattr(rag, "get_collection", lambda: _FakeCollection())
    monkeypatch.setattr(rag, "_cached_pack_filter", lambda: None)
    monkeypatch.setattr(rag, "_blocked_sources_for", lambda viewer: set())
    monkeypatch.setattr(rag, "_pdf_available_cached", lambda src: True)
    monkeypatch.setattr(rag, "_translate_query_to_english", lambda q, **kw: translation)
    return rag


def test_spanish_question_grounds_through_its_english_translation(monkeypatch):
    rag = _spanish_setup(monkeypatch, "How do plants make food using sunlight in photosynthesis?")
    r = rag._retrieve_impl("¿Cómo hacen las plantas su alimento con la luz del sol? fotosíntesis", lang="es")
    assert r["tightly_grounded"] is True
    assert r["sources"] and r["sources"][0]["source"] == "Biology 2e"


def test_spanish_question_with_failed_translation_keeps_distance_rule(monkeypatch):
    rag = _spanish_setup(monkeypatch, None)
    import app.config as cfg
    monkeypatch.setattr(cfg, "RAG_MIN_AGREEING_SOURCES", 1, raising=False)
    monkeypatch.setattr(rag, "RAG_MIN_AGREEING_SOURCES", 1, raising=False)
    r = rag._retrieve_impl("¿Cómo hacen las plantas su alimento con la luz del sol?", lang="es")
    # No translation to compare against: the lexical check must not veto, so the legacy
    # distance rule (one close source here) decides.
    assert r["tightly_grounded"] is True


def test_english_joke_still_ungrounded_in_lexical_mode(monkeypatch):
    rag = _spanish_setup(monkeypatch, None)
    r = rag._retrieve_impl("Tell me a funny joke about cats and dogs", lang="en")
    assert r["tightly_grounded"] is False
