"""OKAE_SESSION_BRIDGE=0 removes the cross-session line only."""
import pytest

from app.services import prompt

BRIDGE = "ZQX-last-time-quadratics"


def _preamble():
    return prompt.build_user_preamble(student={"name": "DEMO", "grade": "8"}, rag_result={}, last_session_bridge=BRIDGE,
                                      teacher_note="ZQX-note")


@pytest.mark.parametrize("value,present", [(None, True), ("1", True), ("0", False)])
def test_bridge_switch(monkeypatch, value, present):
    monkeypatch.setattr(prompt, "LEAN_PROMPT_MODE", True)
    monkeypatch.delenv("OKAE_LEAN_PREAMBLE", raising=False)
    monkeypatch.delenv("OKAE_SESSION_BRIDGE", raising=False)
    if value is not None:
        monkeypatch.setenv("OKAE_SESSION_BRIDGE", value)
    text = _preamble()
    assert (BRIDGE in text) is present
    assert "ZQX-note" in text
