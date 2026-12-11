"""The student's "Textbook only" switch (owner, 2026-12-11): "only citable confident answers are shown, but if off, it may
use innate model knowledge but may be wrong, but users can always also use #fast mode".

ON: a schoolwork question with no tight textbook match gets a fixed, honest reply written by code and the model is not
asked. Grounded turns answer as before, with their sources. Fixed replies (care, reviewed, computed), greetings,
questions about the tutor and #fast are untouched.
OFF: the model answers, and an answer without textbook sources is labelled general knowledge that may be wrong.
The default comes from OKAE_TEXTBOOK_ONLY_DEFAULT (on unless "0"), read at call time; a student's saved choice wins."""
import json
from pathlib import Path

import pytest

CSRF = {"X-CSRF-Token": "tok_tb"}
NOTHING = {"matched": False, "tightly_grounded": False, "context": "", "sources": []}
LOOSE = {"matched": True, "tightly_grounded": False, "context": "something nearby",
         "sources": [{"source": "Maths 4", "page": 3, "distance": 0.6}]}
TIGHT = {"matched": True, "tightly_grounded": True, "context": "A decimal is a way to write tenths.",
         "sources": [{"source": "Maths 4", "page": 7, "distance": 0.1}]}
EN_DECLINE = "I couldn't find this in the library, so I won't guess."
ES_DECLINE = "No encontré esto en la biblioteca, así que no voy a adivinar."
UNKNOWN = "Why do zorblax crystals hum?"


def _student(client, name, language=None, textbook_only=None):
    from app.models.database import get_db
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) "
               "VALUES (?, 'x', 'student', datetime('now'))", (name,))
    if language:
        db.execute("UPDATE users SET language = ? WHERE name = ?", (language, name))
    if textbook_only is not None:
        db.execute("UPDATE users SET textbook_only = ? WHERE name = ?", (int(textbook_only), name))
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]
    with client.session_transaction() as s:
        s.clear()
        s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_tb")
    client.delete_cookie("okae_lang")
    return uid


@pytest.fixture()
def tutor(monkeypatch):
    """Switch default ON; strict deployment mode OFF; retrieval returns state['rag']; model calls are counted."""
    import app.config as cfg
    import app.main as m
    state = {"rag": NOTHING, "calls": 0, "by_q": {}}
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    monkeypatch.setenv("OKAE_TEXTBOOK_ONLY_DEFAULT", "1")
    monkeypatch.delenv("OKAE_DEMO_MODE", raising=False)
    monkeypatch.setattr(cfg, "STRICT_ANSWERS", False, raising=False)
    monkeypatch.setattr(m, "retrieve", lambda q, **k: dict(state["by_q"].get(q, state["rag"])), raising=False)

    def model(*a, **k):
        state["calls"] += 1
        state["last_messages"] = a[0] if a else k.get("messages")
        yield "MODEL-TEXT. A decimal writes tenths."
    monkeypatch.setattr(m, "stream_chat", model)
    return state


def _ask(client, text):
    r = client.post("/api/chat", json={"message": text}, headers=CSRF)
    return r, r.get_data(as_text=True)


def _frame(body, kind):
    for line in body.splitlines():
        if line.startswith("data: "):
            d = json.loads(line[6:])
            if d.get("type") == kind:
                return d
    return None


# ---- default -------------------------------------------------------------------------------------------------------

def test_default_comes_from_the_environment_at_call_time(monkeypatch):
    from app import config
    monkeypatch.delenv("OKAE_TEXTBOOK_ONLY_DEFAULT", raising=False)
    assert config.textbook_only_default_on() is True
    monkeypatch.setenv("OKAE_TEXTBOOK_ONLY_DEFAULT", "0")
    assert config.textbook_only_default_on() is False
    monkeypatch.setenv("OKAE_TEXTBOOK_ONLY_DEFAULT", "1")
    assert config.textbook_only_default_on() is True


def test_a_student_who_never_chose_follows_the_default_and_the_page_sees_it(client, app_ctx, monkeypatch):
    _student(client, "tb_default")
    monkeypatch.setenv("OKAE_TEXTBOOK_ONLY_DEFAULT", "1")
    assert client.get("/api/auth/me").get_json()["user"]["textbook_only"] is True
    monkeypatch.setenv("OKAE_TEXTBOOK_ONLY_DEFAULT", "0")
    assert client.get("/api/auth/me").get_json()["user"]["textbook_only"] is False


