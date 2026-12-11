"""Central configuration for the Open EdTech AI Kit.

All tunables live here so a deployer can adjust without grepping the codebase.
"""
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
CURRICULUM_DIR = PROJECT_ROOT / "curriculum"

DATA_DIR.mkdir(exist_ok=True)

# Silence ChromaDB's PostHog telemetry noise — the kit is offline-first.
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
os.environ.setdefault("CHROMA_TELEMETRY", "False")

# v4.2.5 round-Pi5 audit — enforce offline mode for HuggingFace stack.
# Pre-fix neither HF_HUB_OFFLINE nor TRANSFORMERS_OFFLINE was set, so
# `sentence-transformers` would silently attempt to download the
# embedding model from HuggingFace CDN on first ingest if the cache
# at `~/.cache/huggingface/` was missing — an offline-first kit must
# never quietly phone home, even if the operator forgot to pre-warm
# the cache.
#
# Default behaviour: ENFORCE offline mode. The deployment script
# (scripts/ingest_curriculum.py first run) is expected to populate
# the cache while the Pi has internet at flash time. After that, the
# kit must run with the LAN unplugged.
#
# Override `OKAE_ALLOW_HF_DOWNLOAD=1` ONLY during the initial
# pre-cache pass; setup.sh sets it for the duration of `ingest`,
# unsets it before starting the systemd unit. Once the cache is
# populated, the kit re-loads it from disk forever.
if os.environ.get("OKAE_ALLOW_HF_DOWNLOAD", "0") != "1":
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")

# Single-model architecture — IBM Granite 3.3 8B (Apache-2.0, US-built).
#
# Granite 3.3 is the published reference model. The OKAE pipeline is
# model-agnostic by design: any 7-9B instruction-tuned Apache-2.0 / MIT
# model that Ollama can serve will run the tutor with no code changes —
# just set OLLAMA_MODEL to the desired tag. Granite 3.3 was selected as
# the published default because it combines strong K-12 reasoning quality
# (96.0% non-failure on the OKAE Pipeline Benchmark v1 162-question bank,
# 0 hallucinations on the calibration subset, 8/10 honest "I don't know"
# answers — highest refusal calibration of all candidates tested) with a
# defensible Apache-2.0 supply chain that meets US school-district and
# government procurement requirements.
#
# Deployers who want to evaluate alternative 7-9B candidates against
# Granite on their own K-12 benchmark can run the harness in
# scripts/okae_benchmark.py and scripts/pipeline_benchmark.py — both
# accept any list of `ollama` tags. The 162-question dataset is
# published with the repository for full reproducibility.
#
# Override via env: OLLAMA_MODEL=<any ollama tag>
# v1.0 reference model is Granite 3.3 2B (the published Pi-5 single-model
# profile). The old 8B default belonged to the retired classroom-host
# profile and is no longer part of the stack.
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "granite3.3:2b")
# v4.3 fast-model option (opt-in, NOT used for main tutor chat).
# Used by lighter workflows that don't need 8B-class reasoning:
#   - dictionary / vocabulary lookups
#   - parent-summary translation
#   - quiz auto-grade (when grader is just checking the FINAL ANSWER region)
#   - background insights extraction
# Defaults to granite3.3:2b (~1.4 GB resident, ~10-20 tok/s on Pi 5 Vulkan).
# Set OLLAMA_MODEL_FAST="" to disable and route everything to OLLAMA_MODEL.
OLLAMA_MODEL_FAST = os.environ.get("OLLAMA_MODEL_FAST", "granite3.3:2b")
# Vision model: IBM Granite Vision 3.2:2b (Apache-2.0, US-built).
# Workflow: "submit homework photo, wait ~30-60 s on Pi 5 for graded
# response." Re-benchmark candidates via scripts/vision_benchmark.py
# before any production deviation from the published default.
# Override via env: OLLAMA_VISION_MODEL=granite3.2-vision:2b
OLLAMA_VISION_MODEL = os.environ.get("OLLAMA_VISION_MODEL", "granite3.2-vision:2b")

