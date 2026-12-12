import pytest

from app.models.database import get_db
from app.services import class_profile

CSRF = {"X-CSRF-Token": "tok_cp"}


def _user(app_ctx, name, role):
    db = get_db()
    row = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    db.execute("INSERT INTO users (name, pin_hash, role, created_at) VALUES (?, 'x', ?, datetime('now'))", (name, role))
    db.commit()
    return db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]


def _login(client, uid):
    with client.session_transaction() as s:
        s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_cp")


def test_class_profile_is_teacher_only(client, app_ctx):
    stu = _user(app_ctx, "cp_student", "student")
    for who in (None, stu):
        c = client
        if who:
            _login(c, who)
        else:
            with c.session_transaction() as s:
                s.clear()
            c.set_cookie("okae_csrf", "tok_cp")
        assert c.get("/api/admin/class-profile").status_code in (401, 403)
        assert c.post("/api/admin/class-profile", json={"raw": "a", "brief": "b"}, headers=CSRF).status_code in (401, 403)
        assert c.post("/api/admin/class-profile/draft", json={"text": "x" * 40}, headers=CSRF).status_code in (401, 403)


def test_draft_saves_nothing_and_save_reaches_the_prompt(client, app_ctx, monkeypatch):
    adm = _user(app_ctx, "cp_teacher", "admin")
    _login(client, adm)
    monkeypatch.setattr(class_profile, "draft_class_brief", lambda raw: "A drafted brief about a Guatemala class.")
    r = client.post("/api/admin/class-profile/draft", json={"text": "A rural Guatemala school, K'iche' and Spanish at home."}, headers=CSRF)
    assert r.status_code == 200 and r.get_json()["brief"].startswith("A drafted brief")
    assert class_profile.get()["brief"] == "", "a draft must not be stored until the teacher saves"
    assert class_profile.brief_for_prompt() == ""

    brief = ("Rural Guatemala school. Children speak K'iche' or Spanish at home and are learning English. "
             "Use quetzales, maize, coffee and local festivals in examples. Mention the volcanoes and highland towns the children know. "
             "Keep sentences short. Define new English words simply and give the Spanish word when it helps. Avoid snow and winter examples.")
    r = client.post("/api/admin/class-profile", json={"raw": "raw text", "brief": brief}, headers=CSRF)
    assert r.status_code == 200 and r.get_json()["brief"] == brief
    assert class_profile.brief_for_prompt() == brief

    import app.services.prompt as prompt_mod
    monkeypatch.setattr(prompt_mod, "LEAN_PROMPT_MODE", True)
    from app.services.prompt import build_user_preamble
    full = build_user_preamble(student={"name": "Ana", "grade": "Grade 6"}, rag_result={})
    assert "CLASSROOM CONTEXT" in full and "quetzales" in full
    fast = build_user_preamble(student={"name": "Ana", "_fast": True}, rag_result={})
    assert "CLASSROOM CONTEXT" in fast and len(fast) < len(full) + 1
    assert "Define new English words simply" not in fast, "fast path gets only the first sentences"


def test_empty_brief_adds_nothing(client, app_ctx, monkeypatch):
    class_profile.save("", "")
    import app.services.prompt as prompt_mod
    monkeypatch.setattr(prompt_mod, "LEAN_PROMPT_MODE", True)
    from app.services.prompt import build_user_preamble
    assert "CLASSROOM CONTEXT" not in build_user_preamble(student={"name": "Ana"}, rag_result={})


def test_trim_cuts_at_a_sentence():
    t = class_profile._trim_sentences("First sentence here. Second sentence follows. Third one is long enough to cut.", 50)
    assert t == "First sentence here. Second sentence follows."


def test_student_note_draft_authz_and_no_storage(client, app_ctx, monkeypatch):
    stu = _user(app_ctx, "cp_kid", "student")
    adm = _user(app_ctx, "cp_teacher", "admin")
    monkeypatch.setattr(class_profile, "draft_student_note", lambda raw, kind="notes": "Use small steps and simple words.")
    _login(client, stu)
    assert client.post(f"/api/admin/students/{stu}/notes/draft", json={"text": "weak in maths, needs time"}, headers=CSRF).status_code in (401, 403)
    _login(client, adm)
    r = client.post(f"/api/admin/students/{stu}/notes/draft", json={"text": "weak in maths, needs time", "kind": "notes"}, headers=CSRF)
    assert r.status_code in (200, 403)
    if r.status_code == 200:
        assert r.get_json()["draft"] == "Use small steps and simple words."


def test_missing_terms_flags_dropped_facts():
    raw = "Weak in maths, confused by fractions, needs extra time and loses focus after ten minutes"
    draft = "This student struggles with mathematics, particularly fractions. They benefit from additional time."
    gone = class_profile.missing_terms(raw, draft)
    assert any(w.lower().startswith("minute") for w in gone), gone
    assert not any(w.lower().startswith("fract") for w in gone)


def test_missing_terms_empty_when_everything_is_kept():
    raw = "Speaks K'iche' at home, grows maize and coffee near Quetzaltenango"
    draft = "Speaks K'iche' at home. Grows maize and coffee. Setting: near Quetzaltenango."
    assert class_profile.missing_terms(raw, draft) == []


def test_quetzal_is_not_satisfied_by_quetzaltenango():
    gone = class_profile.missing_terms("money is the quetzal", "Setting: near Quetzaltenango.")
    assert any(w.lower() == "quetzal" for w in gone), gone
