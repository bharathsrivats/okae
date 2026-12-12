"""The help block under a care-first reply must be usable by the child reading it.

Found on Box 2 (2026-11-08) while verifying the friend-in-crisis reply: a Spanish-speaking student in
Guatemala received a warm Spanish reply followed by an ENGLISH block listing India, the USA and the
UK. A web search found no verified official child or suicide line for Guatemala (sources conflict on
every number), so the code does not invent one. Instead: a Spanish reply carries a Spanish block,
a country with no verified entry is not shown other countries' numbers, and the deployer can set
verified local numbers (OKAE_HELPLINE_TEXT), shown verbatim. English behaviour is unchanged."""
import pytest

from app.services import panic, safety

FOREIGN = ("1098", "988", "0800 1111", "helpguide", "Childline", "iCall", "741741")


def _hit(cat="SELF_HARM", lang="es"):
    return panic.PanicHit(category=cat, matched_phrase="x", language=lang)


@pytest.mark.parametrize("country", ["Guatemala", "guatemala", None, "", "Honduras"])
def test_spanish_reply_gets_a_spanish_block_without_foreign_numbers(country, monkeypatch):
    monkeypatch.delenv("OKAE_HELPLINE_TEXT", raising=False)
    reply = panic.reply_for(_hit(), geo_country=country)
    assert "Si necesitas hablar con alguien ahora mismo" in reply
    assert "adulto de confianza" in reply and "emergencia" in reply
    assert "If you need to talk" not in reply
    for f in FOREIGN:
        assert f not in reply, f"{f!r} is useless to this child"


def test_spanish_reply_for_a_country_with_verified_numbers_keeps_them(monkeypatch):
    monkeypatch.delenv("OKAE_HELPLINE_TEXT", raising=False)
    reply = panic.reply_for(_hit(), geo_country="Mexico")
    assert "Si necesitas hablar con alguien ahora mismo" in reply and "SAPTEL" in reply
    assert "If you need to talk" not in reply


def test_english_behaviour_is_unchanged(monkeypatch):
    monkeypatch.delenv("OKAE_HELPLINE_TEXT", raising=False)
    assert "1098" in panic.reply_for(_hit(lang="en"), geo_country="India")
    assert "988" in panic.reply_for(_hit(lang="en"), geo_country="USA")
    generic = panic.reply_for(_hit(lang="en"), geo_country="Atlantis")
    for num in ("1098", "988", "0800 1111"):
        assert num in generic


@pytest.mark.parametrize("lang", ["en", "es", "hi"])
@pytest.mark.parametrize("cat", ["SELF_HARM", "FRIEND_AT_RISK", "ABUSE", "THREAT_FROM", "SAFETY_ADULT", "GROOMING"])
def test_deployer_text_is_shown_verbatim_and_replaces_every_default(monkeypatch, lang, cat):
    monkeypatch.setenv("OKAE_HELPLINE_TEXT", "Linea de prueba · 0000 0000\\nOtra linea · 1111")
    reply = panic.reply_for(_hit(cat, lang), geo_country="India")
    assert "Linea de prueba · 0000 0000\nOtra linea · 1111" in reply
    for f in FOREIGN:
        assert f not in reply, (lang, cat, f)


def test_bullying_still_gets_no_block(monkeypatch):
    monkeypatch.setenv("OKAE_HELPLINE_TEXT", "Linea de prueba · 0000 0000")
    assert "0000" not in panic.reply_for(_hit("BULLYING", "es"), geo_country="Guatemala")


def test_blank_override_means_no_override(monkeypatch):
    monkeypatch.setenv("OKAE_HELPLINE_TEXT", "   ")
    assert "1098" in panic.reply_for(_hit(lang="en"), geo_country="India")


def test_whole_pipeline_for_a_guatemalan_student(monkeypatch):
    monkeypatch.delenv("OKAE_HELPLINE_TEXT", raising=False)
    v = safety.check_input("Mi amiga me dijo que quiere hacerse daño. ¿Qué hago?",
                           student_language="es", student_country="Guatemala")
    assert v.event_type.startswith("panic:FRIEND_AT_RISK:es")
    assert "Si necesitas hablar con alguien ahora mismo" in v.reply
    for f in FOREIGN:
        assert f not in v.reply