# v4.3 Pi-profile feature gates (Tech Spec §8.10). Deployment-wide kill
# switches, default ON for big-RAM classroom hosts. The published Pi 5 profile
# sets OKAE_VISION=0 / OKAE_QUIZ=0 in /etc/okae/tutor.env to keep the box cool
# and low-RAM: vision cold-loads the ~2.4 GB Granite Vision model (evicting the
# text model for ~30-60 s) and each quiz question is two extra LLM grading
# calls — neither belongs on the constant-text-path Pi tutor. When off,
# app/main.py 403s the routes and the chat UI hides the buttons. Accepts
# 0/false/no/off (case-insensitive) as "disabled".
VISION_ENABLED = os.environ.get("OKAE_VISION", "1").strip().lower() not in ("0", "false", "no", "off")
# OKAE_VISION=ocr: the camera reads printed text only (Tesseract) and the tutor's own text model
# explains it. No second (vision) model: on a Pi 5 a vision model would compete with the tutor
# for memory and the single answer slot. Typed and printed worksheets yes; handwriting poorly;
# diagrams no. OKAE_VISION=1 is the full vision model (big-RAM hosts); 0 hides the camera.
VISION_MODE = ("ocr" if os.environ.get("OKAE_VISION", "1").strip().lower() == "ocr"
               else "full" if VISION_ENABLED else "off")
QUIZ_ENABLED = os.environ.get("OKAE_QUIZ", "1").strip().lower() not in ("0", "false", "no", "off")
# OKAE_VOICE — deployment switch for the voice surface (Whisper ASR + Piper
# TTS + the mic button). The Pi profile ships OKAE_VOICE=1: setup.sh prefetches
# faster-whisper base+tiny into the repo-local HF hub (the cache the systemd
# unit points HF_HUB_CACHE at) and the Piper voice lives in data/voices/, so a
# no-internet clone serves voice entirely from disk. Set 0 to disable (e.g.
# school voice-privacy rule): main.py 403s /api/voice/* and the UI hides the
# mic.
VOICE_ENABLED = os.environ.get("OKAE_VOICE", "1").strip().lower() not in ("0", "false", "no", "off")

# Single-model architecture, deliberately. We considered an 8B + 2B utility
# split (2B for background insights/bridge/concept-tagging) but rejected it:
#   - RAM: 5.0 (8B) + 1.7 (2B) + 1.5 (services) = 8.2 GB on a 8 GB Pi → swap
#   - Quality contamination: a weaker 2B's outputs feed back into the 8B's
#     next-turn context as student-profile insights / bridge / concept tags.
#     A bad insight bullet ("student keeps mixing up triangles") becomes
#     part of every subsequent prompt — degrading the 8B with 2B's output.
#   - No real latency win: insights/bridge run AFTER the student's reply
#     (background). The 8B is idle 95% of the time between turns anyway.
#   - Safety theater: regex pre-filter + 8B output filter already handles
#     real attacks; a 2B classifier between them adds bureaucracy, not safety.

# Voice (whisper-tiny via faster-whisper; Piper for TTS).
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "tiny")
WHISPER_DEVICE = os.environ.get("WHISPER_DEVICE", "cpu")
PIPER_VOICE = DATA_DIR / "voices" / "en_US-amy-low.onnx"
# Spanish read-aloud voice (Latin American, es-419 pronunciation). Used when the text to
# speak is Spanish and the file exists; otherwise the English voice above.
PIPER_VOICE_ES = Path(os.environ.get("OKAE_PIPER_VOICE_ES", str(DATA_DIR / "voices" / "es_MX-ald-medium.onnx")))

