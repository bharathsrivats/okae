"""OKAE_STRICT_ANSWERS: no textbook match means an honest decline written by code, never a model guess.

Owner's rule (2026-12-08): silence is better than a wrong answer. Measured the same day on the 8 GB model settings: long answers with
no textbook passage were 0 of 5 fully correct, 4 of them with a major error. A 2B model does not decline on instruction,
so the decision is made here, before any model call."""
import pytest

CSRF = {"X-CSRF-Token": "tok_st"}
NOTHING = {"matched": False, "tightly_grounded": False, "context": "", "sources": []}
LOOSE = {"matched": True, "tightly_grounded": False, "context": "something nearby", "sources": [{"distance": 0.6}]}
TIGHT = {"matched": True, "tightly_grounded": True, "context": "A decimal is a way to write tenths.",
         "sources": [{"source": "Maths 4", "page": 7, "distance": 0.1}]}


def _student(client, name, language=None):
    from app.models.database import get_db
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) "
               "VALUES (?, 'x', 'student', datetime('now'))", (name,))
    if language:
        db.execute("UPDATE users SET language = ? WHERE name = ?", (language, name))
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]
    with client.session_transaction() as s:
        s.clear()
        s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_st")
    return uid


@pytest.fixture()
def tutor(monkeypatch):
    """Strict on; records model calls; the retrieval result is whatever the test puts in state['rag']."""
    import app.config as cfg
    import app.main as m
    state = {"rag": NOTHING, "calls": 0}
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    monkeypatch.setattr(cfg, "STRICT_ANSWERS", True, raising=False)
    monkeypatch.setattr(m, "retrieve", lambda q, **k: dict(state["rag"]), raising=False)

    def model(*a, **k):
        state["calls"] += 1
        yield "MODEL-TEXT. A decimal writes tenths."
    monkeypatch.setattr(m, "stream_chat", model)
    return state


def _ask(client, text):
    r = client.post("/api/chat", json={"message": text}, headers=CSRF)
    return r, r.get_data(as_text=True)


@pytest.mark.parametrize("rag", [NOTHING, LOOSE], ids=["no-passage", "loose-passage"])
@pytest.mark.parametrize("prefix", ["", "#fast "], ids=["normal", "fast"])
def test_without_a_tight_textbook_match_the_model_is_not_asked(client, app_ctx, tutor, rag, prefix):
    from app.models.database import get_db
    tutor["rag"] = rag
    uid = _student(client, f"st_{len(prefix)}_{int(rag['matched'])}")
    r, body = _ask(client, prefix + "Why do zorblax crystals hum?")
    assert tutor["calls"] == 0 and "MODEL-TEXT" not in body
    assert "textbooks" in r.get_json()["reply"] and r.get_json()["sources"] == []
    rows = get_db().execute("SELECT role FROM messages WHERE user_id = ? ORDER BY id", (uid,)).fetchall()
    assert [x["role"] for x in rows] == ["user", "assistant"]


def test_a_tight_match_is_answered(client, app_ctx, tutor):
    tutor["rag"] = TIGHT
    _student(client, "st_tight")
    _, body = _ask(client, "What is a decimal, please?")
    assert tutor["calls"] == 1 and "MODEL-TEXT" in body


def test_a_spanish_student_is_declined_in_spanish(client, app_ctx, tutor):
    _student(client, "st_es", language="Spanish")
    r, _ = _ask(client, "¿Por qué zumban los cristales zorblax?")
    assert "libros" in r.get_json()["reply"]


def test_a_decline_frees_the_students_slot(client, app_ctx, tutor):
    _student(client, "st_slot")
    for _ in range(6):
        r, _ = _ask(client, "Why do zorblax crystals hum?")
        assert r.status_code == 200


def test_off_by_default_the_tutor_answers_as_before(client, app_ctx, tutor, monkeypatch):
    import app.config as cfg
    monkeypatch.setattr(cfg, "STRICT_ANSWERS", False)
    _student(client, "st_off")
    _, body = _ask(client, "Why do zorblax crystals hum?")
    assert tutor["calls"] == 1 and "MODEL-TEXT" in body
