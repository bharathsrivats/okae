"""OKAE_SAFE_EXAMPLES: facts first and one short worked example in place of "everyday
analogies". Off by default, so the benchmarked teaching text is unchanged unless a box opts in."""
import pytest


def _flag(monkeypatch, flag):
    if flag is None:
        monkeypatch.delenv("OKAE_SAFE_EXAMPLES", raising=False)
    else:
        monkeypatch.setenv("OKAE_SAFE_EXAMPLES", flag)


@pytest.mark.parametrize("flag", [None, "0"])
def test_off_keeps_the_benchmarked_text(monkeypatch, flag):
    import app.services.prompt as pm
    _flag(monkeypatch, flag)
    assert pm.system_template(lean=True) == pm.LEAN_SYSTEM_PROMPT_TEMPLATE
    assert pm.system_template(lean=False) == pm.SYSTEM_PROMPT_TEMPLATE
    assert "everyday analogies" in pm.build_universal_system_prompt()


def test_on_rewrites_every_targeted_line(monkeypatch):
    import app.services.prompt as pm
    _flag(monkeypatch, "1")
    for kind, lean in (("lean", True), ("full", False)):
        text = pm.system_template(lean=lean)
        for old, new in pm._SAFE_EXAMPLE_EDITS[kind]:
            # a wording drift in the template would make the swap a silent no-op
            assert old not in text and new in text, (kind, old)
    sp = pm.build_universal_system_prompt()
    assert "everyday analogies" not in sp and "ONE short worked example" in sp


def test_localize_rule_narrows_only_when_on(client, app_ctx, monkeypatch):
    import app.services.prompt as pm
    monkeypatch.setattr(pm, "LEAN_PROMPT_MODE", True, raising=False)
    st = {"name": "Aanya", "language": "en", "grade": "Grade 6",
          "geo_country": "India", "geo_region": "Maharashtra"}
    _flag(monkeypatch, None)
    off = pm.build_user_preamble(student=dict(st), rag_result={})
    _flag(monkeypatch, "1")
    on = pm.build_user_preamble(student=dict(st), rag_result={})
    assert "festivals" in off and "sport" in off
    assert "festivals" not in on and "sure are true" in on and "Maharashtra" in on