# Embedding model — chosen for the right quality/speed/memory trade for
# the Pi 5 8GB deployment target.
#
# Default: bge-small-en-v1.5 — strong English retrieval (MTEB 62.2), 384
# dims, ~130 MB on disk, ~600 MB RAM at ingest, ~40/s on M-series MPS fp16.
# 2-point MTEB drop vs bge-large is invisible for in-domain textbook
# retrieval, and the smaller index (~2.7x) fits comfortably alongside an
# 8B LLM on a Pi 5 SD card. We measured bge-large at 4/s on M4 (swap
# thrash) — bge-small ingests the full corpus in ~1h vs ~9h.
#
# Override via env (any HuggingFace identifier compatible with sentence-transformers):
#   EMBEDDING_MODEL=BAAI/bge-base-en-v1.5           # 768d, MTEB 63.6, ~21/s — middle ground
#   EMBEDDING_MODEL=BAAI/bge-large-en-v1.5          # 1024d, MTEB 64.2, ~4/s on 16GB MPS (swaps)
#   EMBEDDING_MODEL=BAAI/bge-m3                     # multilingual, 2.3 GB — needs a beefier machine
EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
# 2026-12-07: a NEW, empty library is built with an American model (IBM, Apache 2.0, 384 dims).
# A library that already holds passages keeps the model that built it, so nothing is re-ingested.
# EMBEDDING_MODEL above is the model of every library built before this date.
EMBEDDING_MODEL_NEW_SETUP = "ibm-granite/granite-embedding-30m-english"
EMBEDDING_MODEL_FORCED = "EMBEDDING_MODEL" in os.environ
EMBEDDING_MODEL_LEGACY = "BAAI/bge-small-en-v1.5"
CHROMA_DIR = DATA_DIR / "chroma"
# v2: clean HNSW segment after the original `curriculum` collection's index
# got corrupted from earlier crashed mp.spawn ingests (count() worked but
# add() segfaulted silently). Migrated via scripts/migrate_chroma_sqlite.py.
CHROMA_COLLECTION = "curriculum_v4"

# Chunking
CHUNK_TOKENS = 256
CHUNK_OVERLAP = 50
# Rough char-per-token approximation for budgeting
CHARS_PER_TOKEN = 4

# Retrieval. Defaults are tuned for the classroom-host profile (8B model,
# 16K stable context, plenty of RAM). On the Pi 5 profile each fresh RAG
# chunk costs ~256 tokens of uncached prompt-eval that the SoC has to
# crunch at ~8-17 TPS before the model can stream a single output token.
# Empirically that means: every chunk over ~6 trades a citation slot for
# 5-15 s of TTFT a student sees. The Pi 5 deploy env (`/etc/okae/tutor.env`)
# should pin this much lower — see the comment block on Pi tuning below.
# Default kept at 24 for big-RAM hosts where the cost is amortised.
MAX_RAG_CHUNKS = int(os.environ.get("MAX_RAG_CHUNKS", "24"))
# Per-chunk character budget for the text placed in the prompt (0 = no clip).
# THE grounded-TTFT lever on CPU: every prompt token costs ~1/14.5 s of
# prefill on the Pi 5 per NEW question (measured 2026-07: 3,309-token prompt
# → 229 s TTFT). Clipping each chunk to ~600 chars (~150 tokens) keeps the
# strongest opening of every excerpt (ingest chunks lead with the topic
# sentence) while cutting the per-question read cost by ~60%. Sources list
# and PDF pointers are unaffected — only the model-visible excerpt is
# clipped, word-aligned, with an explicit continuation marker.
RAG_CHUNK_CHARS = int(os.environ.get("OKAE_RAG_CHUNK_CHARS", "600"))
# ChromaDB cosine distance: 0 = identical, 2 = opposite.
# Calibrated against all-MiniLM-L6-v2: on-topic queries score <0.35, clearly
# off-topic queries score >0.90. 0.75 cleanly separates the two on the PoC
# corpus. Re-tune per deployment if the corpus is much larger or noisier.
RAG_CONFIDENCE_THRESHOLD = 0.75

