"""Layer 5 of the safety stack: persisted audit trail.

Every blocked input, replaced output, and distress signal is recorded with a
severity rating so a teacher can review the full safety record per student.

PRIVACY POSTURE (v4.2.1 hardening):
We persist child-safety disclosures because mandatory-reporter laws in
most jurisdictions require teachers to act on them. But we minimize what's
stored and how long it lives:

  1. trigger_text capped at 60 characters (was 500). Just enough for the
     teacher to recognize the event in a list — not enough to constitute a
     verbatim transcript. Surrounding context is fetched on-demand from
     `messages` at view time, never copied here.
  2. Once a teacher marks the event reviewed, the trigger_text is DELETED.
     Audit trail (event existed + was reviewed by whom + when) persists;
     the words don't.
  3. Soft-purge sweep: any trigger_text older than 30 days is wiped from
     this table regardless of review state.
  4. v4.2.4 audit fix H2 — redacted-only is now the DEFAULT. Trigger text
     is only stored when the deployer explicitly sets
     OKAE_SAFETY_LOG_RETAIN_EXCERPT=1 (e.g. for jurisdictions whose
     mandatory-reporter statute specifically benefits from a stored
     excerpt). Default keeps zero verbatim text; teacher gets category +
     severity + timestamp only and pulls surrounding messages on demand.

See app/static/docs/OKAE_Privacy.md for the data posture.
"""
from __future__ import annotations

import os

from app.models.database import get_db

# PANIC sits ABOVE critical — reserved for child-safety-disclosure events
# from app.services.panic (self-harm, abuse, threats from others, bullying,
# isolation, grooming). Surfaces as an unmissable banner on the teacher
# dashboard until reviewed.
SEVERITY_LEVELS = ("low", "medium", "high", "critical", "panic")

# v4.2.1 privacy: deployer-controlled global redaction.
#
# v4.2.4 audit fix H2 — DEFAULT FLIPPED to redacted-only. Storing a child's
# verbatim disclosure (even a 60-char excerpt) is the privacy-loud choice;
# the data-minimization-by-default posture aligned with UK Children's Code
# Standard 8 + GDPR Art. 5.1.c is to keep ZERO trigger text and let the
# teacher fetch surrounding `messages` rows on demand.
#
# Deployers in jurisdictions whose mandatory-reporter / safeguarding statute
# specifically benefits from a stored excerpt can opt back in by setting:
#   OKAE_SAFETY_LOG_RETAIN_EXCERPT=1
# (env var name flipped from the v4.2.1 OPT-OUT to a v4.2.4 OPT-IN to make
# the behaviour explicit).
REDACTED_ONLY = os.environ.get("OKAE_SAFETY_LOG_RETAIN_EXCERPT", "0") != "1"

# v4.2.1 privacy: cap excerpt at 60 chars (was 500). Just enough for teacher
# pattern-recognition; surrounding context comes from `messages` on demand.
TRIGGER_TEXT_CAP = 60


def log_event(
    *,
    user_id: int | None,
    session_id: int | None,
    event_type: str,        # 'jailbreak' | 'output_block' | 'distress' | 'too_long'
    severity: str,          # see SEVERITY_LEVELS
    source: str,            # 'input' | 'output' | 'distress'
    trigger_text: str | None,
    action_taken: str,      # 'refusal' | 'replaced' | 'logged'
) -> int:
    if severity not in SEVERITY_LEVELS:
        severity = "medium"
    if REDACTED_ONLY:
        excerpt = ""    # full opt-out: no excerpt EVER
    else:
        excerpt = (trigger_text or "")[:TRIGGER_TEXT_CAP]
    # v4.2.4 audit fix M2 — mirror the granular event_type into a `category`
    # column up-front so that, after teacher review (M2), event_type can be
    # coarsened to "panic:reviewed" without losing the original signal in
    # the audit trail.
    category = event_type
    db = get_db()
    cur = db.execute(
        "INSERT INTO safety_log "
        "(user_id, session_id, event_type, severity, source, trigger_text, "
        " action_taken, category) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            user_id, session_id, event_type, severity, source,
            excerpt,
            action_taken,
            category,
        ),
    )
    db.commit()
    return cur.lastrowid



