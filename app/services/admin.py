"""Teacher dashboard queries.

Read-mostly. Aggregates per-student activity (sessions, messages, last seen,
RAG-hit ratio, safety events). Exposes a delete cascade for cleanup.
"""
from __future__ import annotations

from app.models.database import get_db, loads_sources

_STUDENT_COLUMNS = (
    "id, name, grade, language, role, created_at, last_login, "
    "about_me, learning_style, geo_country, geo_region, "
    "voice_enabled, camera_enabled, session_time_limit, is_locked, "
    # v4 — translation toggle + Tier-2 accommodations + access window
    "translation_mode, iep_accommodations, "
    "access_time_window, access_weekend_ok"
)


def _to_dict(row) -> dict | None:
    if not row:
        return None
    d = dict(row)
    for k in ("voice_enabled", "camera_enabled", "is_locked"):
        if k in d:
            d[k] = bool(d[k])
    return d


def overview() -> dict:
    """v4.2.4 perf-fix #16 — was 8 separate COUNT queries per dashboard
    load. Consolidated into 3 (users / messages / safety) — each does its
    own aggregation in a single scan. Drops dashboard cold load from
    ~8 round-trips to 3, and from ~4 messages-table scans to 1.
    Uses the new has_rag column (perf-fix #17) for the no_rag count
    instead of scanning the rag_sources TEXT column.
    """
    db = get_db()
    # v4.2.5 round-21 audit R21#3 MED — exclude soft-deleted students
    # from the dashboard overview count. R19#10 fixed the same gap in
    # `students_with_stats()` (the table-of-students query) but missed
    # this aggregate. Pre-fix: a teacher who soft-deleted a student
    # saw "Students: 5" in the header but only 4 rows in the list,
    # because the list filters `delete_after_ms > 0` and the count
    # didn't. Mismatched header vs. list confused teachers and
    # incidentally leaked "this student is leaving" via the count.
    # Symmetric with the list-side filter. Teachers (admin role)
    # don't have a delete_after_ms flow, but the COALESCE keeps the
    # query safe on legacy rows where the column is NULL.
    u = db.execute(
        "SELECT "
        "  SUM(CASE WHEN role='student' "
        "           AND COALESCE(delete_after_ms, 0) = 0 "
        "           THEN 1 ELSE 0 END) AS students, "
        "  SUM(CASE WHEN role='admin'   THEN 1 ELSE 0 END) AS teachers "
        "FROM users"
    ).fetchone()
    m = db.execute(
        "SELECT "
        "  COUNT(*) AS total_messages, "
        "  SUM(CASE WHEN role='user'      THEN 1 ELSE 0 END) AS student_messages, "
        "  SUM(CASE WHEN role='assistant' THEN 1 ELSE 0 END) AS assistant_msgs, "
        "  SUM(CASE WHEN role='assistant' AND has_rag=0 THEN 1 ELSE 0 END) AS no_rag "
        "FROM messages"
    ).fetchone()
    s = db.execute(
        "SELECT "
        "  COUNT(*) AS safety_events, "
        # Enterprise sweep P0 — MUST include 'panic'. SEVERITY_LEVELS ranks panic
        # ABOVE critical (safety_log.py), and abuse/grooming disclosures are
        # logged as panic. Filtering on 'critical' alone made the teacher's
        # header stat and per-student column read 0 for exactly the events
        # that most need a human — the teacher scans zeros and moves on.
        "  SUM(CASE WHEN severity IN ('panic','critical') AND reviewed_at IS NULL THEN 1 ELSE 0 END) AS crit_unrev "
        "FROM safety_log"
    ).fetchone()
    sessions = db.execute("SELECT COUNT(*) AS c FROM sessions").fetchone()["c"]
    assistant_msgs = m["assistant_msgs"] or 0
    no_rag_pct = round(100 * (m["no_rag"] or 0) / assistant_msgs, 1) if assistant_msgs else 0.0
    return {
        "students": u["students"] or 0,
        "teachers": u["teachers"] or 0,
        "sessions": sessions,
        "total_messages": m["total_messages"] or 0,
        "student_questions": m["student_messages"] or 0,
        "tutor_replies": assistant_msgs,
        "no_curriculum_match_pct": no_rag_pct,
        "safety_events": s["safety_events"] or 0,
        "critical_unreviewed": s["crit_unrev"] or 0,
    }