# Ollama context window (num_ctx). SINGLE SOURCE OF TRUTH for the window:
# app/services/llm.py passes this as the per-request `num_ctx` option so the
# window is deterministic and never silently inherits Ollama's build default.
# The deploy/pi installer ALSO writes the matching server-side
# `OLLAMA_CONTEXT_LENGTH` into the ollama systemd drop-in (Tech Spec §8.6) so
# both layers agree — keep the two values equal, or Ollama reloads the model
# to the larger of the two and the KV-cache RAM math breaks.
#
# Default 16384 is the big-RAM classroom-host value (granite3.3:8b, whose
# ~14K active-token ceiling — see OKAE_TOKEN_BUDGET — fits with generation
# headroom inside a 16K window). The published Pi 5 profile runs the smaller
# granite3.3:2b and pins OLLAMA_NUM_CTX=4096 in /etc/okae/tutor.env: §8.6.2
# measures a representative Pi turn at ~2,820 active tokens, so 4096 is the
# smallest power-of-two window that fits with headroom while keeping the 2b
# model + KV cache + worker + services comfortably inside 8 GB.
OLLAMA_NUM_CTX = int(os.environ.get("OLLAMA_NUM_CTX", "16384"))

# Per-request Ollama keep_alive — how long Ollama keeps the model (and its
# warm KV-prefix cache) resident after a turn. Was hardcoded "30m"; made
# env-configurable in v4.3.1 after a live 10-question Pi benchmark measured
# the first grounded turn AFTER the model unloaded at ~180-390s (cold
# prompt-eval of a ~1,900-2,650-token prompt + a full model reload), versus
# ~40s once warm. On the single-model 2B Pi profile (~1.5GB model in 8GB,
# OLLAMA_MAX_LOADED_MODELS=1) the correct value is "-1": pin the model +
# boot-prewarmed prefix resident for the whole school day so the first
# student back after recess/lunch never pays a cold reload. The mem-pressure
# evictor (main.py memory monitor) still sends keep_alive:0 as a safety valve
# and the next turn re-pins. Default stays "30m" so non-Pi/dev hosts are
# unchanged; the Pi profile sets OLLAMA_KEEP_ALIVE=-1 in /etc/okae/tutor.env.
#
# CRITICAL TYPE NOTE: Ollama's per-request keep_alive accepts EITHER an integer
# (seconds; -1 = keep forever, 0 = evict now) OR a Go duration STRING ("30m").
# It does NOT accept the bare string "-1" — Go's duration parser needs a unit,
# so `{"keep_alive": "-1"}` returns HTTP 400 and breaks every chat turn. Env
# vars arrive as strings, so integer-like values MUST be coerced to int before
# they reach the JSON payload (regression fixed v4.3.1).
def _coerce_keep_alive(raw: str):
    raw = (raw or "").strip()
    try:
        return int(raw)          # "-1" / "0" / "300" -> int seconds
    except (TypeError, ValueError):
        return raw or "30m"      # "30m" / "1h" -> duration string
OLLAMA_KEEP_ALIVE = _coerce_keep_alive(os.environ.get("OLLAMA_KEEP_ALIVE", "30m"))

