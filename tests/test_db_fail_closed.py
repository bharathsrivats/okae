"""A device that was told to use a database key must never quietly create a plaintext database without it.

Found 2026-11-12 (document audit): a scrubbed or imaged card whose key file is gone still carries
OKAE_DB_KEY_FILE in its settings, but database.py then fell back to stock sqlite and created a PLAINTEXT
tutor.db. Now: key configured + key unreadable + no database yet = refuse. Development and test hosts (no key
configured) are unchanged, and an existing database is never touched by this rule."""
import pytest

from app.models import database as db


def _config(monkeypatch, required, key):
    """Set the module's own state: no reload, so nothing else in the suite is disturbed."""
    monkeypatch.setattr(db, "_KEY_REQUIRED", required)
    monkeypatch.setattr(db, "_DB_KEY", key)


def test_a_configured_key_that_is_missing_refuses_to_create_a_plaintext_database(monkeypatch, tmp_path):
    _config(monkeypatch, True, None)
    with pytest.raises(RuntimeError) as e:
        db._connect(tmp_path / "tutor.db")
    assert "unencrypted" in str(e.value) and "key" in str(e.value)
    assert not (tmp_path / "tutor.db").exists(), "nothing may be created"


def test_the_module_reads_a_missing_or_empty_key_file_as_no_key(monkeypatch, tmp_path):
    """The loader that sets _DB_KEY: a missing file and a blank file both give None while the requirement stays on."""
    import importlib.util
    for name, text in (("gone.key", None), ("empty.key", "  \n")):
        kf = tmp_path / name
        if text is not None:
            kf.write_text(text)
        monkeypatch.setenv("OKAE_DB_KEY_FILE", str(kf))
        monkeypatch.setenv("OKAE_DB_PATH", str(tmp_path / "x.db"))
        spec = importlib.util.spec_from_file_location("okae_db_probe_" + name.replace(".", "_"), db.__file__)
        probe = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(probe)                       # a private copy: the real module is untouched
        assert probe._DB_KEY is None and probe._KEY_REQUIRED is True, name


def test_no_key_configured_is_unchanged_for_development_and_tests(monkeypatch, tmp_path):
    _config(monkeypatch, False, None)
    conn = db._connect(tmp_path / "tutor.db")
    conn.execute("CREATE TABLE t (x)")
    conn.close()
    assert (tmp_path / "tutor.db").exists()


def test_an_existing_database_is_not_touched_by_the_rule(monkeypatch, tmp_path):
    import sqlite3
    sqlite3.connect(tmp_path / "tutor.db").close()
    _config(monkeypatch, True, None)
    db._connect(tmp_path / "tutor.db").close()            # legacy plaintext file: left as it was, not created


def test_the_message_tells_the_operator_what_to_do(monkeypatch, tmp_path):
    _config(monkeypatch, True, None)
    with pytest.raises(RuntimeError) as e:
        db._connect(tmp_path / "tutor.db")
    assert "okae-firstboot" in str(e.value)