def class_concept_heatmap(min_students: int = 2) -> list[dict]:
    """Aggregate the mastery_map across all students into a class-level
    heatmap. Returns a list of {concept, students_total, by_status:{...}}
    sorted by class-wide weakness (more 'struggling' / 'learning' first).

    Drives the Teacher → Concept Heatmap tab — at-a-glance "where is my
    class stuck?" The single highest-leverage view for a teacher who
    needs to plan tomorrow's lesson around real-time signal.
    """
    db = get_db()
    rows = db.execute(
        """
        SELECT
            concept,
            COUNT(DISTINCT user_id) AS students_total,
            SUM(CASE WHEN status = 'mastered'    THEN 1 ELSE 0 END) AS n_mastered,
            SUM(CASE WHEN status = 'learning'    THEN 1 ELSE 0 END) AS n_learning,
            SUM(CASE WHEN status = 'struggling'  THEN 1 ELSE 0 END) AS n_struggling,
            SUM(CASE WHEN status = 'exposed'     THEN 1 ELSE 0 END) AS n_exposed,
            SUM(CASE WHEN status = 'not_started' THEN 1 ELSE 0 END) AS n_not_started
        FROM mastery_map
        GROUP BY concept
        HAVING students_total >= ?
        ORDER BY (n_struggling * 3 + n_learning) DESC, students_total DESC
        LIMIT 40
        """,
        (min_students,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        # Compute a simple "class mastery %": mastered / students_total
        # Enterprise audit — denominate by students actually ASSESSED, not by
        # everyone the concept was ever mentioned to. `mark_concept_exposed()`
        # writes status='exposed' rows for concepts an LLM tagged out of
        # ordinary chat, so the old denominator counted twenty students who
        # merely said "fractions" once alongside the two who were quizzed.
        # That reported "22 students, 9% mastered" and sorted the concept to
        # the top of the weakness ranking — sending the teacher off to
        # reteach something the class did not actually need. Exposure is
        # still reported separately so the signal isn't lost.
        d["students_assessed"] = (d["n_mastered"] + d["n_learning"]
                                  + d["n_struggling"])
        d["mastered_pct"] = round(
            100.0 * d["n_mastered"] / max(d["students_assessed"], 1), 0
        ) if d["students_assessed"] else None
        out.append(d)
    return out


def students_with_stats() -> list[dict]:
    """v4.2.4 perf-fix #15 — was a 5-way LEFT JOIN producing a Cartesian
    `sessions × messages` row explosion before GROUP BY collapsed it,
    plus two correlated subqueries on safety_log re-evaluated per output
    row. With six months of class data this dominated dashboard load
    (empirically 3s for a 5-student class). Rewritten as CTEs that each
    aggregate ONCE per source table, then JOINed on the small per-user
    aggregates. Linear in messages, not multiplicative.
    """
    rows = get_db().execute(
        """
        WITH s_agg AS (
            SELECT user_id, COUNT(*) AS sessions
            FROM sessions GROUP BY user_id
        ),
        m_agg AS (
            SELECT
                user_id,
                COUNT(*) AS messages,
                SUM(CASE WHEN role='user'      THEN 1 ELSE 0 END) AS questions,
                SUM(CASE WHEN role='assistant' THEN 1 ELSE 0 END) AS tutor_replies,
                SUM(CASE WHEN role='assistant' AND has_rag=0 THEN 1 ELSE 0 END) AS no_match,
                MAX(created_at) AS last_message_at
            FROM messages
            GROUP BY user_id
        ),
        sf_agg AS (
            SELECT
                user_id,
                COUNT(*) AS safety_events,
                SUM(CASE WHEN severity IN ('panic','critical') AND reviewed_at IS NULL
                         THEN 1 ELSE 0 END) AS critical_unreviewed
            FROM safety_log
            GROUP BY user_id
        )
        SELECT
            u.id, u.name, u.grade, u.created_at, u.last_login,
            u.is_locked, u.voice_enabled, u.camera_enabled, u.lockout_until_ms,
            COALESCE(s_agg.sessions, 0)                AS sessions,
            COALESCE(m_agg.messages, 0)                AS messages,
            COALESCE(m_agg.questions, 0)               AS questions,
            COALESCE(m_agg.tutor_replies, 0)           AS tutor_replies,
            COALESCE(m_agg.no_match, 0)                AS no_match,
            COALESCE(sf_agg.safety_events, 0)          AS safety_events,
            COALESCE(sf_agg.critical_unreviewed, 0)    AS critical_unreviewed,
            m_agg.last_message_at                      AS last_message_at
        FROM users u
        LEFT JOIN s_agg  ON s_agg.user_id  = u.id
        LEFT JOIN m_agg  ON m_agg.user_id  = u.id
        LEFT JOIN sf_agg ON sf_agg.user_id = u.id
        WHERE u.role = 'student'
          -- v4.2.5 round-19 audit R19#10 LOW — exclude soft-deleted
          -- users (those with `delete_after_ms > 0`). Pre-fix the
          -- 7-day grace-window students appeared on the main teacher
          -- dashboard list AND in CSV exports alongside their full
          -- safety/mastery stats — confusing the teacher and leaking
          -- "this student is leaving" to the wider roster view.
          -- Mirrors `auth.list_students()` which already filters them.
          AND COALESCE(u.delete_after_ms, 0) = 0
        ORDER BY COALESCE(m_agg.last_message_at, u.last_login, u.created_at) DESC
        """
    ).fetchall()
    out = []
    for r in rows:
        d = _to_dict(r)
        for k in ("sessions", "messages", "questions", "tutor_replies",
                  "no_match", "safety_events", "critical_unreviewed"):
            d[k] = d[k] or 0
        # Minutes left on a failed-PIN lockout (0 when not locked out), so the
        # teacher can see a child is locked out and clear it.
        import time as _t
        _left = (d.pop("lockout_until_ms", 0) or 0) - int(_t.time() * 1000)
        d["login_locked_min"] = max(0, -(-_left // 60000)) if _left > 0 else 0
        out.append(d)
    return out


def get_student(user_id: int) -> dict | None:
    """Lightweight existence check (matches old API)."""
    row = get_db().execute(
        f"SELECT {_STUDENT_COLUMNS} FROM users "
        "WHERE id = ? AND role = 'student'",  # interpolates a module constant column list; values are bound  # nosec B608
        (user_id,),
    ).fetchone()
    return _to_dict(row)


def get_student_full(user_id: int) -> dict | None:
    """Full profile for the teacher dashboard detail panel."""
    return get_student(user_id)


def student_history(user_id: int, limit: int = 200) -> list[dict]:
    rows = get_db().execute(
        """
        SELECT m.id, m.session_id, m.role, m.content,
               m.rag_sources, m.rag_confidence,
               m.input_mode, m.emotional_state, m.created_at
        FROM messages m
        WHERE m.user_id = ?
        ORDER BY m.id ASC
        LIMIT ?
        """,
        (user_id, limit),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "session_id": r["session_id"],
            "role": r["role"],
            "content": r["content"],
            "sources": loads_sources(r["rag_sources"]),
            "confidence": r["rag_confidence"],
            "input_mode": r["input_mode"],
            "emotional_state": r["emotional_state"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def delete_student(user_id: int) -> bool:
    db = get_db()
    cur = db.execute(
        "DELETE FROM users WHERE id = ? AND role = 'student'", (user_id,)
    )
    if cur.rowcount > 0:
        # v4.2.5 round-10 audit R10#5 MED — also purge `pdf_visibility`
        # rows keyed on `student:<id>` and the comma-list LIKE form.
        # Pre-fix the round-7 F9 cleanup ONLY ran in the soft-delete
        # daemon; an admin doing a hard-delete via the dashboard route
        # left dangling visibility rows that would re-attach to a
        # recycled `id` and silently grant a new student the prior
        # student's per-PDF access. Same SQL as the daemon's purge
        # block in main.py.
        db.execute(
            "DELETE FROM pdf_visibility WHERE visibility = ?",
            (f"student:{user_id}",),
        )
        db.execute(
            "DELETE FROM pdf_visibility "
            "WHERE visibility LIKE 'student:%' "
            "AND (',' || SUBSTR(visibility, 9) || ',') LIKE ?",
            (f"%,{user_id},%",),
        )
    db.commit()
    return cur.rowcount > 0
