"""Spanish read-aloud voice, Spanish speech hint, and quiz language (Guatemala journey)."""
from app.models.database import get_db
from app.services import voice

CSRF = {"X-CSRF-Token": "tok_sv"}

ES = "La fotosíntesis es el proceso por el que las plantas usan la luz del sol para hacer su alimento."
EN = "Photosynthesis is the process by which plants use sunlight to make their food."


def test_looks_spanish():
    assert voice.looks_spanish(ES)
    assert not voice.looks_spanish(EN)
    assert voice.looks_spanish("¿Qué?")
    assert not voice.looks_spanish("")


def test_voice_for_picks_spanish_only_when_installed(monkeypatch, tmp_path):
    es = tmp_path / "es_MX-ald-medium.onnx"
    monkeypatch.setattr(voice, "PIPER_VOICE_ES", es)
    assert voice.voice_for(ES) == str(voice.PIPER_VOICE), "no Spanish file: fall back to the default voice"
    es.write_bytes(b"x")
    assert voice.voice_for(ES) == str(es)
    assert voice.voice_for(EN) == str(voice.PIPER_VOICE)
    assert voice.voice_for(EN, lang="es") == str(es), "an explicit language wins over the guess"


def _student(name, lang):
    db = get_db()
    row = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()
    if not row:
        db.execute("INSERT INTO users (name, pin_hash, role, created_at) VALUES (?, 'x', 'student', datetime('now'))", (name,))
        row = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()
    db.execute("UPDATE users SET language = ? WHERE id = ?", (lang, row["id"]))
    db.commit()
    return row["id"]


def _speak_hint(client, monkeypatch, uid):
    seen = {}

    def fake(raw, language=None):
        seen["language"] = language
        return {"text": "hola", "language": language or "en", "duration": 1.0}
    monkeypatch.setattr(voice, "transcribe", fake)
    with client.session_transaction() as s:
        s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_sv")
    import io
    client.post("/api/voice/transcribe", data={"audio": (io.BytesIO(b"RIFF" + b"\0" * 4000), "a.wav")},
                headers=CSRF, content_type="multipart/form-data")
    return seen.get("language", "NOT CALLED")


def test_spanish_student_speech_gets_spanish_hint(client, app_ctx, monkeypatch):
    assert _speak_hint(client, monkeypatch, _student("sv_es", "es")) == "es"


def test_english_student_speech_keeps_auto_detect(client, app_ctx, monkeypatch):
    assert _speak_hint(client, monkeypatch, _student("sv_en", "en")) is None


def test_quiz_generation_searches_with_the_language_and_names_it(monkeypatch):
    from app.services import exams
    calls = {}
    monkeypatch.setattr(exams, "retrieve", lambda q, lang=None, **k: calls.setdefault("lang", lang) and {} or {})
    monkeypatch.setattr(exams, "llm_chat", lambda msgs, num_predict=None: calls.setdefault("prompt", msgs[0]["content"]) and "[]")
    exams.generate_questions("fracciones", "Grade 6", n=2, language="es")
    assert calls["lang"] == "Spanish"
    assert "in Spanish, not English" in calls["prompt"] and " in es," not in calls["prompt"]