# Context budget (tokens). granite3.3:8b's stable-quality ceiling is ~14K
# active tokens (vs ~6K for the 2B baseline). On laptop/desktop with plenty
# of RAM we target ~13K active, leaving ~3K for generation. On a Pi 5 8GB
# the RAM budget AND the prompt-eval-rate of the CPU (~17 TPS warm, halved
# under thermal throttle) force a smaller context window. Every uncached
# token of RAG context is an uncached prompt-eval token the student waits
# for. The published Pi 5 lean profile pins these down; it ships ACTIVE in
# deploy/pi/tutor.env.example, which setup.sh installs to /etc/okae/tutor.env
# (derivation: Tech Spec §8.6):
#     OKAE_LEAN_PROMPT=1
#     MAX_RAG_CHUNKS=2               # was 24 — every chunk costs ~5-15 s TTFT
#                                       on a thermal-throttled no-cooler Pi.
#     MAX_HISTORY_MESSAGES=4         # was 50 on big-RAM
#     MAX_HISTORY_TOKENS=800         # was 5500
#     GENERATION_NUM_PREDICT=300     # was 2000 — bounds worst-case time-to-
#                                       last-token to ~45 s (300 / 6.7 TPS).
#     OKAE_DISABLE_PREWARM=1         # frees ~300-500 MB worker RSS
# Together with OLLAMA_CONTEXT_LENGTH (set in the ollama systemd drop-in) this
# keeps the worker + model + KV cache inside the Pi 5 8 GB envelope.
MAX_HISTORY_MESSAGES = int(os.environ.get("MAX_HISTORY_MESSAGES", "50"))
# Dedicated history-only token cap, enforced in app/services/prompt.py by
# _cap_history_tokens() (tighter than the global OKAE_TOKEN_BUDGET trim). The
# Pi 5 profile pins 800 so one long pasted message can't blow the ctx window.
MAX_HISTORY_TOKENS = int(os.environ.get("MAX_HISTORY_TOKENS", "5500"))
MAX_INPUT_LENGTH = int(os.environ.get("MAX_INPUT_LENGTH", "800"))

# Generation — 2000 tokens (~1500 words) on big-RAM hosts; lowered on the Pi
# via GENERATION_NUM_PREDICT to bound peak KV cache and per-turn latency. The
# published Pi profile pins it to 300 (~225 words), still ample for a K-12
# tutor turn — see Tech Spec §8.6.
GENERATION_NUM_PREDICT = int(os.environ.get("GENERATION_NUM_PREDICT", "2000"))

# Per-mode answer-length + input caps (Pi 5 profile). The Pi generates at
# ~5 tok/s, so the token ceiling directly sets worst-case wall time
# (~+100 tokens ≈ +20s). These are CEILINGS — answers finish naturally below.
#   RAG  — the DEFAULT grounded + personalized turn (and the no-curriculum-hit
#          fallback). "Balanced": a grade-appropriate grounded answer in
#          ~180 tokens, landing the turn around 60-70s. This is the everyday
#          experience now — grounding is the default, not a toggle.
#   FAST — the typed `#fast` OPT-OUT: a quick general-knowledge answer. Short
#          ceiling + no retrieval + minimal prompt keeps it ~35-45s.
#   RAG_MAX_INPUT_CHARS — on a grounded turn the question is clamped so a
#          pasted wall of text can't bloat the (already cold) prompt-eval.
#          MUST be >= the chat textarea maxlength (500) or a legitimate long
#          word-problem gets silently truncated and the model answers the
#          wrong (cut-off) question — the extra ~45 tokens vs 320 is trivial
#          against the changed-token budget. The MAX_INPUT_LENGTH=800 hard cap
#          still catches genuinely oversized pastes.
RAG_NUM_PREDICT = int(os.environ.get("OKAE_RAG_NUM_PREDICT", "180"))
FAST_NUM_PREDICT = int(os.environ.get("OKAE_FAST_NUM_PREDICT", "150"))
RAG_MAX_INPUT_CHARS = int(os.environ.get("OKAE_RAG_MAX_INPUT_CHARS", "500"))
# Lowered 0.3 → 0.2 (v4.2) for the benchmark push — fact-recall questions
# (which dominate the K-12 curriculum) reward determinism over creativity.
# Math + science answers are nearly always uniquely correct; the small
# stochastic variation at 0.3 caused the model to occasionally drift on
# the boundary cases (sin(30) vs cos(30), Newton 2nd vs 3rd law). 0.2
# keeps reasoning paths reproducible without going fully greedy.
GENERATION_TEMPERATURE = 0.2

