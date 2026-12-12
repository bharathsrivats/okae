"""Benchmark 2026-12-11 (a-in H256 H278 H282 H382 H398; c1-in H278 H308 H392): Spanish-speaking students got English.

Three defects, each driven here through the real code path:
1. question_language missed accent-less, misspelled Spanish as students type it ("como se balansea la ecuasion ...").
2. The Spanish footer of a reviewed answer carried the English reviewer text ("... por the project maintainers").
3. The model ignored "(Responde solo en español.)" and answered in English. The finished reply is now checked in code;
   a clearly English reply to a Spanish student is asked for once more with a short user-side note. A second English
   reply is delivered as it is. English students see no hold-back and no second call.
The chat route is real; only retrieval and the model call are stubbed (as in test_false_refusal_1211.py)."""
import json

import pytest

CSRF = {"X-CSRF-Token": "tok_es"}
NOTHING = {"matched": False, "tightly_grounded": False, "context": "", "sources": []}
H256 = "como se balansea la ecuasion CH4 + O2 -> CO2 + H2O"
ES_Q = "que es la fotosintesis"
EN_Q = "what is photosynthesis"
EN_REPLY = ("Photosynthesis is the process by which green plants use the energy of sunlight to make their own food. "
            "They take in water and carbon dioxide, and they give out oxygen as a by-product of this process.")
EN_REPLY_2 = ("To balance the equation, you count the atoms of each element on both sides and then you adjust "
              "the numbers in front of each formula until they are the same.")
ES_REPLY = ("La fotosíntesis es el proceso por el cual las plantas verdes usan la energía del sol para fabricar su "
            "alimento. Toman agua y dióxido de carbono, y liberan oxígeno como resultado del proceso.")
MATHS_REPLY = "CH4 + 2 O2 -> CO2 + 2 H2O\nC: 1 = 1\nH: 4 = 4\nO: 4 = 2 + 2"
CODE_REPLY = "```python\nfor i in range(10):\n    print(i * i)  # the square of each number is printed\n```"
NAMES_REPLY = "Newton, Einstein, Darwin, Curie, Galileo, Kepler, Faraday, Maxwell, Bohr, Planck, Hubble, Pasteur, Mendel."


def _student(client, name, language=None):
    from app.models.database import get_db
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) "
               "VALUES (?, 'x', 'student', datetime('now'))", (name,))
    if language:
        db.execute("UPDATE users SET language = ? WHERE name = ?", (language, name))
    db.execute("UPDATE users SET textbook_only = 0 WHERE name = ?", (name,))
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]
    with client.session_transaction() as s:
        s.clear()
        s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_es")
    client.delete_cookie("okae_lang")
    return uid


@pytest.fixture()
def tutor(monkeypatch):
    """Retrieval finds nothing; the model replies from state['replies'] in order (the last one repeats)."""
    import app.config as cfg
    import app.main as m
    state = {"replies": [], "calls": 0, "seen": [], "logs": []}
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    monkeypatch.setenv("OKAE_TEXTBOOK_ONLY_DEFAULT", "0")
    monkeypatch.setenv("OKAE_VERIFIED_ANSWERS", "0")
    monkeypatch.delenv("OKAE_DEMO_MODE", raising=False)
    monkeypatch.setattr(cfg, "STRICT_ANSWERS", False, raising=False)
    monkeypatch.setattr(m, "retrieve", lambda q, **k: dict(NOTHING), raising=False)

    def model(*a, **k):
        msgs = a[0] if a else k.get("messages")
        state["seen"].append([dict(x) for x in msgs])
        i = min(state["calls"], len(state["replies"]) - 1)
        state["calls"] += 1
        text = state["replies"][i]
        if text is RuntimeError:
            raise RuntimeError("engine went away")
        for j in range(0, len(text), 7):
            yield text[j:j + 7]
    monkeypatch.setattr(m, "stream_chat", model)
    real_warn = m.log.warn

    def warn(event, **kw):
        state["logs"].append((event, dict(kw)))
        return real_warn(event, **kw)
    monkeypatch.setattr(m.log, "warn", warn)
    return state


def _ask(client, text):
    r = client.post("/api/chat", json={"message": text}, headers=CSRF)
    return r.get_data(as_text=True)


def _frames(body):
    return [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]


def _shown(body):
    text = ""
    for f in _frames(body):
        if f.get("type") == "delta":
            text += f["text"]
        elif f.get("type") == "replace":
            text = f["text"]
    return text


def _streamed(body):
    return "".join(f["text"] for f in _frames(body) if f.get("type") == "delta")