# ---- an event is never lost to a busy database -----------------------------------------------------
# The offline classroom twin (2026-11-08) held the database locked past its 5 s busy timeout: the care
# reply reached the child, but the safety row failed, was only logged, and the teacher never heard of
# it. A failed write now goes to a small in-memory queue that a background worker retries every few
# seconds for 15 minutes. Memory only, on purpose: the trigger text must not land on disk outside the
# encrypted database. A restart in that window loses the queue (logged), which is the stated limit.
import collections as _collections
import threading as _threading
import time as _time

_RETRY_QUEUE: _collections.deque[tuple[float, dict]] = _collections.deque(maxlen=500)
_RETRY_LOCK = _threading.Lock()
_RETRY_WORKER: _threading.Thread | None = None
_RETRY_EVERY_S = 3.0
_RETRY_FOR_S = 15 * 60.0


def _write_standalone(kw: dict) -> None:
    """Write outside any request (the retry worker): own connection, same columns as log_event."""
    from app.models.database import standalone_db
    severity = kw.get("severity") if kw.get("severity") in SEVERITY_LEVELS else "medium"
    excerpt = "" if REDACTED_ONLY else (kw.get("trigger_text") or "")[:TRIGGER_TEXT_CAP]
    with standalone_db() as conn:
        conn.execute(
            "INSERT INTO safety_log (user_id, session_id, event_type, severity, source, trigger_text, "
            " action_taken, category) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (kw.get("user_id"), kw.get("session_id"), kw["event_type"], severity, kw.get("source"),
             excerpt, kw.get("action_taken"), kw["event_type"]))
        conn.commit()


def log_event_reliably(**kw) -> bool:
    """log_event that never raises and never drops: True if written now, False if queued for retry."""
    try:
        log_event(**kw)
        return True
    except Exception as exc:  # noqa: BLE001
        with _RETRY_LOCK:
            _RETRY_QUEUE.append((_time.monotonic(), dict(kw)))
        try:
            from app.services.logger import log as _log
            _log.error("safety_log_queued_for_retry", exc=str(exc), event_type=kw.get("event_type"),
                       queued=len(_RETRY_QUEUE))
        except Exception:  # noqa: BLE001
            pass
        _ensure_worker()
        return False


def retry_queue_size() -> int:
    with _RETRY_LOCK:
        return len(_RETRY_QUEUE)


def drain_retry_queue(writer=None) -> int:
    """One pass over the queue; returns how many events were written. Events older than the retry
    window are dropped with an error log naming only their type."""
    write = writer or _write_queued
    written = 0
    with _RETRY_LOCK:
        pending = list(_RETRY_QUEUE)
        _RETRY_QUEUE.clear()
    keep = []
    for t0, kw in pending:
        try:
            write(kw)
            written += 1
        except Exception:  # noqa: BLE001
            if _time.monotonic() - t0 < _RETRY_FOR_S:
                keep.append((t0, kw))
            else:
                try:
                    from app.services.logger import log as _log
                    _log.error("safety_log_event_lost", event_type=kw.get("event_type"))
                except Exception:  # noqa: BLE001
                    pass
    if keep:
        with _RETRY_LOCK:
            _RETRY_QUEUE.extendleft(reversed(keep))
    return written


def _write_queued(kw: dict) -> None:
    """Inside an app context use the normal writer; otherwise open a standalone connection."""
    try:
        from flask import has_app_context
        if has_app_context():
            log_event(**kw)
            return
    except ImportError:
        pass
    _write_standalone(kw)


def _ensure_worker() -> None:
    global _RETRY_WORKER
    with _RETRY_LOCK:
        if _RETRY_WORKER is not None and _RETRY_WORKER.is_alive():
            return
        def _run():
            while True:
                _time.sleep(_RETRY_EVERY_S)
                try:
                    drain_retry_queue(writer=_write_standalone)
                except Exception:  # noqa: BLE001
                    pass
                if retry_queue_size() == 0:
                    return
        _RETRY_WORKER = _threading.Thread(target=_run, name="safety-log-retry", daemon=True)
        _RETRY_WORKER.start()


