"""`scripts.create_admin --reset-password` never promotes a student by accident.

Found by the document audit (2026-11-12), the original finding the teacher's PIN-reset route was built to avoid:
run on an existing student's name, the script set role = 'admin'. A reset of an existing teacher is unchanged.
Promoting a student now needs the deliberate flag --promote."""
import io
import sys

import pytest

from app.models.database import get_db

PW = "CorrectHorseBattery9x"


def _mk(name, role):
    db = get_db()
    db.execute("DELETE FROM users WHERE name = ?", (name,))
    db.execute("INSERT INTO users (name, pin_hash, role, created_at) VALUES (?, 'oldhash', ?, datetime('now'))", (name, role))
    db.commit()
    return db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]


def _row(name):
    return get_db().execute("SELECT role, pin_hash FROM users WHERE name = ?", (name,)).fetchone()


def _run(monkeypatch, *argv):
    from scripts import create_admin
    monkeypatch.setattr(sys, "argv", ["create_admin", *argv])
    monkeypatch.setattr(sys, "stdin", io.StringIO(PW + "\n"))
    return create_admin.main()


def test_resetting_a_student_is_refused_and_changes_nothing(app_ctx, monkeypatch, capsys):
    _mk("Cag Student", "student")
    assert _run(monkeypatch, "Cag Student", "--reset-password") == 2
    r = _row("Cag Student")
    assert r["role"] == "student" and r["pin_hash"] == "oldhash"
    err = capsys.readouterr().err
    assert "student" in err and "--promote" in err and "PIN" in err


def test_the_deliberate_flag_promotes_a_student(app_ctx, monkeypatch):
    _mk("Cag Student Two", "student")
    assert _run(monkeypatch, "Cag Student Two", "--reset-password", "--promote") == 0
    r = _row("Cag Student Two")
    assert r["role"] == "admin" and r["pin_hash"] != "oldhash"


def test_resetting_an_existing_teacher_still_works_without_the_flag(app_ctx, monkeypatch):
    _mk("Cag Teacher", "admin")
    assert _run(monkeypatch, "Cag Teacher", "--reset-password") == 0
    r = _row("Cag Teacher")
    assert r["role"] == "admin" and r["pin_hash"] != "oldhash"


def test_the_flag_alone_does_not_touch_a_name_that_is_missing(app_ctx, monkeypatch):
    get_db().execute("DELETE FROM users WHERE name = 'Cag New'"); get_db().commit()
    assert _run(monkeypatch, "Cag New", "--promote") == 0
    assert _row("Cag New")["role"] == "admin"


def test_without_reset_an_existing_name_is_still_refused(app_ctx, monkeypatch):
    _mk("Cag Teacher Two", "admin")
    assert _run(monkeypatch, "Cag Teacher Two") == 2
    assert _row("Cag Teacher Two")["pin_hash"] == "oldhash"