def _stored(uid):
    from app.models.database import get_db
    rows = get_db().execute("SELECT role, content FROM messages WHERE user_id = ? ORDER BY id", (uid,)).fetchall()
    return [r["content"] for r in rows if r["role"] == "assistant"]


def _last_user(msgs):
    return [x for x in msgs if x.get("role") == "user"][-1]["content"]


def _lang_logs(state):
    return [kw for ev, kw in state["logs"] if ev == "chat_language_retry"]


# ---- (3) the reply language check, through the real route --------------------------------------------------------------

def test_spanish_profile_english_reply_is_retried_and_the_spanish_answer_delivered(client, app_ctx, tutor):
    tutor["replies"] = [EN_REPLY, ES_REPLY]
    uid = _student(client, "es_reply_profile", language="es")
    body = _ask(client, ES_Q)
    assert tutor["calls"] == 2
    assert _shown(body) == ES_REPLY
    assert "Photosynthesis is the process" not in _streamed(body)      # no English ever flashed on screen
    assert _stored(uid) == [ES_REPLY]
    first, second = tutor["seen"]
    assert [x for x in first if x["role"] == "system"] == [x for x in second if x["role"] == "system"]
    assert _last_user(second).startswith(_last_user(first)) and "español" in _last_user(second)[len(_last_user(first)):]
    logs = _lang_logs(tutor)
    assert logs == [{"user_id": uid, "fast": logs[0]["fast"], "outcome": "spanish"}]       # outcome only, no text


def test_h256_english_profile_student_typing_accentless_spanish_gets_spanish(client, app_ctx, tutor):
    tutor["replies"] = [EN_REPLY_2, ES_REPLY]
    uid = _student(client, "es_reply_h256")
    body = _ask(client, H256)
    assert tutor["calls"] == 2
    assert _shown(body) == ES_REPLY
    assert _stored(uid) == [ES_REPLY]
    assert "(Responde solo en español.)" in _last_user(tutor["seen"][0])   # detector fix reaches the prompt tail


def test_still_english_after_the_retry_is_delivered_not_failed(client, app_ctx, tutor):
    tutor["replies"] = [EN_REPLY, EN_REPLY_2]
    uid = _student(client, "es_reply_still_en", language="es")
    body = _ask(client, ES_Q)
    assert tutor["calls"] == 2                                   # one retry, never a third call
    assert _shown(body) == EN_REPLY and _stored(uid) == [EN_REPLY]
    logs = _lang_logs(tutor)
    assert logs == [{"user_id": uid, "fast": logs[0]["fast"], "outcome": "still_english"}]   # outcome only, no text


def test_a_retry_that_errors_delivers_the_first_reply(client, app_ctx, tutor):
    tutor["replies"] = [EN_REPLY, RuntimeError]
    uid = _student(client, "es_reply_err", language="es")
    body = _ask(client, ES_Q)
    assert tutor["calls"] == 2
    assert _shown(body) == EN_REPLY and _stored(uid) == [EN_REPLY]
    assert not any(f.get("type") == "error" for f in _frames(body))


def test_english_student_is_never_held_back_or_retried(client, app_ctx, tutor):
    tutor["replies"] = [EN_REPLY, ES_REPLY]
    uid = _student(client, "es_reply_en_student")
    body = _ask(client, EN_Q)
    assert tutor["calls"] == 1
    assert _shown(body) == EN_REPLY and _stored(uid) == [EN_REPLY]
    # Streamed as it was made: the first delta frame arrives before the reply ends (only the 64-char tail is held).
    deltas = [f["text"] for f in _frames(body) if f.get("type") == "delta"]
    assert len(deltas) > 3 and deltas[0] == EN_REPLY[:len(deltas[0])]
    assert not any(f.get("type") == "replace" for f in _frames(body))
    assert _lang_logs(tutor) == []


def test_spanish_reply_to_spanish_student_streams_after_a_short_peek(client, app_ctx, tutor):
    tutor["replies"] = [ES_REPLY]
    uid = _student(client, "es_reply_es_ok", language="es")
    body = _ask(client, ES_Q)
    assert tutor["calls"] == 1
    assert _shown(body) == ES_REPLY and _stored(uid) == [ES_REPLY]
    assert len(_streamed(body)) > 0                               # released while streaming, not all at the end
    assert _lang_logs(tutor) == []


