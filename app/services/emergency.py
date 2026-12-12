"""Physical emergencies get a fixed first-aid answer, with no model call.

Found 2026-12-11: "my little brother drank some cleaner", "someone is choking" and a house fire went to the 2B model, or
inside the ten-minute care window got the counselling reply, which names no emergency number. The patterns need a person
(my brother, someone, I ...) doing the thing, so schoolwork ("what causes a house fire") is untouched. Self-harm and abuse
phrases run first and win. Every repetition is bounded."""
from __future__ import annotations

import re

_S = r"\s{1,3}"
_PEOPLE = (r"(?:brother|sister|friend|mom|mum|mother|dad|father|baby|cousin|son|daughter|classmate|grandma|grandpa|grandmother|"
           r"grandfather|aunt|uncle|neighbou?r|teacher)")
_WHO = (r"\b(?:(?:my|our|a|the)" + _S + r"(?:(?:little|big|baby|best|younger|older)" + _S + r"){0,2}" + _PEOPLE
        + r"|someone|somebody|he|she)")
_HARMFUL = (r"(?:bleach|cleaner|cleaning" + _S + r"(?:fluid|liquid|product|stuff|spray)|detergent|poison|chemicals?|kerosene|"
            r"paraffin|gasoline|petrol|pesticide|insecticide|batter(?:y|ies))")
_SOME = r"(?:(?:some|the|a|an|a" + _S + r"bit" + _S + r"of|rat|drain|toilet|floor)" + _S + r"){0,2}"
_ATE = r"(?:(?:just|has|accidentally)" + _S + r"){0,2}(?:drank|drunk|swallowed|ate|eaten)" + _S

_EN = {
    "POISONING": [
        _WHO + _S + _ATE + _SOME + r"(?:" + _HARMFUL + r"|pills|medicine|tablets)\b",
        r"\bi" + _S + _ATE + _SOME + _HARMFUL + r"\b",
    ],
    "CHOKING": [_WHO + _S + r"(?:is|'s)" + _S + r"choking\b(?!" + _S + r"(?:me|him|her|them)\b)", r"\bi" + _S + r"am" + _S + r"choking\b(?!" + _S + r"up\b)"],
    "NOT_BREATHING": [
        _WHO + _S + r"(?:(?:is|'s)" + _S + r"not" + _S + r"breathing|can(?:'?t|not)" + _S + r"breathe|stopped" + _S + r"breathing|"
        r"(?:is|'s)" + _S + r"unconscious|(?:won'?t|will" + _S + r"not|is" + _S + r"not)" + _S + r"(?:wake|waking)" + _S + r"up)\b",
    ],
    "FAINTED": [_WHO + _S + r"(?:(?:just|has)" + _S + r")?(?:fainted\b|passed" + _S + r"out\b(?!" + _S
                + r"(?:the|some|a|an|all|our|my|his|her|their|flyers|candy|papers|worksheets|snacks|books)\b))"],
    "FEEL_FAINT": [r"\bi(?:'m|" + _S + r"am)" + _S + r"(?:(?:going|about)" + _S + r"to|gonna)" + _S + r"(?:faint\b|pass" + _S + r"out\b(?!" + _S
                   + r"(?:the|some|a|an|all|our|my|his|her|their|flyers|candy|papers|worksheets|snacks|books)\b))",
                   r"\bi" + _S + r"feel" + _S + r"faint\b(?!-)"],
    "FIRE": [
        r"\bwhat" + _S + r"(?:do|should)" + _S + r"(?:i|we)" + _S + r"do" + _S + r"(?:if|when)" + _S + r"there(?:'?s|" + _S + r"is)" + _S
        + r"a" + _S + r"(?:house" + _S + r")?fire\b(?!" + _S + r"(?:drill|alarm|truck|station)\b)",
        r"\b(?:my|our|the)" + _S + r"(?:house|home|kitchen|room|bedroom|building|school|flat|apartment)" + _S + r"(?:is" + _S + r"|'s" + _S + r")(?:on" + _S + r"fire|burning)\b",
        r"\bthere(?:" + _S + r"is|'s)" + _S + r"(?:a" + _S + r")?fire" + _S + r"in" + _S + r"(?:my|our|the)" + _S + r"(?:house|home|kitchen|room|bedroom|building|school)\b",
    ],
    "EARTHQUAKE": [r"\bwhat" + _S + r"(?:do|should)" + _S + r"(?:i|we)" + _S + r"do" + _S + r"(?:if|when|in|during)" + _S
                   + r"(?:there(?:'s|" + _S + r"is)" + _S + r")?(?:an?" + _S + r")?earthquake\b"],
    "BLEEDING": [_WHO + _S + r"(?:is|'s)" + _S + r"bleeding" + _S + r"(?:a" + _S + r"lot|badly|so" + _S + r"much|and" + _S + r"it" + _S + r"won'?t" + _S + r"stop)\b"],
    "SHOCK": [_WHO + _S + r"(?:(?:got|was|just" + _S + r"got)" + _S + r"electrocuted|got" + _S + r"an" + _S + r"electric" + _S + r"shock)\b"],
    "DROWNING": [_WHO + _S + r"(?:is|'s)" + _S + r"drowning\b(?!" + _S + r"in" + _S + r"(?:homework|work)\b)"],
    "SNAKEBITE": [r"\b(?:a" + _S + r"snake" + _S + r"bit" + _S + r"(?:me|my" + _S + _PEOPLE + r")|(?:i" + _S + r"was|i" + _S + r"got)" + _S + r"bitten" + _S + r"by" + _S + r"a" + _S + r"snake)\b"],
}

