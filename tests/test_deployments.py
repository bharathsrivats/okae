"""The deployment and partner tracker (scripts/deployments.py).

Every test that writes runs against a temporary copy of the deployments directory, never the real one."""
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "deployments.py"
REAL = REPO / "deployments"

spec = importlib.util.spec_from_file_location("deployments_cli", SCRIPT)
dep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dep)


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "deployments"
    (r / "photos").mkdir(parents=True)
    (r / "registry.json").write_text('{"about": "t", "entries": []}')
    return r


def run(root, *args):
    return dep.main(["--root", str(root), *args])


def add(root, id_="example-school", consent="no-children"):
    return run(root, "add", id_, "--organization", "Example School", "--stage", "pilot",
               "--country", "India", "--consent-photos", consent)


def gps_jpeg(path, size=(3000, 2000)):
    img = Image.new("RGB", size, (200, 80, 40))
    ex = Image.Exif()
    ex[271] = "PhoneMaker"
    ex[34853] = {1: "N", 2: (12.0, 58.0, 0.0), 3: "E", 4: (77.0, 35.0, 0.0)}
    img.save(path, "JPEG", exif=ex)
    assert Image.open(path).getexif()


def assert_clean(path):
    img = Image.open(path)
    assert img.format == "JPEG"
    assert len(img.getexif()) == 0
    assert "exif" not in img.info and "xmp" not in img.info and "XML:com.adobe.xmp" not in img.info
    assert max(img.size) <= 1600


def test_shipped_registry_valid_and_photos_match():
    if not (REAL / "registry.json").is_file():
        pytest.skip("the public repository ships no deployment registry")
    data = json.loads((REAL / "registry.json").read_text())
    assert dep.validate_registry(data) == []
    listed = set()
    for e in data["entries"]:
        for p in e["photos"]:
            assert (REAL / p).is_file(), p
            listed.add(p)
    on_disk = {str(p.relative_to(REAL)) for p in (REAL / "photos").rglob("*")
               if p.is_file() and p.name != ".gitkeep"}
    assert on_disk == listed


def test_shipped_images_have_no_metadata():
    for p in (REAL / "photos").rglob("*"):
        if p.is_file() and p.name != ".gitkeep":
            assert_clean(p)


def test_photo_strips_gps_and_resizes(root, tmp_path):
    assert add(root) == 0
    src = tmp_path / "in.jpg"
    gps_jpeg(src)
    assert run(root, "photo", "example-school", str(src)) == 0
    out = root / "photos" / "example-school" / "example-school-01.jpg"
    assert_clean(out)
    assert max(Image.open(out).size) == 1600
    assert b"PhoneMaker" not in out.read_bytes()
    entry = json.loads((root / "registry.json").read_text())["entries"][0]
    assert entry["photos"] == ["photos/example-school/example-school-01.jpg"]
    assert run(root, "photo", "example-school", str(src)) == 0
    assert (root / "photos" / "example-school" / "example-school-02.jpg").is_file()


@pytest.mark.skipif(shutil.which("sips") is None, reason="sips (macOS) not present")
def test_photo_from_os_made_heic(root, tmp_path):
    assert add(root) == 0
    png = tmp_path / "x.png"
    Image.new("RGB", (2400, 1800), (10, 120, 200)).save(png)
    heic = tmp_path / "x.heic"
    subprocess.run(["sips", "-s", "format", "heic", str(png), "--out", str(heic)],
                   check=True, capture_output=True)
    assert heic.read_bytes()[4:12] == b"ftypheic" or b"ftyp" in heic.read_bytes()[:16]
    assert run(root, "photo", "example-school", str(heic)) == 0
    assert_clean(root / "photos" / "example-school" / "example-school-01.jpg")


def test_photo_refused_when_consent_none(root, tmp_path, capsys):
    assert add(root, consent="none") == 0
    src = tmp_path / "in.jpg"
    gps_jpeg(src, (100, 100))
    assert run(root, "photo", "example-school", str(src)) == 1
    assert "consent_photos" in capsys.readouterr().err
    assert not list((root / "photos").rglob("*.jpg"))


def test_bad_stage_and_bad_id_exit_1_no_traceback(root):
    assert add(root) == 0
    for args in (["stage", "example-school", "flying"],
                 ["add", "Bad_ID", "--organization", "X", "--stage", "pilot", "--country", "India"],
                 ["add", "ok-id", "--organization", "X", "--stage", "nope", "--country", "India"],
                 ["stage", "missing-id", "pilot"]):
        p = subprocess.run([sys.executable, str(SCRIPT), "--root", str(root), *args],
                           capture_output=True, text=True)
        assert p.returncode == 1, args
        assert "Traceback" not in p.stderr + p.stdout, args
        assert p.stderr.strip()


def test_stage_moves_and_note(root):
    assert add(root) == 0
    assert run(root, "stage", "example-school", "deployment", "--note", "Went live") == 0
    e = json.loads((root / "registry.json").read_text())["entries"][0]
    assert e["stage"] == "deployment" and e["status_note"] == "Went live"


def test_render_idempotent_and_between_markers(root, capsys):
    assert add(root) == 0
    readme = root / "README.md"
    readme.write_text("intro\n<!-- registry:start -->\nold\n<!-- registry:end -->\noutro\n")
    assert run(root, "render") == 0
    first = readme.read_text()
    assert run(root, "render") == 0
    assert readme.read_text() == first
    assert first.startswith("intro\n") and first.endswith("outro\n")
    assert "Example School" in first and "old" not in first
    assert run(root, "list") == 0
    assert "example-school" in capsys.readouterr().out
