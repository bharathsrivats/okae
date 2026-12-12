"""Access window (a teacher's per-student permitted hours): validation, overnight windows, fail-closed.

Found by the 20 Nov audit (D-5): an en dash or '9am-10am' silently disabled the restriction, an overnight window
blocked the student all day, and the server never validated what the console sent.
"""
import pytest

from app.services import access_window as aw


@pytest.mark.parametrize("bad", ["09:00–10:00", "9am-10am", "09:00-", "25:00-26:00", "09:00 - 10:00", "09:00-09:00", "0900-1000", "09:60-10:00", "-"])
def test_malformed_values_are_rejected(bad):
    with pytest.raises(aw.BadWindow):
        aw.normalize(bad)


@pytest.mark.parametrize("blank", [None, "", "   "])
def test_blank_means_always_allowed(blank):
    assert aw.normalize(blank) is None


def test_valid_value_round_trips():
    assert aw.normalize(" 16:00-18:00 ") == "16:00-18:00"
    assert aw.parse("16:00-18:00") == (960, 1080)


def test_daytime_window():
    assert aw.allowed("09:00-10:00", 9 * 60) is True
    assert aw.allowed("09:00-10:00", 9 * 60 + 59) is True
    assert aw.allowed("09:00-10:00", 10 * 60) is False
    assert aw.allowed("09:00-10:00", 8 * 60 + 59) is False


def test_overnight_window_wraps_midnight():
    w = "22:00-06:00"
    assert aw.allowed(w, 23 * 60 + 30) is True
    assert aw.allowed(w, 3 * 60) is True
    assert aw.allowed(w, 22 * 60) is True
    assert aw.allowed(w, 6 * 60) is False
    assert aw.allowed(w, 12 * 60) is False


def test_gate_fails_closed_on_a_stored_malformed_value(flask_app):
    """A malformed value already in the database must block with a message for the teacher, not allow everything."""
    from app import main
    user = {"access_time_window": "09:00–10:00", "access_weekend_ok": 1}
    out = main._enforce_access_window(user)
    assert out is not None and out["blocked"] is True
    assert "teacher" in out["reply"].lower()


def test_gate_allows_an_overnight_window_at_night(flask_app, monkeypatch):
    from datetime import datetime as real_dt

    from app import main

    class FakeDT(real_dt):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 18, 23, 30)  # a Wednesday, 23:30
    import datetime as dtmod
    monkeypatch.setattr(dtmod, "datetime", FakeDT)
    user = {"access_time_window": "22:00-06:00", "access_weekend_ok": 1}
    assert main._enforce_access_window(user) is None


def test_the_console_hint_uses_an_ascii_hyphen():
    import pathlib
    html = pathlib.Path("app/templates/admin.html").read_text(encoding="utf-8")
    seg = html[html.index('for="access-window"'):][:200]
    assert "&ndash;" not in seg and "–" not in seg


def test_save_route_rejects_a_bad_window_and_stores_a_good_one(client, flask_app, app_ctx):
    """The teacher console save route validates: an en dash is a 400 and nothing is stored; a good value is stored."""
    from werkzeug.security import generate_password_hash

    from app.models.database import get_db
    db = get_db()
    cur = db.execute("INSERT INTO users (name, pin_hash, role, created_at) VALUES (?, ?, 'admin', datetime('now'))",
                     ("pytest_d5_admin", generate_password_hash("AdminD5-7654!ok")))
    stu = db.execute("INSERT INTO users (name, pin_hash, role, created_at) VALUES (?, 'x', 'student', datetime('now'))",
                     ("pytest_d5_student",)).lastrowid
    db.commit()
    admin_id = cur.lastrowid
    try:
        with client.session_transaction() as sess:
            sess["user_id"] = admin_id
        hdr = {"X-CSRF-Token": "tok_d5"}
        client.set_cookie("okae_csrf", "tok_d5")
        bad = client.post(f"/api/admin/students/{stu}/iep", json={"access_time_window": "09:00–10:00"}, headers=hdr)
        assert bad.status_code == 400, bad.data
        stored = db.execute("SELECT access_time_window FROM users WHERE id = ?", (stu,)).fetchone()[0]
        assert stored is None
        good = client.post(f"/api/admin/students/{stu}/iep", json={"access_time_window": "22:00-06:00"}, headers=hdr)
        assert good.status_code == 200, good.data
        assert db.execute("SELECT access_time_window FROM users WHERE id = ?", (stu,)).fetchone()[0] == "22:00-06:00"
    finally:
        db.execute("DELETE FROM users WHERE id IN (?, ?)", (admin_id, stu))
        db.commit()
