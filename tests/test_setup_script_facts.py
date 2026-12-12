"""Facts about deploy/pi/setup.sh that were wrong (document audit, 2026-11-12), pinned so they stay right.

setup.sh cannot be run here (it needs a Pi, root and the network), so these read the script. What they do not
prove: that an install on a fresh card works end to end (T38)."""
import re
from pathlib import Path

S = (Path(__file__).resolve().parent.parent / "deploy" / "pi" / "setup.sh").read_text(encoding="utf-8")

import pathlib


def test_the_pack_extraction_tool_is_installed_by_the_script():
    """The pack is unpacked with `zstd -d`; a fresh Pi OS has no zstd."""
    assert "| zstd -d" in S
    apt = S[S.index("apt install -y --no-install-recommends \\\n  python3"):]
    block = apt[:apt.index("cmake pkg-config") + 20]
    assert re.search(r"\bzstd\b", block), "zstd is used but never installed"


def test_the_release_download_names_the_repository_that_exists():
    assert "bharathsrivats/open-edtech-ai-kit" not in S.split("OKAE_REPO", 1)[1][:200]
    assert '${OKAE_REPO:-bharathsrivats/okae}' in S


def test_the_vision_model_is_pulled_only_when_vision_is_switched_on():
    """OKAE_VISION=ocr (the Pi's mode) reads photos with Tesseract and never loads the vision model: pulling
    1.8 GB for it was wasted time and disk. Only OKAE_VISION=1 pulls."""
    gate = S[S.index("Skipping vision model"):]
    head = S[S.rindex("if [", 0, S.index("Skipping vision model")):S.index("Skipping vision model")]
    assert '"${OKAE_VISION:-0}" != "1"' in head, head
    assert "OKAE_VISION:-0}\" = \"0\"" not in head


def test_the_teacher_check_opens_the_encrypted_database_the_app_way_and_never_creates_one():
    block = S[S.index("HAS_ADMIN=NO"):S.index('if [ "$HAS_ADMIN" = "NO" ]')]
    assert "import sqlite3" not in block and "sqlite3.connect" not in block, "plain sqlite3 cannot read the encrypted database"
    assert "standalone_db" in block
    assert '-f "$REPO_DIR/data/tutor.db"' in block, "must not create a database just to look"
    assert "sudo -u" in block, "run as the service user so nothing root-owned appears in data/"


def test_the_header_does_not_claim_the_vision_model_is_pulled_by_default():
    head = S[:S.index("set -")] if "set -" in S else S[:3000]
    assert "pull granite3.3:2b + granite3.2-vision:2b" not in head


def test_the_comment_about_the_shipped_profile_does_not_state_numbers_that_are_wrong():
    assert not re.search(r"MAX_RAG_CHUNKS=2\b", S) and "GENERATION_NUM_PREDICT=300" not in S   # 24 (the big-host default) is fine


def test_the_script_still_parses():
    import subprocess
    assert subprocess.run(["bash", "-n", str(Path(__file__).resolve().parent.parent / "deploy" / "pi" / "setup.sh")]).returncode == 0


def test_every_writable_path_of_the_service_is_created_by_setup():
    """A fresh clone has no logs/ folder; the service then fails with 226/NAMESPACE and the box never starts."""
    root = pathlib.Path(__file__).resolve().parents[1]
    unit = (root / "deploy/pi/systemd/edtech-tutor.service").read_text()
    paths = [w for ln in unit.splitlines() if ln.startswith("ReadWritePaths=") for w in ln.split("=", 1)[1].split()]
    created = (root / "deploy/pi/setup.sh").read_text().split("must exist before it starts", 1)[-1][:600]
    assert paths
    for w in paths:
        assert '"' + w.lstrip("-").replace("@@REPO@@", "$REPO_DIR") + '"' in created, w
