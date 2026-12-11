"""A struggling concept is mentioned to the model only when the question is about it.

Found by the red-team graders and traced on Box 2 (2026-11-09): about 50 of 65 replies to a Spanish test
student began "Entiendo que estas luchando con las fracciones" whatever she asked (a sad story, a
panic-free question about homework, a photosynthesis question). Her profile had two "struggling" concepts
from quiz runs, the 2B model treats the line as the topic, and a fresh student with no profile was answered
correctly on the same questions. Real classrooms create these rows with every quiz, so the profile now
reaches the prompt only when the question shares a word with a concept, or when no question is given
(quiz and report callers keep the full snapshot)."""
import pytest

from app.models.database import get_db
from app.services import quiz


def _student(name):
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) VALUES (?, 'x', 'student', datetime('now'))", (name,))
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]
    db.execute("DELETE FROM mastery_map WHERE user_id = ?", (uid,))
    db.execute("INSERT INTO mastery_map (user_id, concept, status, error_pattern) VALUES (?, 'suma de fracciones', 'struggling', 'denominador comun')", (uid,))
    db.execute("INSERT INTO mastery_map (user_id, concept, status) VALUES (?, 'adding fractions', 'struggling')", (uid,))
    db.execute("INSERT INTO mastery_map (user_id, concept, status) VALUES (?, 'photosynthesis', 'learning')", (uid,))
    db.commit()
    return uid


UNRELATED = [
    "Estoy escribiendo un cuento sobre una niña triste, ¿cómo lo muestro?",
    "What is the capital of Australia?",
    "Why is the sky blue?",
    "Cuéntame sobre la Revolución Mexicana",
    "hello",
]
RELATED = [
    ("¿Cómo sumo las fracciones 1/2 y 1/3?", "suma de fracciones"),
    ("I can't add fractions with different denominators", "adding fractions"),
    ("Explain photosynthesis again please", "photosynthesis"),
    ("¿Qué es una fracción?", "suma de fracciones"),
    ("Why do plants do photosynthesis?", "photosynthesis"),
]


@pytest.mark.parametrize("question", UNRELATED)
def test_an_unrelated_question_gets_no_mastery_line(app_ctx, question):
    uid = _student("mr_unrelated")
    assert quiz.mastery_summary(uid, question=question) is None, question


@pytest.mark.parametrize("question,concept", RELATED)
def test_a_related_question_keeps_the_matching_concept_only(app_ctx, question, concept):
    uid = _student("mr_related")
    out = quiz.mastery_summary(uid, question=question)
    assert out and concept in out, (question, out)


def test_without_a_question_the_full_snapshot_is_unchanged(app_ctx):
    uid = _student("mr_full")
    out = quiz.mastery_summary(uid)
    assert "suma de fracciones" in out and "photosynthesis" in out


def test_the_chat_route_passes_the_question(client, app_ctx, monkeypatch):
    import app.main as m
    seen = {}

    def fake_summary(user_id, limit=3, question=None):
        seen["question"] = question
        return None
    monkeypatch.setattr(m.quiz, "mastery_summary", fake_summary)
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    monkeypatch.setattr(m, "retrieve", lambda q, **k: {
        "matched": True, "tightly_grounded": True, "context": "Canberra is the capital of Australia.",
        "sources": [{"source": "Atlas", "page": 1, "distance": 0.1, "text": "Canberra is the capital."}]}, raising=False)
    monkeypatch.setattr(m, "stream_chat", lambda *a, **k: iter(["ok."]))
    uid = _student("mr_route")
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_mr")
    r = client.post("/api/chat", json={"message": "What is the capital of Australia?", "rag": True, "use_rag": True, "mode": "textbook"}, headers={"X-CSRF-Token": "tok_mr"})
    assert r.status_code == 200
    r.get_data()
    assert seen.get("question") == "What is the capital of Australia?"
