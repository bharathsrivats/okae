"""One-time setup code for the first-boot wizard.

Threat model R-8: on a kit with no teacher yet, the first device on the classroom Wi-Fi to open /setup
became the teacher. The kit now holds a one-time code. The installer shows it; the wizard asks for it from
any device that is not the kit's own screen; it is deleted once the teacher exists.

Fail closed: a missing, unreadable or empty code never matches anything. The code itself is never logged."""
from __future__ import annotations

import hmac
import os
import secrets
import threading
import time
from pathlib import Path

from app.config import DATA_DIR

# No I, O, 0 or 1: the code is read off a screen and typed on a phone.
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
LENGTH = 10                     # 50 bits; guesses are also throttled per address
_FORWARDING_HEADERS = ("X-Forwarded-For", "X-Real-Ip", "Forwarded", "Via")


def path() -> Path:
    return Path(os.environ.get("OKAE_SETUP_TOKEN_FILE") or (DATA_DIR / "setup.token"))


def _read() -> str | None:
    try:
        tok = path().read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    if len(tok) != LENGTH or any(ch not in ALPHABET for ch in tok):
        return None             # empty, truncated or tampered: treat as no code at all
    return tok


def ensure() -> str | None:
    """The current code, minted on first use. None when it cannot be stored or read (callers fail closed)."""
    tok = _read()
    if tok:
        return tok
    p = path()
    fresh = "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.is_file():
            p.unlink()          # an empty or damaged file is replaced, never trusted
        fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(fresh + "\n")
    except OSError:
        return _read()          # another worker may have won the race; otherwise None
    return _read()


def normalize(candidate) -> str:
    if not isinstance(candidate, str):
        return ""
    return "".join(ch for ch in candidate.upper() if ch.isalnum())


def matches(candidate) -> bool:
    tok = _read()
    given = normalize(candidate)
    if not tok or len(given) != LENGTH:
        return False
    return hmac.compare_digest(tok.encode("ascii"), given.encode("ascii", "replace"))


def display(tok: str) -> str:
    return f"{tok[:5]}-{tok[5:]}"


def clear() -> None:
    try:
        path().unlink()
    except OSError:
        pass


# Wrong codes are counted per address and across all addresses (a guesser can change address).
_PER_ADDR, _ALL_ADDRS, _WINDOW_S = 5, 30, 60.0
_FAILS: dict[str, list[float]] = {}
_FAILS_ALL: list[float] = []
_LOCK = threading.Lock()


def _recent(stamps: list[float], now: float) -> list[float]:
    return [t for t in stamps if now - t < _WINDOW_S]


def throttled(addr: str) -> bool:
    now = time.monotonic()
    with _LOCK:
        _FAILS[addr] = _recent(_FAILS.get(addr, []), now)
        _FAILS_ALL[:] = _recent(_FAILS_ALL, now)
        return len(_FAILS[addr]) >= _PER_ADDR or len(_FAILS_ALL) >= _ALL_ADDRS


def note_failure(addr: str) -> None:
    now = time.monotonic()
    with _LOCK:
        _FAILS.setdefault(addr, []).append(now)
        _FAILS_ALL.append(now)
        if len(_FAILS) > 2000:                      # bounded memory under a flood of addresses
            for k in [k for k, v in _FAILS.items() if not _recent(v, now)]:
                _FAILS.pop(k, None)


def is_local(remote_addr, headers) -> bool:
    """True only for a request that comes from the kit itself (its own screen): a loopback peer with no
    forwarding header. A reverse proxy in front makes every peer look like loopback, so any forwarding
    header means "not local", whether or not the proxy is configured as trusted."""
    if remote_addr not in ("127.0.0.1", "::1"):
        return False
    return not any(headers.get(h) for h in _FORWARDING_HEADERS)
