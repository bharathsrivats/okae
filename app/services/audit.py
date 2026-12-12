"""v4.2.5 ENT-5 — admin audit log helper.

Every state-changing admin action calls `audit.record(...)`. Schema in
`SECURITY_SCHEMA` (admin_audit table) carries actor + action + target +
free-form details JSON + request_id (correlates to the logger module's
request_id) + remote_addr.

Usage from a route:
    from app.services import audit
    audit.record(
        action="student.profile_update",
        target_kind="user", target_id=user_id,
        before={"grade": old_grade}, after={"grade": new_grade},
    )

The helper sniffs `flask.g.request_id` + `flask.request.remote_addr` +
the current admin user automatically, so the call site stays tiny.
"""
from __future__ import annotations

import json
from typing import Any

from flask import g, has_request_context, request

from app.models.database import get_db
from app.services.logger import log


def record(
    action: str,
    *,
    target_kind: str | None = None,
    target_id: int | None = None,
    target_name: str | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    note: str | None = None,
    actor_override: dict | None = None,
) -> int | None:
    """Persist one admin-action audit row. Best-effort: if anything fails,
    log a WARN and return None — never block the action itself."""
    actor_id = None
    actor_name = None
    request_id = None
    remote = None
    if has_request_context():
        request_id = getattr(g, "request_id", None)
        try:
            remote = request.remote_addr
        except Exception:  # noqa: BLE001
            remote = None
    if actor_override:
        actor_id = actor_override.get("id")
        actor_name = actor_override.get("name")
    else:
        # Pull from the request-scoped cached user so we don't re-SELECT.
        try:
            cached = getattr(g, "_okae_user", None) if has_request_context() else None
            if cached:
                actor_id = cached.get("id")
                actor_name = cached.get("name")
        except Exception:  # noqa: BLE001
            pass

    details = {}
    if before is not None:
        details["before"] = before
    if after is not None:
        details["after"] = after
    if note:
        details["note"] = note
    details_json = json.dumps(details, default=str) if details else None

    # v4.2.5 round-6 audit Sec#4 — snapshot a target_name when
    # target_kind=='user' so the audit row remains readable after the
    # user is hard-purged.
    # v4.2.5 round-7 audit Holistic#6 MED — prefer the EXPLICIT
    # `target_name` kwarg if the caller provided one. Pre-fix
    # `api_admin_delete_student` ran the SELECT below AFTER the
    # cascade DELETE, so the row was gone and `target_name` was
    # NULL on exactly the audit rows Sec#4 was meant to make
    # readable. Callers that snapshot the name pre-mutation now
    # pass it through and the helper trusts that value.
    if target_name is None and target_kind == "user" and target_id:
        try:
            row = get_db().execute(
                "SELECT name FROM users WHERE id = ?", (target_id,)
            ).fetchone()
            target_name = row["name"] if row else None
        except Exception:  # noqa: BLE001
            target_name = None

    db = get_db()
    try:
        cur = db.execute(
            "INSERT INTO admin_audit "
            "(actor_id, actor_name, action, target_kind, target_id, "
            " target_name, details_json, request_id, remote_addr) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (actor_id, actor_name, action, target_kind, target_id,
             target_name, details_json, request_id, remote),
        )
        db.commit()
        log.info("admin_action", action=action,
                 target_kind=target_kind, target_id=target_id,
                 actor_id=actor_id)
        return cur.lastrowid
    except Exception as exc:  # noqa: BLE001
        # v4.2.5 round-6 audit Sec#11 — for HIGH-IMPACT actions, the
        # audit failing is itself a 503-worthy event: an admin who
        # knows the audit silently drops would intentionally fill the
        # disk to mask destructive actions. Raise so the caller can
        # decide whether to abort the underlying mutation.
        log.error("admin_audit_insert_failed", action=action, exc=str(exc))
        if action in _HIGH_IMPACT_ACTIONS:
            raise AuditFailure(f"audit log unavailable: {exc}")
        return None


class AuditFailure(RuntimeError):
    """Raised when the audit log cannot be written for a high-impact
    action. Routes catch this and return a 503 to the teacher."""


