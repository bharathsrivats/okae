"""v4.2.5 ENT-1 — structured JSON-line logger.

Replaces ad-hoc `print(f"[name] ...", flush=True)` calls scattered through
the codebase. Every log line is a single JSON object on one line, suitable
for `journalctl -u edtech-tutor | jq` or any log-shipping tool.

Schema (one line per record):
  {
    "ts":         "2026-05-05T03:18:54.123Z",
    "level":      "INFO" | "WARN" | "ERROR" | "DEBUG",
    "msg":        "human-readable summary",
    "module":     "rag" | "exams" | "main:chat_stream" | ...,
    "request_id": "abcd1234",          # set by ENT-2 middleware (None if outside a request)
    "user_id":    42,                  # set by middleware if logged in
    ...arbitrary kwargs from the call site
  }

Why JSON instead of plain text?
- A teacher can `journalctl -u edtech-tutor | jq -r 'select(.level=="ERROR")'`
- Request correlation: one `request_id` ties together every log line for a
  single chat turn — the SSE generator, RAG retrieval, LLM call, output filter.
- Future-proof: if the school's IT plugs in Loki/Vector/Fluent Bit later,
  the lines are already structured.

Usage:
  from app.services.logger import log
  log.info("library prewarm complete", sources=2176)
  log.warn("ollama 5xx; retrying", attempt=2, status=503)
  log.error("grader json parse failed", attempt_id=42, exc=str(exc))

CLI override: OKAE_LOG_LEVEL=DEBUG (default INFO).
"""
from __future__ import annotations

import json
import os
import sys
import time
import uuid
from typing import Any

try:
    from flask import g, has_request_context, request
except Exception:  # noqa: BLE001 — logger must work pre-import too
    g = None  # type: ignore
    has_request_context = lambda: False  # type: ignore
    request = None  # type: ignore


_LEVEL_RANK = {"DEBUG": 10, "INFO": 20, "WARN": 30, "WARNING": 30, "ERROR": 40}
_THRESHOLD = _LEVEL_RANK.get(
    os.environ.get("OKAE_LOG_LEVEL", "INFO").upper(), 20
)


# ---- what a child typed never reaches a log line ---------------------------------------------------
# Audit 2026-11-11: 78 call sites log `exc=str(exc)`, and an exception message can embed user input
# ("invalid literal for int(): '<what the child typed>'"). No call site can be trusted to remember,
# so the rule lives here: every string the client sent with the current request (JSON body, query
# string, simple form) is cut out of every call-site field, and every string field is capped.
# The message, route and ids are left alone (messages are constants; a test checks that).
# Outside a request (background workers) only the cap applies.
_MAX_FIELD_CHARS = 400
_REDACTED = "[redacted]"
_MIN_SENSITIVE = 4          # shorter values ("es", "on") are not content and would shred the log
_WINDOW = 12                # a slice this long of a longer value is treated as the value


def _request_strings() -> list[str]:
    if not has_request_context():
        return []
    try:
        # The list is rebuilt once the route has parsed an upload's form: a line logged before that
        # must not freeze a list that lacks the form's text fields.
        form_parsed = "form" in request._get_current_object().__dict__
        cached = getattr(g, "_okae_log_sensitive", None)
        if cached is not None and cached[0] == form_parsed:
            return cached[1]
    except Exception:  # noqa: BLE001
        return []
    out: list[str] = []

    def walk(obj: Any, depth: int = 0) -> None:
        if len(out) >= 64 or depth > 5:
            return
        if isinstance(obj, str):
            s = obj.strip()
            if len(s) >= _MIN_SENSITIVE:
                out.append(s[:4000])
        elif isinstance(obj, dict):
            for v in obj.values():
                walk(v, depth + 1)
        elif isinstance(obj, (list, tuple)):
            for v in obj:
                walk(v, depth + 1)

    try:
        if request.is_json:
            walk(request.get_json(silent=True))
        walk(list(request.args.values()))
        if (request.mimetype or "") == "application/x-www-form-urlencoded":
            walk(list(request.form.values()))
        elif form_parsed:
            # A file upload: use its text fields (a backup passphrase) only when the route has already
            # parsed them. The logger must never be what triggers the parse of a large upload.
            walk(list(request.form.values()))
    except Exception:  # noqa: BLE001 — a body that cannot be parsed has nothing to redact
        pass
    out = sorted(set(out), key=len, reverse=True)
    try:
        g._okae_log_sensitive = (form_parsed, out)
    except Exception:  # noqa: BLE001
        pass
    return out


