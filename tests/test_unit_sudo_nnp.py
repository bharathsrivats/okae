"""A unit that reaches root through sudo must not set any option that makes systemd force NoNewPrivileges=yes.

Defect (reproduced on Pi OS systemd 252, 2026-12-11): okae-vault-door.service ran as User=okae-vault with
NoNewPrivileges=false and RestrictAddressFamilies=. For a unit without CAP_SYS_ADMIN, systemd implies
NoNewPrivileges=yes when any seccomp-backed option is set, overriding the explicit false. The door's
`sudo -n /usr/local/sbin/okae-vault helper-unlock` then failed ("no new privileges flag is set"), the locked page
returned 503, and the card could never be unlocked from the page.

The option list is the systemd.exec(5) NoNewPrivileges= list (a superset is the safe side here: a false alarm is a
red test, a miss is a card that cannot unlock).
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PI = ROOT / "deploy" / "pi"
UNIT_DIRS = (PI / "systemd", PI / "vault" / "systemd")
DROPIN_DIR = PI / "vault" / "dropins"

NNP_IMPLYING = (
    "SystemCallFilter", "SystemCallArchitectures", "SystemCallLog", "RestrictAddressFamilies", "RestrictNamespaces",
    "PrivateDevices", "ProtectKernelTunables", "ProtectKernelModules", "ProtectKernelLogs", "ProtectClock",
    "MemoryDenyWriteExecute", "RestrictRealtime", "RestrictSUIDSGID", "DynamicUser", "LockPersonality",
    "RestrictFileSystems",
)
FALSEY = {"", "no", "false", "0", "off"}


def _settings(text: str) -> dict[str, str]:
    """Last assignment wins, as in systemd. Comments and section headers are dropped."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        s = line.strip()
        if not s or s[0] in "#;[" or "=" not in s:
            continue
        k, v = s.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def _units() -> dict[str, dict[str, str]]:
    units = {}
    for d in UNIT_DIRS:
        for p in sorted(d.glob("*.service")):
            units[p.name] = _settings(p.read_text(encoding="utf-8"))
    for p in sorted(DROPIN_DIR.glob("*.conf")):          # <unit>-10-<name>.conf -> /etc/.../<unit>.service.d/
        base = re.sub(r"-\d+-[^-]+\.conf$", ".service", p.name)
        assert base in units, f"drop-in {p.name} names no known unit {base}"
        units[base].update(_settings(p.read_text(encoding="utf-8")))
    return units


def _sudo_principals() -> set[str]:
    """Users that a sudoers file shipped in deploy/pi grants commands to."""
    users = set()
    for p in PI.rglob("sudoers*"):
        for line in p.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s and not s.startswith(("#", "Defaults")) and "ALL=" in s:
                users.add(s.split()[0])
    return users


def _implying(settings: dict[str, str]) -> list[str]:
    hits = []
    for k in NNP_IMPLYING:
        if k in settings:
            v = settings[k].lower()
            if k in ("SystemCallFilter", "SystemCallArchitectures", "RestrictAddressFamilies", "SystemCallLog",
                     "RestrictFileSystems", "RestrictNamespaces"):
                if v not in ("", "no", "false"):   # an empty assignment resets the option
                    hits.append(k)
            elif v not in FALSEY:
                hits.append(k)
    return hits


def test_units_parse_and_the_door_is_present():
    units = _units()
    assert "okae-vault-door.service" in units and "edtech-tutor.service" in units


def test_no_sudo_unit_sets_an_option_that_forces_no_new_privileges():
    principals = _sudo_principals()
    assert "okae-vault" in principals, "the door's sudo rule was not found; the test would pass vacuously"
    bad = []
    for name, s in _units().items():
        user = s.get("User", "root")
        if user in ("root", "0"):
            continue
        uses_sudo = user in principals or s.get("NoNewPrivileges", "").lower() in FALSEY - {""}
        if uses_sudo:
            hits = _implying(s)
            if hits or s.get("NoNewPrivileges", "").lower() not in FALSEY:
                bad.append(f"{name} (User={user}): {hits or 'NoNewPrivileges=' + s.get('NoNewPrivileges', '')}")
    assert not bad, "units that need sudo but will run with no_new_privs set: " + "; ".join(bad)


def test_the_door_code_still_reaches_root_only_through_its_two_sudo_rules():
    """Ties the unit to the code: if the door stops using sudo (a socket instead), this test and the sudo rule must
    change together, and the NNP test above must then be revisited rather than silently passing."""
    cli = (ROOT / "okae_vault" / "cli.py").read_text(encoding="utf-8")
    assert '["sudo", "-n", START_TUTOR]' in cli and '["sudo", "-n", *HELPER]' in cli
    rule = (PI / "vault" / "sudoers-okae-vault").read_text(encoding="utf-8")
    assert "/usr/local/sbin/okae-vault helper-unlock" in rule and "/usr/local/sbin/okae-vault-start-tutor" in rule
    assert _units()["okae-vault-door.service"]["User"] == "okae-vault"
