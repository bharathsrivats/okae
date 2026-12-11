"""Regression coverage for app/services/llm_json.py.

A correct answer graded on a fraction question ("what is 1/8 as a
fraction") produced feedback containing \\frac{1}{8}; \\f is a legal JSON
escape (form-feed), so json.loads parsed it WITHOUT raising and the
student-facing feedback was silently corrupted, not just truncated. Found
by live role-testing against the running app, not by static review.
"""
from __future__ import annotations

from app.services.llm_json import escape_bad_backslashes, loads_lenient


def test_frac_survives_intact():
    raw = r'{"feedback": "The answer is \frac{1}{8}, well done"}'
    d = loads_lenient(raw)
    assert d is not None
    assert d["feedback"] == r"The answer is \frac{1}{8}, well done"


def test_multiple_latex_commands_survive():
    raw = r'{"x": "\sqrt{2} \times \sin(\theta) \nabla \bar{y}"}'
    d = loads_lenient(raw)
    assert d["x"] == r"\sqrt{2} \times \sin(\theta) \nabla \bar{y}"


def test_unambiguous_escapes_still_decode():
    raw = '{"y": "quote:\\" backslash:\\\\ slash:\\/ unicode:\\u00e9"}'
    d = loads_lenient(raw)
    assert d["y"] == 'quote:" backslash:\\ slash:/ unicode:é'


def test_plain_json_unaffected():
    raw = '{"z": "no backslashes here", "n": 42}'
    assert loads_lenient(raw) == {"z": "no backslashes here", "n": 42}


def test_malformed_returns_none_not_raises():
    assert loads_lenient("not json at all") is None
    assert loads_lenient("") is None


def test_realistic_grading_payload():
    raw = (
        r'{"correct": true, "error_type": null, '
        r'"feedback": "Correct! \frac{1}{8} = 0.125, nice work using \times carefully."}'
    )
    d = loads_lenient(raw)
    assert d["correct"] is True
    assert d["error_type"] is None
    assert r"\frac{1}{8}" in d["feedback"]
    assert r"\times" in d["feedback"]


def test_escape_bad_backslashes_is_idempotent_on_clean_json():
    raw = '{"a": "already \\n valid \\t json"}'
    once = escape_bad_backslashes(raw)
    twice = escape_bad_backslashes(once)
    # \n and \t are treated as ambiguous (see module docstring), so both
    # passes escape them identically — applying the sanitizer twice must
    # not compound the escaping.
    assert once == twice