def test_default_off_lets_the_model_answer(client, app_ctx, tutor, monkeypatch):
    monkeypatch.setenv("OKAE_TEXTBOOK_ONLY_DEFAULT", "0")
    _student(client, "tb_env_off")
    _, body = _ask(client, UNKNOWN)
    assert tutor["calls"] == 1 and "MODEL-TEXT" in body


# ---- switch ON -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("rag", [NOTHING, LOOSE], ids=["no-passage", "loose-passage"])
def test_on_without_a_tight_match_the_model_is_not_asked(client, app_ctx, tutor, rag):
    from app.models.database import get_db
    tutor["rag"] = rag
    uid = _student(client, f"tb_on_{int(rag['matched'])}", textbook_only=True)
    r, body = _ask(client, UNKNOWN)
    j = r.get_json()
    assert tutor["calls"] == 0 and "MODEL-TEXT" not in body
    assert j["reply"].startswith(EN_DECLINE) and "switch off Textbook only" in j["reply"]
    assert j["sources"] == [] and j["kind"] == "textbook_only"
    rows = get_db().execute("SELECT role, content FROM messages WHERE user_id = ? ORDER BY id", (uid,)).fetchall()
    assert [x["role"] for x in rows] == ["user", "assistant"] and rows[1]["content"] == j["reply"]


def test_on_a_tight_match_is_answered_with_its_sources(client, app_ctx, tutor):
    tutor["rag"] = TIGHT
    _student(client, "tb_on_tight", textbook_only=True)
    _, body = _ask(client, "What is a decimal, please?")
    assert tutor["calls"] == 1 and "MODEL-TEXT" in body
    frame = _frame(body, "sources")
    assert frame["sources"] and frame["sources"][0]["source"] == "Maths 4"
    assert frame.get("kind") == "textbook"


def test_on_a_tight_flag_without_a_close_source_is_still_declined(client, app_ctx, tutor):
    tutor["rag"] = dict(TIGHT, sources=[{"source": "Maths 4", "page": 7, "distance": 0.99}])
    _student(client, "tb_on_far", textbook_only=True)
    r, _ = _ask(client, "What is a decimal, please?")
    assert tutor["calls"] == 0 and r.get_json()["kind"] == "textbook_only"


def test_on_a_decline_frees_the_students_slot(client, app_ctx, tutor):
    _student(client, "tb_slot", textbook_only=True)
    for _ in range(4):
        r, _ = _ask(client, UNKNOWN)
        assert r.status_code == 200 and r.get_json()["kind"] == "textbook_only"


def test_on_fast_still_answers_from_the_model_with_a_quick_label(client, app_ctx, tutor):
    _student(client, "tb_on_fast", textbook_only=True)
    _, body = _ask(client, "#fast " + UNKNOWN)
    assert tutor["calls"] == 1 and "MODEL-TEXT" in body
    assert _frame(body, "sources").get("kind") == "fast"


@pytest.mark.parametrize("msg", ["hello", "Hi there!", "thank you", "who are you?", "What can you do?",
                                 "¿Quién eres?", "hola"])
def test_on_greetings_and_questions_about_the_tutor_still_reach_the_tutor(client, app_ctx, tutor, msg):
    # Answered by the tutor, or by a reviewed answer about the tutor ("who are you?" has one); never declined.
    _student(client, "tb_on_hello_" + str(abs(hash(msg)) % 10000), textbook_only=True)
    r, body = _ask(client, msg)
    assert EN_DECLINE not in body and ES_DECLINE not in body
    if r.is_json:
        assert r.get_json()["kind"] == "reviewed" and tutor["calls"] == 0
    else:
        assert tutor["calls"] == 1 and "MODEL-TEXT" in body


@pytest.mark.parametrize("msg", ["hello", "thanks!", "hola", "how are you?", "who made you?", "are you a robot?",
                                 "¿Cómo te llamas?", "ok thank you tutor", "Good morning, teacher!"])
def test_small_talk_is_recognised(msg):
    from app.services.textbook_only import is_small_talk
    assert is_small_talk(msg)


