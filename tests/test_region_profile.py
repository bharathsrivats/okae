"""OKAE_REGION=guatemala in deploy/pi/setup.sh: run the real block against a temp tutor.env."""
import re
import subprocess
from pathlib import Path

SETUP = Path(__file__).resolve().parent.parent / "deploy" / "pi" / "setup.sh"


def _block() -> str:
    s = SETUP.read_text()
    start = s.index("# Regional profile. OKAE_REGION=guatemala")
    end = s.index("esac", start) + len("esac")
    return s[start:end]


def _run(tmp_path, region, env_text="OKAE_BRAND=example\nOKAE_UI_LANG=en\nOKAE_AUTO_L1_MODE=enhanced\n", times=1):
    env = tmp_path / "tutor.env"
    env.write_text(env_text)
    script = _block().replace("/etc/okae/tutor.env", str(env))
    for _ in range(times):
        out = subprocess.run(["bash", "-c", f"OKAE_REGION={region!r}\n{script}"], capture_output=True, text=True)
        assert out.returncode == 0, out.stderr
    return env.read_text(), out.stdout


def _vals(text, key):
    return re.findall(rf"^{key}=(.*)$", text, re.M)


def test_guatemala_sets_spanish_screens_and_full_spanish_answers(tmp_path):
    text, out = _run(tmp_path, "guatemala")
    assert _vals(text, "OKAE_UI_LANG") == ["es"] and _vals(text, "OKAE_AUTO_L1_MODE") == ["full"]
    assert _vals(text, "OKAE_BRAND") == ["example"], "other settings are untouched"


def test_running_twice_leaves_one_value_each(tmp_path):
    text, _ = _run(tmp_path, "Guatemala", times=2)
    assert _vals(text, "OKAE_UI_LANG") == ["es"] and _vals(text, "OKAE_AUTO_L1_MODE") == ["full"]


def test_no_region_changes_nothing(tmp_path):
    before = "OKAE_BRAND=example\nOKAE_UI_LANG=en\nOKAE_AUTO_L1_MODE=enhanced\n"
    text, _ = _run(tmp_path, "", env_text=before)
    assert text == before


def test_unknown_region_is_ignored_with_a_warning(tmp_path):
    before = "OKAE_UI_LANG=en\n"
    text, out = _run(tmp_path, "atlantis; rm -rf /", env_text=before)
    assert text == before and "unknown OKAE_REGION" in out


def test_spanish_voice_script_pins_hashes():
    s = (SETUP.parent.parent.parent / "scripts" / "download_voice_es.sh").read_text()
    assert re.search(r'ONNX_SHA256="[0-9a-f]{64}"', s) and re.search(r'JSON_SHA256="[0-9a-f]{64}"', s)
    assert "/resolve/main/" not in s, "pinned to a commit, not a moving branch"