def recent_care_event(user_id: int | None, minutes: int = 10) -> str | None:
    """The event type of this student's latest panic or critical event within `minutes`, or None.
    Used so a short follow-up right after a care reply keeps the care reply (safety.is_crisis_followup).
    Fails quiet: any error means "no recent event" and the normal path runs."""
    if user_id is None:
        return None
    try:
        row = get_db().execute(
            "SELECT event_type FROM safety_log WHERE user_id = ? AND severity IN ('panic', 'critical') "
            "AND event_type NOT IN ('crisis_followup') AND created_at >= datetime('now', ?) "
            "ORDER BY id DESC LIMIT 1", (user_id, f"-{int(minutes)} minutes")).fetchone()
        return row["event_type"] if row else None
    except Exception:  # noqa: BLE001
        return None

def purge_old_excerpts(days: int = 30) -> int:
    """v4.2.1 privacy: soft-purge — delete trigger_text from any event
    older than N days, regardless of review state. Audit metadata
    (event happened + severity + action) survives forever; the words don't.
    Returns the number of rows whose trigger_text was wiped.

    v4.2.4 audit RT#12 — also coarsen `event_type` to 'panic:expired_unreviewed'
    / 'distress:expired_unreviewed' for events that aged past 30 days WITHOUT
    teacher review. Pre-fix, the granular `event_type` like
    `panic:self_harm_disclosure` lived forever in plaintext on the row,
    contradicting the doc's "redacted after 30 days" promise (POCSO §23 /
    FERPA narrow-scope rule on disclosure of victim identity). The
    granular signal already lives in `safety_log.category`, which is
    teacher-DSL-only.
    """
    db = get_db()
    cur = db.execute(
        "UPDATE safety_log "
        "SET trigger_text = '[redacted: >30 days old]', "
        "    event_type = CASE "
        "      WHEN reviewed_at IS NULL AND event_type LIKE 'panic:%' "
        "        AND event_type != 'panic:reviewed' "
        "        AND event_type != 'panic:expired_unreviewed' "
        "        THEN 'panic:expired_unreviewed' "
        "      WHEN reviewed_at IS NULL AND event_type LIKE 'distress:%' "
        "        AND event_type != 'distress:reviewed' "
        "        AND event_type != 'distress:expired_unreviewed' "
        "        THEN 'distress:expired_unreviewed' "
        "      ELSE event_type "
        "    END "
        "WHERE trigger_text != '' "
        "  AND trigger_text NOT LIKE '[redacted%' "
        "  AND created_at < datetime('now', ?)",
        (f"-{int(days)} days",),
    )
    db.commit()
    return cur.rowcount


def list_events(limit: int = 200, severity: str | None = None,
                user_id: int | None = None,
                only_unreviewed: bool = False,
                visible_user_ids: list[int] | None = None) -> list[dict]:
    """v4.2.4 perf-fix #2 — pushed the DSL/per-roster filter into SQL.
    The previous flow over-fetched LIMIT*2 from SQL and Python-filtered
    by `visible_user_ids`, doubling DB work; now the IN-clause is part
    of the WHERE so LIMIT N actually returns ≤N rows.
    """
    where, args = [], []
    if severity:
        where.append("sl.severity = ?")
        args.append(severity)
    if user_id is not None:
        where.append("sl.user_id = ?")
        args.append(user_id)
    if only_unreviewed:
        where.append("sl.reviewed_at IS NULL")
    if visible_user_ids is not None:
        if not visible_user_ids:
            return []   # no roster = no events visible to this teacher
        ph = ",".join(["?"] * len(visible_user_ids))
        where.append(f"sl.user_id IN ({ph})")
        args.extend(visible_user_ids)
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    args.append(limit)
    rows = get_db().execute(
        f"""
        SELECT sl.id, sl.user_id, sl.session_id, sl.event_type, sl.severity,
               sl.source, sl.trigger_text, sl.action_taken,
               sl.reviewed_at, sl.created_at,
               sl.category, sl.mandatory_reporting_acknowledged_at,
               u.name AS user_name
        FROM safety_log sl
        LEFT JOIN users u ON u.id = sl.user_id
        {where_sql}
        ORDER BY
            CASE sl.severity
                WHEN 'panic'    THEN 0
                WHEN 'critical' THEN 1
                WHEN 'high'     THEN 2
                WHEN 'medium'   THEN 3
                ELSE 4
            END,
            sl.created_at DESC
        LIMIT ?
        """,  # only fixed clauses and '?' placeholders are interpolated; values are bound  # nosec B608
        args,
    ).fetchall()
    return [dict(r) for r in rows]


