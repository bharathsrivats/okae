"""okae-hotspot-test: the way back is armed before the switch, and refusing is the default when anything is unclear.

Not provable here: joining a real phone hotspot. That needs the phone; this tool exists so the rehearsal cannot
strand the box (a separate timer returns it to home Wi-Fi even if the session, the Mac or the command is gone)."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("okae_hotspot_test", ROOT / "deploy" / "pi" / "okae_hotspot_test.py")
ht = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ht)

SAVED = ["Ra", "okae-hotspot", "Other"]


def test_the_way_back_is_armed_before_the_switch():
    cmds, why = ht.plan("Ra", "okae-hotspot", 12, SAVED)
    assert len(cmds) == 2 and why
    assert f"--unit={ht.TIMER_UNIT}" in cmds[0] and "--on-active=720s" in cmds[0] and cmds[0][-3:] == ["connection", "up", "Ra"]
    assert f"--unit={ht.SWITCH_UNIT}" in cmds[1] and cmds[1][-1] == "okae-hotspot" and "--no-block" in cmds[1]


@pytest.mark.parametrize("home,hot,saved,needle", [
    (None, "okae-hotspot", SAVED, "nothing to return to"),
    ("okae-hotspot", "okae-hotspot", SAVED, "already on the hotspot"),
    ("Ra", "okae-hotspot", ["Ra"], "no saved Wi-Fi profile named okae-hotspot"),
    ("Ra", "okae-hotspot", ["okae-hotspot"], "home profile Ra is not saved"),
])
def test_anything_unclear_refuses_and_runs_nothing(home, hot, saved, needle):
    cmds, why = ht.plan(home, hot, 12, saved)
    assert cmds == [] and needle in why


def test_minutes_are_bounded_and_garbage_falls_back_to_the_default():
    assert ht.minutes_from(None) == 12 and ht.minutes_from("abc") == 12
    assert ht.minutes_from("0") == 1 and ht.minutes_from("-5") == 1 and ht.minutes_from("9999") == 60 and ht.minutes_from("20") == 20


def test_active_wifi_is_read_from_nmcli_output_including_colons_in_names():
    out = "Ra:802-11-wireless:wlan0\nlo:loopback:lo\nMy\\:Net:802-11-wireless:wlan1\neth:802-3-ethernet:eth0\n"
    assert ht.parse_active(out) == [("Ra", "wlan0"), ("My:Net", "wlan1")]
    assert ht.parse_active("") == [] and ht.parse_active(None) == []


class Fake:
    def __init__(self, monkeypatch, arm_ok=True, switch_ok=True, active="Ra:802-11-wireless:wlan0", saved="Ra:802-11-wireless\nokae-hotspot:802-11-wireless"):
        self.cmds = []
        def run(*c, **k):
            self.cmds.append(c)
            if c[:2] == ("nmcli", "-t") and "--active" in c: return 0, active
            if c[:2] == ("nmcli", "-t"): return 0, saved
            if c[0] == "systemd-run" and any(x.startswith(f"--unit={ht.TIMER_UNIT}") for x in c): return (0 if arm_ok else 1), ""
            if c[0] == "systemd-run": return (0 if switch_ok else 1), ""
            return 0, ""
        monkeypatch.setattr(ht, "_run", run)
        monkeypatch.delenv("OKAE_HOME_WIFI", raising=False)
        monkeypatch.delenv("OKAE_HOTSPOT_PROFILE", raising=False)

    def runs(self, unit):
        return [i for i, c in enumerate(self.cmds) if c[0] == "systemd-run" and any(unit in x for x in c)]


def test_start_arms_first_then_switches(monkeypatch):
    f = Fake(monkeypatch)
    assert ht.cmd_start("10") == 0
    arm, sw = f.runs(ht.TIMER_UNIT)[0], f.runs(ht.SWITCH_UNIT)[0]
    assert arm < sw


def test_if_the_way_back_cannot_be_armed_the_switch_never_happens(monkeypatch, capsys):
    f = Fake(monkeypatch, arm_ok=False)
    assert ht.cmd_start("10") == 3
    assert f.runs(ht.SWITCH_UNIT) == [] and "NOT switching" in capsys.readouterr().out


def test_if_the_switch_cannot_start_the_timer_is_cancelled(monkeypatch):
    f = Fake(monkeypatch, switch_ok=False)
    assert ht.cmd_start("10") == 3
    assert ("systemctl", "stop", f"{ht.TIMER_UNIT}.timer") in [c[:3] for c in f.cmds[-2:]] or any(c[:3] == ("systemctl", "stop", f"{ht.TIMER_UNIT}.timer") for c in f.cmds)


def test_no_saved_hotspot_changes_nothing(monkeypatch, capsys):
    f = Fake(monkeypatch, saved="Ra:802-11-wireless")
    assert ht.cmd_start(None) == 3
    assert not any(c[0] == "systemd-run" for c in f.cmds)


def test_back_without_a_known_home_asks_instead_of_guessing(monkeypatch, capsys):
    f = Fake(monkeypatch)
    assert ht.cmd_back() == 3 and "OKAE_HOME_WIFI" in capsys.readouterr().out
    assert not any(c[:3] == ("nmcli", "connection", "up") for c in f.cmds)


def test_back_with_a_home_joins_it_and_cancels_the_timer(monkeypatch):
    f = Fake(monkeypatch)
    monkeypatch.setenv("OKAE_HOME_WIFI", "Ra")
    assert ht.cmd_back() == 0
    assert ("nmcli", "connection", "up", "Ra") in [c[:4] for c in f.cmds]
    assert any(c[:3] == ("systemctl", "stop", f"{ht.TIMER_UNIT}.timer") for c in f.cmds)


def test_the_tool_never_creates_an_access_point_or_touches_data():
    src = (ROOT / "deploy" / "pi" / "okae_hotspot_test.py").read_text(encoding="utf-8")
    import re
    body = src.replace("The box never becomes an access point", "")
    for bad in (r"hostapd", r"ap-mode", r"enable_ship_mode", r"tutor\.db", r"\brm\b", r"mode\", \"ap"):
        assert not re.search(bad, body), bad


def test_typeable_addresses_are_ipv4_only_and_well_formed():
    urls = ht.typeable_urls(["172.20.10.3", "2001:db8::1", "fe80::1"])
    assert urls == ["http://172.20.10.3:3000"] and ht.typeable_urls([]) == []