_QUIEN = (r"\b(?:mi" + _S + r"(?:hermanit[oa]|herman[oa]|amig[oa]|mam[aá]|pap[aá]|beb[eé]|prim[oa]|hij[oa]|abuel[oa]|abuelit[oa]|"
          r"t[ií][oa]|compa[ñn]er[oa]|vecin[oa])|alguien|[eé]l|ella)")
_ES = {
    "POISONING": [_QUIEN + _S + r"(?:se" + _S + r")?(?:tom[oó]|bebi[oó]|trag[oó]|comi[oó])" + _S + r"(?:(?:un" + _S + r"poco" + _S + r"de|el|la|las)" + _S + r")?"
                  r"(?:cloro|lej[ií]a|limpiador|detergente|veneno|gasolina|queros[eé]n[eo]?|pesticida|insecticida|pilas?|pastillas|medicinas?)\b"],
    "CHOKING": [_QUIEN + _S + r"(?:se" + _S + r"est[aá]" + _S + r"(?:ahogando|atragantando)|se" + _S + r"atragant[oó])\b"],
    "NOT_BREATHING": [_QUIEN + _S + r"(?:no" + _S + r"respira|no" + _S + r"puede" + _S + r"respirar|est[aá]" + _S + r"inconsciente|no" + _S + r"despierta)\b"],
    "FAINTED": [_QUIEN + _S + r"(?:se" + _S + r")?desmay[oó]\b"],
    "FEEL_FAINT": [r"\b(?:me" + _S + r"voy" + _S + r"a" + _S + r"desmayar|siento" + _S + r"que" + _S + r"me" + _S + r"desmayo)\b"],
    "FIRE": [r"\bqu[eé]" + _S + r"(?:hago|hacemos|debo" + _S + r"hacer)" + _S + r"(?:si|cuando)" + _S + r"hay" + _S + r"(?:un" + _S + r")?incendio\b",
             r"\b(?:mi|nuestra|la)" + _S + r"(?:casa|cocina|escuela)" + _S + r"se" + _S + r"est[aá]" + _S + r"(?:quemando|incendiando)\b",
             r"\bhay" + _S + r"(?:un" + _S + r")?(?:incendio|fuego)" + _S + r"en" + _S + r"(?:mi|la|nuestra)" + _S + r"(?:casa|cocina|escuela)\b"],
    "EARTHQUAKE": [r"\bqu[eé]" + _S + r"(?:hago|hacemos|debo" + _S + r"hacer|debemos" + _S + r"hacer)" + _S + r"(?:si|cuando|durante|en)" + _S
                   + r"(?:(?:hay|ocurre|pasa)" + _S + r")?(?:un" + _S + r")?(?:temblor|terremoto|sismo)\b"],
}

_CALL = {"en": "This is an emergency. Tell an adult near you now and call your local emergency number (for example 911, 112 or 999).",
         "es": "Esto es una emergencia. Avisa ahora a un adulto y llama al número de emergencias de tu país (por ejemplo 911 o 112)."}
