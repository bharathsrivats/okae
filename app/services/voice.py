"""Voice I/O: ASR (faster-whisper) + TTS (Piper).

Both engines are loaded lazily on first use so the Flask app boots quickly
even when voice isn't being exercised. Sequential by design — Whisper and
Piper never run in parallel; the Pi can't afford it.

ASR output goes through the SAME input sanitization layer as typed text
(see app/services/safety.py). Voice adds no new attack surface.
"""
from __future__ import annotations

import io
import logging
import threading
import wave
from functools import lru_cache
from pathlib import Path

from app.config import PIPER_VOICE, PIPER_VOICE_ES, WHISPER_DEVICE, WHISPER_MODEL

log = logging.getLogger(__name__)

# v4.2.5 round-18 audit R18#3 HIGH — enforce the "sequential by design"
# contract from the module docstring at the code level. Pre-fix the
# claim was a comment, not a constraint: two concurrent requests (one
# ASR, one TTS) both ran while the 8B text model was also resident, and the
# 8GB Pi swapped. With gevent/16 threads + 5 students hitting voice
# simultaneously this was a deterministic OOM trigger. A bounded
# semaphore of size 1 makes Whisper and Piper take turns; the cost
# is a small queueing delay under contention, the benefit is no
# OOM under realistic classroom load.
_VOICE_GATE = threading.BoundedSemaphore(1)


# ---------- ASR ----------

def _av_compat() -> None:
    """faster-whisper 1.2.1 calls av.open(..., metadata_errors="ignore"); PyAV 19 removed that
    argument and every transcription raised TypeError. requirements.txt pins PyAV below 19;
    this keeps speech working if a later install drifts anyway. Idempotent."""
    try:
        from faster_whisper import audio as _fw_audio
        av = _fw_audio.av
    except Exception:  # noqa: BLE001
        return
    if getattr(av.open, "_okae_compat", False):
        return
    _orig = av.open

    def _open(*args, **kwargs):
        try:
            return _orig(*args, **kwargs)
        except TypeError as exc:
            if "metadata_errors" in str(exc) or "metadata_encoding" in str(exc):
                kwargs.pop("metadata_errors", None)
                kwargs.pop("metadata_encoding", None)
                return _orig(*args, **kwargs)
            raise
    _open._okae_compat = True  # type: ignore[attr-defined]
    av.open = _open


@lru_cache(maxsize=1)
def _whisper():
    from faster_whisper import WhisperModel  # heavy import — lazy
    _av_compat()
    log.info("Loading Whisper model %s on %s", WHISPER_MODEL, WHISPER_DEVICE)
    return WhisperModel(WHISPER_MODEL, device=WHISPER_DEVICE, compute_type="int8")


def transcribe(audio_bytes: bytes, language: str | None = None) -> dict:
    """Take a raw audio file blob (any format ffmpeg/av can decode) and
    return {'text': ..., 'language': ..., 'duration': ...}."""
    # v4.2.5 round-19 audit R19#6 LOW — load the model BEFORE we take
    # the gate so a 15-30s cold-start lru_cache populate doesn't
    # serialise behind it. Subsequent calls hit the cache and the
    # `_whisper()` call is effectively free.
    model = _whisper()
    _av_compat()
    # R18#3 — serialise voice work behind the gate (released in finally).
    _VOICE_GATE.acquire()
    try:
        # faster-whisper accepts a path OR a file-like; we pass bytes via BytesIO.
        segments, info = model.transcribe(
            io.BytesIO(audio_bytes),
            language=language,
            vad_filter=True,
            beam_size=1,           # speed > accuracy on Pi-class hardware
        )
        text = " ".join(s.text.strip() for s in segments).strip()
    finally:
        _VOICE_GATE.release()
    # v4.2.5 round-10 audit R10#11 LOW — hard cap on transcript length.
    # The route already enforces a 5MB upload cap, but at 64kbps Opus
    # that's ~10 minutes of speech ≈ ~3000 words ≈ ~15-20 KB of text.
    # The downstream `safety.check_input` only logs a `too_long` event
    # past `MAX_INPUT_LENGTH`; if the panic-handled path returns
    # `verdict.reply or transcript`, the FULL untrimmed transcript
    # round-trips back to the client. Cap here so the chat path can
    # safely echo whatever survived the safety check.
    if len(text) > 8000:
        text = text[:8000].rsplit(" ", 1)[0]  # word-aligned trim
    return {
        "text": text,
        "language": info.language,
        "duration": round(info.duration, 2),
    }