def _cut_slices(value: str, secret: str) -> str:
    """Remove any run of `secret` at least _WINDOW long that appears in `value`."""
    for _ in range(8):
        hit = None
        for i in range(0, len(secret) - _WINDOW + 1, _WINDOW // 2):
            pos = value.find(secret[i:i + _WINDOW])
            if pos >= 0:
                hit = (i, pos)
                break
        if hit is None:
            return value
        i, pos = hit
        start_s, start_v = i, pos
        while start_s > 0 and start_v > 0 and secret[start_s - 1] == value[start_v - 1]:
            start_s -= 1
            start_v -= 1
        end_s, end_v = i + _WINDOW, pos + _WINDOW
        while end_s < len(secret) and end_v < len(value) and secret[end_s] == value[end_v]:
            end_s += 1
            end_v += 1
        value = value[:start_v] + _REDACTED + value[end_v:]
    return value


def _scrub(value: Any, sensitive: list[str]) -> Any:
    if isinstance(value, str):
        for s in sensitive:
            if s in value:
                value = value.replace(s, _REDACTED)
            elif len(s) >= 2 * _WINDOW:
                value = _cut_slices(value, s)
        if len(value) > _MAX_FIELD_CHARS:
            value = value[:_MAX_FIELD_CHARS] + f"...[+{len(value) - _MAX_FIELD_CHARS} chars]"
        return value
    if isinstance(value, dict):
        return {k: _scrub(v, sensitive) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_scrub(v, sensitive) for v in value]
    return value


def _emit(level: str, msg: str, module: str | None = None, **fields: Any) -> None:
    if _LEVEL_RANK.get(level, 20) < _THRESHOLD:
        return
    # v4.2.5 round-5 audit Code#10 + round-6 Gen#13 — single time.time()
    # read AND derive the fractional from the integer portion of the
    # SAME read so gmtime's truncation can't disagree with the ms
    # calculation. Pre-fix `(_now % 1) * 1000` could compute against
    # a fractional that's about to round up while gmtime already
    # truncated to the prior second.
    _now = time.time()
    _whole = int(_now)
    _frac_ms = int((_now - _whole) * 1000)
    record: dict[str, Any] = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(_whole)) + f".{_frac_ms:03d}Z",
        "level": level,
        "msg": msg,
    }
    if module:
        record["module"] = module
    # Pull request-correlation context if we're inside a Flask request.
    if has_request_context():
        rid = getattr(g, "request_id", None)
        if rid:
            record["request_id"] = rid
        uid = None
        try:
            cached = getattr(g, "_okae_user", None)
            if cached:
                uid = cached.get("id")
        except Exception:  # noqa: BLE001
            pass
        if uid is not None:
            record["user_id"] = uid
        try:
            if request and request.path:
                record["route"] = request.path
        except Exception:  # noqa: BLE001
            pass
    # Arbitrary call-site fields, with request content cut out and every string capped.
    try:
        sensitive = _request_strings()
    except Exception:  # noqa: BLE001 — logger never raises
        sensitive = []
    for k, v in fields.items():
        # Coerce non-JSON-able values to strings; avoid logger crashes.
        try:
            json.dumps(v)
        except (TypeError, ValueError):
            v = str(v)
        try:
            record[k] = _scrub(v, sensitive)
        except Exception:  # noqa: BLE001 — if scrubbing fails, drop the value, never log it raw
            record[k] = "[unloggable]"
    # Single-line emit on stderr (gunicorn → journald).
    try:
        sys.stderr.write(json.dumps(record, ensure_ascii=False) + "\n")
        sys.stderr.flush()
    except Exception:  # noqa: BLE001 — logger never raises
        pass


class _Logger:
    """Convenience facade. Each method auto-stamps `module` from the caller's
    file. Kept thin so it's safe to use from background threads."""
    def _log(self, level: str, msg: str, **fields: Any) -> None:
        # Sniff the caller's module from the stack — cheap, only on log.
        import inspect
        frame = inspect.currentframe()
        caller_module = None
        try:
            if frame and frame.f_back and frame.f_back.f_back:
                fname = frame.f_back.f_back.f_code.co_filename
                # ".../app/services/exams.py" → "exams"
                # ".../app/main.py" → "main"
                base = os.path.basename(fname).removesuffix(".py")
                caller_module = base
        finally:
            del frame
        _emit(level, msg, module=caller_module, **fields)

    def debug(self, msg: str, **k: Any) -> None: self._log("DEBUG", msg, **k)
    def info(self, msg: str, **k: Any)  -> None: self._log("INFO",  msg, **k)
    def warn(self, msg: str, **k: Any)  -> None: self._log("WARN",  msg, **k)
    def error(self, msg: str, **k: Any) -> None: self._log("ERROR", msg, **k)

    def warning(self, msg: str, **k: Any) -> None: self._log("WARN", msg, **k)

    def exception(self, msg: str, **k: Any) -> None:
        """ERROR with the active exception's type and message (no traceback: journald lines stay one
        line). Until 2026-11-11 this method did not exist, so its one caller crashed instead of logging."""
        _et, _ev, _tb = sys.exc_info()
        if _et is not None:
            k.setdefault("exc_type", _et.__name__)
            k.setdefault("exc", str(_ev))
        self._log("ERROR", msg, **k)


log = _Logger()


def new_request_id() -> str:
    """Compact 12-char hex token; long enough for grep, short enough for logs."""
    return uuid.uuid4().hex[:12]