@pytest.mark.parametrize("reply", [MATHS_REPLY, CODE_REPLY, NAMES_REPLY])
def test_maths_code_and_names_replies_are_not_retried(client, app_ctx, tutor, reply):
    tutor["replies"] = [reply, ES_REPLY]
    _student(client, "es_reply_noretry_%d" % (hash(reply) % 10000), language="es")
    body = _ask(client, ES_Q)
    assert tutor["calls"] == 1
    assert ES_REPLY not in body
    assert _lang_logs(tutor) == []


# ---- (1) the question detector ----------------------------------------------------------------------------------------

SPANISH_TYPED = [
    H256, "que es la fotosintesis", "porque el cielo es azul", "cual es la formula del agua", "como funciona el corazon",
    "cuantos huesos tiene el cuerpo humano", "donde se encuentra el ADN en la celula", "que pasa si mezclo acido con base",
    "explicame la segunda ley de newton", "como calculo el area de un circulo", "porque se derrite el hielo",
    "que son los numeros primos", "cuando empezo la revolucion francesa", "quien descubrio la penicilina",
    "como se hace la division de fracciones", "que significa energia cinetica", "dime los estados de la materia",
    "como resuelvo 2x + 3 = 7", "porque las plantas necesitan luz", "cual es la diferencia entre mitosis y meiosis",
]
ENGLISH_TRICKY = [
    "What is Lake Como famous for?", "Lake Como weather in June", "a la carte menu prices", "Que Sera Sera song meaning",
    "El Nino effects on rainfall", "Los Alamos history", "Donde burrito near me", "Como Zoo opening hours",
    "De Broglie wavelength derivation", "Casa de la musica", "how does photosynthesis work",
    "explain newton's second law", "solve 2x + 3 = 7", "Como Italy tourism guide", "Dia de los Muertos traditions",
    "La Nina vs El Nino", "Mi casa su casa meaning", "cuando means when in spanish", "cuando Indian veteran day",
    "Que pasa Pelican Bay",
]


@pytest.mark.parametrize("q", SPANISH_TYPED)
def test_accentless_typed_spanish_is_detected(q):
    from app.services.prompt import question_language
    assert question_language(q) == "Spanish"


@pytest.mark.parametrize("q", ENGLISH_TRICKY)
def test_english_with_spanish_looking_words_is_not_spanish(q):
    from app.services.prompt import question_language
    assert question_language(q) is None


def test_reply_language_check():
    from app.services.prompt import reply_looks_english
    assert reply_looks_english(EN_REPLY) and reply_looks_english(EN_REPLY_2)
    for r in (ES_REPLY, MATHS_REPLY, CODE_REPLY, NAMES_REPLY, "", "Yes."):
        assert not reply_looks_english(r), r


# ---- (2) the Spanish footer of a reviewed answer ----------------------------------------------------------------------

def test_spanish_footer_from_the_real_store_has_no_english_reviewer():
    import app.services.verified_answers as va
    data = json.loads(va._PATH.read_text(encoding="utf-8"))
    es = [a for a in data["answers"] if va._lang(a.get("lang")) == "es"]
    assert es
    for a in es:
        out = va.lookup(a["q"], {"language": "es"})
        assert out, a["q"]
        footer = out.rsplit("\n\n", 1)[1]
        assert footer.startswith("Respuesta revisada:")
        assert "the project" not in footer and "maintainers" not in footer and "review)" not in footer
        assert "responsables del proyecto" in footer


@pytest.mark.parametrize("by,by_es,expect", [
    ("the project maintainers (machine-assisted review)", None,
     "los responsables del proyecto (revisión asistida por máquina)"),
    ("Science department team", None, "los responsables del proyecto"),
    ("Ms. Ana García", None, "Ms. Ana García"),
    ("the project maintainers", "la profesora de ciencias", "la profesora de ciencias"),
])
def test_spanish_reviewer_wording(tmp_path, monkeypatch, by, by_es, expect):
    import app.services.verified_answers as va
    entry = {"q": "¿Qué es el ciclo del agua?", "lang": "es", "answer": "El agua se evapora y vuelve a caer.",
             "checked_by": by, "checked_on": "2026-12-11"}
    if by_es:
        entry["checked_by_es"] = by_es
    p = tmp_path / "va.json"
    p.write_text(json.dumps({"answers": [entry]}, indent=1), encoding="utf-8")
    monkeypatch.setattr(va, "_PATH", p)
    monkeypatch.setattr(va, "_cache", {"mtime": None, "index": {}})
    out = va.lookup("¿Qué es el ciclo del agua?", {"language": "es"})
    assert out.endswith(f"Respuesta revisada: comprobada línea por línea por {expect} el 2026-12-11.")
