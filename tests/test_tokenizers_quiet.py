"""The embedding library must not spam the journal.

Found on Box 2 (2026-11-10): the previous boot's journal held 33,161 lines of "huggingface/tokenizers: The
current process just got forked, after parallelism has already been used", one per helper process the app
starts (the thermal controller runs one every few seconds). On an SD card that is needless wear and it buries
real errors. Setting TOKENIZERS_PARALLELISM=false before the library loads silences it; the app does not
depend on tokenizer parallelism."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_app_import_sets_tokenizers_parallelism_off():
    code = ("import os; os.environ.pop('TOKENIZERS_PARALLELISM', None); import app.main; "
            "print(os.environ.get('TOKENIZERS_PARALLELISM'))")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=180)
    assert out.stdout.strip().splitlines()[-1] == "false", out.stdout[-300:] + out.stderr[-300:]


def test_an_explicit_operator_setting_is_respected():
    code = ("import os; os.environ['TOKENIZERS_PARALLELISM'] = 'true'; import app.main; "
            "print(os.environ.get('TOKENIZERS_PARALLELISM'))")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=180)
    assert out.stdout.strip().splitlines()[-1] == "true"
