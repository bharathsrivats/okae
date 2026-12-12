"""The vector store never calls the telemetry sender, whatever versions are installed.

Found 2026-11-13 on Box 2: every retrieval logged "Failed to send telemetry event ClientCreateCollectionEvent". Reproduced
locally: with ANONYMIZED_TELEMETRY=False in the environment AND Settings(anonymized_telemetry=False), chromadb 0.5.23 with
posthog 7.86.6 still calls posthog.capture on every client start and collection open. The newer posthog's different
signature makes that call raise, so nothing is sent today; an upgrade that removes the mismatch (the chromadb upgrade test
T36, a Dependabot bump, a downgrade of posthog) would turn it into a real outbound event from a classroom. The offline
promise must not rest on a version mismatch: telemetry is now replaced by a client that does nothing."""
import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
chromadb = pytest.importorskip("chromadb")
from app.services import chroma_quiet  # noqa: E402


def test_the_shared_settings_replace_the_telemetry_client(tmp_path):
    s = chroma_quiet.settings()
    assert s.anonymized_telemetry is False
    assert s.chroma_product_telemetry_impl == "app.services.chroma_quiet.NoProductTelemetry"
    assert s.chroma_telemetry_impl == "app.services.chroma_quiet.NoProductTelemetry"


def test_a_real_client_never_reaches_the_posthog_sender(tmp_path, monkeypatch):
    posthog = pytest.importorskip("posthog")
    calls = []
    monkeypatch.setattr(posthog, "capture", lambda *a, **k: calls.append((a, k)))
    client = chromadb.PersistentClient(path=str(tmp_path / "c"), settings=chroma_quiet.settings())
    col = client.get_or_create_collection("tele_test")
    col.add(ids=["1"], documents=["a"], embeddings=[[0.1, 0.2, 0.3]])
    col.query(query_embeddings=[[0.1, 0.2, 0.3]], n_results=1)
    assert calls == [], f"telemetry was sent to posthog: {calls[:2]}"


def test_the_old_settings_did_reach_the_sender_so_this_test_can_fail(tmp_path, monkeypatch):
    """Proof the check above is able to fail: the settings the app used before still call the sender."""
    posthog = pytest.importorskip("posthog")
    calls = []
    monkeypatch.setattr(posthog, "capture", lambda *a, **k: calls.append(a))
    monkeypatch.delitem(sys.modules, "pytest", raising=False)      # chromadb disables itself when it sees pytest loaded
    try:
        client = chromadb.PersistentClient(path=str(tmp_path / "old"), settings=chromadb.config.Settings(anonymized_telemetry=False))
        client.get_or_create_collection("tele_test")
    finally:
        sys.modules["pytest"] = pytest
    assert calls, "the previous configuration no longer reaches the sender: this guard may be obsolete"


def _client_calls(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "PersistentClient":
            yield node


def test_every_place_that_opens_the_store_uses_the_shared_settings():
    bad = []
    for p in list((ROOT / "app").rglob("*.py")) + list((ROOT / "scripts").rglob("*.py")):
        for node in _client_calls(p):
            kw = {k.arg: ast.unparse(k.value) for k in node.keywords}
            if "chroma_quiet.settings()" not in kw.get("settings", ""):
                bad.append(f"{p.relative_to(ROOT)}:{node.lineno}")
    assert not bad, bad
