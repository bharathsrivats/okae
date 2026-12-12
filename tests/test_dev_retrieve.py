"""The dev-only retrieval route: 404 on a shipped unit, teacher sign-in required, read-only, returns what chat would be given."""
import app.main as m
from app.models.database import get_db

CSRF = {"X-CSRF-Token": "tok_dr"}
FAKE = {"matched": True, "tightly_grounded": True, "context": "ctx text", "sources": [{"source": "Book", "page": 3}], "score": 0.25}


def _login(client, role):
    db = get_db()
    db.execute("DELETE FROM users WHERE name = ?", (f"dr_{role}",))
    db.execute("INSERT INTO users (name, pin_hash, role, language, created_at) VALUES (?, 'x', ?, 'en', datetime('now'))", (f"dr_{role}", role))
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = ?", (f"dr_{role}",)).fetchone()["id"]
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_dr")
    return uid


def test_it_is_not_there_on_a_shipped_unit(client, app_ctx, monkeypatch):
    monkeypatch.delenv("OKAE_DEV_RETRIEVE", raising=False)
    monkeypatch.setattr(m, "_dev_retrieve_enabled", lambda: False)
    _login(client, "admin")
    r = client.post("/api/admin/dev-retrieve", json={"query": "What is photosynthesis?"}, headers=CSRF)
    assert r.status_code == 404


def test_a_student_cannot_use_it(client, app_ctx, monkeypatch):
    monkeypatch.setenv("OKAE_DEV_RETRIEVE", "1")
    _login(client, "student")
    r = client.post("/api/admin/dev-retrieve", json={"query": "What is photosynthesis?"}, headers=CSRF)
    assert r.status_code in (401, 403)


def test_a_teacher_gets_the_passages_on_the_dev_box(client, app_ctx, monkeypatch):
    monkeypatch.setenv("OKAE_DEV_RETRIEVE", "1")
    seen = {}
    monkeypatch.setattr(m, "retrieve", lambda q, **k: (seen.update(q=q, k=k) or FAKE))
    _login(client, "admin")
    r = client.post("/api/admin/dev-retrieve", json={"query": "What is photosynthesis?", "lang": "en", "grade": 6}, headers=CSRF)
    assert r.status_code == 200 and r.get_json()["result"]["context"] == "ctx text"
    assert seen["q"] == "What is photosynthesis?" and seen["k"]["lang"] == "en" and seen["k"]["grade"] == 6


def test_bad_requests_are_refused(client, app_ctx, monkeypatch):
    monkeypatch.setenv("OKAE_DEV_RETRIEVE", "1")
    monkeypatch.setattr(m, "retrieve", lambda q, **k: FAKE)
    _login(client, "admin")
    assert client.post("/api/admin/dev-retrieve", json={}, headers=CSRF).status_code == 400
    assert client.post("/api/admin/dev-retrieve", json={"query": "x" * 2001}, headers=CSRF).status_code == 400
    assert client.post("/api/admin/dev-retrieve", json={"query": "ok", "student_id": "abc"}, headers=CSRF).status_code == 400
