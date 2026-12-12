"""Editions stay overlays: C1 sets the owner's decision, C2 only sets keys the app reads, showcase stays honest.
Public export: the A and B overlays are private, so these tests read C1 and C2 (identical settings)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import edition  # noqa: E402


def test_edition_c1_sets_only_the_owners_decision():
    """Owner's model decision 2026-12-10; 4 passages and the three accuracy switches measured
    2026-12-11 (60-question A/B and 450-question runs)."""
    assert edition.parse(ROOT / "editions" / "c1-8gb.env") == {
        "OLLAMA_MODEL": "granite4.2:3b", "OLLAMA_MODEL_FAST": "granite4.2:3b",
        "OLLAMA_NUM_CTX": "4096", "MAX_RAG_CHUNKS": "4", "OKAE_RAG_CHUNK_CHARS": "350",
        "OKAE_ANSWER_HINTS": "1", "OKAE_RESULT_FIRST": "1", "OKAE_PREMISE_CHECK": "1"}


def test_edition_c2_only_sets_keys_the_app_reads():
    source = (ROOT / "app" / "config.py").read_text()
    unknown = [k for k in edition.parse(ROOT / "editions" / "c2-16gb.env") if f'"{k}"' not in source]
    assert unknown == []


def test_showcase_entry_is_captured_only_with_a_record():
    items = json.loads((ROOT / "editions" / "showcase.json").read_text())["items"]
    assert len({i["id"] for i in items}) == len(items)
    for item in items:
        assert item["status"] in ("target", "captured"), item["id"]
        assert item["status"] == "target" or item.get("record"), item["id"]


def test_a_stranger_can_install_without_a_curriculum_pack():
    """No flag needed: without a pack the installer starts with an empty library (2026-12-10)."""
    setup = (ROOT / "deploy" / "pi" / "setup.sh").read_text()
    assert "No curriculum chosen" not in setup
    assert "starting with an empty library" in setup and "starting with an empty open library" in setup
