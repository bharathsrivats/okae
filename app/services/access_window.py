"""Per-student daily access window ('16:00-18:00'): parse, validate, test a time.

The teacher types the value in the console and the chat gate enforces it. Both must agree on exactly one format, and
a value the gate cannot read must never silently turn the restriction off (it fails closed, with a message that tells
the child to ask the teacher). An overnight window ('22:00-06:00') is a normal request and wraps past midnight.
"""
from __future__ import annotations

import re

_RX = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)$")


class BadWindow(ValueError):
    pass


def parse(window: str) -> tuple[int, int]:
    """(start_minute, end_minute) from 'HH:MM-HH:MM' with an ASCII hyphen; raises BadWindow otherwise."""
    m = _RX.match((window or "").strip())
    if not m:
        raise BadWindow("Use HH:MM-HH:MM with a plain hyphen, for example 16:00-18:00.")
    sh, sm, eh, em = (int(x) for x in m.groups())
    start, end = sh * 60 + sm, eh * 60 + em
    if start == end:
        raise BadWindow("The start and the end of the permitted hours must differ.")
    return start, end


def normalize(window: str | None) -> str | None:
    """The value to store: None for blank (always allowed), the stripped text if valid; raises BadWindow if not."""
    w = (window or "").strip()
    if not w:
        return None
    parse(w)
    return w


def allowed(window: str, now_minute: int) -> bool:
    """True when now_minute (0..1439) is inside the window. start > end means overnight (wraps past midnight)."""
    start, end = parse(window)
    if start < end:
        return start <= now_minute < end
    return now_minute >= start or now_minute < end