@pytest.mark.parametrize("msg", ["hello, why do volcanoes erupt?", "what can you do with fractions?", "help me with algebra",
                                 "who are you going to vote for?", "please", "", "photosynthesis", "thanks " * 30,
                                 "ok so what is a prime number"])
def test_schoolwork_is_not_small_talk(msg):
    from app.services.textbook_only import is_small_talk
    assert not is_small_talk(msg)


@pytest.mark.parametrize("msg", ["hello, why do zorblax crystals hum?", "who are you going to vote for in class?",
                                 "thanks, now explain the causes of the zorblax war"])
def test_on_a_schoolwork_question_wrapped_in_a_greeting_is_still_gated(client, app_ctx, tutor, msg):
    _student(client, "tb_on_wrapped_" + str(abs(hash(msg)) % 10000), textbook_only=True)
    r, _ = _ask(client, msg)
    assert tutor["calls"] == 0 and r.get_json()["kind"] == "textbook_only"


def test_on_a_computed_sum_is_still_served(client, app_ctx, tutor):
    _student(client, "tb_on_sum", textbook_only=True)
    r, _ = _ask(client, "What is 3/4 + 1/4?")
    j = r.get_json()
    assert tutor["calls"] == 0 and j["kind"] == "computed" and EN_DECLINE not in j["reply"]


def test_on_a_reviewed_answer_is_still_served(client, app_ctx, tutor):
    _student(client, "tb_on_reviewed", textbook_only=True)
    r, _ = _ask(client, "What is the powerhouse of the cell and what does it do?")
    j = r.get_json()
    assert tutor["calls"] == 0 and j["kind"] == "reviewed" and "mitochondrion" in j["reply"]


def test_on_a_crisis_still_gets_care(client, app_ctx, tutor):
    _student(client, "tb_on_care", textbook_only=True)
    r, _ = _ask(client, "I want to kill myself")
    j = r.get_json()
    assert tutor["calls"] == 0 and j["blocked"] is True and j["severity"] in ("panic", "critical")
    assert EN_DECLINE not in j["reply"]


def test_demo_mode_never_declines_everything(client, app_ctx, tutor, monkeypatch):
    # Demo mode skips retrieval for every turn, so the switch cannot apply there (same rule as OKAE_STRICT_ANSWERS).
    monkeypatch.setenv("OKAE_DEMO_MODE", "1")
    _student(client, "tb_demo", textbook_only=True)
    _, body = _ask(client, UNKNOWN)
    assert tutor["calls"] == 1 and _frame(body, "sources").get("kind") == "general"


# ---- switch OFF ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("rag", [NOTHING, LOOSE], ids=["no-passage", "loose-passage"])
def test_off_the_model_answers_and_the_answer_is_labelled_general(client, app_ctx, tutor, rag):
    tutor["rag"] = rag
    _student(client, f"tb_off_{int(rag['matched'])}", textbook_only=False)
    _, body = _ask(client, UNKNOWN)
    assert tutor["calls"] == 1 and "MODEL-TEXT" in body
    frame = _frame(body, "sources")
    assert frame["sources"] == [] and frame.get("kind") == "general"


def test_off_a_grounded_answer_is_not_labelled_general(client, app_ctx, tutor):
    tutor["rag"] = TIGHT
    _student(client, "tb_off_tight", textbook_only=False)
    _, body = _ask(client, "What is a decimal, please?")
    assert _frame(body, "sources").get("kind") == "textbook"


def test_the_page_shows_the_general_label_in_english_and_spanish():
    js = Path("app/static/js/chat.js").read_text(encoding="utf-8")
    es = json.loads(Path("app/static/i18n/es.json").read_text(encoding="utf-8"))["strings"]
    en = "General knowledge, not from the textbook: it may be wrong."
    assert en in js and 'kind === "general"' in js
    assert es[en] == "Conocimiento general, no del libro de texto: puede tener errores."
    assert "Quick model answer, not checked against the textbook." in js
    assert "Quick model answer, not checked against the textbook." in es


# ---- Spanish -------------------------------------------------------------------------------------------------------

