"""One-tap system check for the teacher: is this box ready to teach right now?

Each check returns a status (ok, warn, fail, skip), a plain label, what it found, and, when
something is wrong, the one thing to do about it. Written for a teacher with no technical
help: no jargon, no log lines, no student data.

Fail closed: a check that raises is reported as "fail: could not run", never as a pass.
The heavy checks (the model writing a word, a Spanish search that needs a translation) are
skipped, not queued, while a student is being answered, so pressing the button never makes a
child wait.
"""
from __future__ import annotations

import glob
import os
import shutil
import time

import requests

from app import config

OK, WARN, FAIL, SKIP = "ok", "warn", "fail", "skip"
BACKUP_MAX_AGE_DAYS = 8
DISK_FAIL_GB, DISK_WARN_GB = 1.0, 3.0


def _check(label: str, fn) -> dict:
    t0 = time.time()
    try:
        status, detail, fix = fn()
    except Exception:  # noqa: BLE001 — never let a broken check read as a pass
        status, detail, fix = FAIL, "This check could not run.", "Restart the device. If it happens again, call your technician."
    return {"label": label, "status": status, "detail": detail, "fix": fix if status in (WARN, FAIL) else "",
            "ms": int((time.time() - t0) * 1000)}


def _engine_busy() -> bool:
    try:
        from app.services import llm
        st = getattr(llm, "_GATE_STATE", {}) or {}
        return int(st.get("holding", 0)) > 0 or int(st.get("waiting", 0)) > 0
    except Exception:  # noqa: BLE001
        return False


def _model():
    host = config.OLLAMA_HOST.rstrip("/")
    tags = requests.get(host + "/api/tags", timeout=4).json().get("models", [])
    names = {m.get("name") for m in tags}
    if config.OLLAMA_MODEL not in names:
        return FAIL, "The AI model is not installed.", "Call your technician: the model file is missing."
    loaded = {m.get("name") for m in requests.get(host + "/api/ps", timeout=4).json().get("models", [])}
    if config.OLLAMA_MODEL not in loaded:
        return WARN, "The AI model is installed but not loaded yet.", "The first answer will be slow. Ask one question to wake it up."
    return OK, "The AI model is installed and ready.", ""


def _writes():
    if _engine_busy():
        return SKIP, "A student is being answered right now, so the tutor is working.", ""
    from app.services.llm import chat
    out = (chat([{"role": "user", "content": "Reply with the single word: ready"}], num_predict=6) or "").strip()
    if not out:
        return FAIL, "The tutor did not write anything.", "Restart the device. If it happens again, call your technician."
    return OK, "The tutor writes answers.", ""


def _search_english():
    from app.services.rag import retrieve
    r = retrieve("What is photosynthesis?", lang="en")
    src = (r.get("sources") or [])
    if not r.get("tightly_grounded") or not src:
        return FAIL, "The tutor could not find the textbooks.", "Call your technician: the textbook index may be damaged."
    return OK, "The textbooks are found: " + _src(src[0]) + ".", ""


def _spanish_relevant() -> bool:
    if os.environ.get("OKAE_UI_LANG", "en").strip().lower().startswith("es"):
        return True
    try:
        from app.models.database import get_db
        row = get_db().execute(
            "SELECT COUNT(*) FROM users WHERE lower(coalesce(language,'')) IN ('es','spanish','español','espanol')"
        ).fetchone()
        return bool(row and row[0])
    except Exception:  # noqa: BLE001
        return False


def _search_spanish():
    if not _spanish_relevant():
        return SKIP, "No student uses Spanish on this device.", ""
    if _engine_busy():
        return SKIP, "A student is being answered right now; try again in a minute.", ""
    from app.services.rag import retrieve
    r = retrieve("¿Qué es la fotosíntesis?", lang="es")
    src = (r.get("sources") or [])
    if not r.get("tightly_grounded") or not src:
        return FAIL, "Questions in Spanish do not find the textbooks.", "Call your technician: Spanish questions are answered without the textbooks."
    return OK, "Questions in Spanish find the textbooks: " + _src(src[0]) + ".", ""


def _src(s: dict) -> str:
    page = s.get("page")
    return f"{s.get('source', 'a textbook')}" + (f", p. {page}" if page not in (None, "", "?") else "")


