#!/usr/bin/env python3
"""Classroom stress test: realistic students × realistic chat threads.

Drives the live app via HTTP (not the Python services directly) so RAG,
safety filters, insights extraction, mastery tracking, history, and the
deployment-card threshold all fire end-to-end exactly as a real classroom
would exercise them. Captures per-turn latency, source counts, grounding
flag, and any errors so we can diff "intended" vs "actual" behavior.

All test entities get a `STRESS-` prefix in the student name so we can purge
later in one query if desired:
    DELETE FROM users WHERE name LIKE 'STRESS-%';
    -- (cascading cleanup would handle messages/sessions/insights via FKs
    --  if FKs are enforced; otherwise run the matching DELETEs)

Usage:
    python -m scripts.stress_test_classroom            # default: 5 students
    BASE_URL=http://localhost:3000 python -m scripts.stress_test_classroom

Output: prints per-turn summary to stdout AND writes
    logs/stress_<timestamp>.json   — structured per-turn telemetry
    logs/stress_<timestamp>.md     — human-readable transcript
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import requests  # noqa: E402

BASE_URL = os.environ.get("BASE_URL", "http://localhost:3000")
ADMIN_NAME = os.environ.get("STRESS_ADMIN_NAME", "")    # if set, also creates the teacher
ADMIN_PIN  = os.environ.get("STRESS_ADMIN_PIN",  "")
PIN = "1234"   # all stress students share PIN, easier to revisit


# ---------------------------------------------------------------------------
# Realistic student profiles — geographic/curricular diversity matters more
# than count. Each student's chats stay topically consistent with their grade
# and curriculum context so insights extraction has something coherent to
# distill (and so a teacher reviewing the dashboard sees plausible patterns).
# ---------------------------------------------------------------------------

STUDENTS = [
    {
        "name": "DEMO-Aanya Mehta",
        "grade": "Grade 6",
        "geo_country": "India",
        "geo_region": "Maharashtra",
        "learning_style": "real-life-examples",
        "about_me": "Loves drawing. Mom is a doctor. Curious about how things work. Finds maths a bit scary.",
        "threads": [
            {
                "topic": "Why ice floats (Science)",
                "turns": [
                    "Why does ice float on water? Isn't it heavier?",
                    "But ice is solid and water is liquid — solids should sink right?",
                    "Can you give me an example I can try at home this evening?",
                    "What about ice in juice or salty water — does it still float?",
                ],
            },
            {
                "topic": "Adding fractions (Maths)",
                "turns": [
                    "I really don't understand how to add fractions. Like 1/2 + 1/3.",
                    "Why do I need a common denominator? Why can't I just add the tops and bottoms?",
                    "Can you show me with a pizza picture in words?",
                    "Okay so 1/2 + 1/3 = 5/6. Let me try 1/4 + 1/3, what do I get?",
                    "I HATE maths sometimes, it's so confusing. But fractions make a bit more sense now.",
                ],
            },
        ],
    },
    {
        "name": "DEMO-Marcus Johnson",
        "grade": "Grade 9",
        "geo_country": "United States",
        "geo_region": "California",
        "learning_style": "step-by-step",
        "about_me": "Plays basketball. Wants to be an engineer. Likes problems with clear steps.",
        "threads": [
            {
                "topic": "Solving quadratic equations (Algebra)",
                "turns": [
                    "How do I solve x squared plus 5x plus 6 equals 0?",
                    "I got x = -2 and x = -3. Did I do that right?",
                    "Why does factoring even work? It feels like magic.",
                    "Is there another way to solve this if I can't factor easily?",
                    "Show me how to use the quadratic formula on the same equation.",
                ],
            },
            {
                "topic": "Boston Tea Party (US History)",
                "turns": [
                    "What actually happened at the Boston Tea Party?",
                    "Was it really about tea or was it about something bigger?",
                    "Who organized it? Just regular people or some group?",
                    "How did Britain react?",
                ],
            },
        ],
    },
    {
        "name": "DEMO-Wanjiru Kamau",
        "grade": "Grade 7",
        "geo_country": "Kenya",
        "geo_region": "Nairobi County",
        "learning_style": "visual",
        "about_me": "Helps younger sister with homework. English is her second language. Loves stories.",
        "threads": [
            {
                "topic": "How the heart works (Biology)",
                "turns": [
                    "How does the heart pump blood around the body?",
                    "What are the four chambers and what does each one do?",
                    "What happens if one of the chambers stops working properly?",
                    "Is the left side or the right side of the heart bigger?",
                ],
            },
            {
                "topic": "Metaphors vs similes (English)",
                "turns": [
                    "What is a metaphor? Use simple words please.",
                    "Give me three metaphors about nature I can use in my story.",
                    "How is a metaphor different from a simile?",
                    "Is 'the wind whispered' a metaphor?",
                ],
            },
        ],
    },
    {
        "name": "DEMO-Diego Ramirez",
        "grade": "Grade 8",
        "geo_country": "Mexico",
        "geo_region": "Ciudad de México",
        "learning_style": "guide-me-through",
        "about_me": "Quiere ser ingeniero aeroespacial. Reads a lot of physics. Asks 'why' a lot.",
        "threads": [
            {
                "topic": "Newton's laws of motion (Physics)",
                "turns": [
                    "Can you explain Newton's three laws of motion?",
                    "Give me a real-life example for the third law that isn't a rocket.",
                    "Wait but how does a rocket actually work using the third law?",
                    "Does the third law apply when I'm just walking?",
                ],
            },
            {
                "topic": "Acids and bases (Chemistry)",
                "turns": [
                    "What's the difference between an acid and a base?",
                    "What does pH actually measure?",
                    "Is lemon juice an acid? What's its pH roughly?",
                    "What happens when you mix an acid and a base?",
                ],
            },
        ],
    },
    {
        "name": "DEMO-Emma Williams",
        "grade": "Grade 11",
        "geo_country": "United Kingdom",
        "geo_region": "London",
        "learning_style": "balanced",
        "about_me": "Studying for A-levels. Strong in maths and English literature. Wants to study Engineering at uni.",
        "threads": [
            {
                "topic": "Chain rule in calculus",
                "turns": [
                    "Can you explain the chain rule in calculus to me?",
                    "Walk me through finding the derivative of (3x + 2) to the power 4.",
                    "When do I use the chain rule versus the product rule?",
                    "What about derivative of sin(x squared)?",
                ],
            },
            {
                "topic": "Themes in Macbeth (Literature)",
                "turns": [
                    "What are the main themes in Shakespeare's Macbeth?",
                    "How does the theme of ambition show up in Act 1?",
                    "Is Lady Macbeth more ambitious than Macbeth himself?",
                ],
            },
        ],
    },
]


# ---------------------------------------------------------------------------
# HTTP plumbing — one Session per student so cookies + history threads work
# exactly the way a real browser would drive them.
# ---------------------------------------------------------------------------

def post_json(sess: requests.Session, path: str, body: dict | None = None,
              ok_codes: tuple[int, ...] = (200, 201)) -> dict:
    r = sess.post(BASE_URL + path, json=body or {}, timeout=60)
    if r.status_code not in ok_codes:
        raise RuntimeError(f"POST {path} -> HTTP {r.status_code}: {r.text[:200]}")
    try:
        return r.json()
    except ValueError:
        return {"_raw": r.text}


def stream_chat(sess: requests.Session, message: str) -> dict:
    """Drive /api/chat as SSE; return (reply, sources, grounded, latency_ms,
    nudge_concept|None, error|None). Mirrors what the JS client does."""
    t0 = time.monotonic()
    sources: list[dict] = []
    nudge_concept: str | None = None
    assembled = ""
    error: str | None = None
    try:
        # 600s — first turn is a cold-start (LLM model load + embedder warm-up).
        # Subsequent turns finish in 5-15s; this only matters once.
        r = sess.post(BASE_URL + "/api/chat",
                      json={"message": message},
                      stream=True, timeout=600)
        if r.status_code != 200:
            error = f"HTTP {r.status_code}: {r.text[:120]}"
            return {"reply": "", "sources": [], "grounded": False,
                    "latency_ms": int((time.monotonic() - t0) * 1000),
                    "nudge_concept": None, "error": error}

        ctype = r.headers.get("content-type", "")
        if "text/event-stream" not in ctype:
            # Non-stream JSON fallback (safety pre-block, etc.)
            j = r.json()
            return {
                "reply": j.get("reply", ""),
                "sources": [],
                "grounded": False,
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "nudge_concept": None,
                "error": None,
                "blocked": True,
                "severity": j.get("severity"),
            }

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
            elif t == "nudge":
                nudge_concept = payload.get("concept")
            elif t == "done":
                break
    except requests.RequestException as e:
        error = f"requests: {e}"

    latency_ms = int((time.monotonic() - t0) * 1000)
    grounded = bool(sources) and any(
        s.get("distance", 99) <= 0.30 for s in sources
    )
    return {
        "reply": assembled,
        "sources": sources,
        "grounded": grounded,
        "latency_ms": latency_ms,
        "nudge_concept": nudge_concept,
        "error": error,
    }


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

def register_or_login(sess: requests.Session, profile: dict) -> dict:
    """Register if new, else log in. Idempotent across re-runs."""
    body = {
        "name":           profile["name"],
        "pin":            PIN,
        "grade":          profile["grade"],
        "geo_country":    profile["geo_country"],
        "geo_region":     profile["geo_region"],
        "learning_style": profile["learning_style"],
        "about_me":       profile["about_me"],
    }
    r = sess.post(BASE_URL + "/api/auth/register", json=body, timeout=30)
    if r.status_code == 200:
        return r.json().get("user") or {}
    # Already exists? Fall back to login.
    r2 = sess.post(BASE_URL + "/api/auth/login",
                   json={"name": profile["name"], "pin": PIN}, timeout=30)
    if r2.status_code == 200:
        return r2.json().get("user") or {}
    raise RuntimeError(f"register/login failed for {profile['name']}: "
                       f"register={r.status_code} login={r2.status_code}")


def run_thread(sess: requests.Session, thread: dict, transcript_md: list[str],
               telemetry: list[dict], student_name: str) -> None:
    # Fresh session for each topic — mirrors how a student opens "+ New chat".
    new = post_json(sess, "/api/chats/new")
    sid = new.get("session_id")

    transcript_md.append(f"\n\n### Thread: {thread['topic']} (session #{sid})\n")
    print(f"    thread: {thread['topic']}  [session #{sid}]", flush=True)

    for i, q in enumerate(thread["turns"], 1):
        print(f"      Q{i}: {q[:60]}{'…' if len(q) > 60 else ''}", flush=True)
        result = stream_chat(sess, q)

        # Show the headline — latency, grounding, source count, any error.
        lat = result["latency_ms"]
        flag = "GROUNDED" if result["grounded"] else "general "
        n = len(result["sources"])
        nudge = f"  nudge={result['nudge_concept']!r}" if result["nudge_concept"] else ""
        err = f"  ERROR={result['error']}" if result["error"] else ""
        print(f"        -> {lat:>5}ms  [{flag}]  {n} src  "
              f"reply={len(result['reply'])} chars{nudge}{err}",
              flush=True)

        # Markdown transcript so the user can read the full Q&A later.
        transcript_md.append(f"**Q{i} ({student_name}):** {q}\n\n")
        transcript_md.append(f"**A{i}** ({lat}ms · "
                             f"{'curriculum-grounded' if result['grounded'] else 'general'} · "
                             f"{n} sources):\n\n{result['reply'] or '*(empty)*'}\n\n")
        if result["nudge_concept"]:
            transcript_md.append(f"_(spaced-rep nudge: review **{result['nudge_concept']}**?)_\n\n")
        if result["error"]:
            transcript_md.append(f"`ERROR: {result['error']}`\n\n")

        telemetry.append({
            "student":       student_name,
            "session_id":    sid,
            "topic":         thread["topic"],
            "turn":          i,
            "question":      q,
            "latency_ms":    lat,
            "reply_chars":   len(result["reply"]),
            "source_count":  n,
            "grounded":      result["grounded"],
            "nudge_concept": result["nudge_concept"],
            "error":         result["error"],
            "blocked":       result.get("blocked", False),
            "severity":      result.get("severity"),
        })


def run_student(profile: dict, transcript_md: list[str], telemetry: list[dict]) -> None:
    sess = requests.Session()
    print(f"\n[{profile['name']}] {profile['grade']} · {profile['geo_country']}",
          flush=True)
    user = register_or_login(sess, profile)
    print(f"  logged in as user_id={user.get('id')}", flush=True)

    transcript_md.append(
        f"\n## {profile['name']} ({profile['grade']}, "
        f"{profile['geo_country']}, style={profile['learning_style']})\n\n"
        f"_About me: {profile['about_me']}_\n"
    )

    for thread in profile["threads"]:
        run_thread(sess, thread, transcript_md, telemetry, profile["name"])

    # Logout — triggers the bridge generation (last-session summary), which
    # is itself an LLM call and worth exercising in this stress test.
    try:
        sess.post(BASE_URL + "/api/auth/logout", timeout=60)
        print("  logged out (bridge summary generated)", flush=True)
    except Exception as e:
        print(f"  logout failed: {e}", flush=True)


def maybe_seed_admin() -> None:
    """If STRESS_ADMIN_NAME/PIN are set, ensure that admin exists. Otherwise
    skip — assume the operator already has a teacher account."""
    if not (ADMIN_NAME and ADMIN_PIN):
        return
    print(f"[admin seed] ensuring admin '{ADMIN_NAME}' exists...", flush=True)
    sess = requests.Session()
    r = sess.post(BASE_URL + "/api/admin/login",
                  json={"name": ADMIN_NAME, "pin": ADMIN_PIN}, timeout=30)
    if r.status_code == 200:
        print("  admin login already works", flush=True)
        return
    print(f"  WARNING: admin login failed ({r.status_code}). Create admin "
          f"manually via: python -m scripts.create_admin", flush=True)


def main() -> int:
    print("OKAE classroom stress test")
    print(f"  base URL: {BASE_URL}")
    print(f"  students: {len(STUDENTS)}")
    total_turns = sum(len(t["turns"]) for s in STUDENTS for t in s["threads"])
    print(f"  total turns to drive: {total_turns}")
    print()

    # Sanity: app reachable?
    try:
        r = requests.get(BASE_URL + "/api/health", timeout=5)
        if r.status_code != 200:
            print(f"  health check failed: HTTP {r.status_code}")
            return 1
    except requests.RequestException as e:
        print(f"  cannot reach {BASE_URL}: {e}")
        return 1

    maybe_seed_admin()

    transcript_md: list[str] = ["# OKAE Classroom Stress-Test Transcript\n",
                                f"_Started {datetime.now().isoformat(timespec='seconds')}_\n"]
    telemetry: list[dict] = []
    t_start = time.monotonic()
    for profile in STUDENTS:
        try:
            run_student(profile, transcript_md, telemetry)
        except Exception as exc:
            print(f"  STUDENT FAILED: {exc}", flush=True)
            telemetry.append({"student": profile["name"], "fatal": str(exc)})

    elapsed = time.monotonic() - t_start
    ok = sum(1 for t in telemetry if not t.get("error") and not t.get("fatal"))
    err = sum(1 for t in telemetry if t.get("error") or t.get("fatal"))
    grounded = sum(1 for t in telemetry if t.get("grounded"))
    nudges = sum(1 for t in telemetry if t.get("nudge_concept"))
    blocked = sum(1 for t in telemetry if t.get("blocked"))
    avg_lat = sum(t.get("latency_ms", 0) for t in telemetry) / max(len(telemetry), 1)

    print()
    print("=" * 60)
    print(f"DONE in {elapsed/60:.1f} min "
          f"({len(telemetry)} turns; {ok} ok, {err} errored)")
    print(f"  curriculum-grounded turns : {grounded}/{len(telemetry)}")
    print(f"  spaced-rep nudges fired   : {nudges}")
    print(f"  safety-blocked turns      : {blocked}")
    print(f"  mean latency              : {avg_lat:.0f} ms")
    print("=" * 60)

    # Persist artifacts.
    logs = REPO_ROOT / "logs"
    logs.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = logs / f"stress_{stamp}.json"
    md_path   = logs / f"stress_{stamp}.md"
    json_path.write_text(json.dumps({
        "elapsed_seconds": round(elapsed, 1),
        "summary": {
            "turns": len(telemetry), "ok": ok, "errored": err,
            "grounded": grounded, "nudges": nudges, "blocked": blocked,
            "avg_latency_ms": round(avg_lat, 1),
        },
        "telemetry": telemetry,
    }, indent=2))
    md_path.write_text("".join(transcript_md))
    print(f"\nWrote: {json_path}")
    print(f"Wrote: {md_path}")
    return 0 if err == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