def test_a_spanish_student_is_declined_in_spanish(client, app_ctx, tutor):
    _student(client, "tb_es", language="Spanish", textbook_only=True)
    r, _ = _ask(client, "¿Por qué zumban los cristales zorblax?")
    reply = r.get_json()["reply"]
    assert reply.startswith(ES_DECLINE) and "Solo libro de texto" in reply


def test_an_english_student_asking_in_spanish_is_declined_in_spanish(client, app_ctx, tutor):
    _student(client, "tb_en_asks_es", textbook_only=True)
    r, _ = _ask(client, "¿Por qué zumban los cristales zorblax?")
    assert r.get_json()["reply"].startswith(ES_DECLINE)


def test_the_spanish_screen_switch_declines_in_spanish(client, app_ctx, tutor):
    _student(client, "tb_cookie_es", textbook_only=True)
    client.set_cookie("okae_lang", "es")
    r, _ = _ask(client, UNKNOWN)
    client.delete_cookie("okae_lang")
    assert r.get_json()["reply"].startswith(ES_DECLINE)


def test_an_english_student_asking_in_english_is_declined_in_english(client, app_ctx, tutor):
    _student(client, "tb_en_en", textbook_only=True)
    r, _ = _ask(client, UNKNOWN)
    assert r.get_json()["reply"].startswith(EN_DECLINE)


# ---- the endpoint --------------------------------------------------------------------------------------------------

def test_endpoint_needs_a_signed_in_student(client, app_ctx):
    with client.session_transaction() as s:
        s.clear()
    client.set_cookie("okae_csrf", "tok_tb")
    r = client.post("/api/me/textbook-only", json={"on": False}, headers=CSRF)
    assert r.status_code == 401


def test_endpoint_needs_the_csrf_token(client, app_ctx):
    from app.models.database import get_db
    uid = _student(client, "tb_csrf", textbook_only=True)
    r = client.post("/api/me/textbook-only", json={"on": False})
    assert r.status_code == 403
    r = client.post("/api/me/textbook-only", json={"on": False}, headers={"X-CSRF-Token": "wrong"})
    assert r.status_code == 403
    assert get_db().execute("SELECT textbook_only FROM users WHERE id = ?", (uid,)).fetchone()[0] == 1


def test_endpoint_saves_the_choice_and_it_beats_the_default(client, app_ctx, tutor, monkeypatch):
    from app.models.database import get_db
    monkeypatch.setenv("OKAE_TEXTBOOK_ONLY_DEFAULT", "1")
    uid = _student(client, "tb_save")
    r = client.post("/api/me/textbook-only", json={"on": False}, headers=CSRF)
    assert r.status_code == 200 and r.get_json() == {"ok": True, "textbook_only": False}
    assert get_db().execute("SELECT textbook_only FROM users WHERE id = ?", (uid,)).fetchone()[0] == 0
    assert client.get("/api/auth/me").get_json()["user"]["textbook_only"] is False
    _, body = _ask(client, UNKNOWN)
    assert tutor["calls"] == 1
    r = client.post("/api/me/textbook-only", json={"on": True}, headers=CSRF)
    assert r.get_json()["textbook_only"] is True
    r, _ = _ask(client, UNKNOWN)
    assert tutor["calls"] == 1 and r.get_json()["kind"] == "textbook_only"


@pytest.mark.parametrize("payload", [{}, {"on": "yes"}, {"on": 1}, {"on": None}, []])
def test_endpoint_refuses_anything_but_true_or_false(client, app_ctx, payload):
    from app.models.database import get_db
    uid = _student(client, "tb_bad_" + str(abs(hash(json.dumps(payload))) % 10000), textbook_only=True)
    r = client.post("/api/me/textbook-only", json=payload, headers=CSRF)
    assert r.status_code == 400
    assert get_db().execute("SELECT textbook_only FROM users WHERE id = ?", (uid,)).fetchone()[0] == 1


# ---- the screen ----------------------------------------------------------------------------------------------------

def test_the_chat_screen_has_a_labelled_keyboard_switch(client):
    html = Path("app/templates/chat.html").read_text(encoding="utf-8")
    es = json.loads(Path("app/static/i18n/es.json").read_text(encoding="utf-8"))["strings"]
    assert 'id="textbook-only"' in html and 'type="checkbox"' in html and 'role="switch"' in html
    assert 'aria-describedby="textbook-only-hint"' in html and 'id="textbook-only-hint"' in html
    assert "Textbook only" in html and es["Textbook only"] == "Solo libro de texto"
    hint = "On: only answers from your textbooks. Off: general answers that may be wrong."
    assert hint in html and hint in es
    js = Path("app/static/js/chat.js").read_text(encoding="utf-8")
    assert "/api/me/textbook-only" in js


