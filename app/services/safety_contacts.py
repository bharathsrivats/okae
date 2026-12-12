"""School safety contacts: help lines and a trusted adult, entered by the teacher.

No help line is built in for a country that cannot be verified, so the school supplies its own
at first setup and can change it later in the teacher console. Stored as plain text in
app_settings; every place that shows it escapes it (the chat page escapes HTML, the console and
sign-in screens use textContent, and Jinja never sees it as a template).

Precedence in a care-first reply is applied in app/services/panic.py:
teacher setting (the Spanish version for a Spanish reply when there is one) > OKAE_HELPLINE_TEXT >
built-in table. Reading is fail-closed: any error returns "" so the caller falls back; it never
returns a blank reply and never raises into the safety path.
"""
from __future__ import annotations

import datetime as _dt
import re

from app.services import settings as app_settings

K_HELPLINE = "safety_helpline"
K_HELPLINE_ES = "safety_helpline_es"
K_ADULT = "safety_trusted_adult"
K_AT = "safety_contacts_at"
KEYS = (K_HELPLINE, K_HELPLINE_ES, K_ADULT)

HELPLINE_MAX = 600      # a handful of lines: service, number, hours
ADULT_MAX = 80          # a name and a role

_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


class ContactsError(ValueError):
    """The teacher's input cannot be saved; the message is shown to them."""


def clean(value, *, limit: int, multiline: bool, label: str) -> str:
    """Plain text only: strip control characters, trim, cap blank lines. Refuses (does not cut)
    an over-long value, because a phone number cut in half is worse than none."""
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ContactsError(f"{label} must be text.")
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    text = _CTRL.sub("", text)
    if multiline:
        text = "\n".join(ln.rstrip() for ln in text.split("\n"))
        text = re.sub(r"\n{4,}", "\n\n\n", text)
    else:
        text = re.sub(r"\s+", " ", text)
    text = text.strip()
    if len(text) > limit:
        raise ContactsError(f"{label} is too long (at most {limit} characters).")
    return text


def normalize(helpline=None, helpline_es=None, trusted_adult=None) -> dict[str, str]:
    return {
        K_HELPLINE: clean(helpline, limit=HELPLINE_MAX, multiline=True, label="Help line text"),
        K_HELPLINE_ES: clean(helpline_es, limit=HELPLINE_MAX, multiline=True, label="Spanish help line text"),
        K_ADULT: clean(trusted_adult, limit=ADULT_MAX, multiline=False, label="Trusted adult"),
    }


def write_with_conn(conn, values: dict[str, str]) -> None:
    """Write already-normalized values on the caller's connection (the setup wizard uses this so
    the teacher account and the contacts are one transaction). Does not commit."""
    now = _dt.datetime.now(_dt.UTC).strftime("%Y-%m-%d %H:%M UTC")
    for k, v in {**values, K_AT: now}.items():
        conn.execute(
            "INSERT INTO app_settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (k, v))


def save(helpline=None, helpline_es=None, trusted_adult=None) -> dict:
    values = normalize(helpline, helpline_es, trusted_adult)
    for k, v in values.items():
        app_settings.set(k, v)
    app_settings.set(K_AT, _dt.datetime.now(_dt.UTC).strftime("%Y-%m-%d %H:%M UTC"))
    return get()


def _read(key: str) -> str:
    try:
        return (app_settings.get(key, "") or "").strip()
    except Exception:  # noqa: BLE001 - fail closed: no context or a DB error means "not set"
        return ""


def get() -> dict:
    h, hes, adult = _read(K_HELPLINE), _read(K_HELPLINE_ES), _read(K_ADULT)
    return {"helpline": h, "helpline_es": hes, "trusted_adult": adult,
            "updated_at": _read(K_AT), "set": bool(h or hes or adult)}


def is_set() -> bool:
    return get()["set"]


def adult_name() -> str:
    return _read(K_ADULT)


def helpline_for(lang: str | None) -> str:
    """The teacher's help line text for a reply in `lang`, or "". A Spanish reply uses the Spanish
    version when there is one; otherwise the main text is used for every language."""
    main, es = _read(K_HELPLINE), _read(K_HELPLINE_ES)
    if (lang or "").lower() == "es" and es:
        return _safe(es)
    return _safe(main or es)


def adult_line(lang: str | None) -> str:
    name = _safe(_read(K_ADULT))
    if not name:
        return ""
    if (lang or "").lower() == "es":
        return f"En la escuela puedes hablar con {name}."
    return f"At school, you can talk to {name}."


def _safe(text: str) -> str:
    """Remove the prompt sentinels: a reply is stored in the chat history the model later reads."""
    if not text:
        return ""
    try:
        from app.services.exams import _strip_sentinels
        return _strip_sentinels(text)
    except Exception:  # noqa: BLE001
        return text
