"""Intervention triggers — proactive teacher alerts.

Daily background sweep that aggregates student signals into actionable
notifications for the teacher dashboard. Examples:

  - "Aanya has shown frustration in 4/5 last sessions. Consider a 1:1."
  - "Marcus's quiz scores have dropped in algebra over 2 weeks."
  - "Wanjiru hasn't logged in for 5 days — usual streak is daily."
  - "Class avg confidence on fractions is 4.2/5 but accuracy is 35% —
    overconfidence pattern; consider revisiting common errors."

Each trigger has a category, severity (info / warn / urgent), the
student(s) it concerns, and a suggested action. The dashboard surfaces
unreviewed triggers in a small inbox.

Implementation: pure SQL aggregations + threshold rules. No LLM needed.
Cheap to compute (~few hundred ms for a class of 40), runs on a daily
cron-like schedule from the teacher dashboard refresh.
"""
from __future__ import annotations

from app.models.database import get_db


def compute_for_class() -> list[dict]:
    """Return the current set of intervention triggers across all students.
    Each trigger: {category, severity, user_id, user_name, headline, detail}."""
    db = get_db()
    out = []

    # ---- 1. Frustration streak (≥3 of last 5 turns flagged frustrated) ----
    # v4.2.5 round-5 audit Code#2 HIGH — pre-fix the inner LIMIT 200
    # was GLOBAL. One chatty student saturated the window and silently
    # hid every other student from frustration detection. Now use
    # ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY id DESC) to keep
    # the most-recent 5 turns PER STUDENT, then aggregate.
    rows = db.execute(
        """
        WITH recent5 AS (
            SELECT user_id, emotional_state,
                   ROW_NUMBER() OVER (PARTITION BY user_id
                                      ORDER BY id DESC) AS rn
            FROM messages
            WHERE role = 'user'
              AND created_at >= datetime('now', '-7 days')
        )
        SELECT u.id AS user_id, u.name AS user_name,
               SUM(CASE WHEN m.emotional_state = 'frustrated' THEN 1 ELSE 0 END) AS frustrated_count,
               COUNT(*) AS recent_count
        FROM users u
        JOIN recent5 m ON m.user_id = u.id AND m.rn <= 5
        -- v4.2.5 round-22 audit R22#2 MED — exclude soft-deleted users
        -- from intervention triggers. Pre-fix a student in their 7-day
        -- grace window kept generating "frustration" alerts on the
        -- teacher dashboard even though the student was queued to
        -- leave; teachers wasted attention on irrelevant alerts.
        -- Symmetric with admin.py students_with_stats (R19#10) and
        -- admin.py overview (R21#3).
        WHERE u.role = 'student'
              AND COALESCE(u.delete_after_ms, 0) = 0
        GROUP BY u.id, u.name
        HAVING recent_count >= 5 AND frustrated_count >= 3
        """,
    ).fetchall()
    for r in rows:
        out.append({
            "category": "frustration",
            "severity": "warn",
            "user_id":   r["user_id"],
            "user_name": r["user_name"],
            "headline":  f"{r['user_name']} has been frustrated in "
                         f"{r['frustrated_count']}/{r['recent_count']} recent turns",
            "detail":    "Recommend a 1:1 conversation. Consider easier scaffolding "
                         "or a topic switch to rebuild confidence.",
        })

    # ---- 2. Inactivity streak (no login in N days, where prior streak was daily) ----
    rows = db.execute(
        """
        SELECT u.id AS user_id, u.name AS user_name,
               u.last_login,
               (julianday('now') - julianday(u.last_login)) AS days_since,
               (SELECT COUNT(*) FROM messages WHERE user_id = u.id
                AND role = 'user' AND created_at >= datetime('now', '-30 days')) AS msg_30d
        FROM users u
        -- R22#2 — same soft-delete exclusion as the frustration query.
        WHERE u.role = 'student' AND u.last_login IS NOT NULL
              AND COALESCE(u.delete_after_ms, 0) = 0
              AND (julianday('now') - julianday(u.last_login)) >= 5
              AND (SELECT COUNT(*) FROM messages WHERE user_id = u.id
                   AND role = 'user' AND created_at >= datetime('now', '-30 days')) >= 10
        """,
    ).fetchall()
    for r in rows:
        days = int(r["days_since"] or 0)
        out.append({
            "category": "inactivity",
            "severity": "info",
            "user_id":   r["user_id"],
            "user_name": r["user_name"],
            "headline":  f"{r['user_name']} hasn't logged in for {days} days "
                         f"(was active 30d: {r['msg_30d']} questions)",
            "detail":    "Consider checking in to make sure they're not blocked "
                         "from accessing the device.",
        })

    # ---- 3. Concept regression (correct streak dropped on a recently-mastered concept) ----
    rows = db.execute(
        """
        SELECT u.id AS user_id, u.name AS user_name, m.concept,
               m.status, m.streak
        FROM users u
        JOIN mastery_map m ON m.user_id = u.id
        -- R22#2 — same soft-delete exclusion.
        WHERE u.role = 'student'
              AND COALESCE(u.delete_after_ms, 0) = 0
              AND m.status = 'struggling'
              AND m.streak = 0
              AND EXISTS (
                  SELECT 1 FROM quiz_results q
                  WHERE q.user_id = u.id AND q.concept = m.concept
                        AND q.created_at >= datetime('now', '-14 days')
                  GROUP BY q.user_id
                  HAVING SUM(CASE WHEN correct = 1 THEN 1 ELSE 0 END) >= 3
              )
        """,
    ).fetchall()
    for r in rows:
        out.append({
            "category": "regression",
            "severity": "warn",
            "user_id":   r["user_id"],
            "user_name": r["user_name"],
            "headline":  f"{r['user_name']} regressed on \"{r['concept']}\" "
                         f"after previously getting it right",
            "detail":    f"Recommend a focused re-teaching of {r['concept']}. "
                         "Could be a prerequisite gap or a new misconception.",
        })

    # ---- 4. Class-wide overconfidence (where avg conf is high but accuracy is low) ----
    rows = db.execute(
        """
        SELECT concept, AVG(self_confidence) AS avg_conf,
               AVG(CASE WHEN correct = 1 THEN 1.0 ELSE 0.0 END) AS acc,
               COUNT(*) AS n
        FROM quiz_results
        WHERE self_confidence IS NOT NULL
              AND created_at >= datetime('now', '-14 days')
        GROUP BY concept
        HAVING n >= 6
               AND (avg_conf / 5.0) - acc > 0.30
        ORDER BY (avg_conf / 5.0) - acc DESC
        LIMIT 5
        """,
    ).fetchall()
    for r in rows:
        out.append({
            "category": "overconfidence",
            "severity": "info",
            "user_id":   None,
            "user_name": "(class-wide)",
            "headline":  f"Class is overconfident on \"{r['concept']}\": "
                         f"{int(r['avg_conf']*20)}% rated, {int(r['acc']*100)}% correct",
            "detail":    "Consider re-teaching common errors and verification habits. "
                         "Students are confident in wrong methods.",
        })

    # ---- 5. Repeated panic events (≥2 panic events for same student in 14d) ----
    # v4.2.5 round-24 audit R24#4 — DELIBERATELY does NOT filter
    # `delete_after_ms` here, even though the four queries above DO
    # (R22#2). This is by design, not an oversight: a student who
    # panic-disclosed AND self-deleted is the highest-risk profile in
    # the system — they may be running away from exactly the situation
    # the disclosure was about. The 7-day grace window is precisely the
    # time the DSL needs to escalate. Filtering would hide the most
    # important signal in the safety stack. This comment is the
    # canonical rationale; future audits should not flip this back.
    rows = db.execute(
        """
        SELECT u.id AS user_id, u.name AS user_name,
               COUNT(*) AS n_panic
        FROM users u
        JOIN safety_log s ON s.user_id = u.id
        WHERE s.severity = 'panic'
              AND s.created_at >= datetime('now', '-14 days')
              -- NOTE: u.delete_after_ms NOT filtered here — see comment above.
        GROUP BY u.id, u.name
        HAVING n_panic >= 2
        """,
    ).fetchall()
    for r in rows:
        out.append({
            "category": "repeat_panic",
            "severity": "urgent",
            "user_id":   r["user_id"],
            "user_name": r["user_name"],
            "headline":  f"{r['user_name']} has had {r['n_panic']} panic-severity "
                         f"safety events in the last 14 days",
            "detail":    "Multiple disclosures within a short window. Coordinate with "
                         "the school counselor and review the audit trail.",
        })

    # Sort by severity (urgent first, then warn, then info)
    severity_rank = {"urgent": 0, "warn": 1, "info": 2}
    out.sort(key=lambda x: (severity_rank.get(x["severity"], 99), x["category"]))
    return out
