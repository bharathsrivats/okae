"""Pytest fixtures for the OKAE smoke suite.

v4.2.5 round-9 audit R9#11 MED — every test session now runs against a
TEMP SQLite DB (controlled via OKAE_DB_PATH env var, set BEFORE
importing app.main). Pre-fix the suite wrote into the production
`data/tutor.db`, leaving stray pytest_* rows after every run and
sometimes failing to clean up where the round-7 F8 append-only
trigger blocked the DELETE. The temp DB is initialised by app.main's
import-time `init_db()` call.
"""
from __future__ import annotations

import atexit
import os
import shutil
import tempfile

import pytest

# Set the env var BEFORE the first import of app.main, otherwise
# `app.models.database.DB_PATH` resolves to the production path.
# v4.2.5 round-10 audit R10#8 LOW — use a temp DIR (not a file) so we
# can remove it via shutil.rmtree on atexit. Pre-fix the
# `pytest_sessionfinish` hook only ran on graceful pytest exit;
# Ctrl-C / segfault / OOM-kill leaked the file (and -wal/-shm
# siblings) into $TMPDIR, accumulating ~100MB after a few dozen
# cancelled runs. atexit fires on more shutdown paths than the
# pytest hook AND survives across pytest re-runs of the same
# python process.
_TMP_DIR = tempfile.mkdtemp(prefix="okae_pytest_")
os.environ["OKAE_DB_PATH"] = os.path.join(_TMP_DIR, "tutor.db")
# The after-answer note extractor runs in a background thread and calls the model. Left on, a stray call from one
# test holds the model queue while a later test inspects it. Tests of the extractor itself call it directly.
os.environ.setdefault("OKAE_EXTRACT_INSIGHTS", "0")
# The "Textbook only" switch ships ON, but the rest of the suite mocks retrieval as empty and checks what the model
# answers. Its own tests (tests/test_textbook_only.py) set the default explicitly, on and off.
os.environ.setdefault("OKAE_TEXTBOOK_ONLY_DEFAULT", "0")


@atexit.register
def _cleanup_tmp_dir():
    shutil.rmtree(_TMP_DIR, ignore_errors=True)


from app.main import app  # noqa: E402 — must come after env override


@pytest.fixture(scope="session")
def flask_app():
    return app


@pytest.fixture
def client(flask_app):
    return flask_app.test_client()


@pytest.fixture
def app_ctx(flask_app):
    with flask_app.app_context():
        yield


def pytest_sessionfinish(session, exitstatus):
    """Tear down the temp DB after the suite finishes (graceful path).
    The atexit hook above is the catch-all for non-graceful exits."""
    shutil.rmtree(_TMP_DIR, ignore_errors=True)