def _words(t: str) -> list[str]:
    import re
    import unicodedata
    t = unicodedata.normalize("NFD", (t or "").lower())
    return re.findall(r"[a-z]+", "".join(c for c in t if unicodedata.category(c) != "Mn"))


def _voice():
    from app.services import voice
    v = voice.voice_available() or {}
    if not v.get("asr") and not v.get("tts"):
        return WARN, "Voice is off: students type their questions.", "Typing works. Call your technician if you want voice."
    if not v.get("tts"):
        return WARN, "The tutor cannot read answers aloud.", "Call your technician if you want answers read aloud."
    es = _spanish_relevant()
    if es and not v.get("tts_es"):
        return WARN, "Answers are read aloud with an English voice only.", "Spanish answers will sound wrong when read aloud. Ask your technician to add a Spanish voice."
    if v.get("asr"):
        # Listed is not working: say a phrase, listen to it, and check the words come back. A
        # PyAV upgrade once broke every voice question while the files were all present.
        phrase, lang = (("Hola, buenos días, muchas gracias.", "es") if es else ("Hello, good morning, thank you very much.", "en"))
        heard = _words((voice.transcribe(voice.synthesize_wav(phrase, lang=lang), language=lang) or {}).get("text", ""))
        want = _words(phrase)
        if sum(w in heard for w in want) / len(want) < 0.6:
            return FAIL, "The microphone does not understand speech.", "Students can still type. Call your technician."
        return OK, "The tutor speaks and understands speech.", ""
    return OK, "Read-aloud voice is ready (speech input is off).", ""


def _temperature():
    from app.services import thermal
    t = thermal.status() or {}
    if not t.get("available"):
        return SKIP, "This device does not report its temperature.", ""
    c = t.get("temp_c")
    if t.get("zone") == "red":
        return FAIL, f"The device is too hot ({c} °C).", "Check that the fan turns and the air vents are clear. Keep it out of direct sun."
    if t.get("zone") == "amber":
        return WARN, f"The device is warm ({c} °C).", "Answers may pause to cool down. Keep the air vents clear."
    return OK, f"The temperature is fine ({c} °C).", ""


def _disk():
    free = shutil.disk_usage(str(config.DATA_DIR)).free / 1e9
    if free < DISK_FAIL_GB:
        return FAIL, f"Storage is almost full ({free:.1f} GB free).", "Call your technician: student work may stop saving."
    if free < DISK_WARN_GB:
        return WARN, f"Storage is getting full ({free:.1f} GB free).", "Call your technician soon to free space."
    return OK, f"There is enough storage ({free:.0f} GB free).", ""


def _backups():
    files = sorted(glob.glob(str(config.DATA_DIR / "backups" / "*.okae")), key=os.path.getmtime)
    if not files:
        return FAIL, "No automatic backup has been made yet.", "Use “Download an encrypted backup of everything” in Advanced settings today, and tell your technician."
    age_d = (time.time() - os.path.getmtime(files[-1])) / 86400
    if age_d > BACKUP_MAX_AGE_DAYS:
        return WARN, f"The last automatic backup is {int(age_d)} days old.", "Use “Download an encrypted backup of everything” in Advanced settings, and tell your technician."
    return OK, ("The last automatic backup was made today." if age_d < 1 else f"The last automatic backup is {int(age_d)} days old."), ""


def _database():
    from app.models.database import get_db
    n = get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0]
    return OK, f"Student records open correctly ({n} accounts).", ""


def _clock():
    year = time.localtime().tm_year
    if year < 2025:
        return WARN, "The device clock is wrong.", "Dates in reports will be wrong. Connect the device to the internet once, or ask your technician."
    return OK, "The device clock looks right.", ""


CHECKS = (
    ("The AI model", _model),
    ("The tutor writes", _writes),
    ("Textbook search", _search_english),
    ("Spanish questions", _search_spanish),
    ("Voice", _voice),
    ("Temperature", _temperature),
    ("Storage", _disk),
    ("Backups", _backups),
    ("Student records", _database),
    ("Clock", _clock),
)


def run() -> dict:
    t0 = time.time()
    checks = [_check(label, fn) for label, fn in CHECKS]
    statuses = {c["status"] for c in checks}
    overall = FAIL if FAIL in statuses else (WARN if WARN in statuses else OK)
    problems = sum(1 for c in checks if c["status"] in (WARN, FAIL))
    return {"overall": overall, "problems": problems, "checks": checks, "elapsed_s": round(time.time() - t0, 1)}