# v4.2.5 audit Sec#11 — actions that must NEVER complete silently if
# their audit row fails to persist. Lower-impact actions (a CSS toggle,
# a config flip) can still proceed with a logged WARN.
_HIGH_IMPACT_ACTIONS = frozenset({
    "student.delete",
    "student.profile_update",   # includes is_locked toggle
    "safety.review",
    "safety.mandatory_report_ack",
    "library.delete_source",
    "user.undelete_via_login",
    # v4.2.5 round-19 audit R19#3 MED — promote upload to high-impact.
    # Pre-fix delete WAS high-impact (regulator can ask "what was here
    # before"); upload was NOT, so a disk-full / FK race / any
    # exception during audit.record swallowed silently while the
    # file was already on disk + in ChromaDB. A regulator querying
    # "show me all PDFs added between dates X and Y" then saw a
    # source materialise from nothing. Symmetric with delete now.
    "library.upload_pdf",
    # v4.2.5 round-21 audit R21#1 MED — promote daemon-driven hard
    # delete to high-impact. R20#4 added the audit row but kept this
    # action OUT of the high-impact set, so a disk-full at exactly
    # the wrong moment would log "purge complete" via log.error and
    # commit the cascade DELETE anyway (because audit.record's INSERT
    # shares the daemon's open transaction; raising AuditFailure
    # here makes the daemon's outer-except roll back via app_context
    # teardown — closing the connection without commit). The
    # student stays soft-deleted; next sweep retries once disk is
    # free. Symmetric with the admin-initiated `student.delete`.
    "student.hard_delete_purge",
})


def list_for_target(target_kind: str, target_id: int, limit: int = 50) -> list[dict]:
    # v4.2.5 round-8 audit R8#14 LOW — also return `target_name`. Sec#4
    # added the column and Holistic#6 made callers pass it explicitly,
    # but this read-side helper was still SELECTing only the original
    # 8 columns. The teacher dashboard / regulator export consequently
    # showed "user 42 (deleted)" again exactly when target_name was
    # supposed to fix that.
    # v4.2.5 round-9 audit R9#9 LOW — also return target_kind + target_id
    # so the JSON each row carries is self-describing for tamper-evident
    # exports. The caller already knows the (kind, id) pair from the URL,
    # but a regulator pulling a JSON dump shouldn't have to trust the URL
    # to validate which student a row belongs to.
    rows = get_db().execute(
        "SELECT id, actor_id, actor_name, action, "
        "       target_kind, target_id, target_name, "
        "       details_json, request_id, remote_addr, created_at "
        "FROM admin_audit WHERE target_kind = ? AND target_id = ? "
        "ORDER BY id DESC LIMIT ?",
        (target_kind, target_id, limit),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        if d.get("details_json"):
            try:
                d["details"] = json.loads(d["details_json"])
            except Exception:  # noqa: BLE001
                d["details"] = None
        out.append(d)
    return out

def redact_user(db, user_id: int) -> int:
    """Right-to-erasure redaction of the append-only audit trail.

    Privacy audit finding: admin_audit is append-only by trigger (correctly —
    a safeguarding record must not be quietly editable), but that meant a
    hard-purged child's name, login IPs, and profile-edit diffs persisted
    forever in the one table erasure never touched. A regulator reads that
    as a GDPR/DPDP erasure failure; "our audit log is immutable" is not an
    erasure exemption for a child's personal data.

    Resolution keeps both properties: rows are NOT deleted (the trail keeps
    its shape, ids, timestamps, actions), but personal fields for the erased
    subject are overwritten — name → '[erased]', details_json → '{}',
    remote_addr → NULL — inside one transaction that drops the append-only
    triggers, updates, recreates them, and APPENDS an 'audit.redaction' row
    recording that N rows were redacted for this target_id. The redaction is
    itself audited; silence is the one thing this function cannot produce.
    """
    rows = db.execute(
        "SELECT COUNT(*) AS n FROM admin_audit "
        "WHERE target_kind = 'user' AND target_id = ?", (user_id,),
    ).fetchone()
    n = rows["n"] if rows else 0
    if not n:
        return 0
    db.execute("DROP TRIGGER IF EXISTS admin_audit_no_update")
    db.execute("DROP TRIGGER IF EXISTS admin_audit_no_delete")
    try:
        db.execute(
            "UPDATE admin_audit SET target_name = '[erased]', "
            "       details_json = '{}', remote_addr = NULL "
            "WHERE target_kind = 'user' AND target_id = ?", (user_id,),
        )
    finally:
        db.execute(
            "CREATE TRIGGER IF NOT EXISTS admin_audit_no_update "
            "BEFORE UPDATE ON admin_audit BEGIN "
            "SELECT RAISE(ABORT, 'admin_audit is append-only (round-7 F8)'); END")
        db.execute(
            "CREATE TRIGGER IF NOT EXISTS admin_audit_no_delete "
            "BEFORE DELETE ON admin_audit BEGIN "
            "SELECT RAISE(ABORT, 'admin_audit is append-only (round-7 F8)'); END")
    db.execute(
        "INSERT INTO admin_audit (actor_id, actor_name, action, target_kind, "
        "                         target_id, target_name, details_json) "
        "VALUES (NULL, 'system:erasure', 'audit.redaction', 'user', ?, "
        "        '[erased]', ?)",
        (user_id, '{"rows_redacted": %d}' % n),
    )
    return n