# --- speech decoding guard: PyAV 19 removed av.open(metadata_errors=...) and broke every voice question
def _wav_bytes(seconds=0.2, rate=16000):
    import io
    import wave
    b = io.BytesIO()
    w = wave.open(b, "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
    w.writeframes(b"\0\0" * int(seconds * rate)); w.close()
    return b.getvalue()


def test_whisper_can_decode_audio_with_the_installed_pyav():
    import io

    from faster_whisper.audio import decode_audio
    voice._av_compat()
    assert len(decode_audio(io.BytesIO(_wav_bytes()))) > 0


def test_av_compat_drops_removed_arguments(monkeypatch):
    from faster_whisper import audio as fw_audio
    seen = {}

    def strict_open(*a, **k):
        if "metadata_errors" in k:
            raise TypeError("open() got an unexpected keyword argument 'metadata_errors'")
        seen["ok"] = True
        return "container"
    monkeypatch.setattr(fw_audio.av, "open", strict_open)
    voice._av_compat()
    assert fw_audio.av.open("x", mode="r", metadata_errors="ignore") == "container" and seen["ok"]


def test_self_check_voice_is_a_real_round_trip(monkeypatch):
    from app.services import self_check
    monkeypatch.setattr(self_check, "_spanish_relevant", lambda: True)
    monkeypatch.setattr(voice, "voice_available", lambda: {"asr": True, "tts": True, "tts_es": True})
    monkeypatch.setattr(voice, "synthesize_wav", lambda text, lang=None: b"RIFF")
    monkeypatch.setattr(voice, "transcribe", lambda b, language=None: {"text": "Hola, buenos días, muchas gracias."})
    assert self_check._voice()[0] == "ok"
    monkeypatch.setattr(voice, "transcribe", lambda b, language=None: {"text": ""})
    st, detail, fix = self_check._voice()
    assert st == "fail" and fix, "files present but speech not understood must be a failure"


# --- Today's Path is written in the student's language (first thing a child reads after sign-in)
def _path_prompt(monkeypatch, lang):
    from app.services import lesson_plan as lp
    seen = {}
    monkeypatch.setattr(lp.insights_svc, "latest_insight", lambda uid: "Struggles with fractions.")
    monkeypatch.setattr(lp.teacher_notes, "get_notes", lambda uid: {})
    monkeypatch.setattr(lp.quiz_svc, "due_reviews", lambda uid, limit=3: [])
    monkeypatch.setattr(lp.bridge_svc, "last_session_bridge", lambda uid: None, raising=False)
    import app.services.history as hist
    monkeypatch.setattr(hist, "last_session_bridge", lambda uid: None, raising=False)
    monkeypatch.setattr(lp, "llm_chat", lambda msgs, num_predict=None: seen.setdefault("user", msgs[-1]["content"]) and '{"headline":"","steps":[]}')
    lp.compose_path({"id": 1, "name": "Sofia", "grade": "Grade 6", "language": lang})
    return seen.get("user", "")


def test_todays_path_is_written_in_spanish_for_a_spanish_student(monkeypatch):
    p = _path_prompt(monkeypatch, "es")
    assert "in Spanish, not English" in p and "Keep the JSON keys in English" in p


def test_todays_path_unchanged_for_an_english_student(monkeypatch):
    assert "not English" not in _path_prompt(monkeypatch, "en")


# --- opt-in accuracy rule for full-language answers (OKAE_L1_FACT_GUARD)
def _preamble(monkeypatch, lang, mode="full", flag=None):
    import app.services.prompt as pm
    monkeypatch.setattr(pm, "LEAN_PROMPT_MODE", True, raising=False)
    if flag is None:
        monkeypatch.delenv("OKAE_L1_FACT_GUARD", raising=False)
    else:
        monkeypatch.setenv("OKAE_L1_FACT_GUARD", flag)
    return pm.build_user_preamble(student={"name": "Diego", "language": lang, "translation_mode": mode}, rag_result={})


def test_fact_guard_is_off_by_default(client, app_ctx, monkeypatch):
    assert "ACCURACY IN" not in _preamble(monkeypatch, "es")


def test_fact_guard_on_applies_to_full_spanish_only(client, app_ctx, monkeypatch):
    assert "ACCURACY IN SPANISH" in _preamble(monkeypatch, "es", flag="1")
    assert "ACCURACY IN" not in _preamble(monkeypatch, "en", mode="auto", flag="1")
    assert "ACCURACY IN" not in _preamble(monkeypatch, "es", mode="enhanced", flag="1")


# --- quiz grading: feedback is for the child, in their language; search ignores the difficulty filler
def test_grader_prompt_speaks_to_the_child():
    from app.services import exams
    assert "shown to the STUDENT" in exams.EVAL_SYSTEM and "Never mention these rules" in exams.EVAL_SYSTEM
    assert "shown to the STUDENT" in exams.BATCH_EVAL_SYSTEM, "batch prompt is derived from the single one"
    assert "You are grading SEVERAL answers" in exams.BATCH_EVAL_SYSTEM, "derivation replace still hits"


def test_batch_feedback_language(monkeypatch):
    import app.services.llm as llm
    from app.services import exams
    seen = {}
    monkeypatch.setattr(llm, "chat", lambda msgs, num_predict=None: seen.setdefault("u", msgs[-1]["content"]) and '[{"id":0,"score":0,"feedback":"x"}]')
    exams.grade_batch([{"id": 0, "question": "q", "expected": "e", "answer": "a", "points": 10}], language="es")
    assert 'in Spanish, speaking directly to the student' in seen["u"]
    seen.clear()
    exams.grade_batch([{"id": 0, "question": "q", "expected": "e", "answer": "a", "points": 10}])
    assert "speaking directly" not in seen["u"]


def test_quiz_search_drops_the_difficulty_suffix(monkeypatch):
    from app.services import exams
    seen = {}
    monkeypatch.setattr(exams, "retrieve", lambda q, lang=None, **k: seen.setdefault("q", q) and {} or {})
    monkeypatch.setattr(exams, "llm_chat", lambda msgs, num_predict=None: "[]")
    exams.generate_questions("suma de fracciones — at easy (basic application) difficulty", "Grade 6", n=1, language="es")
    assert seen["q"] == "suma de fracciones"
