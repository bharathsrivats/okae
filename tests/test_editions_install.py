"""The two public editions install as the documents say (2026-12-10; public export: C1 and C2 only, A and B refused).

Covers: the edition table (owner decisions), the 16 GB memory refusal, writing an edition into
tutor.env, the models the installer pulls, the installer needing no flag on a fresh clone,
first boot seeding no demo students, no browser speech service, and the data-download button.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import edition  # noqa: E402

SETUP = (ROOT / "deploy" / "pi" / "setup.sh").read_text()
FIRSTBOOT = (ROOT / "deploy" / "pi" / "okae-firstboot.sh").read_text()
GIB_KB = 1024 * 1024


def _meminfo(tmp_path, kb):
    p = tmp_path / "meminfo"
    p.write_text(f"MemTotal:       {kb} kB\nMemFree:        1000 kB\n")
    return p


# ---- the edition table ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["c1", "C1"])
def test_8gb_editions_ship_granite_4_2_with_four_short_passages(name):
    env = edition.effective(name)
    assert env["OLLAMA_MODEL"] == "granite4.2:3b"
    assert env["OLLAMA_MODEL_FAST"] == "granite4.2:3b"   # one model resident on 8 GB
    assert (env["MAX_RAG_CHUNKS"], env["OKAE_RAG_CHUNK_CHARS"], env["OLLAMA_NUM_CTX"]) == ("4", "350", "4096")
    assert (env["OKAE_ANSWER_HINTS"], env["OKAE_RESULT_FIRST"], env["OKAE_PREMISE_CHECK"]) == ("1", "1", "1")


@pytest.mark.parametrize("name", ["c2", "C2"])
def test_16gb_editions_ship_the_measured_gemma_profile(name):
    env = edition.effective(name)
    assert env["OLLAMA_MODEL"] == "gemma4:e4b-it-q4_K_M"
    assert (env["MAX_RAG_CHUNKS"], env["OKAE_RAG_CHUNK_CHARS"], env["OLLAMA_NUM_CTX"]) == ("4", "350", "4096")
    assert env["OKAE_RAG_NUM_PREDICT"] == "600"
    assert env["OKAE_PREMISE_CHECK"] == "1"


@pytest.mark.parametrize("c", ["c1", "c2"])
def test_public_editions_hold_the_open_library(c):
    assert edition.LIBRARY[c] == "open"
    assert set(edition.OVERLAYS) == {"c1", "c2"}


@pytest.mark.parametrize("name", ["c1", "c2"])
def test_every_overlay_key_is_read_by_the_app(name):
    source = (ROOT / "app" / "config.py").read_text()
    assert [k for k in edition.overlay(name) if f'"{k}"' not in source] == []


@pytest.mark.parametrize("name", ["D", "A", "b"])
def test_unknown_edition_is_refused(name):
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "edition.py"), "--get", name, "OLLAMA_MODEL"],
                       capture_output=True, text=True)
    assert r.returncode != 0 and "C1 or C2" in r.stderr


def test_models_lists_each_model_once():
    assert edition.models("c1") == ["granite4.2:3b"]
    assert edition.models("c2") == ["gemma4:e4b-it-q4_K_M", "granite3.3:2b"]


# ---- memory refusal ------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["c2"])
def test_16gb_edition_refused_on_an_8gb_board(tmp_path, name):
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "edition.py"), "--check-memory", name,
                        str(_meminfo(tmp_path, 8 * GIB_KB - 200_000))], capture_output=True, text=True)
    assert r.returncode == 1
    assert "16 GB" in r.stderr and "OKAE_EDITION=C1" in r.stderr


@pytest.mark.parametrize("name, kb", [("c1", 8 * GIB_KB - 200_000), ("c2", 16 * GIB_KB - 300_000)])
def test_edition_accepted_on_enough_memory(tmp_path, name, kb):
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "edition.py"), "--check-memory", name,
                        str(_meminfo(tmp_path, kb))], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_unreadable_meminfo_refuses_a_16gb_edition(tmp_path):
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "edition.py"), "--check-memory", "c2",
                        str(tmp_path / "missing")], capture_output=True, text=True)
    assert r.returncode == 1


# ---- writing an edition into tutor.env -----------------------------------------------------------

def test_apply_replaces_edition_keys_and_keeps_everything_else(tmp_path):
    env = tmp_path / "tutor.env"
    env.write_text("# header\nOLLAMA_MODEL=granite3.3:2b\nMAX_RAG_CHUNKS=9\nOKAE_BRAND=example\n# OLLAMA_NUM_CTX=16384\n")
    edition.apply("c1", env)
    edition.apply("c1", env)                      # idempotent
    text = env.read_text()
    got = edition.parse(env)
    assert got["OLLAMA_MODEL"] == "granite4.2:3b" and got["MAX_RAG_CHUNKS"] == "4"
    assert got["OKAE_BRAND"] == "example" and got["OKAE_EDITION"] == "C1"
    assert "# OLLAMA_NUM_CTX=16384" in text and "# header" in text
    assert len(re.findall(r"^OLLAMA_MODEL=", text, re.M)) == 1
    assert text.count("# Edition C1") == 1


@pytest.mark.parametrize("first, second", [("c2", "c1"), ("c1", "c2")])
def test_switching_edition_leaves_no_setting_of_the_old_one(tmp_path, first, second):
    env = tmp_path / "tutor.env"
    env.write_text((ROOT / "deploy" / "pi" / "tutor.env.example").read_text())
    edition.apply(first, env)
    edition.apply(second, env)
    got, want = edition.parse(env), edition.effective(second)
    for key in set().union(*(edition.overlay(n) for n in edition.OVERLAYS)):
        assert got.get(key) == want.get(key), key
    assert got["OKAE_EDITION"] == second.upper()


def test_apply_keeps_owner_and_mode(tmp_path):
    env = tmp_path / "tutor.env"
    env.write_text("OLLAMA_MODEL=x\n")
    env.chmod(0o640)
    inode = env.stat().st_ino
    edition.apply("c2", env)
    assert env.stat().st_ino == inode and (env.stat().st_mode & 0o777) == 0o640


# ---- installer -----------------------------------------------------------------------------------

def test_setup_parses():
    assert subprocess.run(["bash", "-n", str(ROOT / "deploy" / "pi" / "setup.sh")]).returncode == 0


def test_setup_reads_the_edition_and_checks_memory_before_installing_anything():
    i_edition = SETUP.index('OKAE_EDITION="${OKAE_EDITION:-')
    i_mem = SETUP.index("edition.py\" --check-memory")
    i_apt = SETUP.index("\napt update\n")
    assert i_edition < i_mem < i_apt


def test_setup_pulls_the_editions_models_not_a_fixed_one():
    assert "edition.py\" --models" in SETUP
    assert not re.search(r"^\s*ollama pull granite3\.3:2b\s*$", SETUP, re.M)


def test_setup_sets_the_server_context_from_the_edition():
    assert "Environment=OLLAMA_CONTEXT_LENGTH=4096" not in SETUP
    assert "OLLAMA_CONTEXT_LENGTH=${OKAE_ED_CTX}" in SETUP
    assert "OLLAMA_MAX_LOADED_MODELS=${OKAE_ED_NMODELS}" in SETUP


def test_setup_writes_the_edition_into_tutor_env():
    assert "edition.py\" --apply" in SETUP


def test_fresh_clone_needs_no_flag():
    """No pack: every edition installs with an empty library; nothing exits on 'No curriculum chosen'."""
    assert "No curriculum chosen" not in SETUP
    block = SETUP[SETUP.index("# ---- 3.5."):SETUP.index("# ---- 4. Piper voice")]
    assert "exit 1\nfi\n\n" not in block[block.rindex("else"):]
    assert "docs/BYO_CURRICULUM.md" in block and "OKAE_DATA_PACK_DIR" in block


def test_readme_quick_start_is_the_plain_command():
    readme = (ROOT / "README.md").read_text()
    assert "sudo bash deploy/pi/setup.sh" in readme
    assert "OKAE_EDITION=C2" in readme
    assert "OKAE_EMPTY_LIBRARY=1" not in readme


# ---- first boot ----------------------------------------------------------------------------------

def test_firstboot_seeds_demo_students_only_on_request():
    assert "OKAE_SEED_DEMO" in FIRSTBOOT
    call = FIRSTBOOT[FIRSTBOOT.index("-m scripts.seed_pilot") - 400:FIRSTBOOT.index("-m scripts.seed_pilot")]
    assert 'OKAE_SEED_DEMO="$SEED_DEMO"' in call


@pytest.mark.parametrize("env_value, file_line, want", [
    ("", "", "0"), ("1", "", "1"), ("0", "OKAE_SEED_DEMO=1", "0"), ("", "OKAE_SEED_DEMO=1", "1"),
    ("", "OKAE_SEED_DEMO=yes", "0"), ("", "# OKAE_SEED_DEMO=1", "0"), ("", None, "0")])
def test_firstboot_demo_switch_runs_under_strict_bash(tmp_path, env_value, file_line, want):
    """The lines that decide SEED_DEMO, run as first boot runs them (set -euo pipefail). An absent
    setting once aborted the whole script because grep found nothing."""
    start = FIRSTBOOT.index('  SEED_DEMO="${OKAE_SEED_DEMO:-}"')
    lines = FIRSTBOOT[start:].splitlines()[:3]
    envf = tmp_path / "tutor.env"
    if file_line is not None:
        envf.write_text(file_line + "\n")
    script = "set -euo pipefail\n" + "\n".join(lines) + '\necho "SEED_DEMO=$SEED_DEMO"\n'
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True,
                       env={"PATH": "/usr/bin:/bin", "OKAE_SEED_DEMO": env_value, "ENVF": str(envf)})
    assert r.stdout.strip() == f"SEED_DEMO={want}", r.stderr


@pytest.mark.parametrize("given, want", [("", "Edition C1 (open library"), ("c1", "Edition C1 (open library"),
                                         ("A", "Unknown edition"), ("b", "Unknown edition"), ("D", "Unknown edition")])
def test_setup_edition_section_runs_under_strict_bash(given, want):
    sec = SETUP[SETUP.index("# ---- 0b. edition"):]
    sec = sec[:sec.index("\n", sec.index('echo "Edition $OKAE_EDITION')) + 1]
    r = subprocess.run(["bash", "-c", "set -euo pipefail\n" + sec], capture_output=True, text=True,
                       env={"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "OKAE_EDITION": given,
                            "REPO_DIR": str(ROOT)})
    assert want in r.stdout + r.stderr


def test_firstboot_still_records_the_teacher_password():
    assert "OKAE_TEACHER_BOOTSTRAP_PASSWORD=%s" in FIRSTBOOT
    assert "OKAE-CREDENTIALS.txt" in FIRSTBOOT


def test_classroom_seed_has_no_students_and_leaves_signup_alone(app_ctx, monkeypatch):
    import scripts.seed_pilot as seed
    from app.models.database import get_db
    from app.services import settings as s
    calls = []
    monkeypatch.setattr(s, "set_signups_locked", lambda v: calls.append(v))
    monkeypatch.delenv("OKAE_SEED_DEMO", raising=False)
    assert seed.main() == 0
    db = get_db()
    assert db.execute("SELECT COUNT(*) c FROM users WHERE role='student'").fetchone()["c"] == 0
    assert db.execute("SELECT COUNT(*) c FROM users WHERE role='admin'").fetchone()["c"] == 1
    assert calls == []


def test_demo_seed_on_request(app_ctx, monkeypatch):
    import scripts.seed_pilot as seed
    from app.models.database import get_db
    monkeypatch.setenv("OKAE_SEED_DEMO", "1")
    assert seed.main() == 0
    assert get_db().execute("SELECT COUNT(*) c FROM users WHERE role='student'").fetchone()["c"] == 10
    monkeypatch.setenv("OKAE_SEED_DEMO", "0")
    assert seed.main() == 0
    assert get_db().execute("SELECT COUNT(*) c FROM users WHERE role='student'").fetchone()["c"] == 0


# ---- privacy: no browser speech service ---------------------------------------------------------

def _web_files():
    for p in list((ROOT / "app" / "static" / "js").glob("*.js")) + list((ROOT / "app" / "templates").glob("*.html")):
        yield p, p.read_text(encoding="utf-8", errors="replace")


def test_no_page_uses_the_browser_speech_recognition_service():
    hits = [p.name for p, t in _web_files() if re.search(r"SpeechRecognition|webkitSpeech|SpeechGrammar", t)]
    assert hits == []


def test_wake_word_control_is_gone():
    hits = [p.name for p, t in _web_files() if re.search(r"wake-word-btn|okae:wakeword", t)]
    assert hits == []


def test_server_side_voice_input_remains():
    chat = (ROOT / "app" / "static" / "js" / "chat.js").read_text(encoding="utf-8", errors="replace")
    assert "getUserMedia" in chat and "/api/voice/transcribe" in chat


# ---- data download button ------------------------------------------------------------------------

def test_profile_has_a_download_my_data_link_in_both_languages(client):
    html = (ROOT / "app" / "templates" / "chat.html").read_text()
    profile = html[html.index('id="profile-overlay"'):html.index('id="quiz-overlay"')]
    assert 'href="/api/me/export.json"' in profile
    es = json.loads((ROOT / "app" / "static" / "i18n" / "es.json").read_text(encoding="utf-8"))["strings"]
    assert es["Download my data"] and es["Saves a file on this device. On a shared device, delete it afterwards."]