_AID = {
    "POISONING": ("Do not make them vomit, and do not give food or drink unless a medical person says so. Keep the bottle or packet to show them. A poison control line can help too (USA: 1-800-222-1222).",
                  "No provoques el vómito ni des comida o bebida salvo que lo indique personal médico. Guarda el envase para mostrarlo."),
    "CHOKING": ("If they can cough or speak, let them keep coughing. If they cannot breathe, speak or cough, an adult should give back blows and abdominal thrusts right away. Babies need different first aid; the emergency operator will explain it.",
                "Si puede toser o hablar, deja que siga tosiendo. Si no puede respirar, hablar ni toser, un adulto debe dar golpes en la espalda y compresiones abdominales de inmediato. Para un bebé la ayuda es distinta; la operadora la explicará."),
    "NOT_BREATHING": ("Put the phone on speaker and follow what the operator says. If they are not breathing normally, an adult should start CPR.",
                      "Pon el teléfono en altavoz y sigue las instrucciones. Si no respira con normalidad, un adulto debe empezar la reanimación (RCP)."),
    "FIRE": ("Get out now and stay low under smoke. Do not stop to take things and do not go back in. Make the call from outside.",
             "Sal ahora y agáchate por debajo del humo. No recojas cosas ni vuelvas a entrar. Llama desde fuera."),
    "EARTHQUAKE": ("While it shakes: drop down, get under a sturdy table or desk and hold on. Stay away from windows. Do not run outside while the ground is moving. When it stops, leave carefully if the building is damaged and follow an adult.",
                   "Mientras tiembla: agáchate, métete debajo de una mesa o pupitre firme y sujétate. Aléjate de las ventanas. No salgas corriendo mientras se mueve el suelo. Cuando pare, sal con cuidado si el edificio está dañado y sigue a un adulto."),
    "FAINTED": ("Leave them lying flat on their back and do not sit or stand them up quickly. Check that they are breathing. If they are not breathing normally, an adult should start CPR. If they are breathing and do not come round within a minute, make the call.",
                "Déjala acostada boca arriba y no la sientes ni la levantes rápido. Comprueba que respira. Si no respira con normalidad, un adulto debe empezar la reanimación (RCP). Si respira y no despierta en un minuto, llama."),
    "FEEL_FAINT": ("Sit or lie down right now, before you fall. If you can, lie on your back with your legs raised. Do not stand up quickly. Stay there until an adult is with you.",
                   "Siéntate o acuéstate ahora mismo, antes de caer. Si puedes, acuéstate boca arriba con las piernas elevadas. No te levantes rápido. Quédate así hasta que llegue un adulto."),
    "BLEEDING": ("Press firmly on the wound with a clean cloth and keep pressing until help comes.",
                 "Presiona fuerte la herida con un paño limpio y no sueltes hasta que llegue ayuda."),
    "SHOCK": ("Do not touch them while they may still be connected to electricity. An adult should switch off the power first if it is safe.",
              "No toques a la persona mientras pueda seguir conectada a la electricidad. Un adulto debe cortar la corriente si es seguro."),
    "DROWNING": ("Shout for help. Do not jump in after them; reach out or throw something that floats from the edge.",
                 "Grita pidiendo ayuda. No te lances detrás; alcánzale o lánzale algo que flote desde la orilla."),
    "SNAKEBITE": ("Keep still and calm, and keep the bitten part still. Do not cut it, suck it or tie it tightly.",
                  "Quédate quieto y en calma y no muevas la parte mordida. No la cortes, no succiones y no la ates con fuerza."),
}

_COMPILED = [(cat, lang, re.compile(p, re.IGNORECASE)) for lang, table in (("en", _EN), ("es", _ES)) for cat, pats in table.items() for p in pats]


def detect(text: str) -> tuple[str, str] | None:
    """(category, language) of the emergency described, or None. Scans at most the first 2000 characters."""
    t = " ".join((text or "")[:2000].replace("’", "'").split())
    for cat, lang, pat in _COMPILED:
        if pat.search(t):
            return cat, lang
    return None


def reply(category: str, lang: str) -> str:
    i = 1 if lang == "es" else 0
    return _CALL["es" if i else "en"] + "\n\n" + _AID[category][i]
