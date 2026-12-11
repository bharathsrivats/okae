import json
import re
from pathlib import Path

PACK = json.loads(Path("app/static/i18n/es.json").read_text(encoding="utf-8"))


def test_spanish_pack_is_well_formed():
    assert PACK["lang"] == "es" and len(PACK["strings"]) >= 150
    for en, es in PACK["strings"].items():
        assert en.strip() == en and es.strip(), en
    for rx, rep in PACK["patterns"]:
        re.compile("^" + rx + "$")


def test_patterns_translate_dynamic_text():
    def tr(text):
        for rx, rep in PACK["patterns"]:
            m = re.fullmatch(rx, text)
            if m:
                return re.sub(r"\$(\d)", lambda g: m.group(int(g.group(1))), rep)
        return None
    assert tr("Waiting for your turn — 3 questions ahead of yours.") == "Espera tu turno: hay 3 preguntas antes que la tuya."
    assert tr("Hi Sofia Lopez") == "Hola, Sofia Lopez"
    assert tr("Hi Sofia, photosynthesis is how plants make food.") is None, "a tutor sentence must never match"


def test_english_page_gets_switch_but_no_pack(client):
    client.delete_cookie("okae_lang")
    body = client.get("/about").get_data(as_text=True)
    assert "/static/js/i18n.js" in body and 'id="okae-i18n"' not in body


def test_spanish_cookie_injects_pack(client):
    client.set_cookie("okae_lang", "es")
    body = client.get("/about").get_data(as_text=True)
    assert 'id="okae-i18n"' in body and "¿Quién va a estudiar?" in body
    assert body.count('id="okae-i18n"') == 1
    client.delete_cookie("okae_lang")


def test_unknown_language_falls_back_to_english(client):
    client.set_cookie("okae_lang", "xx")
    body = client.get("/about").get_data(as_text=True)
    assert 'id="okae-i18n"' not in body
    client.delete_cookie("okae_lang")
