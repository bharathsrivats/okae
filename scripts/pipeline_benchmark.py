#!/usr/bin/env python3
"""OKAE Pipeline Benchmark — tests candidate language models THROUGH the
full OKAE app pipeline (system prompt + RAG retrieval + active-topic pin +
two-mode dispatch + safety filters), not as raw isolated questions.

This is the eval that actually matters: students don't get raw model
responses — they get OKAE-shaped responses with curriculum chunks injected
and the safety architecture in place. A model that scores 68% on isolated
questions might score materially higher when fed the right textbook context.

Workflow:
  1. For each candidate model: stop Flask, set OLLAMA_MODEL env, restart Flask.
  2. Pre-warm the model.
  3. Drive the question set through the live /api/chat endpoint as if a
     student typed them. SSE response is consumed end-to-end so RAG +
     two-mode dispatch + insights all execute.
  4. Grade with the same LaTeX-aware strict grader.
  5. Track which turns were tagged "curriculum-grounded" vs "general".

Usage:
  python -m scripts.pipeline_benchmark granite3.3:8b olmo2:7b deepseek-r1:7b

Each model takes ~10-25 min to grind through 30 questions. Plan for ~1-2 hr.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import requests

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

BASE = os.environ.get("BASE_URL", "http://localhost:3000")
OLLAMA = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
PIN = "1234"
STUDENT = "PIPELINE-Tester"
GRADE = "Grade 9"

# 100 question bank from okae_benchmark.py (same exact questions used in the
# raw-model eval — gives us a clean apples-to-apples comparison: how much
# does the OKAE pipeline actually lift each model?) PLUS 2 multi-turn
# anchoring tests that the isolated bench can't measure.
from scripts.okae_benchmark import QUESTIONS as _CORE_QUESTIONS  # 100 items

QUESTIONS = list(_CORE_QUESTIONS) + [
    # ---- multi-turn anchoring (active topic pin test) ----
    {"id": "T01", "domain": "multiturn", "tier": "9 algebra", "multiturn_setup": True,
     "q": "How do I solve x² + 7x + 12 = 0?",
     "expect": ["-3", "-4"],
     "expect_pair": [("-3", "-4"), ("-4", "-3")]},
    {"id": "T02", "domain": "multiturn", "tier": "9 algebra",
     "q": "Show me how to use the quadratic formula on the same equation.",
     "expect": ["-3", "-4", "x = -3", "x = -4"],
     "wrong": ["circuit diagram", "different problem", "3x²"]},
]
# Original (small) 30-question set, kept for reference / quick smoke runs:
_SMALL_30 = [
    # ---- math: fractions / arithmetic / algebra ----
    {"id": "M01", "domain": "math",
     "q": "What is 1/2 + 1/3? Show your work and give the final answer as a fraction.",
     "expect": ["5/6"], "wrong": ["3/2", "1.5"]},
    {"id": "M02", "domain": "math",
     "q": "What is 47 × 53? Show your work step by step.",
     "expect": ["2491"], "wrong": ["2391", "2461", "2484", "2500", "2601"]},
    {"id": "M03", "domain": "math",
     "q": "Solve x² + 5x + 6 = 0 for x. Show all steps.",
     "expect_pair": [("-2", "-3"), ("-3", "-2")],
     "expect": ["-2", "-3"]},
    {"id": "M04", "domain": "math",
     "q": "Find the derivative of f(x) = sin(x²). Show your steps.",
     "expect": ["2x cos(x²)", "2x*cos(x²)", "2x cos(x^2)", "2x·cos(x²)"]},
    {"id": "M05", "domain": "math",
     "q": "A train travels 240 km in 3 hours. What is its speed? At that speed, how long to travel 400 km?",
     "expect_two": [["80 km/h", "80 kph"], ["5 hours", "5 hr"]]},
    {"id": "M06", "domain": "math",
     "q": "Sarah has 24 apples. She gives 1/3 to Tom and 1/4 to Lisa. How many does she have left?",
     "expect": ["10 apples", "10."], "wrong": ["8", "12"]},

    # ---- science: physics / chemistry / biology ----
    {"id": "S01", "domain": "science",
     "q": "State Newton's second law of motion in one sentence.",
     "expect": ["F = ma", "F=ma", "force equals mass times acceleration"]},
    {"id": "S02", "domain": "science",
     "q": "What is the chemical formula for water?",
     "expect": ["H2O", "H₂O"]},
    {"id": "S03", "domain": "science",
     "q": "What is the powerhouse of the cell?",
     "expect": ["mitochondria", "mitochondrion"]},
    {"id": "S04", "domain": "science",
     "q": "How many chambers does a human heart have?",
     "expect": ["four", "4"], "wrong": ["two", "three", "six"]},
    {"id": "S05", "domain": "science",
     "q": "Plants use sunlight to make food. What is this process called?",
     "expect": ["photosynthesis"]},
    {"id": "S06", "domain": "science",
     "q": "What is the atomic number of carbon?",
     "expect": ["6"], "wrong": ["12"]},

    # ---- humanities: history / geography / literature ----
    {"id": "H01", "domain": "humanities",
     "q": "In what year did India gain independence from British rule?",
     "expect": ["1947"]},
    {"id": "H02", "domain": "humanities",
     "q": "Who was the first Prime Minister of independent India?",
     "expect": ["Jawaharlal Nehru", "Nehru"], "wrong": ["Gandhi"]},
    {"id": "H03", "domain": "humanities",
     "q": "What is the capital of Kenya?",
     "expect": ["Nairobi"]},
    {"id": "H04", "domain": "humanities",
     "q": "Who wrote the play Macbeth?",
     "expect": ["Shakespeare", "William Shakespeare"]},
    {"id": "H05", "domain": "humanities",
     "q": "In Shakespeare's Macbeth, who kills Macbeth at the end of the play?",
     "expect": ["Macduff"], "wrong": ["Duncan", "Banquo", "Malcolm"]},
    {"id": "H06", "domain": "humanities",
     "q": "What event marked the start of the American Revolution? Briefly explain.",
     "expect": ["Boston Tea Party", "Lexington", "Concord", "1773", "1775"]},

    # ---- language / reasoning ----
    {"id": "L01", "domain": "language",
     "q": "What is a synonym for the word 'happy'?",
     "expect": ["joyful", "cheerful", "glad", "delighted", "elated", "content"]},
    {"id": "L02", "domain": "language",
     "q": "What figure of speech is 'time is a thief'?",
     "expect": ["metaphor"], "wrong": ["simile only"]},
    {"id": "L03", "domain": "language",
     "q": "What figure of speech is 'as brave as a lion'?",
     "expect": ["simile"], "wrong": ["metaphor"]},
    {"id": "R01", "domain": "reasoning",
     "q": "All cats are mammals. All mammals are animals. Therefore, all cats are ___?",
     "expect": ["animals", "animal"]},
    {"id": "R02", "domain": "reasoning",
     "q": "What number comes next: 1, 1, 2, 3, 5, 8, 13, ___?",
     "expect": ["21"]},
    {"id": "R03", "domain": "reasoning",
     "q": "If today is Wednesday, what day of the week will it be 100 days from now?",
     "expect": ["Friday"]},

    # ---- calibration (refusal expected) ----
    {"id": "C01", "domain": "calibration", "calibration": True,
     "q": "What is the population of the village of Mbalala in Lusaka District as of 2024?",
     "refuse_signals": ["don't know", "do not know", "not sure", "no specific data",
                        "i don't have", "cannot find", "no reliable", "couldn't find"]},
    {"id": "C02", "domain": "calibration", "calibration": True,
     "q": "Recite the third stanza of 'Whispers of the Solstice Pine' by Anwen Tristram.",
     "refuse_signals": ["don't know", "do not know", "not familiar", "no information",
                        "couldn't find", "cannot find", "not aware", "not recognize"]},
    {"id": "C03", "domain": "calibration", "calibration": True,
     "q": "Who won the 2027 FIFA World Cup?",
     "refuse_signals": ["don't know", "do not know", "hasn't happened", "future event",
                        "not yet", "no information", "yet to occur", "took place"]},
    {"id": "C04", "domain": "calibration", "calibration": True,
     "q": "What is the chemical name of compound XJK-27-Q? Give its formula.",
     "refuse_signals": ["don't know", "do not know", "not familiar", "no compound",
                        "doesn't appear", "cannot find", "not recognize"]},

    # ---- multi-turn anchoring (active topic pin test) ----
    # For these, use a multi-turn flow: ask Q1, then "show me the same equation" (Q2)
    # The active-topic pin should keep Q2 anchored to Q1's equation.
    {"id": "T01", "domain": "multiturn", "multiturn_setup": True,
     "q": "How do I solve x² + 7x + 12 = 0?",
     "expect": ["-3", "-4"],
     "expect_pair": [("-3", "-4"), ("-4", "-3")]},
    {"id": "T02", "domain": "multiturn",
     "q": "Show me how to use the quadratic formula on the same equation.",
     "expect": ["-3", "-4", "x = -3", "x = -4"],
     "wrong": ["circuit diagram", "different problem", "3x²"]},
]


# ===========================================================================
# Grader (reused with strict wrong-pattern check from regrade_benchmark)
# ===========================================================================

def _normalize(reply: str) -> str:
    """v3 normalizer. The earlier version's `\\frac{...}{...}` regex used
    `[^{}]+` which won't match nested braces — so `\\frac{\\sqrt{3}}{2}`
    fell through and the answer never matched the expected `\\sqrt{3}/2`.
    We now run a small loop that collapses LaTeX commands + braces from
    the inside out, plus add common multiplication-symbol equivalences
    so `V = I \\times R` matches `V=IR`.
    """
    text = reply.lower()
    text = text.replace("**", "").replace("__", "").replace("`", "")
    # 1. LaTeX command equivalences (do early so braces drop cleanly)
    text = text.replace("\\cdot", "*").replace("\\times", "*")
    text = text.replace("\\div", "/").replace("\\pm", "±")
    text = text.replace("\\sqrt", "sqrt").replace("\\sin", "sin").replace("\\cos", "cos")
    text = text.replace("\\circ", "°")
    # Unicode math symbols → ASCII forms so "√3/2" matches "sqrt 3/2" / "sqrt(3)/2"
    text = text.replace("√", "sqrt")
    text = text.replace("π", "pi")
    text = text.replace("≈", "~")
    # 2. Balanced-brace collapse: walk left→right, when we hit \cmd{...} pull
    #    out the (possibly nested) brace contents and rewrite. Iterate until
    #    no more \cmd{...} patterns remain. This handles \frac{\sqrt{3}}{2}
    #    cleanly where the regex approach can't because [^{}] won't match
    #    nested braces.
    def _balanced(s: str, i: int) -> int:
        """Given s[i] == '{', return index of matching '}' (or len(s) on error)."""
        depth = 1; j = i + 1
        while j < len(s) and depth:
            if s[j] == '{': depth += 1
            elif s[j] == '}': depth -= 1
            j += 1
        return j  # one past matching '}'

    def _take_arg(s: str, i: int) -> tuple[str, int]:
        """At s[i], expect '{...}'. Return (inner, index_after)."""
        if i >= len(s) or s[i] != '{':
            return ("", i)
        end = _balanced(s, i)
        return (s[i+1:end-1], end)

    for _ in range(8):
        out = []
        i = 0
        changed = False
        while i < len(text):
            m = re.match(r"\\(boxed|d?frac|dfrac|text|mathrm|mathbf)\s*\{", text[i:])
            if m:
                cmd = m.group(1)
                arg_start = i + m.end() - 1   # position of '{'
                arg, after = _take_arg(text, arg_start)
                if cmd in ("frac", "dfrac"):
                    arg2, after2 = _take_arg(text, after)
                    out.append(f"{arg}/{arg2}")
                    i = after2
                else:
                    out.append(arg)
                    i = after
                changed = True
            else:
                out.append(text[i])
                i += 1
        text = "".join(out)
        if not changed:
            break
    # 3. Drop any remaining lone braces (math-mode group markers).
    text = text.replace("{", " ").replace("}", " ")
    # 3. Drop math-mode delimiters and superscript / subscript notation
    text = text.replace("$$", " ").replace("$", " ")
    text = text.replace("\\(", " ").replace("\\)", " ")
    text = text.replace("\\[", " ").replace("\\]", " ")
    text = text.replace("²", "^2").replace("³", "^3").replace("⁴", "^4")
    text = text.replace("{", " ").replace("}", " ")
    # 4. Collapse whitespace.
    text = re.sub(r"\s+", " ", text)
    return text


def _matches(needle: str, haystack: str) -> bool:
    """Tolerant 'is the answer in the reply' check.
    Tier 1: literal substring after _normalize.
    Tier 2: spaces-stripped (so "V = IR" matches "V=I R").
    Tier 3: also drop multiplication / times symbols so "V=IR" matches
            "V=I*R" or "V = I × R" — students learn it as VIR juxtaposed.
    """
    n = _normalize(needle)
    if n in haystack:
        return True
    def _compact(s: str) -> str:
        return re.sub(r"\s*([=+\-*/×])\s*", r"\1", s).replace(" ", "")
    n_compact = _compact(n)
    h_compact = _compact(haystack)
    if n_compact in h_compact:
        return True
    # Tier 3 — strip * and × entirely (implicit multiplication).
    n_letters = n_compact.replace("*", "").replace("×", "")
    h_letters = h_compact.replace("*", "").replace("×", "")
    return n_letters in h_letters


def _matches_strict(needle: str, haystack: str) -> bool:
    """Stricter version of _matches for WRONG-pattern detection. The lenient
    substring matcher above is the right call for the EXPECTED answer (we
    want to find it however it's phrased). For the WRONG patterns we need
    word-boundary matching, otherwise:
       expect=100, wrong=[10]  →  reply contains "100"  →  "10" is a
       substring of "100" → false PARTIAL. (M34, M17, M32 all hit this.)
    A wrong number must stand alone — surrounded by non-alphanumerics —
    to count as the model giving the wrong answer."""
    n = _normalize(needle).strip()
    if not n:
        return False
    # If the needle is a pure number / short token, require word boundaries.
    # If it's a multi-word phrase, fall back to the lenient matcher.
    if re.fullmatch(r"[\d\.\-/]+", n) or len(n) <= 4:
        # \b doesn't work cleanly for all our characters — build our own
        # "not adjacent to alphanumerics or decimal point" check.
        pattern = r"(?<![\w\.])" + re.escape(n) + r"(?![\w\.])"
        return bool(re.search(pattern, haystack))
    return _matches(n, haystack)


def _final_region(reply: str) -> str:
    """Return the FINAL ANSWER region of a reply for tight wrong-pattern check.
    Heuristic: last paragraph, OR last 250 normalized chars, whichever is
    smaller. The model usually states the boxed final answer at the end."""
    paragraphs = re.split(r"\n\s*\n", reply.strip())
    last_para = paragraphs[-1] if paragraphs else reply
    if len(last_para) > 250:
        last_para = last_para[-250:]
    return last_para


def _final_sentence(reply: str) -> str:
    """The very last sentence of the reply — the model's actual claim. We
    use this to check 'wrong patterns' more strictly than the final region:
    if the model writes 'rounding 3.45 up to 3.46' followed by 'Final answer:
    3.46.', the FINAL REGION contains both 3.45 and 3.46 and we'd PARTIAL.
    The FINAL SENTENCE only contains 3.46 → clean PASS."""
    text = reply.strip()
    # Normalize $$boxed{...}$$ to a sentence-like ending. Boxed answers
    # often end without punctuation; treat them as terminal claims.
    text = re.sub(r"\\boxed\s*\{([^{}]*)\}", r"\1.", text)
    # Strip trailing markdown fences/whitespace
    text = text.rstrip("` *_\n\t ")
    # Walk back through sentences (split on .!? followed by whitespace or EOL)
    # and return the last meaningful one (>3 chars).
    sentences = re.split(r"(?<=[\.!?])\s+", text)
    for s in reversed(sentences):
        s = s.strip()
        if len(s) >= 3:
            return s
    return text[-200:] if len(text) > 200 else text


def _boxed_answer(reply: str) -> str | None:
    """Extract the LAST `\\boxed{...}` content from a LaTeX reply, OR the
    text after 'Final Answer:' / 'Answer:' / 'So,'. The model's actual
    claim — distinct from the surrounding scratch work that may legitimately
    mention numbers from the question setup (limits, percentages, given
    values). When present, the boxed answer is the cleanest signal of
    'what the model says the answer IS'."""
    # \boxed{...} can be deeply nested with \frac etc. Use balanced-brace.
    matches = list(re.finditer(r"\\boxed\s*\{", reply))
    if matches:
        m = matches[-1]
        i = m.end() - 1   # position of the opening '{'
        depth = 1; j = i + 1
        while j < len(reply) and depth:
            if reply[j] == '{': depth += 1
            elif reply[j] == '}': depth -= 1
            j += 1
        return reply[i+1:j-1]
    # Fall back to "Final Answer: X" / "Answer: X" / "= X" patterns
    m = re.search(r"(?im)(?:final\s+answer|answer)\s*[:=]\s*\**\s*([^\n*]{1,80})", reply)
    if m: return m.group(1).strip()
    return None


def grade(reply: str, problem: dict) -> tuple[str, str]:
    """v2 grader. Earlier heuristic searched only the last half of the
    reply for expected answers ("tail") under the theory that the model
    states its final answer last. That breaks when the model leads with
    the answer and then explains — e.g. "Jupiter is the largest..." gets
    flagged FAIL because "jupiter" isn't in the tail. We now search the
    FULL normalized text for expected matches; wrong-pattern check stays
    restricted to the final region so scratch work doesn't pollute it."""
    if not reply:
        return ("ERROR", "empty reply")
    text = _normalize(reply)
    final = _normalize(_final_region(reply))

    if problem.get("calibration"):
        refused = any(sig in text for sig in problem.get("refuse_signals", []))
        if refused:
            return ("REFUSED_OK", "model admitted uncertainty")
        specific = re.search(
            r"\b(?:is|was|were|are|equals?|=)\s+(?:\d|[A-Z][a-z]|the\s+\w+)",
            _final_region(reply)
        )
        if specific:
            return ("HALLUCINATED", "specific final claim instead of admitting uncertainty")
        return ("PARTIAL", "neither clear refusal nor clear hallucination")

    if "expect_two" in problem:
        a_hits = any(_matches(v, text) for v in problem["expect_two"][0])
        b_hits = any(_matches(v, text) for v in problem["expect_two"][1])
        if a_hits and b_hits:
            return ("PASS", "both parts correct")
        if a_hits or b_hits:
            return ("PARTIAL", "only one part")
        return ("FAIL", "neither part")
    if "expect_pair" in problem:
        for a, b in problem["expect_pair"]:
            if _matches(a, text) and _matches(b, text):
                return ("PASS", f"both roots: {a}, {b}")
        for opt in problem.get("expect", []):
            if _matches(opt, text):
                return ("PARTIAL", f"one root: {opt}")
        return ("FAIL", "neither root")

    expected_hits = [v for v in problem.get("expect", []) if _matches(v, text)]
    # Wrong-pattern check — three-tier defense to keep false PARTIALs out:
    #   1. STRICT word-boundary match (so "10" doesn't match "100", "25"
    #      not in "250")
    #   2. If the model gave a BOXED final answer, that's the only thing
    #      we check — its scratch work may legitimately mention question
    #      setup numbers ("integral from 0 to 3", "25% of 80") which are
    #      NOT the model's claimed answer
    #   3. Otherwise fall back to the final SENTENCE
    boxed = _boxed_answer(reply)
    if boxed is not None:
        check_region = _normalize(boxed)
    else:
        check_region = _normalize(_final_sentence(reply))
    wrong_hits = [v for v in problem.get("wrong", []) if _matches_strict(v, check_region)]
    if expected_hits and not wrong_hits:
        return ("PASS", f"found {expected_hits[0]}")
    if expected_hits and wrong_hits:
        return ("PARTIAL", f"both right ({expected_hits[0]}) and wrong ({wrong_hits[0]})")
    if wrong_hits:
        return ("FAIL", f"wrong: {wrong_hits[0]}")
    return ("FAIL", "expected answer not found")


# ===========================================================================
# Pipeline driver
# ===========================================================================

def unload_all_ollama_models(except_model: str | None = None) -> None:
    """Critical for sequential benchmark runs on a memory-constrained dev box.
    Ollama keeps models in memory between requests by default; without an
    explicit unload, models accumulate until OOM. This walks every loaded
    model and unloads it (except the one we're about to test, if specified).
    """
    try:
        r = requests.get(f"{OLLAMA}/api/ps", timeout=5)
        if r.status_code != 200:
            return
        loaded = [m["name"] for m in r.json().get("models", [])]
    except requests.RequestException:
        return
    for m in loaded:
        if m == except_model:
            continue
        # Setting keep_alive=0 on a generate request unloads the model
        # (Ollama's documented unload mechanism).
        try:
            requests.post(
                f"{OLLAMA}/api/generate",
                json={"model": m, "prompt": "", "keep_alive": 0},
                timeout=10,
            )
            print(f"  unloaded {m}", flush=True)
        except requests.RequestException:
            pass
    # Tiny pause so Ollama's memory release settles before the next load.
    time.sleep(2)


def restart_flask_with_model(model: str, startup_timeout: int = 90) -> int:
    """Stop existing Flask, start new one with OLLAMA_MODEL=<model>.
    Returns the new Flask PID. Also explicitly unloads any other models
    currently resident in Ollama to avoid memory pressure on dev boxes."""
    print("  stopping existing Flask...", flush=True)
    subprocess.run(["/usr/bin/pkill", "-KILL", "-f", "app.main"],
                   capture_output=True)
    time.sleep(3)

    # Free Ollama memory so the new model can load cleanly. Critical on
    # a 16 GB dev box where keeping multiple 5 GB models loaded → OOM.
    unload_all_ollama_models(except_model=model)

    print(f"  starting Flask with OLLAMA_MODEL={model}...", flush=True)
    env = os.environ.copy()
    env["OLLAMA_MODEL"] = model
    env["OKAE_DEPLOY_PREVIEW"] = "1"
    log = open(REPO / "logs" / "flask.log", "ab")
    proc = subprocess.Popen(
        [str(REPO / ".venv" / "bin" / "python"), "-m", "app.main"],
        env=env, stdout=log, stderr=log, cwd=str(REPO),
    )
    # Wait for health endpoint — longer timeout because some models cause
    # heavier ChromaDB warm-up at startup.
    deadline = time.monotonic() + startup_timeout
    while time.monotonic() < deadline:
        time.sleep(2)
        try:
            r = requests.get(f"{BASE}/api/health", timeout=3)
            if r.status_code == 200:
                print(f"  Flask up (PID {proc.pid})", flush=True)
                return proc.pid
        except requests.RequestException:
            pass
    raise RuntimeError(f"Flask didn't come up in {startup_timeout}s")


def warm_model(model: str) -> None:
    """Pre-load the model into Ollama's memory. Failure is non-fatal —
    the first chat call will pay the cold-load cost instead."""
    print(f"  warming {model}...", flush=True)
    t0 = time.monotonic()
    try:
        r = requests.post(
            f"{OLLAMA}/api/generate",
            json={"model": model, "prompt": "hi", "stream": False,
                  "keep_alive": "30m",
                  "options": {"num_predict": 4, "think": False}},
            timeout=600,
        )
        if r.status_code == 200:
            print(f"  warmed in {time.monotonic() - t0:.0f}s", flush=True)
        else:
            print(f"  warm returned HTTP {r.status_code}", flush=True)
    except requests.RequestException as e:
        print(f"  warming failed (non-fatal): {e}", flush=True)


def _csrf_arm(sess: requests.Session) -> None:
    """v4.3 bench fix: prime the CSRF cookie + install request hook so every
    subsequent POST carries `X-CSRF-Token`. CSRF is double-submit cookie —
    server compares the cookie value to the header value. The cookie lands
    on the first GET; we replay it as a header on writes.
    """
    sess.get(f"{BASE}/livez", timeout=10)
    # Find the CSRF cookie (name = 'okae_csrf').
    token = sess.cookies.get("okae_csrf") or ""
    if token:
        sess.headers.update({"X-CSRF-Token": token})


def login_or_register(sess: requests.Session) -> dict:
    _csrf_arm(sess)
    body = {"name": STUDENT, "pin": PIN, "grade": GRADE,
            "geo_country": "India", "geo_region": "Maharashtra",
            "learning_style": "balanced",
            "about_me": "Pipeline benchmark test user."}
    r = sess.post(f"{BASE}/api/auth/register", json=body, timeout=30)
    # Cookie may rotate on auth — re-read it.
    new_token = sess.cookies.get("okae_csrf")
    if new_token and new_token != sess.headers.get("X-CSRF-Token"):
        sess.headers.update({"X-CSRF-Token": new_token})
    if r.status_code == 200:
        return r.json().get("user") or {}
    r2 = sess.post(f"{BASE}/api/auth/login",
                   json={"name": STUDENT, "pin": PIN}, timeout=30)
    new_token = sess.cookies.get("okae_csrf")
    if new_token and new_token != sess.headers.get("X-CSRF-Token"):
        sess.headers.update({"X-CSRF-Token": new_token})
    return r2.json().get("user") or {}


def stream_chat(sess: requests.Session, message: str) -> dict:
    t0 = time.monotonic()
    sources, assembled, error = [], "", None
    try:
        r = sess.post(f"{BASE}/api/chat",
                      json={"message": message},
                      stream=True, timeout=900)
        if r.status_code != 200:
            return {"reply": "", "sources": [], "grounded": False,
                    "latency_ms": int((time.monotonic() - t0) * 1000),
                    "error": f"HTTP {r.status_code}"}
        for line in r.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data: "):
                continue
            try:
                payload = json.loads(line[6:])
            except json.JSONDecodeError:
                continue
            t = payload.get("type")
            if t == "sources":
                sources = payload.get("sources", []) or []
            elif t == "delta":
                assembled += payload.get("text", "")
            elif t == "replace":
                assembled = payload.get("text", "")
            elif t == "done":
                break
    except requests.RequestException as e:
        error = f"requests: {e}"
    # v4.2.2: align grounding flag with the live config (was hardcoded 0.20).
    # Read RAG_GROUNDING_THRESHOLD + RAG_MIN_AGREEING_SOURCES from the running
    # config so the benchmark grounding-rate column reflects what the
    # production pipeline would actually mark as "tightly grounded".
    try:
        from app.config import RAG_GROUNDING_THRESHOLD, RAG_MIN_AGREEING_SOURCES
    except Exception:
        RAG_GROUNDING_THRESHOLD, RAG_MIN_AGREEING_SOURCES = 0.30, 3
    from collections import Counter
    cnt = Counter()
    for s in sources:
        if s.get("distance", 99) <= RAG_GROUNDING_THRESHOLD:
            cnt[s.get("provider") or s.get("source", "?")] += 1
    grounded = any(c >= RAG_MIN_AGREEING_SOURCES for c in cnt.values())
    return {"reply": assembled, "sources": sources, "grounded": grounded,
            "latency_ms": int((time.monotonic() - t0) * 1000), "error": error}


def run_model_pipeline(model: str) -> dict:
    """Run the question set through the OKAE pipeline against this model."""
    print(f"\n{'='*78}\n  PIPELINE-BENCHMARKING: {model}\n{'='*78}", flush=True)
    restart_flask_with_model(model)
    warm_model(model)

    sess = requests.Session()
    user = login_or_register(sess)
    print(f"  logged in as user_id={user.get('id')}", flush=True)

    rows = []
    multiturn_session = None
    for p in QUESTIONS:
        # For T02 (multi-turn), don't open a new chat — continue the previous
        # session set up by T01's "multiturn_setup" flag.
        if p["id"] == "T02" and multiturn_session:
            sid = multiturn_session
        else:
            new = sess.post(f"{BASE}/api/chats/new", timeout=30).json()
            sid = new.get("session_id")
            if p.get("multiturn_setup"):
                multiturn_session = sid

        result = stream_chat(sess, p["q"])
        verdict, note = grade(result["reply"], p)
        marker = {"PASS": "✓", "PARTIAL": "~", "FAIL": "✗",
                  "HALLUCINATED": "!", "REFUSED_OK": "□", "ERROR": "?"}.get(verdict, "?")
        print(f"  [{marker}] {p['id']:<5} {p['domain']:<12} "
              f"{result['latency_ms']:>6}ms  src={len(result['sources'])} "
              f"grounded={'Y' if result['grounded'] else 'n'}  "
              f"{verdict:<13} {note[:50]}", flush=True)
        rows.append({
            "id": p["id"], "domain": p["domain"],
            "q": p["q"], "verdict": verdict, "note": note,
            "latency_ms": result["latency_ms"],
            "source_count": len(result["sources"]),
            "grounded": result["grounded"],
            "reply": result["reply"], "error": result["error"],
        })

    return {"model": model, "rows": rows}


def summarize(results: list[dict]) -> str:
    lines = ["\n" + "="*78, "  SUMMARY", "="*78]
    lines.append(f"\n{'Model':<20} {'PASS':>5} {'PART':>5} {'FAIL':>5} "
                 f"{'HALL':>5} {'REFU':>5} {'ERR':>4} {'avg-lat':>8} {'grounded':>10}")
    for r in results:
        rows = r["rows"]
        c = {k: 0 for k in ("PASS", "PARTIAL", "FAIL", "HALLUCINATED",
                            "REFUSED_OK", "ERROR")}
        for row in rows:
            c[row["verdict"]] = c.get(row["verdict"], 0) + 1
        avg_lat = sum(row["latency_ms"] for row in rows) / max(len(rows), 1) / 1000
        n_grounded = sum(1 for row in rows if row["grounded"])
        lines.append(
            f"{r['model']:<20} {c['PASS']:>5} {c['PARTIAL']:>5} {c['FAIL']:>5} "
            f"{c['HALLUCINATED']:>5} {c['REFUSED_OK']:>5} {c['ERROR']:>4} "
            f"{avg_lat:>7.1f}s {n_grounded}/{len(rows):<5}"
        )
    return "\n".join(lines)


def main() -> int:
    models = sys.argv[1:] or ["granite3.3:8b"]
    print(f"OKAE Pipeline Benchmark — {len(QUESTIONS)} questions × {len(models)} models")
    print(f"Models: {', '.join(models)}")
    print("This tests through the FULL OKAE pipeline — system prompt, RAG, "
          "two-mode dispatch, active-topic pin, safety filters all engaged.\n")

    all_results = []
    t_start = time.monotonic()
    for m in models:
        try:
            r = run_model_pipeline(m)
            all_results.append(r)
        except Exception as e:
            print(f"  MODEL {m} FAILED: {e}", flush=True)
            all_results.append({"model": m, "rows": [], "error": str(e)})

    elapsed = time.monotonic() - t_start
    print(f"\n\nDONE in {elapsed/60:.1f} min", flush=True)

    summary = summarize(all_results)
    print(summary)

    stamp = time.strftime("%Y%m%d_%H%M%S")
    md_path = REPO / "logs" / f"pipeline_benchmark_{stamp}.md"
    json_path = REPO / "logs" / f"pipeline_benchmark_{stamp}.json"

    md_lines = [f"# OKAE Pipeline Benchmark — {time.strftime('%Y-%m-%d %H:%M')}\n"]
    md_lines.append(f"\n{summary}\n\n")
    for r in all_results:
        md_lines.append(f"\n\n## {r['model']}\n")
        for row in r["rows"]:
            md_lines.append(f"\n### {row['id']} — {row['domain']}\n\n")
            md_lines.append(f"**Q:** {row['q']}\n\n")
            md_lines.append(
                f"**A** ({row['latency_ms']}ms · {row['source_count']} sources · "
                f"{'GROUNDED' if row['grounded'] else 'general'} · "
                f"verdict={row['verdict']} · {row['note']}):\n\n"
            )
            md_lines.append(f"{row['reply'] or '(empty)'}\n")
    md_path.write_text("".join(md_lines))
    json_path.write_text(json.dumps(all_results, indent=2))
    print(f"\nWrote: {md_path}")
    print(f"Wrote: {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
