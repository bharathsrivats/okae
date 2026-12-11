"""When the model call fails mid-answer, the child sees a plain sentence and the operator sees the cause.

Found on 2026-11-11 by replaying a real chat turn with a failing model (while checking that logs carry no
child text): the route forwarded the raw exception text to the browser, where the chat page shows it in the
answer bubble and in a toast. A real failure reads like "Ollama unreachable after retries:
HTTPConnectionPool(host='localhost', port=11434) ..."; an error that quotes its request would put prompt text
(teacher notes included) on a child's screen. And the route logged nothing, so nobody could see it happened."""
import json

import pytest

CSRF = {"X-CSRF-Token": "tok_se"}
INTERNAL = "HTTPConnectionPool(host='localhost', port=11434): Max retries exceeded INTERNAL-DETAIL-77"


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
    client.set_cookie("okae_csrf", "tok_se")
    return uid


@pytest.fixture()
def failing_model(monkeypatch):
    import app.main as m
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    monkeypatch.setattr(m, "retrieve", lambda q, **k: {"matched": False, "tightly_grounded": False,
                                                     "context": "", "sources": []}, raising=False)

    def boom(messages, *a, **k):
        raise RuntimeError("Ollama unreachable after retries: " + INTERNAL + " | sent: "
                           + json.dumps(messages, ensure_ascii=False)[:4000])
        yield ""  # pragma: no cover  (a generator, like the real call)
    monkeypatch.setattr(m, "stream_chat", boom)


def _frames(body):
    out = []
    for ln in body.splitlines():
        if ln.startswith("data: "):
            try:
                out.append(json.loads(ln[6:]))
            except ValueError:
                pass
    return out


def test_the_child_sees_a_plain_sentence_not_the_exception(client, app_ctx, failing_model, capsys):
    _student(client, "se_kid1")
    capsys.readouterr()
    r = client.post("/api/chat", json={"message": "What is a decimal, please?"}, headers=CSRF)
    body = r.get_data(as_text=True)
    errors = [f for f in _frames(body) if f.get("type") == "error"]
    assert len(errors) == 1, body[-400:]
    text = errors[0]["text"]
    assert "try asking again" in text.lower() and len(text) < 200
    for leaked in ("HTTPConnectionPool", "INTERNAL-DETAIL-77", "localhost", "11434", "Ollama", "role", "system"):
        assert leaked not in body, f"{leaked!r} reached the child's screen"
    recs = [json.loads(ln) for ln in capsys.readouterr().err.splitlines() if ln.startswith("{")]
    failed = [x for x in recs if x["msg"] == "chat_stream_failed"]
    assert failed and failed[-1]["level"] == "ERROR" and failed[-1]["exc_type"] == "RuntimeError"
    assert "INTERNAL-DETAIL-77" in failed[-1]["exc"], "the operator must be able to see the cause"
    assert "What is a decimal, please?" not in json.dumps(failed[-1]), "the question itself is not logged"


def test_a_spanish_student_gets_it_in_spanish(client, app_ctx, failing_model):
    _student(client, "se_kid2", language="Spanish")
    r = client.post("/api/chat", json={"message": "¿Qué es una fracción, por favor?"}, headers=CSRF)
    errors = [f for f in _frames(r.get_data(as_text=True)) if f.get("type") == "error"]
    assert len(errors) == 1 and "intenta preguntar de nuevo" in errors[0]["text"].lower()


def test_nothing_internal_is_stored_as_the_tutor_s_reply(client, app_ctx, failing_model):
    from app.models.database import get_db
    uid = _student(client, "se_kid3")
    client.post("/api/chat", json={"message": "What is a decimal, please?"}, headers=CSRF).get_data()
    rows = get_db().execute("SELECT role, content FROM messages WHERE user_id = ? ORDER BY id", (uid,)).fetchall()
    stored = " ".join(r["content"] or "" for r in rows)
    assert "HTTPConnectionPool" not in stored and "INTERNAL-DETAIL-77" not in stored
