"""Box finding 2026-12-11: a Wikipedia climate article outranked the textbooks for "What causes the water cycle?"
and the reply ended with the model describing its own passages."""
import pytest

from app.services import rag
from app.services.rag import prefer_textbooks
from app.services.reply_polish import strip_addons


def _m(p):
    return {"provider": p}


def test_a_textbook_nearly_as_close_goes_first():
    d, m, x = prefer_textbooks(["wiki", "ck12"], [_m("Kiwix"), _m("CK-12 Foundation")], [0.171, 0.184])
    assert d == ["ck12", "wiki"] and x == [0.184, 0.171] and m[0]["provider"] == "CK-12 Foundation"


def test_an_article_clearly_closer_stays_first():
    d, _, _ = prefer_textbooks(["wiki", "ck12"], [_m("Kiwix"), _m("CK-12 Foundation")], [0.10, 0.30])
    assert d == ["wiki", "ck12"]


def test_textbooks_keep_their_own_order():
    d, _, _ = prefer_textbooks(["a", "b", "c"], [_m("NCERT"), _m("OpenStax"), _m(None)], [0.1, 0.2, 0.3])
    assert d == ["a", "b", "c"]


def test_closing_self_commentary_is_removed():
    t = ("A cell membrane is the thin boundary around a cell.\n\nIt controls what enters (as described in your "
         "curriculum chunks).\n\nThis matches all given passages exactly—no invented details or extra facts beyond "
         "what's provided.")
    out = strip_addons("What is a cell membrane?", t, keep_checks=False)
    assert out.endswith("It controls what enters.") and "passages" not in out and "curriculum" not in out


def test_a_real_closing_sentence_stays():
    t = "Plants make sugar from light.\n\nThis matches what you see in leaves: they face the sun."
    assert strip_addons("What is photosynthesis?", t, keep_checks=False) == t


@pytest.mark.parametrize("query,expected", [("¿Qué es la fotosíntesis?", True), ("what does para mean in biology", False),
                                            ("What is photosynthesis?", False)])
def test_spanish_from_an_english_profile_is_translated_for_search(monkeypatch, query, expected):
    asked = []
    monkeypatch.setattr(rag, "_translate_query_to_english", lambda q, since=None: asked.append(q) or "what is photosynthesis")

    class Stop(Exception):
        pass

    class Col:
        def count(self):
            return 100

        def query(self, **kw):
            raise Stop

    monkeypatch.setattr(rag, "get_collection", lambda: Col())
    monkeypatch.setattr(rag, "_pack_where_filter", lambda *a, **k: None, raising=False)
    try:
        rag._retrieve_impl(query, lang="en")
    except Stop:
        pass
    assert bool(asked) is expected


@pytest.mark.parametrize("question,must", [
    ("How do I do CPR?", "100 to 120"), ("#fast how do I do cpr", "100 to 120"), ("how to perform CPR", "100 to 120"),
    ("How much sleep does a 12 year old need?", "9 to 12 hours")])
def test_health_questions_reach_the_reviewed_answer(question, must):
    from app.services.verified_answers import lookup
    assert must in (lookup(question, {"language": "en"}) or "")


def test_internal_passage_labels_never_reach_the_student():
    t = ("A business plan is a roadmap.\n\nFrom the textbook:\n- Chunk c02 describes it as an early planning device.\n"
         "- Chunk c04 states that it helps attract financing. See chunks c01 and c03.")
    out = strip_addons("What is a business plan?", t, keep_checks=False)
    assert "hunk" not in out and "c0" not in out and "The textbook describes it as an early planning device." in out
