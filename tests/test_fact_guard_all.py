"""OKAE_FACT_GUARD: the facts-first rule for every student whose reply is not whole-language
(those have OKAE_L1_FACT_GUARD). Off by default: the benchmarked prompt is unchanged."""


def _pre(monkeypatch, lang="en", mode="auto", flag=None, fast=False):
    import app.services.prompt as pm
    monkeypatch.setattr(pm, "LEAN_PROMPT_MODE", True, raising=False)
    monkeypatch.delenv("OKAE_L1_FACT_GUARD", raising=False)
    if flag is None:
        monkeypatch.delenv("OKAE_FACT_GUARD", raising=False)
    else:
        monkeypatch.setenv("OKAE_FACT_GUARD", flag)
    st = {"name": "Aanya", "language": lang, "translation_mode": mode}
    if fast:
        st["_fast"] = True
    return pm.build_user_preamble(student=st, rag_result={})


def test_off_by_default(client, app_ctx, monkeypatch):
    assert "ACCURACY:" not in _pre(monkeypatch)
    assert "ACCURACY:" not in _pre(monkeypatch, flag="0")


def test_on_for_english_and_quick_answers(client, app_ctx, monkeypatch):
    assert "ACCURACY: first state the facts" in _pre(monkeypatch, flag="1")
    assert "Never invent quotes, who said what" in _pre(monkeypatch, flag="1", fast=True)


def test_on_for_english_glossed_replies_but_not_whole_spanish(client, app_ctx, monkeypatch):
    assert "ACCURACY:" in _pre(monkeypatch, lang="es", mode="enhanced", flag="1")
    assert "ACCURACY:" not in _pre(monkeypatch, lang="es", mode="full", flag="1")
