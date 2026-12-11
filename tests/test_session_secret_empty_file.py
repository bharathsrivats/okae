"""The encrypted build pre-creates secrets/session.secret EMPTY inside the volume (so the card-side bind target has a
source). Its mtime is fresh, so an age-only check called it current and the app booted with an empty secret key, which
Flask treats as no key at all: every sign-in fails. An empty or short file must be replaced with a new secret."""
import os

from app.main import _rotate_session_secret_if_stale


def test_an_empty_session_secret_file_is_replaced_not_used(tmp_path):
    p = tmp_path / "session.secret"
    p.write_bytes(b"")
    os.chmod(p, 0o600)
    key = _rotate_session_secret_if_stale(p)
    assert len(key) == 32 and p.read_bytes() == key
    assert os.stat(p).st_mode & 0o777 == 0o600


def test_a_short_session_secret_file_is_replaced(tmp_path):
    p = tmp_path / "session.secret"
    p.write_bytes(b"abc")
    os.chmod(p, 0o600)
    assert len(_rotate_session_secret_if_stale(p)) == 32


def test_a_current_full_secret_is_kept(tmp_path):
    p = tmp_path / "session.secret"
    good = os.urandom(32)
    p.write_bytes(good)
    os.chmod(p, 0o600)
    assert _rotate_session_secret_if_stale(p) == good
