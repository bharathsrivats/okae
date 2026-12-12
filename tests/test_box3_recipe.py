"""scripts/make_box3_recipe.py: deterministic Box 3 (encrypted build) image recipe."""
from __future__ import annotations

import getpass
import hashlib
import json
import pathlib
import platform
import shutil
import socket
import subprocess
import sys

from scripts import make_box3_recipe as mr

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMMIT = "b" * 40


def _tree(tmp_path, *, systemd=("edtech-tutor.service", "okae-backup.timer"), skip=()):
    """A small repository-shaped tree; files in `skip` are not created."""
    root = tmp_path / "repo"
    files = {
        "requirements.lock": "flask==3.0.0\n",
        "deploy/pi/build_image.sh": "#!/bin/bash\necho build\n",
        "deploy/pi/okae-firstboot.sh": "#!/bin/bash\necho first\n",
        "docs/KEY_MANAGEMENT.md": "# design\n",
    }
    for name in systemd:
        files[f"deploy/pi/systemd/{name}"] = f"[Unit]\nDescription={name}\n"
    for rel, body in files.items():
        if rel in skip:
            continue
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    return root


def _run(root, out, version="4.3", commit=COMMIT):
    rc = mr.main(["--version", version, "--out-dir", str(out), "--root", str(root), "--commit", commit])
    assert rc == 0
    return (out / mr.JSON_NAME).read_bytes(), (out / mr.MD_NAME).read_bytes()


def test_same_inputs_give_byte_identical_output(tmp_path):
    root = _tree(tmp_path)
    a = _run(root, tmp_path / "a")
    b = _run(root, tmp_path / "b")
    assert a == b
    # a second tree with the same contents at a different location is identical too
    other = tmp_path / "elsewhere"
    other.mkdir()
    root2 = _tree(other)
    assert _run(root2, tmp_path / "c") == a


def test_a_changed_file_changes_its_hash_and_the_output(tmp_path):
    root = _tree(tmp_path)
    before_json, before_md = _run(root, tmp_path / "a")
    (root / "deploy/pi/systemd/edtech-tutor.service").write_text("[Unit]\nChanged=1\n", encoding="utf-8")
    after_json, after_md = _run(root, tmp_path / "b")
    assert before_json != after_json and before_md != after_md
    old = {r["path"]: r for r in json.loads(before_json)["inputs"]}
    new = {r["path"]: r for r in json.loads(after_json)["inputs"]}
    changed = [p for p in new if new[p] != old[p]]
    assert changed == ["deploy/pi/systemd/edtech-tutor.service"]
    want = hashlib.sha256((root / changed[0]).read_bytes()).hexdigest()
    assert new[changed[0]]["sha256"] == want


def test_every_required_input_is_hashed_and_a_new_unit_is_picked_up(tmp_path):
    root = _tree(tmp_path)
    (root / "deploy/pi/systemd/okae-unlock.service").write_text("[Unit]\n", encoding="utf-8")
    rec = json.loads(_run(root, tmp_path / "o")[0])
    rows = {r["path"]: r for r in rec["inputs"]}
    for rel in ("requirements.lock", "deploy/pi/build_image.sh", "deploy/pi/okae-firstboot.sh",
                "deploy/pi/systemd/edtech-tutor.service", "deploy/pi/systemd/okae-backup.timer",
                "deploy/pi/systemd/okae-unlock.service"):
        assert rows[rel]["sha256"] == hashlib.sha256((root / rel).read_bytes()).hexdigest(), rel
    assert [r["path"] for r in rec["inputs"]] == sorted(rows)


def test_a_missing_optional_file_is_listed_as_absent_not_a_crash(tmp_path):
    root = _tree(tmp_path, systemd=(), skip=("deploy/pi/okae-firstboot.sh", "docs/KEY_MANAGEMENT.md"))
    assert not (root / "deploy/pi/systemd").exists()
    rec = json.loads(_run(root, tmp_path / "o")[0])
    rows = {r["path"]: r for r in rec["inputs"]}
    assert rows["deploy/pi/okae-firstboot.sh"] == {"path": "deploy/pi/okae-firstboot.sh", "status": "absent"}
    assert rows["docs/KEY_MANAGEMENT.md"]["status"] == "absent"
    assert "sha256" in rows["requirements.lock"]
    md = (tmp_path / "o" / mr.MD_NAME).read_text(encoding="utf-8")
    assert "absent" in md