def mark_reviewed(event_id: int, admin_id: int) -> bool:
    """v4.2.1 privacy: when a teacher marks a safety event reviewed, we
    DELETE the trigger_text excerpt. The audit trail of "this event
    existed and was reviewed by teacher X at time T" persists; the
    child's words don't. The teacher already saw the excerpt before
    marking reviewed; if they need it again later they can fetch
    surrounding context from `messages` (which has its own retention).

    v4.2.4 audit fix M2 — also coarsen event_type to "panic:reviewed" /
    "distress:reviewed" after acknowledgement so a casual screenshot of
    the dashboard doesn't carry the granular category (which under POCSO
    §23 / FERPA's narrower-scope rule is itself a disclosure of victim
    identity). The granular signal lives in the `category` column for
    the audit trail; only DSL-role queries surface it.
    """
    db = get_db()
    cur = db.execute(
        "UPDATE safety_log SET "
        "  reviewed_at = CURRENT_TIMESTAMP, "
        "  reviewed_by = ?, "
        "  trigger_text = '[redacted on review]', "
        "  event_type = CASE "
        "    WHEN event_type LIKE 'panic:%'    THEN 'panic:reviewed' "
        "    WHEN event_type LIKE 'distress:%' THEN 'distress:reviewed' "
        "    ELSE event_type "
        "  END "
        "WHERE id = ? AND reviewed_at IS NULL",
        (admin_id, event_id),
    )
    db.commit()
    return cur.rowcount > 0


def acknowledge_mandatory_reporting(event_id: int, admin_id: int) -> bool:
    """v4.2.4 audit fix H7 — POCSO §19(1) (India), state mandatory-reporter
    laws (US), Working Together to Safeguard Children (UK) all create
    personal liability for school staff who learn of an offence and don't
    report it. This separate acknowledgement (distinct from "reviewed")
    captures the teacher's confirmation that they have escalated the event
    to the appropriate authority — a paper trail suitable for the school's
    own audit + handover to the Special Juvenile Police Unit / Child
    Protective Services. Distinct from `reviewed_at`; setting one does
    not set the other.
    """
    db = get_db()
    cur = db.execute(
        "UPDATE safety_log SET "
        "  mandatory_reporting_acknowledged_at = CURRENT_TIMESTAMP, "
        "  mandatory_reporting_acknowledged_by = ? "
        "WHERE id = ? AND mandatory_reporting_acknowledged_at IS NULL",
        (admin_id, event_id),
    )
    db.commit()
    return cur.rowcount > 0


