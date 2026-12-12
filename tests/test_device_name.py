"""The names the installer tells people to type must be names the app accepts and the device answers to.

Found 2026-11-12: setup.sh printed http://tutor.local:3000 while the shipped origin lists held only the
IP address, okae.local and localhost, so a sign-in typed at tutor.local would be refused as cross-origin.
okae.local never resolves on a shipped device either: first boot names it okae-<suffix>. What does answer
on the device's own Wi-Fi is the IP (192.168.4.1) and tutor / tutor.local (its DNS, network/dnsmasq.conf).
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PI = ROOT / "deploy" / "pi"
NAMES = ("http://192.168.4.1:3000", "http://tutor.local:3000", "http://tutor:3000", "http://localhost:3000")


def _origin_lines(path):
    text = (PI / path).read_text(encoding="utf-8")
    return [ln for ln in text.splitlines() if "http://" in ln and re.search(r"NEW_ORIGINS=|OKAE_ALLOWED_ORIGINS=|OKAE_CLASSROOM_ORIGINS=", ln)
            and not ln.lstrip().startswith("#")]


def test_every_shipped_origin_list_accepts_the_names_the_device_answers_to():
    for f in ("tutor.env.example", "enable_ship_mode.sh", "scrub_lib.sh"):
        lines = _origin_lines(f)
        assert lines, f
        for ln in lines:
            ln = ln.replace("$AP_IP", "192.168.4.1")        # enable_ship_mode.sh holds the address in a variable
            for n in NAMES:
                assert n in ln, f"{f}: {n} missing from: {ln.strip()[:120]}"


def test_the_origin_list_does_not_carry_a_name_no_shipped_device_has():
    for f in ("tutor.env.example", "enable_ship_mode.sh", "scrub_lib.sh"):
        for ln in _origin_lines(f):
            assert "okae.local" not in ln, f


def test_the_device_is_never_described_as_okae_local():
    """First boot sets the hostname to okae-<suffix>; okae.local would not resolve."""
    for f in ("setup.sh", "enable_ship_mode.sh", "POST_INSTALL_CHECKLIST.md", "QUICK_START.md", "build_image.sh"):
        text = (PI / f).read_text(encoding="utf-8")
        assert not re.search(r"\bokae\.local\b", text), f"{f} still names okae.local"


def test_the_device_name_is_the_same_in_every_message_the_installer_prints():
    s = (PI / "setup.sh").read_text(encoding="utf-8")
    shown = set(re.findall(r"http://(tutor\.local|okae-tutor\.local|okae\.local):3000", s))
    assert shown == {"tutor.local"}, shown


def test_the_device_dns_answers_to_the_name_everything_else_prints():
    dns = (PI / "network" / "dnsmasq.conf").read_text(encoding="utf-8")
    assert "address=/tutor.local/192.168.4.1" in dns and "address=/tutor/192.168.4.1" in dns
