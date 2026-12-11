"""Key material: the stick key file, the recovery key, passphrases. No I/O, no subprocess."""
from __future__ import annotations

import base64
import binascii
import hashlib
import os
import re
import unicodedata
from dataclasses import dataclass

from . import passphrase_policy as P
from .passphrase_policy import PASSPHRASE_MAX_BYTES, PASSPHRASE_MIN_CHARS  # noqa: F401  (one source of truth)

STICK_MAGIC = "OKAE-STICK-KEY v1"
STICK_KEY_BYTES = 64
RECOVERY_BYTES = 32
STICK_FILE_MAX = 512


class KeyError_(ValueError):
    """Malformed key material. The message never contains key bytes."""


class Secret:
    """Holds key bytes. repr and str are redacted so a log line or a traceback cannot leak them."""

    __slots__ = ("_b",)

    def __init__(self, data: bytes):
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError("Secret holds bytes")
        self._b = bytearray(data)

    def reveal(self) -> bytes:
        return bytes(self._b)

    def __len__(self) -> int:
        return len(self._b)

    def zero(self) -> None:
        for i in range(len(self._b)):
            self._b[i] = 0

    def __repr__(self) -> str:
        return "Secret(<redacted>)"

    __str__ = __repr__

    def __reduce__(self):  # pickling a secret is always a bug
        raise TypeError("a Secret cannot be pickled")


@dataclass(frozen=True)
class StickKey:
    stick_id: str          # 16 hex chars, names the stick in the slot book; not secret
    key: Secret

    def __repr__(self) -> str:
        return f"StickKey(stick_id={self.stick_id!r}, key=<redacted>)"


def new_stick_key(rng=os.urandom) -> StickKey:
    return StickKey(stick_id=rng(8).hex(), key=Secret(rng(STICK_KEY_BYTES)))


def encode_stick_file(sk: StickKey) -> bytes:
    body = f"{STICK_MAGIC}\nid={sk.stick_id}\nkey={base64.b64encode(sk.key.reveal()).decode()}\n"
    return body.encode("ascii")


def parse_stick_file(data: bytes) -> StickKey:
    """Strict: a wrong size, magic, id or key length is rejected without saying which bytes were wrong."""
    if not isinstance(data, (bytes, bytearray)) or len(data) > STICK_FILE_MAX:
        raise KeyError_("not a stick key file")
    try:
        text = bytes(data).decode("ascii")
    except UnicodeDecodeError:
        raise KeyError_("not a stick key file")
    lines = text.split("\n")
    if len(lines) != 4 or lines[3] != "" or lines[0] != STICK_MAGIC:
        raise KeyError_("not a stick key file")
    if not lines[1].startswith("id=") or not lines[2].startswith("key="):
        raise KeyError_("not a stick key file")
    stick_id = lines[1][3:]
    if not re.fullmatch(r"[0-9a-f]{16}", stick_id):
        raise KeyError_("not a stick key file")
    try:
        raw = base64.b64decode(lines[2][4:], validate=True)
    except (binascii.Error, ValueError):
        raise KeyError_("not a stick key file")
    if len(raw) != STICK_KEY_BYTES:
        raise KeyError_("not a stick key file")
    return StickKey(stick_id=stick_id, key=Secret(raw))


# ---- recovery key -------------------------------------------------------------------------------
# 32 random bytes, shown as base32 in groups of four with a 4-character check group, so a typo is caught
# before the (slow) volume unlock is attempted. The check is not a secret and adds no strength.

def _check(raw: bytes) -> str:
    return base64.b32encode(hashlib.sha256(b"okae-recovery-check" + raw).digest()).decode()[:4]


def new_recovery_key(rng=os.urandom) -> Secret:
    return Secret(rng(RECOVERY_BYTES))


def format_recovery_key(key: Secret) -> str:
    raw = key.reveal()
    text = base64.b32encode(raw).decode().rstrip("=") + _check(raw)
    return "-".join(text[i:i + 4] for i in range(0, len(text), 4))


_RECOVERY_RE = re.compile(r"[A-Z2-7]{56}")


def looks_like_recovery_key(text: str) -> bool:
    return bool(_RECOVERY_RE.fullmatch(re.sub(r"[\s\-]", "", text or "").upper()))


def parse_recovery_key(text: str) -> Secret:
    cleaned = re.sub(r"[\s\-]", "", text or "").upper()
    if not _RECOVERY_RE.fullmatch(cleaned):
        raise KeyError_("not a recovery key")
    body, chk = cleaned[:-4], cleaned[-4:]
    pad = "=" * (-len(body) % 8)
    try:
        raw = base64.b32decode(body + pad)
    except (binascii.Error, ValueError):
        raise KeyError_("not a recovery key")
    if len(raw) != RECOVERY_BYTES or _check(raw) != chk:
        raise KeyError_("not a recovery key")
    return Secret(raw)


# ---- passphrase ---------------------------------------------------------------------------------

def normalize_passphrase(text: str) -> Secret:
    """NFC-normalise so the same words typed on a phone and on the device keyboard are the same bytes."""
    if not isinstance(text, str):
        raise KeyError_("not a passphrase")
    raw = unicodedata.normalize("NFC", text).encode("utf-8")
    if not raw or len(raw) > PASSPHRASE_MAX_BYTES:
        raise KeyError_("not a passphrase")
    return Secret(raw)


def passphrase_problems(text: str) -> list[str]:
    """Policy for a NEW vault passphrase (never applied when unlocking). The rules live in passphrase_policy, the one
    source of truth shared with the backup export button; the vault adds only the recovery-key check."""
    out = P.passphrase_problems(text)
    if looks_like_recovery_key(unicodedata.normalize("NFC", text or "")):
        out.append("that is a recovery key, not a passphrase")
    return out
