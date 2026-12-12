"""The Español / English switch decides what a student is ANSWERED in, not only the screen (his word, 2026-11-15).

English stays the default. A student who presses Español is answered entirely in Spanish from then on, until they press English.
The device's choice is the okae_lang cookie the switch already sets; only a student is affected, only 'en' and 'es' count, and the
stored profile is never changed."""
import json

import pytest

import app.main as m
from app.models.database import get_db
from app.services import auth

CSRF = {"X-CSRF-Token": "tok_ls"}


def _user(client, name, role="student", language="en"):
    db = get_db()
    db.execute("DELETE FROM users WHERE name = ?", (name,))
    db.execute("INSERT INTO users (name, pin_hash, role, language, created_at) VALUES (?, 'x', ?, ?, datetime('now'))", (name, role, language))
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_ls")
    return uid


def _who(client, cookie):
    if cookie is not None:
        client.set_cookie("okae_lang", cookie)
    with m.app.test_request_context("/", headers={"Cookie": f"okae_lang={cookie}"} if cookie is not None else {}):
        from flask import session
        session["user_id"] = client_uid[0]
        return auth.current_user()


client_uid = [0]


@pytest.mark.parametrize("profile,cookie,want_lang,want_mode", [
    ("en", "es", "Spanish", "full"),            # English student presses Español: whole answer in Spanish
    ("Spanish", "en", "English", None),         # Spanish student presses English: back to English
    ("en", None, "en", None),                   # never pressed: profile language, nothing changed
    ("Hindi", None, "Hindi", None),             # another language, never pressed: untouched
    ("en", "xx", "en", None),                   # junk cookie: ignored
    ("en", "ES", "Spanish", "full"),            # case does not matter
])
def test_students_follow_the_switch(client, app_ctx, profile, cookie, want_lang, want_mode):
    client_uid[0] = _user(client, "ls_kid", language=profile)
    u = _who(client, cookie)
    assert u["language"] == want_lang
    if want_mode:
        assert u["translation_mode"] == want_mode


def test_a_teacher_is_never_changed(client, app_ctx):
    client_uid[0] = _user(client, "ls_teacher", role="admin", language="en")
    assert _who(client, "es")["language"] == "en"


def test_the_stored_profile_is_not_touched(client, app_ctx):
    uid = _user(client, "ls_kid2", language="en")
    client_uid[0] = uid
    _who(client, "es")
    assert get_db().execute("SELECT language FROM users WHERE id = ?", (uid,)).fetchone()["language"] == "en"


def _ask(client, monkeypatch, cookie):
    seen = {}
    monkeypatch.setattr(m, "retrieve", lambda *a, **k: {"matched": True, "tightly_grounded": True, "context": "ctx",
                                                        "sources": [{"source": "B", "page": 1, "provider": "P", "type": "curriculum", "distance": 0.2, "pdf_available": False}]}, raising=False)

    def fake(messages, *a, **k):
        seen["sys"] = " ".join(str(x.get("content", "")) for x in messages if x.get("role") == "system")
        return iter(["ok."])
    monkeypatch.setattr(m, "stream_chat", fake)
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    client.set_cookie("okae_lang", cookie)
    r = client.post("/api/chat", json={"message": "What is photosynthesis in plants?", "rag_enabled": True}, headers=CSRF)
    assert r.status_code == 200
    body = r.get_data(as_text=True)                  # the reply is a stream: the model is called as it is read
    assert "sys" in seen, body[:400]
    return seen["sys"], [json.loads(x[6:]) for x in body.splitlines() if x.startswith("data: ")]


def test_pressing_espanol_puts_the_tutor_in_whole_answer_spanish(client, app_ctx, monkeypatch):
    _user(client, "ls_chat1", language="en")
    sysprompt, _ = _ask(client, monkeypatch, "es")
    assert "Write your ENTIRE reply in Spanish" in sysprompt


def test_pressing_english_takes_a_spanish_student_back_to_english(client, app_ctx, monkeypatch):
    _user(client, "ls_chat2", language="Spanish")
    sysprompt, _ = _ask(client, monkeypatch, "en")
    assert "Write your ENTIRE reply in" not in sysprompt and "respond entirely in the student's L1" not in sysprompt


def test_a_student_who_never_pressed_it_keeps_the_profile_language(client, app_ctx, monkeypatch):
    _user(client, "ls_chat3", language="Spanish")
    seen = {}
    monkeypatch.setattr(m, "retrieve", lambda *a, **k: {"matched": True, "tightly_grounded": True, "context": "ctx", "sources": []}, raising=False)
    monkeypatch.setattr(m, "stream_chat", lambda messages, *a, **k: (seen.update(sys=" ".join(str(x.get("content", "")) for x in messages if x.get("role") == "system")) or iter(["ok."])))
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    monkeypatch.setenv("OKAE_AUTO_L1_MODE", "full")          # what Box 2 runs; the switch itself does not depend on it
    client.delete_cookie("okae_lang")
    client.post("/api/chat", json={"message": "What is photosynthesis in plants?", "rag_enabled": True}, headers=CSRF).get_data()
    assert "Write your ENTIRE reply in Spanish" in seen["sys"]        # the box default (full) for a Spanish-profile student