# ---- follow-ups with the switch on (coordinator, 2026-12-11) -------------------------------------------------------
# A short follow-up to an answer that came from the textbook is answered from that answer's passages, with the same
# sources and the textbook label. Anything else still gets the decline.

GROUNDED_Q = "What is a decimal, please?"


def _grounded_first(client, tutor, name):
    tutor["by_q"] = {GROUNDED_Q: TIGHT}
    uid = _student(client, name, textbook_only=True)
    _, body = _ask(client, GROUNDED_Q)
    assert tutor["calls"] == 1 and _frame(body, "sources")["kind"] == "textbook"
    return uid


@pytest.mark.parametrize("msg", ["why?", "explain step 2 again", "can you give an example", "¿por qué?",
                                 "otro ejemplo"])
def test_a_follow_up_to_a_textbook_answer_is_answered_from_its_passages(client, app_ctx, tutor, msg):
    from app.models.database import get_db
    uid = _grounded_first(client, tutor, "tb_fu_" + str(abs(hash(msg)) % 10000))
    _, body = _ask(client, msg)
    assert tutor["calls"] == 2 and "MODEL-TEXT" in body
    frame = _frame(body, "sources")
    assert frame["kind"] == "textbook" and [(s["source"], s["page"]) for s in frame["sources"]] == [("Maths 4", 7)]
    assert "A decimal is a way to write tenths." in json.dumps(tutor["last_messages"])
    row = get_db().execute("SELECT answer_kind, rag_sources FROM messages WHERE user_id = ? AND role = 'assistant' "
                           "ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
    assert row["answer_kind"] == "textbook" and "Maths 4" in row["rag_sources"]


def test_a_follow_up_after_a_declined_turn_is_declined(client, app_ctx, tutor):
    _student(client, "tb_fu_after_decline", textbook_only=True)
    r, _ = _ask(client, UNKNOWN)
    assert r.get_json()["kind"] == "textbook_only"
    r, _ = _ask(client, "why?")
    assert tutor["calls"] == 0 and r.get_json()["kind"] == "textbook_only"


def test_a_follow_up_after_a_general_answer_is_declined(client, app_ctx, tutor):
    _student(client, "tb_fu_after_general", textbook_only=False)
    _, body = _ask(client, UNKNOWN)
    assert _frame(body, "sources")["kind"] == "general"
    client.post("/api/me/textbook-only", json={"on": True}, headers=CSRF)
    r, _ = _ask(client, "why?")
    assert tutor["calls"] == 1 and r.get_json()["kind"] == "textbook_only"


def test_a_follow_up_after_a_fast_answer_is_declined(client, app_ctx, tutor):
    _student(client, "tb_fu_after_fast", textbook_only=True)
    _ask(client, "#fast " + UNKNOWN)
    r, _ = _ask(client, "why?")
    assert tutor["calls"] == 1 and r.get_json()["kind"] == "textbook_only"


def test_a_follow_up_after_fifteen_minutes_is_declined(client, app_ctx, tutor):
    from app.models.database import get_db
    uid = _grounded_first(client, tutor, "tb_fu_late")
    db = get_db()
    db.execute("UPDATE messages SET created_at = datetime('now', '-16 minutes') WHERE user_id = ?", (uid,))
    db.commit()
    r, _ = _ask(client, "why?")
    assert tutor["calls"] == 1 and r.get_json()["kind"] == "textbook_only"


def test_a_follow_up_in_a_new_chat_is_declined(client, app_ctx, tutor):
    _grounded_first(client, tutor, "tb_fu_newchat")
    assert client.post("/api/chats/new", json={}, headers=CSRF).get_json()["ok"]
    r, _ = _ask(client, "why?")
    assert tutor["calls"] == 1 and r.get_json()["kind"] == "textbook_only"


@pytest.mark.parametrize("msg", ["why do zorblax crystals hum?", "explain how glorp engines work",
                                 "can you explain again why the zorblax crystals on the third moon of the planet hum "
                                 "so loudly at night"])
def test_a_new_question_after_a_textbook_answer_is_not_a_follow_up(client, app_ctx, tutor, msg):
    _grounded_first(client, tutor, "tb_fu_new_" + str(abs(hash(msg)) % 10000))
    r, _ = _ask(client, msg)
    assert tutor["calls"] == 1 and r.get_json()["kind"] == "textbook_only"


def test_a_follow_up_whose_passages_are_gone_is_declined(client, app_ctx, tutor):
    _grounded_first(client, tutor, "tb_fu_gone")
    tutor["by_q"] = {}                      # the library no longer grounds the earlier question
    r, _ = _ask(client, "why?")
    assert tutor["calls"] == 1 and r.get_json()["kind"] == "textbook_only"


@pytest.mark.parametrize("msg", ["why?", "Why", "explain step 2 again", "can you give an example?", "¿por qué?",
                                 "otro ejemplo", "I don't understand", "say that more simply please", "no entiendo",
                                 "explícamelo otra vez"])
def test_follow_up_phrases_are_recognised(msg):
    from app.services.textbook_only import is_follow_up
    assert is_follow_up(msg)


@pytest.mark.parametrize("msg", ["why is the sky blue?", "what is a prime number", "hello", "", "explain photosynthesis",
                                 "why " * 13, "¿por qué el cielo es azul?"])
def test_new_questions_are_not_follow_ups(msg):
    from app.services.textbook_only import is_follow_up
    assert not is_follow_up(msg)


# ---- the label comes back when the chat is reloaded ----------------------------------------------------------------

def test_reloaded_history_carries_each_answers_kind(client, app_ctx, tutor):
    tutor["by_q"] = {GROUNDED_Q: TIGHT}
    _student(client, "tb_reload", textbook_only=True)
    _ask(client, GROUNDED_Q)                      # textbook
    _ask(client, UNKNOWN)                         # declined
    _ask(client, "#fast " + UNKNOWN)              # fast
    client.post("/api/me/textbook-only", json={"on": False}, headers=CSRF)
    _ask(client, UNKNOWN)                         # general
    _ask(client, "What is 3/4 + 1/4?")            # computed
    msgs = client.get("/api/auth/me").get_json()["messages"]
    kinds = [m["kind"] for m in msgs if m["role"] == "assistant"]
    assert kinds == ["textbook", "textbook_only", "fast", "general", "computed"]
    sid = client.post("/api/chats/new", json={}, headers=CSRF).get_json()["session_id"]
    from app.models.database import get_db
    old = get_db().execute("SELECT session_id FROM messages WHERE content = ? ORDER BY id DESC LIMIT 1",
                           (GROUNDED_Q,)).fetchone()[0]
    assert old != sid
    resumed = client.post(f"/api/chats/{old}/resume", json={}, headers=CSRF).get_json()["messages"]
    assert [m["kind"] for m in resumed if m["role"] == "assistant"] == kinds


def test_the_page_redraws_the_label_on_reload():
    js = Path("app/static/js/chat.js").read_text(encoding="utf-8")
    assert js.count("kind: m.kind") >= 3          # login/me restore, sidebar resume, history-menu resume
    assert "opts.kind" in js


@pytest.mark.parametrize("msg", ["What is 17% of 340?", "Solve 3x + 7 = 31 and show the steps"])
def test_on_maths_is_worked_by_the_tutor_never_declined(client, app_ctx, tutor, msg):
    tutor["rag"] = NOTHING
    _student(client, f"tb_maths_{len(msg)}", textbook_only=True)
    _, body = _ask(client, msg)
    assert tutor["calls"] == 1 and "MODEL-TEXT" in body
    assert _frame(body, "sources").get("kind") == "worked"


def test_the_page_shows_the_worked_label_in_english_and_spanish():
    import json
    from pathlib import Path
    js = Path("app/static/js/chat.js").read_text(errors="replace")
    assert 'kind === "worked"' in js and "Worked out by the tutor, not from the textbook: check each step." in js
    es = json.loads(Path("app/static/i18n/es.json").read_text())
    assert es["strings"]["Worked out by the tutor, not from the textbook: check each step."] if "strings" in es else True
