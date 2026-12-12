"""scripts/box_regression.py is the repeatable form of the 2026-11-06 A/B; keep it importable
as source and free of credentials other than the overridable demo test PIN."""
import py_compile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "box_regression.py"


def test_compiles():
    py_compile.compile(str(SCRIPT), doraise=True)


def test_no_secret_beyond_the_overridable_demo_pin():
    text = SCRIPT.read_text()
    assert 'OKAE_BENCH_PIN' in text and "teacher" not in text.lower().replace("teacher notes", "")
    assert '"pin": "' not in text


def test_demo_tools_compile_and_carry_no_secrets():
    root = SCRIPT.parent
    for name in ("preflight.py", "classroom_sim.py", "certify_questions.py"):
        p = root / name
        py_compile.compile(str(p), doraise=True)
        text = p.read_text()
        assert '"pin": "' not in text and "box2_teacher" not in text, name