def test_output_never_carries_a_home_path_or_the_machine_name(tmp_path):
    root = _tree(tmp_path)
    blob = b"".join(_run(root, tmp_path / "o")).decode("utf-8")
    forbidden = {str(tmp_path), str(pathlib.Path.home()), str(ROOT), "/Users/", "/home/"}
    # a machine or user name is only a meaningful probe when it is not an ordinary word the recipe itself uses
    source = pathlib.Path(mr.__file__).read_text(encoding="utf-8").lower()
    for name in (socket.gethostname(), platform.node(), getpass.getuser()):
        if len(name) >= 5 and name.lower() not in source:
            forbidden.add(name)
    for token in forbidden:
        assert token not in blob, token
    # the real repository too, with no override of the root
    out = tmp_path / "real"
    assert mr.main(["--version", "4.3", "--out-dir", str(out)]) == 0
    real = b"".join(((out / mr.JSON_NAME).read_bytes(), (out / mr.MD_NAME).read_bytes())).decode("utf-8")
    for token in forbidden:
        assert token not in real, token


def test_recipe_states_the_build_command_slots_status_and_commit(tmp_path):
    root = _tree(tmp_path)
    jb, mb = _run(root, tmp_path / "o")
    rec = json.loads(jb)
    assert rec["build"]["command"] == "OKAE_ENCRYPT=1 deploy/pi/build_image.sh --encrypt"
    assert rec["build"]["env"] == {"OKAE_ENCRYPT": "1"}
    assert rec["commit"] == COMMIT and rec["version"] == "4.3"
    assert [s["slot"] for s in rec["key_slots"]] == ["school key", "teacher passphrase", "recovery key"]
    assert "holds no key" in rec["key_custody"]
    assert "not yet tested on Pi hardware" in rec["status"]
    text = jb.decode() + mb.decode()
    assert "OKAE_ENCRYPT=1 deploy/pi/build_image.sh --encrypt" in mb.decode()
    low = text.lower()
    for claim in ("production ready", "enterprise grade", "certified", "fully tested"):
        assert claim not in low, claim
    assert "—" not in text, "no em dashes"


def test_inside_and_outside_lists_still_match_the_design_document():
    doc = (ROOT / "docs" / "KEY_MANAGEMENT.md").read_text(encoding="utf-8").lower()
    for item in (*mr.INSIDE_VOLUME, *mr.OUTSIDE_VOLUME):
        assert item.lower() in doc, f"{item!r} no longer appears in docs/KEY_MANAGEMENT.md"
    for needle in ("school key", "teacher passphrase", "recovery key", "holds no key"):
        assert needle in doc


def test_missing_git_gives_unknown_commit_and_bad_commit_is_refused(tmp_path):
    root = _tree(tmp_path)  # not a git repository
    out = tmp_path / "o"
    assert mr.main(["--version", "1", "--out-dir", str(out), "--root", str(root)]) == 0
    assert json.loads((out / mr.JSON_NAME).read_text())["commit"] == "unknown"
    assert mr.main(["--version", "1", "--out-dir", str(tmp_path / "x"), "--root", str(root), "--commit", "nothex"]) == 2


def test_cli_runs_as_a_script_twice_with_identical_bytes(tmp_path):
    script = ROOT / "scripts" / "make_box3_recipe.py"
    outs = []
    for name in ("one", "two"):
        out = tmp_path / name
        r = subprocess.run([sys.executable, str(script), "--version", "9.9", "--out-dir", str(out),
                            "--commit", COMMIT], capture_output=True, text=True, cwd=tmp_path)
        assert r.returncode == 0, r.stderr
        outs.append(((out / mr.JSON_NAME).read_bytes(), (out / mr.MD_NAME).read_bytes()))
    assert outs[0] == outs[1]
    shutil.rmtree(tmp_path / "one")