# ---------- TTS ----------

@lru_cache(maxsize=2)
def _piper(path: str | None = None):
    path = str(path or PIPER_VOICE)
    if not Path(path).exists():
        raise RuntimeError(
            f"Piper voice file missing: {path}. Run "
            "`bash scripts/download_voice.sh` to fetch it."
        )
    from piper import PiperVoice  # heavy import — lazy
    log.info("Loading Piper voice %s", path)
    return PiperVoice.load(path)


_ES_WORDS = frozenset("el la los las de del que es un una por para con en y se su sus como más son al lo".split())
_EN_WORDS = frozenset("the is of and to in a that it are for with as this by on".split())


def looks_spanish(text: str) -> bool:
    """Is this text Spanish? Function-word count, plus ¿ ¡ ñ as a tie-breaker. Enough to pick
    a voice: an English voice reading Spanish (or the reverse) is unintelligible to a child."""
    import re
    t = (text or "").lower()
    words = re.findall(r"[a-záéíóúñü]+", t)
    es = sum(w in _ES_WORDS for w in words)
    en = sum(w in _EN_WORDS for w in words)
    if es + en == 0:
        return bool(re.search(r"[¿¡ñ]", t))
    return es / (es + en) >= 0.6


def voice_for(text: str, lang: str | None = None) -> str:
    """Path of the voice to read this text with."""
    want_es = (lang or "").lower().startswith("es") if lang else looks_spanish(text)
    if want_es and Path(PIPER_VOICE_ES).exists():
        return str(PIPER_VOICE_ES)
    return str(PIPER_VOICE)


def synthesize_wav(text: str, lang: str | None = None) -> bytes:
    """Render `text` to a 16-bit mono WAV (returned as bytes), in a Spanish voice when the
    text is Spanish and that voice is installed."""
    text = (text or "").strip()
    if not text:
        return b""
    # R19#6 — load the model OUTSIDE the gate so a cold-start lru_cache
    # populate doesn't make a second concurrent voice request wait.
    voice = _piper(voice_for(text, lang))
    # R18#3 — serialise behind the same gate as ASR.
    _VOICE_GATE.acquire()
    try:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            # Pull a sample to get the rate; piper-tts >= 1.3 stores it on the voice.
            sample_rate = getattr(voice.config, "sample_rate", 16000)
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(sample_rate)
            for chunk in voice.synthesize(text):
                wav.writeframes(chunk.audio_int16_bytes)
        return buf.getvalue()
    finally:
        _VOICE_GATE.release()


def voice_available() -> dict:
    """For health checks. Doesn't actually load the models."""
    # Probe the HF cache for the actual model snapshot instead of assuming
    # a download is possible — the shipped profile runs HF_HUB_OFFLINE=1,
    # so an absent snapshot means the mic is a dead end, and this probe is
    # the only place that can say so honestly (fleet audit R3).
    import os
    from importlib.util import find_spec
    hub = os.environ.get("HF_HUB_CACHE") or os.path.expanduser("~/.cache/huggingface/hub")
    asr_cached = bool(list(Path(hub).glob(f"models--Systran--faster-whisper-{WHISPER_MODEL}*")))
    return {
        "asr": asr_cached,
        "tts": Path(PIPER_VOICE).exists() and find_spec("piper") is not None,
        "tts_es": Path(PIPER_VOICE_ES).exists(),
        "voice_path": str(PIPER_VOICE),
    }
