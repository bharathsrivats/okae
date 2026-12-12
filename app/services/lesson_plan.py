"""Today's Path — start-of-session personalized lesson plan.

When a student logs in, we compose a 3-step ~20-minute path drawn from:
  1. Last session bridge ("Yesterday we got stuck on X")
  2. Spaced-rep due concepts ("Two prerequisites overdue: GCD, distributive")
  3. Teacher's weekly objective ("Chapter 5: Algebra II by Friday")

The 8B reads all three signals + student profile and proposes a path that's
specific enough to feel personal but loose enough that the student can pick
or skip. Output is a small JSON the chat UI renders as a dismissible card.

This is a v4 feature — wasn't possible on the 2B model because the prompt
needed to hold all three signals + student profile + insights + mastery
simultaneously. The 8B's 14K stable context handles it cleanly.
"""
from __future__ import annotations

import re

from app.services import bridge as bridge_svc
from app.services import insights as insights_svc
from app.services import quiz as quiz_svc
from app.services import teacher_notes
from app.services.llm import chat as llm_chat
from app.services.llm_json import loads_lenient

_SYSTEM = """\
You compose a brief personalized lesson plan for a K-12 student starting a
new tutoring session. Output ONLY a JSON object with this exact shape:

{
  "headline": "<one short friendly sentence introducing the path>",
  "steps": [
    {"title": "<3-6 word step title>", "minutes": <int>, "why": "<one sentence justifying it>"},
    {"title": "...", "minutes": ..., "why": "..."},
    {"title": "...", "minutes": ..., "why": "..."}
  ]
}

Rules:
- 2 to 4 steps total, totaling ~15-25 minutes
- Each "why" must reference a SPECIFIC signal from the input (yesterday's
  session, an overdue concept, the teacher's weekly objective). NEVER
  invent a signal that wasn't in the input.
- If the student has no prior history (cold start), suggest a gentle
  warm-up tied to their grade and the teacher's weekly objective only.
- If you can't compose a path (no signals at all), output:
  {"headline": "", "steps": []}
- Output ONLY the JSON. No preamble, no markdown fences, no explanation.
"""


def compose_path(user: dict) -> dict | None:
    """Compose Today's Path for the given user. Returns the JSON payload
    the UI renders, or None if there's nothing meaningful to suggest."""
    user_id = user.get("id")
    if not user_id:
        return None

    # Gather signals (all cheap, no LLM calls except the final compose step)
    bridge_text = bridge_svc.last_session_bridge(user_id) if hasattr(bridge_svc, "last_session_bridge") else None
    # bridge_svc doesn't expose last_session_bridge; use history's instead
    if not bridge_text:
        from app.services import history
        bridge_text = history.last_session_bridge(user_id)
    insight_text = insights_svc.latest_insight(user_id)
    notes = teacher_notes.get_notes(user_id) or {}
    objective = notes.get("weekly_objective")
    teacher_note = notes.get("note_text")
    due_concepts = quiz_svc.due_reviews(user_id, limit=3)

    # Cold-start: no signals at all → return None so UI shows nothing.
    has_signal = (bridge_text or insight_text or objective or due_concepts)
    if not has_signal:
        return None

    # Build the input payload for the LLM
    parts = [
        f"STUDENT: {user.get('name', 'Student')}, "
        f"{user.get('grade', '?')}, "
        f"{user.get('geo_country', '')}, "
        f"prefers {user.get('learning_style', 'balanced')} style.",
    ]
    if bridge_text:
        parts.append(f"\nLAST SESSION BRIDGE:\n{bridge_text.strip()}")
    if insight_text:
        parts.append(f"\nLEARNING INSIGHTS:\n{insight_text.strip()}")
    if objective:
        parts.append(f"\nTEACHER'S WEEKLY OBJECTIVE:\n{objective.strip()}")
    if teacher_note:
        parts.append(f"\nTEACHER NOTE:\n{teacher_note.strip()}")
    if due_concepts:
        labels = ", ".join(c.get("concept", "") for c in due_concepts if c.get("concept"))
        if labels:
            parts.append(f"\nCONCEPTS DUE FOR REVIEW: {labels}")

    user_msg = "".join(parts) + "\n\nCompose Today's Path now (JSON only)."
    # The path is the first thing a non-English student reads after signing in: write it in
    # their language (keys stay English so the JSON still parses).
    try:
        from app.services.prompt import LANG_CODE_TO_NAME as _LANG_CODE_TO_NAME
        _lc = str(user.get("language") or "").strip().lower()
        _lname = _LANG_CODE_TO_NAME.get(_lc, user.get("language") or "")
        if _lc and _lc not in ("en", "eng", "english") and _lname:
            user_msg += (f" Write the headline, every title and every why in {_lname}, "
                         f"not English. Keep the JSON keys in English.")
    except Exception:  # noqa: BLE001
        pass

    try:
        raw = llm_chat([
            {"role": "system", "content": _SYSTEM},
            {"role": "user",   "content": user_msg},
        ], num_predict=260)  # audit P0: was inheriting the chat knob (120) — 2-4 step JSON path
    except Exception:
        return None

    # Extract the JSON object — model sometimes wraps in markdown fences
    # despite the instruction. Be lenient.
    #
    # Audit fix — parsed through loads_lenient: a lesson-plan "why" line
    # containing math notation (\times, \frac) hit the same silent-
    # corruption bug as the quiz and exam graders (\f/\t/\n are each both
    # a legal JSON escape and a common LaTeX command start). See
    # app/services/llm_json.py.
    raw = (raw or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.M)
    payload = loads_lenient(raw)
    if payload is None:
        # Last-resort: find the first { ... } block in the text
        m = re.search(r"\{.*\}", raw, re.S)
        if not m:
            return None
        payload = loads_lenient(m.group(0))
        if payload is None:
            return None

    # Sanity: must have at least 1 step with non-empty title.
    # v4.2.5 round-15 audit R15#6 MED — `int()` raises ValueError on
    # `{"minutes": "five"}` or `{"minutes": "5 mins"}` from a creative
    # LLM. Without this guard the welcome-card rendering 500s on every
    # login until the next time the LLM happens to emit clean JSON.
    # Coerce safely; clamp to 1-60.
    def _safe_minutes(v):
        try:
            n = int(v)
        except (TypeError, ValueError):
            return 5
        # v4.2.5 round-16 audit R16#6 LOW — `_safe_minutes("0")` returned
        # `max(1, min(60, 0)) = 1`, rendering "1 min step" — worse UX
        # than the 5-min default the surrounding `or 5` was supposed
        # to enforce. Treat <=0 the same as missing.
        if n <= 0:
            return 5
        return min(60, n)

    steps = payload.get("steps") or []
    steps = [
        {"title": (s.get("title") or "").strip()[:60],
         "minutes": _safe_minutes(s.get("minutes") or 5),
         "why": (s.get("why") or "").strip()[:200]}
        for s in steps if (s.get("title") or "").strip()
    ]
    if not steps:
        return None
    return {
        "headline": (payload.get("headline") or "").strip()[:200],
        "steps": steps[:4],
    }
