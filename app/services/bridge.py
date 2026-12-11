"""Tutor intelligence #13: last-session bridge.

When a session closes (logout or admin force-close), summarize the conversation
into 1-2 sentences so the next session can pick up where the last one left off.
Uses the same Ollama LLM. Failures never block logout.
"""
from __future__ import annotations

from app.models.database import get_db
from app.services.llm import chat as llm_chat

BRIDGE_PROMPT = """\
Summarize this tutoring session in 1-2 short sentences. Mention what topic
was covered and any specific thing the student practiced or struggled with.
Write in third person, plain text, under 200 characters total. No preamble,
no quotes, no bullets — just the summary.
"""


def _session_dialog(session_id: int, limit: int = 30) -> str:
    # v4.2.5 round-7 audit Holistic#8 MED — last-N, not first-N. Pre-fix
    # `ORDER BY id ASC LIMIT 30` returned the FIRST 30 messages of a
    # session, so any session longer than ~15 turns had its bridge
    # summary built from the warm-up greetings instead of the actual
    # conclusion the next session needs to pick up from. Now: pull the
    # newest N then reverse so the LLM still sees them in chronological
    # order.
    rows = get_db().execute(
        "SELECT role, content FROM messages "
        "WHERE session_id = ? ORDER BY id DESC LIMIT ?",
        (session_id, limit),
    ).fetchall()
    if not rows:
        return ""
    lines = []
    for r in reversed(rows):
        speaker = "Student" if r["role"] == "user" else "Tutor"
        lines.append(f"{speaker}: {r['content'].strip()}")
    return "\n".join(lines)


def generate_bridge(session_id: int) -> str | None:
    dialog = _session_dialog(session_id)
    if not dialog.strip():
        return None
    try:
        text = llm_chat([
            {"role": "system", "content": BRIDGE_PROMPT},
            {"role": "user", "content": dialog},
        ], num_predict=90).strip()  # audit P0: was inheriting the chat knob (120)
    except Exception:  # noqa: BLE001 — never block logout
        return None
    if not text:
        return None
    # Hard cap to keep prompt budget honest.
    return text[:240]
