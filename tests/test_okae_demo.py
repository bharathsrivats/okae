"""okae-demo: the one command for demo day. Decisions and the order of steps, with the box faked.

What this cannot prove: real screens, real USB devices, the real sway session. Those are proven on the day
by the command itself (it runs the two-station self-test and falls back to one station if it fails)."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("okae_demo", ROOT / "deploy" / "pi" / "okae_demo.py")
od = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(od)


@pytest.mark.parametrize("screens,sway,helper,sets,want", [
    (0, True, True, None, "none"), (-1, True, True, None, "none"),
    (1, True, True, None, "single"), (1, False, False, None, "single"),
    (2, False, True, None, "single"), (2, True, False, None, "single"),
    (2, True, True, 1, "single"), (2, True, True, 0, "single"),
    (2, True, True, 2, "dual"), (2, True, True, None, "dual"), (3, True, True, None, "dual"),
])
def test_decide_covers_every_combination(screens, sway, helper, sets, want):
    mode, why = od.decide(screens, sway, helper, sets)
    assert mode == want and why


def test_every_reason_is_plain_words_a_teacher_can_act_on():
    assert "plug a monitor" in od.decide(0, True, True)[1]
    assert "one station" in od.decide(1, True, True)[1]
    assert "keyboard and mouse" in od.decide(2, True, True, 1)[1]


def test_who_owns_the_screen_is_stated_without_a_monitor():
    d = od.describe(0, True, True, "active", "inactive", "single")
    assert "owner of the screen: the desktop session" in d
    assert "owner of the screen: the kiosk" in od.describe(0, True, True, "inactive", "active", "single")


class Box:
    """A fake box: records every command and answers from a script."""
    def __init__(self, monkeypatch, screens=2, selftest_ok=True, display_manager="active", installed=True):
        self.cmds, self.dm = [], display_manager
        monkeypatch.setattr(od, "screens_attached", lambda: screens)
        monkeypatch.setattr(od.os.path, "exists", lambda p: installed if p in ("/usr/bin/sway", od.DUAL_CMD) else False)
        monkeypatch.setattr(od, "_state", lambda unit: self.dm if unit.startswith("display") else "active")
        monkeypatch.setattr(od, "_mode", lambda: "single")
        monkeypatch.setattr(od, "_kiosk_user", lambda: "pi")
        monkeypatch.setattr(od, "_wait_for_selftest", lambda user, seconds=45: (selftest_ok, "PASS x\nRESULT 1 of 1" if selftest_ok else "FAIL x"))
        monkeypatch.setattr(od.time, "sleep", lambda s: None)
        monkeypatch.setattr(od, "_run", lambda *c, **k: (self.cmds.append(c) or (0, "")))


def test_two_screens_and_a_passing_self_test_give_two_stations(monkeypatch, capsys):
    b = Box(monkeypatch)
    assert od.cmd_up() == 0
    assert (od.MODE_CMD, "dual") in b.cmds and (od.MODE_CMD, "single") not in b.cmds
    assert "TWO STATIONS" in capsys.readouterr().out


def test_a_failing_self_test_falls_back_to_one_station_by_itself(monkeypatch, capsys):
    b = Box(monkeypatch, selftest_ok=False)
    assert od.cmd_up() == 0
    assert b.cmds.index((od.MODE_CMD, "dual")) < b.cmds.index((od.MODE_CMD, "single"))
    out = capsys.readouterr().out
    assert "ONE STATION" in out and "self-test did not pass" in out


def test_one_screen_gives_one_station_and_never_tries_two(monkeypatch, capsys):
    b = Box(monkeypatch, screens=1)
    assert od.cmd_up() == 0
    assert (od.MODE_CMD, "dual") not in b.cmds and (od.MODE_CMD, "single") in b.cmds


def test_missing_two_station_software_gives_one_station(monkeypatch):
    b = Box(monkeypatch, installed=False)
    assert od.cmd_up() == 0 and (od.MODE_CMD, "dual") not in b.cmds and (od.MODE_CMD, "single") in b.cmds


def test_no_screen_changes_nothing_and_says_so(monkeypatch, capsys):
    b = Box(monkeypatch, screens=0)
    assert od.cmd_up() == 3
    assert not any(c[0] == od.MODE_CMD for c in b.cmds) and not any("stop" in c for c in b.cmds)
    assert "NO SCREEN" in capsys.readouterr().out


def test_the_desktop_session_is_stopped_before_the_kiosk_is_asked_for_the_screen(monkeypatch):
    b = Box(monkeypatch)
    od.cmd_up()
    stop = b.cmds.index(("systemctl", "stop", "display-manager.service"))
    assert stop < b.cmds.index((od.MODE_CMD, "dual"))


def test_an_inactive_desktop_session_is_left_alone(monkeypatch):
    b = Box(monkeypatch, display_manager="inactive")
    od.cmd_up()
    assert not any(c[:2] == ("systemctl", "stop") for c in b.cmds)


def test_running_it_twice_gives_the_same_commands(monkeypatch):
    b1 = Box(monkeypatch); od.cmd_up(); first = list(b1.cmds)
    b2 = Box(monkeypatch); od.cmd_up(); od.cmd_up()
    assert b2.cmds == first + first


def test_single_and_status_do_what_they_say(monkeypatch, capsys):
    b = Box(monkeypatch)
    assert od.cmd_single() == 0 and (od.MODE_CMD, "single") in b.cmds
    b.cmds.clear()
    assert od.cmd_status() == 0
    assert all(c[0] == "hostname" for c in b.cmds), b.cmds       # status only reads: no restart, no stop, no mode change
    assert "owner of the screen" in capsys.readouterr().out


def test_an_unknown_word_prints_usage_and_exits_2(capsys):
    assert od.main(["okae-demo", "go"]) == 2 and "okae-demo up" in capsys.readouterr().out


def test_the_installer_installs_it_as_a_command():
    s = (ROOT / "deploy" / "pi" / "setup.sh").read_text(encoding="utf-8")
    assert 'okae_demo.py" /usr/local/bin/okae-demo' in s


def test_typeable_addresses_are_ipv4_only_and_well_formed():
    """`hostname -I` also lists IPv6 addresses; 'http://2001:db8:...:3000' is not a usable address (found on Box 2)."""
    urls = od.typeable_urls(["192.168.0.94", "2001:db8::1", "fe80::1", "10.0.0.7", "192.168.0.94"])
    assert urls == ["http://192.168.0.94:3000", "http://10.0.0.7:3000"]
    assert od.typeable_urls([]) == [] and od.typeable_urls(["::1"]) == []
