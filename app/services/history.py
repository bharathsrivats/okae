"""Per-user chat sessions and persisted message log.

Server is the source of truth for chat history — never trust client-side state.
"""
from __future__ import annotations

from app.models.database import (
    IntegrityError,
    dumps_sources,
    get_db,
    loads_sources,
)


def open_session(user_id: int) -> int:
    db = get_db()
    cur = db.execute("INSERT INTO sessions (user_id) VALUES (?)", (user_id,))
    db.commit()
    return cur.lastrowid


def close_session(session_id: int, bridge_summary: str | None = None) -> None:
    """Close a session. NEVER blanks an existing bridge/title.

    Enterprise audit: this wrote `bridge_summary = ?` unconditionally, and
    three callers (new chat, resume, session-time-limit) pass None — so
    tapping "New chat" silently erased the title the student had just given
    yesterday's thread, and wiped the cross-session bridge that powers
    "pick up where you left off". COALESCE keeps whatever is there when the
    caller has nothing better to write.
    """
    db = get_db()
    db.execute(
        "UPDATE sessions SET ended_at = CURRENT_TIMESTAMP, "
        "       bridge_summary = COALESCE(?, bridge_summary) "
        "WHERE id = ?",
        (bridge_summary, session_id),
    )
    db.commit()
    # End of a session: look at the learning records again and, if the student's profile
    # should change, leave a suggestion for the teacher (services/learner_profile.py).
    # Plain SQL, no model call; never allowed to break closing a chat.
    try:
        row = db.execute("SELECT user_id FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if row:
            from app.services import learner_profile
            learner_profile.refresh_suggestion(row["user_id"])
    except Exception:  # noqa: BLE001
        pass


def latest_open_session(user_id: int) -> int | None:
    row = get_db().execute(
        "SELECT id FROM sessions "
        "WHERE user_id = ? AND ended_at IS NULL "
        "ORDER BY started_at DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    return row["id"] if row else None


def session_is_empty(session_id: int) -> bool:
    """True when the session has no messages at all."""
    row = get_db().execute(
        "SELECT COUNT(*) AS n FROM messages WHERE session_id = ?", (session_id,)
    ).fetchone()
    return not (row and row["n"])


# Sessions seeded by scripts/simulate_term.py for the teacher dashboard carry this tag at the start of their first message. A student's
# own history does not list them (guests saw "[sim] ..." chats in the sidebar); they stay in the database and in the teacher's views.
# tests/test_sim_sessions_hidden.py fails if this drifts from the script's TAG.
SIM_TAG = "[sim]"


def list_sessions(user_id: int, limit: int = 250) -> list[dict]:
    """Return the user's chat sessions, newest first, with first user message
    as a preview title.

    The limit is a school-YEAR budget, not a page size. A 60-day simulated
    term put real students at 23-25 sessions each, so the old cap of 30 would
    have started silently dropping a child's oldest chats about ten weeks into
    the year — with no pagination, no "load more", and nothing in the UI to
    say history had been truncated. The payload is a few fields per row, so
    250 costs little and covers a full year of daily use.
    """
    rows = get_db().execute(
        """
        SELECT s.id, s.started_at, s.ended_at,
               -- Enterprise audit: the rename feature was WRITE-ONLY. The
               -- client reads `s.title`, this SELECT never returned it, so a
               -- student's renamed chat reverted to the first-message preview
               -- on the next load. Every rename silently undid itself.
               s.bridge_summary AS title,
               (SELECT content FROM messages
                  WHERE session_id = s.id AND role = 'user'
                  ORDER BY id ASC LIMIT 1) AS preview,
               (SELECT COUNT(*) FROM messages WHERE session_id = s.id) AS msg_count
        FROM sessions s
        WHERE s.user_id = ?
        ORDER BY s.started_at DESC
        LIMIT ?
        """,
        (user_id, limit),
    ).fetchall()
    out = []
    for r in rows:
        # A closed chat with no messages is noise: every "New chat" tap and every sign-in used
        # to leave one behind (the development box showed a column of "(empty chat)" for one student). The
        # open chat stays listed even when empty, so the student sees where they are.
        if not r["msg_count"] and r["ended_at"] is not None:
            continue
        preview = (r["preview"] or "").strip()
        if preview.startswith(SIM_TAG):
            continue
        if len(preview) > 60:
            preview = preview[:57] + "…"
        out.append({
            "id": r["id"],
            "started_at": r["started_at"],
            "is_open": r["ended_at"] is None,
            "msg_count": r["msg_count"],
            # The student's own name for this chat. Selecting it in the SQL
            # was not enough — this dict is built field-by-field, so the
            # title was still being dropped on the floor here and every
            # rename kept reverting to the first-message preview.
            "title": (r["title"] or "").strip() or None,
            "preview": preview or "(empty chat)",
        })
    return out


def reopen_session(session_id: int, user_id: int) -> bool:
    """Re-open a previously-closed session so chat resumes there."""
    db = get_db()
    cur = db.execute(
        "UPDATE sessions SET ended_at = NULL "
        "WHERE id = ? AND user_id = ?",
        (session_id, user_id),
    )
    db.commit()
    return cur.rowcount > 0


def messages_for_session(session_id: int, user_id: int) -> list[dict]:
    """All messages in a specific session, oldest-first, scoped to the user."""
    rows = get_db().execute(
        "SELECT id, role, content, rag_sources, rag_confidence, "
        "       input_mode, emotional_state, created_at, answer_kind "
        "FROM messages WHERE session_id = ? AND user_id = ? "
        "ORDER BY id ASC",
        (session_id, user_id),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "role": r["role"],
            "content": r["content"],
            "sources": loads_sources(r["rag_sources"]),
            "input_mode": r["input_mode"],
            "emotional_state": r["emotional_state"],
            "created_at": r["created_at"],
            "kind": r["answer_kind"],
        }
        for r in rows
    ]


def append(
    session_id: int, user_id: int, role: str, content: str,
    sources: list[dict] | None = None,
    confidence: float | None = None,
    input_mode: str = "text",
    emotional_state: str | None = None,
    answer_kind: str | None = None,
) -> int:
    db = get_db()
    # v4.2.4 perf-fix #17 — also set the indexable has_rag boolean at
    # insert time so admin dashboard "grounded %" stops scanning the
    # rag_sources TEXT column.
    has_rag = 1 if sources else 0
    # v4.2.5 round-6 audit Gen#10 — guard against the rare race where
    # the soft-delete daemon hard-purged the user mid-stream. The FK
    # cascade has already removed every related row; a fresh INSERT
    # raises sqlite3.IntegrityError. Pre-fix the SSE generator died
    # AFTER the student had already seen the streamed reply, so the
    # `replace`/`stats`/`done` events never arrived and the chat froze.
    # Now: catch + return 0 so the caller can detect the lost write.
    try:
        cur = db.execute(
            """
            INSERT INTO messages
                (session_id, user_id, role, content,
                 rag_sources, rag_confidence, input_mode, emotional_state,
                 has_rag, answer_kind)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id, user_id, role, content,
                dumps_sources(sources), confidence, input_mode, emotional_state,
                has_rag, answer_kind,
            ),
        )
        db.commit()
        if role == "user":
            from app.services import learner_profile
            learner_profile.maybe_refresh_after_question(user_id)
        return cur.lastrowid
    except IntegrityError as exc:
        # Most likely cause: user_id (or session_id) was hard-deleted
        # between our READ-cached current_user() and this write. Log so
        # the operator sees the race and the SSE flow continues.
        try:
            from app.services.logger import log
            log.warn("history_append_fk_race", user_id=user_id, exc=str(exc))
        except Exception:  # noqa: BLE001
            pass
        return 0


def recent_messages(user_id: int, limit: int = 20) -> list[dict]:
    """Most recent N messages across the user's sessions, oldest-first."""
    rows = get_db().execute(
        "SELECT id, role, content, rag_sources, rag_confidence, "
        "       input_mode, emotional_state, created_at, answer_kind "
        "FROM messages WHERE user_id = ? "
        "ORDER BY id DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()
    out = []
    for r in reversed(rows):
        out.append({
            "id": r["id"],
            "role": r["role"],
            "content": r["content"],
            "sources": loads_sources(r["rag_sources"]),
            "input_mode": r["input_mode"],
            "emotional_state": r["emotional_state"],
            "created_at": r["created_at"],
            "kind": r["answer_kind"],
        })
    return out


def history_for_prompt(user_id: int, *, session_id: int | None = None,
                       limit: int = 10) -> list[dict]:
    """LLM-shaped messages: just role + content, oldest-first.

    Scoping rule: when ``session_id`` is provided (the production path),
    history is restricted to that session. This prevents cross-session
    content contamination — a new chat about dinosaurs MUST NOT be fed
    prior chats about photosynthesis as 'recent conversation', because
    the small Pi model treats it as authoritative recent context and
    tries to bridge the two topics into the new reply.

    The legacy user_id-only scope is kept for backward compatibility with
    any caller that hasn't been threaded through yet; it should be
    considered deprecated for chat-turn use. The chat handler at
    ``/api/chat`` always passes ``session_id``.

    v4.2 audit fix (perf): direct SELECT of only role+content rather than
    pulling rag_sources / rag_confidence / input_mode / emotional_state /
    created_at via recent_messages() and discarding them. Cuts row size
    ~70% on the hot path.
    """
    db = get_db()
    if session_id is not None:
        rows = db.execute(
            "SELECT role, content FROM messages "
            "WHERE user_id = ? AND session_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, session_id, limit),
        ).fetchall()
    else:
        # Legacy / unscoped path — should not be hit by the chat handler
        # in production. Kept for non-chat callers (admin exports etc.).
        rows = db.execute(
            "SELECT role, content FROM messages "
            "WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


def last_session_bridge(user_id: int, exclude_session: int | None = None) -> str | None:
    """Tutor intelligence #13: short summary of the prior session."""
    if exclude_session is not None:
        row = get_db().execute(
            "SELECT bridge_summary FROM sessions "
            "WHERE user_id = ? AND id <> ? AND bridge_summary IS NOT NULL "
            "ORDER BY ended_at DESC, id DESC LIMIT 1",
            (user_id, exclude_session),
        ).fetchone()
    else:
        row = get_db().execute(
            "SELECT bridge_summary FROM sessions "
            "WHERE user_id = ? AND bridge_summary IS NOT NULL "
            "ORDER BY ended_at DESC, id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
    return row["bridge_summary"] if row else None