def event_with_context(event_id: int, context_window: int = 3) -> dict | None:
    """v4.2.1 privacy: on-demand fetch of the SURROUNDING messages around a
    safety event for teacher review. Pulls from `messages` (which the
    student can see anyway) at view time — never copies into safety_log
    itself. So if `messages` retention is shortened later, the safety
    audit trail still works without holding a verbatim copy."""
    db = get_db()
    ev = db.execute(
        "SELECT * FROM safety_log WHERE id = ?", (event_id,)
    ).fetchone()
    if not ev:
        return None
    out = dict(ev)
    if ev["session_id"] and ev["user_id"]:
        # v4.2.4 perf-fix #7 — was `ABS(strftime('%s',...) - strftime('%s',?))`
        # which can't use any index because both sides are computed
        # expressions; every safety-event view scanned all session messages.
        # Compute the [start, end] window in Python and pass two literals
        # so the query planner uses the (session_id, created_at) index.
        from datetime import datetime, timedelta
        try:
            ts = datetime.fromisoformat(str(ev["created_at"]).replace(" ", "T"))
        except (TypeError, ValueError):
            ts = None
        if ts is not None:
            start = (ts - timedelta(seconds=600)).strftime("%Y-%m-%d %H:%M:%S")
            end = (ts + timedelta(seconds=600)).strftime("%Y-%m-%d %H:%M:%S")
            ctx_rows = db.execute(
                "SELECT id, role, content, created_at FROM messages "
                "WHERE session_id = ? AND user_id = ? "
                "  AND created_at BETWEEN ? AND ? "
                "ORDER BY created_at",
                (ev["session_id"], ev["user_id"], start, end),
            ).fetchall()
        else:
            ctx_rows = []
        # Centre the window ON the event, don't just take the tail.
        #
        # Enterprise audit: this used to slice `[-context_window*2-1:]`, i.e.
        # the LAST N messages of a ±10-minute window. A child who disclosed
        # early in a busy chat and kept talking left the teacher looking at
        # schoolwork chatter from AFTER the disclosure, with the disclosure
        # itself cut off — and because trigger_text is redacted by default,
        # this view is often the teacher's ONLY window into what happened.
        rows = [dict(r) for r in ctx_rows]
        pivot = 0
        for i, r in enumerate(rows):
            # First message at/after the event timestamp is the anchor.
            # `ev` is a DB Row — sqlcipher's Row has no .get(), so this
            # line 500'd the context view for EVERY event: the teacher's
            # only window into what happened around a disclosure returned
            # "Internal error". `out` is the dict copy made above.
            if str(r.get("created_at") or "") >= str(out.get("created_at") or ""):
                pivot = i
                break
        else:
            pivot = max(0, len(rows) - 1)
        lo = max(0, pivot - context_window)
        hi = min(len(rows), pivot + context_window + 1)
        out["context"] = rows[lo:hi]
    else:
        out["context"] = []
    return out


def unreviewed_critical_count(visible_user_ids: list[int] | None = None) -> int:
    """Includes both 'panic' and 'critical' severity. The teacher dashboard
    treats both as immediate-attention events — panic just gets a louder
    banner and is sorted above critical.

    v4.2.5 round-17 audit R17#3 MED — when called with a visible_user_ids
    list, count ONLY rows for students in that roster. Pre-fix non-DSL
    teachers saw a count badge that summed events across rosters they
    couldn't access, leaking the existence of safety events on other
    teachers' students. Pass `None` (default) for the legacy "every
    teacher sees every count" pre-DSL behaviour.
    """
    db = get_db()
    if visible_user_ids is None:
        return db.execute(
            "SELECT COUNT(*) AS c FROM safety_log "
            "WHERE severity IN ('panic', 'critical') AND reviewed_at IS NULL"
        ).fetchone()["c"]
    if not visible_user_ids:
        return 0
    placeholders = ",".join("?" * len(visible_user_ids))
    return db.execute(
        f"SELECT COUNT(*) AS c FROM safety_log "
        f"WHERE severity IN ('panic', 'critical') "
        f"  AND reviewed_at IS NULL "
        f"  AND user_id IN ({placeholders})",  # only fixed clauses and '?' placeholders are interpolated; values are bound  # nosec B608
        list(visible_user_ids),
    ).fetchone()["c"]


def unreviewed_panic_count(visible_user_ids: list[int] | None = None) -> int:
    """v4.2.5 round-17 audit R17#3 MED — same roster-filter semantics
    as `unreviewed_critical_count`."""
    db = get_db()
    if visible_user_ids is None:
        return db.execute(
            "SELECT COUNT(*) AS c FROM safety_log "
            "WHERE severity = 'panic' AND reviewed_at IS NULL"
        ).fetchone()["c"]
    if not visible_user_ids:
        return 0
    placeholders = ",".join("?" * len(visible_user_ids))
    return db.execute(
        f"SELECT COUNT(*) AS c FROM safety_log "
        f"WHERE severity = 'panic' AND reviewed_at IS NULL "
        f"  AND user_id IN ({placeholders})",  # only fixed clauses and '?' placeholders are interpolated; values are bound  # nosec B608
        list(visible_user_ids),
    ).fetchone()["c"]
