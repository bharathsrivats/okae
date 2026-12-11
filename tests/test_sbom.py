"""scripts/make_sbom.py: CycloneDX 1.5 SBOM from requirements.lock."""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import subprocess
import sys

import pytest

from scripts import make_sbom as sb

ROOT = pathlib.Path(__file__).resolve().parent.parent
LOCK = ROOT / "requirements.lock"


def _lock_names() -> dict[str, str]:
    out = {}
    for line in LOCK.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            name, ver = line.split("==")
            out[sb.canonical_name(name)] = ver
    return out


def _build(**kw):
    raw = LOCK.read_bytes()
    entries = sb.parse_lock(raw.decode())
    args = dict(version="4.3", commit="a" * 40, lock_sha256=hashlib.sha256(raw).hexdigest(),
                commit_time="2026-11-10T12:00:00+00:00")
    args.update(kw)
    return sb.build_sbom(entries, **args)


def test_every_lock_entry_appears_exactly_once_with_its_version():
    want = _lock_names()
    assert len(want) > 50, "requirements.lock looks truncated"
    comps = _build()["components"]
    got = {c["name"]: c["version"] for c in comps}
    assert got == want
    assert len(comps) == len(want)


def test_lock_is_fully_pinned_and_free_of_dev_tools():
    names = set(_lock_names())
    for line in LOCK.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            assert re.fullmatch(r"[A-Za-z0-9._-]+==[A-Za-z0-9._+!-]+", line), line
    for dev in ("pytest", "bandit", "pip-audit", "weasyprint", "pluggy"):
        assert dev not in names, dev
    # every top-level runtime requirement is present
    for top in ("flask", "werkzeug", "requests", "chromadb", "sentence-transformers",
                "torch", "pillow", "numpy", "faster-whisper", "av",
                "segno", "gunicorn", "gevent", "psutil", "sqlcipher3"):
        assert top in names, top


def test_structure_is_cyclonedx_1_5():
    s = _build()
    assert s["bomFormat"] == "CycloneDX"
    assert s["specVersion"] == "1.5"
    assert re.fullmatch(r"urn:uuid:[0-9a-f-]{36}", s["serialNumber"])
    assert s["version"] == 1
    root = s["metadata"]["component"]
    assert root["type"] == "application"
    assert root["version"] == "4.3"
    assert {"name": "okae:git-commit", "value": "a" * 40} in root["properties"]
    assert s["metadata"]["timestamp"] == "2026-11-10T12:00:00Z"
    refs = [c["bom-ref"] for c in s["components"]]
    assert len(refs) == len(set(refs))
    for c in s["components"]:
        assert c["type"] == "library"
        assert c["purl"] == f"pkg:pypi/{c['name']}@{c['version']}"
        assert c["bom-ref"] == c["purl"]
    deps = {d["ref"]: d["dependsOn"] for d in s["dependencies"]}
    assert set(deps[root["bom-ref"]]) == set(refs)
    assert set(deps) == set(refs) | {root["bom-ref"]}


def test_output_is_deterministic_and_input_sensitive():
    assert sb.render(_build()) == sb.render(_build())
    assert sb.render(_build()) != sb.render(_build(commit="b" * 40))
    assert sb.render(_build()) != sb.render(_build(version="4.4"))
    assert sb.render(_build()) != sb.render(_build(lock_sha256="0" * 64))


def test_cli_writes_identical_bytes_twice_and_valid_json(tmp_path):
    outs = []
    for n in (1, 2):
        out = tmp_path / f"sbom{n}.json"
        r = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "make_sbom.py"), "--out", str(out),
             "--version", "9.9", "--commit", "c" * 40],
            capture_output=True, text=True, timeout=60,
            env={"PATH": "/usr/bin:/bin", "SOURCE_DATE_EPOCH": "1700000000"},
        )
        assert r.returncode == 0, r.stderr
        outs.append(out.read_bytes())
    assert outs[0] == outs[1]
    doc = json.loads(outs[0])
    assert doc["metadata"]["timestamp"] == "2023-11-14T22:13:20Z"
    assert len(doc["components"]) == len(_lock_names())


def test_hashes_in_a_lock_are_carried_through():
    h = "ab" * 32
    entries = sb.parse_lock(f"Foo_Bar==1.2.3 \\\n    --hash=sha256:{h}\nbaz==2.0\n")
    assert [e["name"] for e in entries] == ["baz", "foo-bar"]
    comp = {c["name"]: c for c in sb.build_sbom(
        entries, version="1", commit=None, lock_sha256="0" * 64)["components"]}
    assert comp["foo-bar"]["hashes"] == [{"alg": "SHA-256", "content": h}]
    assert "hashes" not in comp["baz"]


@pytest.mark.parametrize("bad", [
    "flask>=3\n",
    "flask\n",
    "flask==3.1.3\nflask==3.1.4\n",
    "-e git+https://example.invalid/x.git#egg=x\n",
    "# only comments\n",
    "",
])
def test_bad_lock_fails_closed(bad):
    with pytest.raises(sb.LockError):
        sb.parse_lock(bad)


def test_cli_refuses_a_bad_lock_and_a_missing_lock(tmp_path):
    bad = tmp_path / "bad.lock"
    bad.write_text("flask>=3\n")
    for lock in (bad, tmp_path / "absent.lock"):
        r = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "make_sbom.py"), "--lock", str(lock),
             "--out", str(tmp_path / "o.json")],
            capture_output=True, text=True, timeout=60,
        )
        assert r.returncode == 2
        assert not (tmp_path / "o.json").exists()
