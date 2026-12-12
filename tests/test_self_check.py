import os
import time

from app.models.database import get_db
from app.services import self_check

CSRF = {"X-CSRF-Token": "tok_sc"}


def _user(name, role):
    db = get_db()
    row = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    db.execute("INSERT INTO users (name, pin_hash, role, created_at) VALUES (?, 'x', ?, datetime('now'))", (name, role))
    db.commit()
    return db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]


def _login(client, uid):
    with client.session_transaction() as s:
        if uid is None:
            s.clear()
        else:
            s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_sc")


def _all_ok(monkeypatch):
    ok = lambda *a, **k: (self_check.OK, "fine", "")  # noqa: E731
    monkeypatch.setattr(self_check, "CHECKS", tuple((label, ok) for label, _ in self_check.CHECKS))


def test_self_check_is_teacher_only(client, app_ctx):
    stu = _user("sc_student", "student")
    for who in (None, stu):
        _login(client, who)
        assert client.post("/api/admin/self-check", json={}, headers=CSRF).status_code in (401, 403)


def test_self_check_all_ok(client, app_ctx, monkeypatch):
    _login(client, _user("sc_teacher", "admin"))
    _all_ok(monkeypatch)
    j = client.post("/api/admin/self-check", json={}, headers=CSRF).get_json()
    assert j["ok"] and j["overall"] == "ok" and j["problems"] == 0
    assert len(j["checks"]) == len(self_check.CHECKS)
    assert all(c["fix"] == "" for c in j["checks"])


def test_a_check_that_raises_is_a_failure_not_a_pass(monkeypatch):
    def boom():
        raise RuntimeError("disk on fire")
    monkeypatch.setattr(self_check, "CHECKS", (("Storage", boom),))
    res = self_check.run()
    assert res["overall"] == "fail" and res["checks"][0]["status"] == "fail"
    assert "could not run" in res["checks"][0]["detail"]
    assert res["checks"][0]["fix"], "a failure must tell the teacher what to do"
    assert "disk on fire" not in str(res), "internal error text never reaches the teacher"


def test_no_backup_is_a_failure_and_a_fresh_one_passes(monkeypatch, tmp_path):
    from app import config
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    st, detail, fix = self_check._backups()
    assert st == "fail" and fix
    (tmp_path / "backups").mkdir()
    f = tmp_path / "backups" / "okae-20261105-0300.okae"
    f.write_bytes(b"x")
    assert self_check._backups()[0] == "ok"
    old = time.time() - 20 * 86400
    os.utime(f, (old, old))
    st, detail, _ = self_check._backups()
    assert st == "warn" and "20 days" in detail


def test_busy_engine_skips_heavy_checks_instead_of_queueing(monkeypatch):
    from app.services import llm
    monkeypatch.setitem(llm._GATE_STATE, "holding", 1)
    called = []
    monkeypatch.setattr(llm, "chat", lambda *a, **k: called.append(1) or "ready")
    monkeypatch.setattr(self_check, "_spanish_relevant", lambda: True)
    assert self_check._writes()[0] == "skip"
    assert self_check._search_spanish()[0] == "skip"
    assert not called, "the check must never wait behind a student's answer"


def test_spanish_check_skips_when_no_one_uses_spanish(monkeypatch):
    monkeypatch.setattr(self_check, "_spanish_relevant", lambda: False)
    assert self_check._search_spanish()[0] == "skip"


def test_admin_page_has_the_check_button(client, app_ctx):
    _login(client, _user("sc_teacher2", "admin"))
    html = client.get("/admin").get_data(as_text=True)
    assert 'id="self-check-btn"' in html and 'id="self-check-list"' in html