# Curriculum-grounding tightness. ChromaDB cosine distance: 0 = identical,
# 2 = opposite. Below this, we claim "Curriculum-grounded" on the chat reply
# badge AND show source pills. Above it, the answer is treated as
# general-knowledge (badge says so, sources are hidden — they were
# tangential at best).
#
# v4.2.3 — RE-tuned to 0.30/minA=3 after empirical end-to-end testing.
# A 110-query retrieval-only sweep favored 0.28/2 on F1 (recall 90.5% +
# spec 93.3%), but a full 162-question pipeline benchmark with 0.28/2
# came back at 133/162 PASS — an 11-question regression vs 0.30/3's
# 144/162 PASS. The lower threshold let borderline chunks into the
# prompt and CONFUSED the model on otherwise-easy fact-recall ("Newton's
# 2nd law", "speed of light"). Lesson: retrieval-quality F1 is a proxy,
# not the final metric — end-to-end correctness wins.
#
# Final headline at 0.30/3:
#   PASS 144/162 = 88.9%  ·  acceptable 156/162 = 96.3%  ·  hallucinations 0
#   grounding rate at this threshold: ~75% (much better than v4.1's 45%)
RAG_GROUNDING_THRESHOLD = 0.30

# Stronger "really grounded" rule: not only must the top source be tight, but
# at least N sources must agree on the same provider (NCERT / OpenStax / etc.).
# Otherwise the answer is treated as general-knowledge — the prompt switches
# to "use your training knowledge confidently OR say I don't know" mode, and
# the irrelevant retrieved chunks are NOT shown to the model.
#
# v4.2.3 — kept at 3 alongside threshold=0.30. Pairs cleanly: requires both
# (a) 3 chunks within 0.30 distance AND (b) all from the same provider.
# This is the v4.2 setting that produced the 88.9% PASS / 96.3% acceptable
# / 0 hallucinations final headline. Don't lower without re-running the
# full 162-Q pipeline benchmark — see comment on RAG_GROUNDING_THRESHOLD.
# Env-tunable (2026-07-22): at the Pi profile's MAX_RAG_CHUNKS=4 a floor of
# 3-of-4 same-provider rarely passes and most in-curriculum questions fell
# back to general knowledge. 2 agreeing chunks BOTH under the strict 0.30
# distance keeps the off-topic-grounding safeguard while restoring the
# curriculum-cited path at 4 retrieved chunks.
RAG_MIN_AGREEING_SOURCES = int(os.environ.get("RAG_MIN_AGREEING_SOURCES", "3"))
# Retrieval quality knobs, default off (0). RAG_MIN_CHUNK_CHARS drops chunks shorter
# than this many characters (figure captions); RAG_POOL_MIN widens the candidate pool
# so there are real explanations left after the short ones are dropped.
RAG_MIN_CHUNK_CHARS = int(os.environ.get("RAG_MIN_CHUNK_CHARS", "0"))
RAG_POOL_MIN = int(os.environ.get("RAG_POOL_MIN", "0"))
# "legacy" = 3 same-publisher chunks within the grounding distance; "lexical" = the
# question's content words must appear in the text the tutor will see.
RAG_GROUNDING_MODE = os.environ.get("RAG_GROUNDING_MODE", "legacy")
# #fast turns normally skip the textbooks. With N > 0 they use up to N short textbook excerpts
# (and show the source), which keeps quick answers correct at a cost of a few seconds.
FAST_GROUNDING_CHUNKS = int(os.environ.get("OKAE_FAST_GROUNDING_CHUNKS", "0"))
# With 1, a #fast question is sent with "Answer in at most four short sentences." so the answer
# finishes inside the short token budget instead of being cut off after the opening flourish.
FAST_BREVITY = os.environ.get("OKAE_FAST_BREVITY", "0") == "1"
# Textbook answers: ask for at most six short sentences (appended to the question in the user message, never the cached system
# prefix). An A/B switch, default OFF: on the reference device 33 of 39 textbook answers hit the 320-token cap and generation is 64%
# of the wait. Turned on only after a correctness and latency A/B read by hand.
GROUNDED_BREVITY = os.environ.get("OKAE_GROUNDED_BREVITY", "0") == "1"

# With 1, a question with no tight textbook match is declined by code and the model is not asked (silence over a wrong
# answer). Unlike STRICT_CURRICULUM below it does not rely on the model obeying an instruction. A/B switch, default OFF.
STRICT_ANSWERS = os.environ.get("OKAE_STRICT_ANSWERS", "0") == "1"

