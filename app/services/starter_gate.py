"""Factory starter key gate (owner's decision, 2026-12-11).

A shipped encrypted card unlocks with a factory starter key that its creator knows. Until the activator replaces it,
the encryption protects nothing, so the app: shows a red banner on every page, keeps the teacher console and student
chat locked, and offers one activation page to the master teacher.

Whether the starter key is still in use is read WITHOUT root from a state file the vault writes at first boot
(`okae_vault.ops.provision_starter`, before the volume exists) and removes on activation. Fail closed: on an encrypted
image (the flag file is present), a state that cannot be checked counts as "starter still active".

Activation itself needs root. The tutor runs under NoNewPrivileges=true with an empty capability bounding set, so it
cannot use sudo; it talks to one root-owned Unix socket instead (deploy/pi/vault/systemd/okae-vault-activate.socket).
systemd runs exactly one fixed command for each connection, `/usr/local/sbin/okae-vault activate-starter
--stdin-json`, with the socket as its stdin and stdout. This module writes one JSON object and parses one strict
JSON reply; nothing the web sends can reach an argv, and this module never starts a process.

The starter value never passes through here: the vault compares it.
"""
from __future__ import annotations

import json
import os
import re
import socket

# The app may import exactly one name from the vault package (tests/test_vault_isolation.py), so the two paths are
# restated here with the same OKAE_VAULT_* overrides the vault reads; tests/test_starter_activation_gate.py holds
# them equal to okae_vault.config.VaultConfig's defaults.
FLAG_FILE = "/etc/okae/encrypt.flag"
STATE_FILE = "/etc/okae/starter.active"
SOCKET_PATH = "/run/okae-vault-activate.sock"
TIMEOUT_S = 240              # argon2id slot add (7.3 s on a Pi 5, KEY_MANAGEMENT.md) + proofs + new recovery slot
MAX_REPLY = 8192
RECOVERY_RE = re.compile(r"[A-Z2-7]{4}(?:-[A-Z2-7]{4}){13}")
ERRORS = frozenset({"bad_request", "refused", "device_error", "not_confirmed", "not_allowed"})

BANNER = {
    "en": "This box is using the factory starter key. Set your own key now. "
          "Until you do, the encryption does not protect you.",
    "es": "Esta caja usa la clave de fábrica. Pon tu propia clave ahora. "
          "Hasta que lo hagas, el cifrado no te protege.",
}
NOT_READY = {
    "en": "This box is not set up yet. Ask your teacher.",
    "es": "Esta caja todavía no está lista. Pregunta a tu maestro.",
}
TEACHER_LOCKED = "Set your own encryption key first: open /admin/activate."


def starter_key_active() -> bool:
    """True while the factory starter key is (or may be) in use. False only on a standard build (no flag file) or on
    an encrypted build whose state file is provably absent."""
    try:
        flag = os.environ.get("OKAE_VAULT_FLAG_FILE") or FLAG_FILE
        state = os.environ.get("OKAE_VAULT_STARTER_STATE") or STATE_FILE
    except Exception:  # noqa: BLE001 - an environment that cannot be read decides nothing: locked
        return True
    try:
        os.stat(flag)
    except FileNotFoundError:
        return False                      # standard (unencrypted) build: there is no starter key
    except OSError:
        return True                       # cannot tell whether this is an encrypted build: locked
    try:
        os.stat(state)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return True


class HelperError(Exception):
    """The key service did not give a usable answer. `kind`: unreachable (nothing was sent), timeout, bad_reply."""

    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


def _socket_transport(data: bytes, timeout: float) -> bytes:
    path = os.environ.get("OKAE_VAULT_ACTIVATE_SOCKET", SOCKET_PATH)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        try:
            s.connect(path)
        except OSError as exc:
            raise HelperError("unreachable") from exc
        s.sendall(data)
        s.shutdown(socket.SHUT_WR)
        chunks, n = [], 0
        while True:
            b = s.recv(4096)
            if not b:
                break
            n += len(b)
            if n > MAX_REPLY:
                raise HelperError("bad_reply")
            chunks.append(b)
    return b"".join(chunks)


_transport = _socket_transport


def parse_reply(raw: bytes) -> dict:
    """Exactly one JSON object on one line, in one of three shapes. Anything else is bad_reply."""
    try:
        text = raw.decode("utf-8")
    except (UnicodeDecodeError, AttributeError) as exc:
        raise HelperError("bad_reply") from exc
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) != 1:
        raise HelperError("bad_reply")
    try:
        obj = json.loads(lines[0])
    except ValueError as exc:
        raise HelperError("bad_reply") from exc
    if not isinstance(obj, dict) or not isinstance(obj.get("ok"), bool):
        raise HelperError("bad_reply")
    keys = set(obj)
    if obj["ok"] is True:
        if keys == {"ok", "activated", "recovery_key"} and obj["activated"] is True \
                and isinstance(obj["recovery_key"], str) and RECOVERY_RE.fullmatch(obj["recovery_key"]):
            return obj
        if keys == {"ok", "acknowledged"} and obj["acknowledged"] is True:
            return obj
        raise HelperError("bad_reply")
    if keys <= {"ok", "error", "message"} and obj.get("error") in ERRORS \
            and isinstance(obj.get("message", ""), str) and len(obj.get("message", "")) <= 300:
        return obj
    raise HelperError("bad_reply")


def _call(payload: dict) -> dict:
    data = json.dumps(payload).encode("utf-8")
    try:
        raw = _transport(data, TIMEOUT_S)
    except HelperError:
        raise
    except (TimeoutError, socket.timeout) as exc:
        raise HelperError("timeout") from exc
    except OSError as exc:
        raise HelperError("unreachable") from exc
    return parse_reply(raw)


def activate(new_passphrase: str) -> dict:
    return _call({"new": new_passphrase})


def acknowledge(last4: str) -> dict:
    return _call({"ack": last4})
