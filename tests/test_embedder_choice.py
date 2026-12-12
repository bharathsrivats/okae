"""An existing library keeps the search model that built it; a new one gets the new-setup model."""
import pytest

import app.services.rag as rag

OLD, NEW = "BAAI/bge-small-en-v1.5", "ibm-granite/granite-embedding-30m-english"


def choose(monkeypatch, stamp, filled, forced=None):
    monkeypatch.setattr(rag, "_stored_library", lambda: (object(), stamp, filled))
    monkeypatch.setattr(rag, "EMBEDDING_MODEL", forced or OLD)
    monkeypatch.setattr(rag, "EMBEDDING_MODEL_FORCED", bool(forced))
    return rag.EMBEDDING_MODEL if rag._library_is_legacy() else rag.EMBEDDING_MODEL_NEW_SETUP


@pytest.mark.parametrize("stamp,filled,forced,expected", [
    (None, False, None, NEW),                                   # new setup
    (NEW, True, None, NEW),                                     # new library, restarted
    (None, True, None, OLD),                                    # library built before stamps
    (None, True, "local:data/models/bge-small-int8", "local:data/models/bge-small-int8"),
    (None, True, "BAAI/bge-base-en-v1.5", "BAAI/bge-base-en-v1.5"),  # deployer's own choice
    (None, False, OLD, OLD),                                    # new setup, old model asked for
])
def test_choice(monkeypatch, stamp, filled, forced, expected):
    assert choose(monkeypatch, stamp, filled, forced) == expected


@pytest.mark.parametrize("stamp,filled,forced", [
    (None, True, NEW), (NEW, True, OLD), ("some/other-model", True, None),
])
def test_mismatch_is_refused(monkeypatch, stamp, filled, forced):
    with pytest.raises(RuntimeError):
        choose(monkeypatch, stamp, filled, forced)
