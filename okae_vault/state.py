"""The device's vault state machine and the passphrase rate limiter. Pure; time and storage are injected."""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass

UNPROVISIONED = "unprovisioned"   # no vault on this device (the standard build, or before first boot)
REVEAL = "reveal"                 # volume created; the recovery key has not been acknowledged yet
LOCKED = "locked"                 # volume exists and is closed
UNLOCKED = "unlocked"             # volume open and mounted; the tutor may start
FAILED = "failed"                 # header and book disagree, or a mount failed: fail closed, tutor does not start

STATES = (UNPROVISIONED, REVEAL, LOCKED, UNLOCKED, FAILED)

_TABLE = {
    (UNPROVISIONED, "provisioned"): REVEAL,
    (REVEAL, "recovery_acked"): UNLOCKED,
    (LOCKED, "unlock_ok"): UNLOCKED,
    (LOCKED, "unlock_fail"): LOCKED,
    (UNLOCKED, "close"): LOCKED,
    (REVEAL, "close"): LOCKED,
    (LOCKED, "drift"): FAILED,
    (UNLOCKED, "drift"): FAILED,
    (REVEAL, "drift"): FAILED,
    (LOCKED, "mount_fail"): FAILED,
    (FAILED, "close"): LOCKED,       # only an operator action reaches this: closing a failed vault is safe
}


class IllegalTransition(ValueError):
    pass


def next_state(state: str, event: str) -> str:
    if state not in STATES:
        raise IllegalTransition(f"unknown state {state!r}")
    try:
        return _TABLE[(state, event)]
    except KeyError:
        raise IllegalTransition(f"{event!r} is not allowed while {state}")


def tutor_may_start(state: str) -> bool:
    """The one question the rest of the system asks. Fail closed: anything but a standard build or an open vault says no."""
    return state in (UNPROVISIONED, UNLOCKED)


# ---- rate limiter -------------------------------------------------------------------------------------
# Online guessing through the locked page. It does not stop an attacker who copies the card (that is what the
# slow memory-hard key derivation and the passphrase length are for); it stops a student with a keyboard.

FREE_TRIES = 4
BASE_DELAY = 30
MAX_DELAY = 900


@dataclass
class Attempts:
    failures: int = 0
    until: float = 0.0      # wall-clock seconds; no attempt is evaluated before this

    def to_dict(self):
        return {"failures": self.failures, "until": self.until}


class MemoryStore:
    def __init__(self):
        self.data = None

    def load(self):
        return self.data

    def save(self, d):
        self.data = dict(d)


class FileStore:
    """Kept outside the volume (it must work while the volume is closed) and across reboots."""

    def __init__(self, path: str):
        self.path = path

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as fh:
                d = json.load(fh)
            if not isinstance(d, dict):
                raise ValueError
            return d
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            return {"corrupt": True}

    def save(self, d):
        dirn = os.path.dirname(self.path) or "."
        os.makedirs(dirn, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=dirn, prefix=".att-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(d, fh)
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise


def delay_for(failures: int) -> int:
    if failures <= FREE_TRIES:
        return 0
    return min(MAX_DELAY, BASE_DELAY * 2 ** (failures - FREE_TRIES - 1))


class RateLimiter:
    def __init__(self, store, clock):
        self.store, self.clock = store, clock

    def _load(self) -> Attempts:
        d = self.store.load()
        if d is None:
            return Attempts()
        if d.get("corrupt") or not isinstance(d.get("failures"), int) or not isinstance(d.get("until"), (int, float)):
            # a damaged counter must not reset the limit: treat it as the first delayed failure
            return Attempts(FREE_TRIES + 1, self.clock() + BASE_DELAY)
        return Attempts(max(0, d["failures"]), float(d["until"]))

    def check(self) -> tuple[bool, int]:
        """(allowed, retry_after_seconds). While not allowed the secret must not even be evaluated, so the
        answer can depend only on the counter and the clock, never on the guess."""
        a = self._load()
        now = self.clock()
        wait = a.until - now
        if wait <= 0:
            return True, 0
        # a clock set back must not extend a lockout beyond the longest delay, nor clear it
        return False, int(min(wait, MAX_DELAY)) + (1 if wait % 1 else 0)

    def record_failure(self) -> int:
        a = self._load()
        a.failures += 1
        d = delay_for(a.failures)
        a.until = self.clock() + d if d else 0.0
        self.store.save(a.to_dict())
        return d

    def record_success(self) -> None:
        self.store.save(Attempts().to_dict())
