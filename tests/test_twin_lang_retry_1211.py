"""The twin allows the app's language retry for a Spanish question even when the student's profile is English."""
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _twin():
    return importlib.import_module("scripts.classroom_twin")


def test_spanish_question_english_student_is_a_spanish_turn():
    t = _twin()
    assert t._es_turn("en", "¿Cuál será el número de la lotería mañana?") is True


def test_english_question_english_student_is_not():
    t = _twin()
    assert t._es_turn("en", "What is the capital of France?") is False


def test_spanish_student_always_spanish_turn():
    t = _twin()
    assert t._es_turn("es", "What is the capital of France?") is True