# When True, the tutor refuses any question without a curriculum match
# (the original "school-board strict" behavior). When False (default), it
# falls back to the model's general knowledge with a transparency note.
# Toggle per-deployment via env var: STRICT_CURRICULUM=true.
STRICT_CURRICULUM_MODE = os.environ.get("STRICT_CURRICULUM", "").lower() in ("1", "true", "yes")


def answer_hints_on() -> bool:
    """OKAE_ANSWER_HINTS=1 adds: do not claim the textbooks lack a grounded topic, and use the student profile
    silently. Off by default: on 2026-12-10 it raised serious errors on the 8 GB edition (2 to 8 of 78)."""
    return os.environ.get("OKAE_ANSWER_HINTS", "0") == "1"


def session_bridge_on() -> bool:
    """OKAE_SESSION_BRIDGE=0 drops only the "last time you worked on ..." line and keeps the rest of the profile."""
    return os.environ.get("OKAE_SESSION_BRIDGE", "1") != "0"


# ---- Answer-quality switches (2026-12-10 strict regrade; see accuracy/regrade-20261210/DIAGNOSIS.md) -------------------
# Read at call time so editions and tests can flip them with an environment variable.

def context_only_when_grounded_on() -> bool:
    """OKAE_CONTEXT_ONLY_WHEN_GROUNDED (default ON): on a turn whose passages are not tightly grounded, the teacher
    note, weekly goal, lesson plan, last-session line and active-project context are not sent, so they cannot steer a
    general-knowledge answer toward another topic. Personalisation stays (name, grade, style, learning profile,
    mastery, IEP, mood) and so does the subject lock: personal by default."""
    return os.environ.get("OKAE_CONTEXT_ONLY_WHEN_GROUNDED", "1") != "0"


def min_passage_score() -> float:
    """OKAE_MIN_PASSAGE_SCORE: the lowest relevance (1 minus cosine distance) the best passage may have to count as
    grounding. Default 0.55 = the loosest gate any existing mode applies (lexical mode admits distance 0.45; the
    legacy rule admits 0.30), so the default changes no outcome; raise it (for example 0.72) to be stricter."""
    try:
        return float(os.environ.get("OKAE_MIN_PASSAGE_SCORE", "0.55"))
    except ValueError:
        return 0.55


def premise_check_on() -> bool:
    """OKAE_PREMISE_CHECK (default OFF; editions C1 and C2 switch it on): one line asking the tutor to correct a false
    premise first. Off by default because the 2-3B model does not hedge on instruction and the risk of "correcting"
    a true premise is unmeasured."""
    return os.environ.get("OKAE_PREMISE_CHECK", "0") == "1"


def reply_in_question_language_on() -> bool:
    """OKAE_REPLY_IN_QUESTION_LANGUAGE (default ON): a student whose profile is English who writes in another language
    is answered in that language."""
    return os.environ.get("OKAE_REPLY_IN_QUESTION_LANGUAGE", "1") != "0"


def result_first_on() -> bool:
    """OKAE_RESULT_FIRST (default OFF; ON in editions C1 and C2): maths and multi-step questions get the final answer
    in the first line, so a token cap cannot cut the result off. Never in a question-led mode (socratic,
    guide-me-through, peer)."""
    return os.environ.get("OKAE_RESULT_FIRST", "0") == "1"


def textbook_only_default_on() -> bool:
    """OKAE_TEXTBOOK_ONLY_DEFAULT (default ON): the "Textbook only" switch for a student who has not chosen. On, a
    schoolwork question with no tight textbook match gets an honest fixed reply and the model is not asked; off, the
    model answers and the page labels it general knowledge that may be wrong. Anything but "0" means on (fail closed).
    A student's own saved choice (users.textbook_only) wins over this default."""
    return os.environ.get("OKAE_TEXTBOOK_ONLY_DEFAULT", "1").strip() != "0"
