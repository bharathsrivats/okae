"""Two stations from one box (OKAE_KIOSK_MODE=dual): everything that can be proven without hardware.

The real proof needs two screens, two keyboards and two mice on a Pi; `okae-kiosk-dual selftest` is that
check. Here: how keyboards and mice are split, the sway commands issued, the browser command, the self-test's
own judgement (each property broken once to show the check notices), the mode switch command run for real
against a temporary file, and guards that the single-screen kiosk stays the default and is not replaced.

The input lists below follow the shape of `swaymsg -t get_inputs` but are written by hand: no keyboard or
mouse has been attached to the development box yet. Replace them with captured output after the hardware test.
"""
import importlib.util
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PI = ROOT / "deploy" / "pi"
_spec = importlib.util.spec_from_file_location("okae_kiosk_dual", PI / "okae_kiosk_dual.py")
kd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(kd)


def dev(vendor, product, name, kind):
    return {"identifier": f"{vendor}:{product}:{name.replace(' ', '_')}", "name": name, "vendor": vendor,
            "product": product, "type": kind}


BOARD = [dev(0, 1, "pwr_button", "keyboard"), dev(0, 0, "vc4-hdmi-0", "keyboard"), dev(0, 0, "vc4-hdmi-1", "keyboard")]
COMBO_1 = [dev(1133, 50484, "Logitech USB Receiver", "keyboard"), dev(1133, 50484, "Logitech USB Receiver Mouse", "pointer"),
           dev(1133, 50484, "Logitech USB Receiver Consumer Control", "keyboard")]
COMBO_2 = [dev(1118, 1957, "Microsoft Wireless Combo Keyboard", "keyboard"), dev(1118, 1957, "Microsoft Wireless Combo Mouse", "pointer")]
KB_A, MOUSE_A = dev(1008, 8480, "HP USB Keyboard", "keyboard"), dev(1008, 2100, "HP USB Optical Mouse", "pointer")
KB_B, MOUSE_B = dev(16700, 8467, "Dell KB216 Wired Keyboard", "keyboard"), dev(16700, 12314, "Dell MS116 USB Optical Mouse", "pointer")


def ids(devs):
    return [d["identifier"] for d in devs]


# ---- splitting keyboards and mice -----------------------------------------------------------------
def test_two_combo_sets_of_different_models_become_two_stations():
    p = kd.pair_inputs(BOARD + COMBO_1 + COMBO_2)
    assert p["ok"], p
    assert p["A"]["keyboards"] == [COMBO_1[0]["identifier"], COMBO_1[2]["identifier"]]
    assert p["A"]["pointers"] == [COMBO_1[1]["identifier"]]
    assert p["B"]["keyboards"] == [COMBO_2[0]["identifier"]] and p["B"]["pointers"] == [COMBO_2[1]["identifier"]]
    assert p["problems"] == []


def test_separate_keyboards_and_mice_pair_in_the_order_they_are_listed():
    p = kd.pair_inputs(BOARD + [KB_A, MOUSE_A, KB_B, MOUSE_B])
    assert p["ok"], p
    assert p["A"] == {"keyboards": [KB_A["identifier"]], "pointers": [MOUSE_A["identifier"]]}
    assert p["B"] == {"keyboards": [KB_B["identifier"]], "pointers": [MOUSE_B["identifier"]]}


def test_a_combo_set_and_a_separate_pair():
    p = kd.pair_inputs([KB_A] + COMBO_1 + [MOUSE_A])
    assert p["ok"], p
    assert COMBO_1[1]["identifier"] in p["A"]["pointers"] and p["B"]["keyboards"] == [KB_A["identifier"]]


def test_the_boards_own_buttons_are_never_a_students_keyboard():
    p = kd.pair_inputs(BOARD + COMBO_1 + COMBO_2)
    used = p["A"]["keyboards"] + p["B"]["keyboards"]
    assert not any("pwr_button" in i or "vc4" in i for i in used), used
    assert kd.station_devices(BOARD) == []


def test_two_identical_models_cannot_be_split_and_the_reason_is_said():
    twin = dev(1008, 8480, "HP USB Keyboard", "keyboard")
    p = kd.pair_inputs([KB_A, twin, MOUSE_A, MOUSE_B])
    assert p["ok"] is False
    assert any("same model" in x and "different models" in x for x in p["problems"]), p["problems"]


def test_one_set_only_is_not_two_stations():
    p = kd.pair_inputs(BOARD + COMBO_1)
    assert p["ok"] is False and any("station B has no keyboard" in x for x in p["problems"]), p


def test_nothing_attached_is_not_two_stations():
    p = kd.pair_inputs(BOARD)
    assert p["ok"] is False and p["A"] == {"keyboards": [], "pointers": []}
    assert kd.pair_inputs([])["ok"] is False and kd.pair_inputs(None)["ok"] is False


def test_a_keyboard_without_a_mouse_is_reported():
    p = kd.pair_inputs(COMBO_1 + [KB_A])
    assert p["ok"] is False and any("no mouse to pair with" in x for x in p["problems"]), p


def test_swap_exchanges_the_sets_and_cross_exchanges_only_the_mice():
    base = kd.pair_inputs([KB_A, MOUSE_A, KB_B, MOUSE_B])
    swapped = kd.pair_inputs([KB_A, MOUSE_A, KB_B, MOUSE_B], swap=True)
    assert swapped["A"] == base["B"] and swapped["B"] == base["A"] and swapped["ok"]
    crossed = kd.pair_inputs([KB_A, MOUSE_A, KB_B, MOUSE_B], cross=True)
    assert crossed["A"] == {"keyboards": base["A"]["keyboards"], "pointers": base["B"]["pointers"]}
    assert crossed["B"] == {"keyboards": base["B"]["keyboards"], "pointers": base["A"]["pointers"]}


def test_an_explicit_split_is_used_as_given_and_an_unknown_device_stops_it():
    a = ",".join([KB_B["identifier"], MOUSE_A["identifier"]])
    b = ",".join([KB_A["identifier"], MOUSE_B["identifier"]])
    p = kd.pair_inputs([KB_A, MOUSE_A, KB_B, MOUSE_B], seat_a=a, seat_b=b)
    assert p["ok"] and p["A"]["keyboards"] == [KB_B["identifier"]] and p["B"]["pointers"] == [MOUSE_B["identifier"]]
    bad = kd.pair_inputs([KB_A, MOUSE_A, KB_B, MOUSE_B], seat_a=a, seat_b="9:9:Not_There," + MOUSE_B["identifier"])
    assert bad["ok"] is False and any("not attached" in x for x in bad["problems"])
    both = kd.pair_inputs([KB_A, MOUSE_A, KB_B, MOUSE_B], seat_a=a, seat_b=a)
    assert any("both stations" in x for x in both["problems"])


# ---- the commands given to sway --------------------------------------------------------------------
def test_station_b_gets_its_own_seat_and_everything_else_stays_on_the_default_seat():
    p = kd.pair_inputs(COMBO_1 + COMBO_2)
    cmds = kd.seat_commands(p)
    assert "seat seat0 fallback true" in cmds and "seat okae-b fallback false" in cmds
    for i in ids(COMBO_2):
        assert f'seat okae-b attach "{i}"' in cmds
    for i in ids(COMBO_1):
        assert f'seat seat0 attach "{i}"' in cmds
        assert f'seat okae-b attach "{i}"' not in cmds


def test_the_two_screens_are_placed_apart_so_a_cursor_cannot_cross():
    cmds = kd.output_commands(["HDMI-A-1", "HDMI-A-2"])
    assert 'output "HDMI-A-1" position 0 0' in cmds
    assert f'output "HDMI-A-2" position {kd.GAP} {kd.GAP}' in cmds and kd.GAP >= 10000
    assert 'workspace 1 output "HDMI-A-1"' in cmds and 'workspace 2 output "HDMI-A-2"' in cmds


def test_screens_are_ordered_by_name_and_inactive_ones_are_left_out():
    outs = [{"name": "HDMI-A-2", "active": True}, {"name": "HDMI-A-1", "active": True}, {"name": "HEADLESS-9", "active": False}]
    assert kd.pick_outputs(outs) == ["HDMI-A-1", "HDMI-A-2"]


def test_each_station_has_its_own_browser_profile_and_the_same_lockdown_flags_as_the_single_kiosk():
    a = kd.browser_command("A", "http://localhost:3000", "1.5", "/run/user/1000")
    b = kd.browser_command("B", "http://localhost:3000", "1.5", "/run/user/1000")
    dir_a = next(x for x in a if x.startswith("--user-data-dir="))
    dir_b = next(x for x in b if x.startswith("--user-data-dir="))
    assert dir_a != dir_b and dir_a.endswith("okae-kiosk-a") and dir_b.endswith("okae-kiosk-b")
    assert a[:2] == ["/usr/bin/cage", "--"] and a[-1] == "http://localhost:3000"
    single = (PI / "okae-kiosk-start").read_text(encoding="utf-8")
    block = single[single.index("exec /usr/bin/cage -- /usr/bin/chromium"):]
    flags = [f for f in re.findall(r"(--[a-z][a-z0-9-]*(?:=[A-Za-z0-9]+)?)", block) if "scale-factor" not in f]
    assert flags, "the single-screen kiosk's flags were not found"
    for f in flags:
        assert f in a, f"the single-screen kiosk passes {f}; the two-station browser must too"
    assert "--force-device-scale-factor=1.5" in a
    direct = kd.browser_command("A", "http://localhost:3000", "1.5", "/run/user/1000", nest="none")
    assert direct[0] == "/usr/bin/chromium" and "--ozone-platform=wayland" in direct


# ---- the self-test's own judgement -----------------------------------------------------------------
def _good():
    pairs = kd.pair_inputs(COMBO_1 + COMBO_2)
    outputs = [{"name": "HDMI-A-1", "active": True, "rect": {"x": 0, "y": 0, "width": 1920, "height": 1080}},
               {"name": "HDMI-A-2", "active": True, "rect": {"x": kd.GAP, "y": kd.GAP, "width": 1920, "height": 1080}}]
    tree = {"type": "root", "nodes": [
        {"type": "output", "name": "__i3", "nodes": [{"type": "workspace", "nodes": [{"type": "con", "pid": 1, "id": 99, "nodes": []}]}]},
        {"type": "output", "name": "HDMI-A-1", "nodes": [{"type": "workspace", "name": "1", "nodes": [
            {"type": "con", "id": 11, "pid": 501, "fullscreen_mode": 1, "nodes": [], "floating_nodes": []}]}]},
        {"type": "output", "name": "HDMI-A-2", "nodes": [{"type": "workspace", "name": "2", "nodes": [
            {"type": "con", "id": 12, "pid": 502, "fullscreen_mode": 1, "nodes": [], "floating_nodes": []}]}]}]}
    seats = [{"name": "seat0", "focus": 11, "devices": [{"identifier": i} for i in ids(BOARD + COMBO_1)]},
             {"name": "okae-b", "focus": 12, "devices": [{"identifier": i} for i in ids(COMBO_2)]}]
    return outputs, seats, tree, pairs


def _failed(checks):
    return [what for what, ok, _ in checks if not ok]


def test_a_correct_two_station_kiosk_passes_every_check():
    outputs, seats, tree, pairs = _good()
    checks = kd.selftest_checks(outputs, seats, tree, pairs, True, 900)
    assert _failed(checks) == [] and len(checks) >= 11


def test_each_broken_property_fails_its_own_check():
    def run(mut, health=True, mem=900):
        outputs, seats, tree, pairs = _good()
        mut(outputs, seats, tree, pairs)
        return _failed(kd.selftest_checks(outputs, seats, tree, pairs, health, mem))

    def one_screen(o, s, t, p): o.pop()
    assert "two screens are active" in run(one_screen)

    def adjacent(o, s, t, p): o[1]["rect"].update(x=1920, y=0)
    assert any("cursor cannot cross" in f for f in run(adjacent))

    def both_on_one(o, s, t, p):
        t["nodes"][1]["nodes"][0]["nodes"].append(t["nodes"][2]["nodes"][0]["nodes"].pop())
    assert "each screen shows exactly one window" in run(both_on_one)

    def not_full(o, s, t, p): t["nodes"][2]["nodes"][0]["nodes"][0]["fullscreen_mode"] = 0
    assert "each window is full screen" in run(not_full)

    def same_process(o, s, t, p): t["nodes"][2]["nodes"][0]["nodes"][0]["pid"] = 501
    assert "the two windows are separate browser processes" in run(same_process)

    def b_on_a(o, s, t, p): s[0]["devices"] += s[1]["devices"]
    assert "station B's devices are not also on station A" in run(b_on_a)

    def no_second_seat(o, s, t, p): s.pop()
    assert "station B has its own keyboard and mouse" in run(no_second_seat)

    def crossed_focus(o, s, t, p): s[0]["focus"], s[1]["focus"] = 12, 11
    assert "each station's keyboard types into its own screen" in run(crossed_focus)

    def nothing(o, s, t, p): pass
    assert "the tutor answers on this box" in run(nothing, health=False)
    assert any("memory left" in f for f in run(nothing, mem=150))


def test_an_incomplete_split_fails_the_self_test_and_says_why():
    outputs, seats, tree, _ = _good()
    pairs = kd.pair_inputs(COMBO_1)
    failed = _failed(kd.selftest_checks(outputs, seats, tree, pairs, True, 900))
    assert any("station B has no keyboard" in f for f in failed), failed


def test_the_self_test_without_a_running_kiosk_fails_plainly(monkeypatch, capsys, tmp_path):
    monkeypatch.delenv("SWAYSOCK", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    assert kd.run_selftest() == 1
    assert "FAIL" in capsys.readouterr().out


# ---- the single-screen kiosk stays the default -----------------------------------------------------
def test_the_start_script_defaults_to_one_station_and_keeps_the_single_screen_kiosk():
    s = (PI / "okae-kiosk-start").read_text(encoding="utf-8")
    assert '"${OKAE_KIOSK_MODE:-single}" = "dual"' in s
    dual, single = s.index("exec /usr/bin/sway"), s.index("exec /usr/bin/cage -- /usr/bin/chromium")
    assert dual < single, "the two-station branch must come first and fall through to the single kiosk"
    guard = s[s.index('if [ "${OKAE_KIOSK_MODE:-single}" = "dual" ]'):dual]
    for need in ("connected_count", "-ge 2", "-x /usr/bin/sway", "-x /usr/local/bin/okae-kiosk-dual"):
        assert need in guard, need
    assert subprocess.run(["sh", "-n", str(PI / "okae-kiosk-start")]).returncode == 0


def test_the_sway_configuration_has_no_key_bindings_and_starts_the_session():
    conf = (PI / "okae-kiosk-sway.conf").read_text(encoding="utf-8")
    live = [ln.strip() for ln in conf.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    assert not any(ln.startswith(("bindsym", "bindcode", "bindswitch", "bindgesture", "mode ")) for ln in live), live
    assert live[-1] == "exec /usr/local/bin/okae-kiosk-dual session"
    assert "focus_follows_mouse always" in live and "mouse_warping none" in live


def test_the_unit_reads_the_station_mode_after_the_tutor_settings():
    unit = (PI / "systemd" / "okae-kiosk.service").read_text(encoding="utf-8")
    assert unit.index("EnvironmentFile=-/etc/okae/tutor.env") < unit.index("EnvironmentFile=-/etc/okae/kiosk.env")


def test_the_installer_installs_the_helper_the_switch_and_the_configuration():
    s = (PI / "setup.sh").read_text(encoding="utf-8")
    for need in ("okae_kiosk_dual.py\" /usr/local/bin/okae-kiosk-dual", "okae-kiosk-mode\" /usr/local/bin/okae-kiosk-mode",
                 "okae-kiosk-sway.conf\" /etc/okae/kiosk-sway.conf"):
        assert need in s, need
    assert os.access(PI / "okae_kiosk_dual.py", os.X_OK) and os.access(PI / "okae-kiosk-mode", os.X_OK)


# ---- the one-command switch, run for real ----------------------------------------------------------
def _mode(arg, env_file):
    env = dict(os.environ, OKAE_KIOSK_ENV=str(env_file), OKAE_KIOSK_NO_RESTART="1")
    return subprocess.run(["sh", str(PI / "okae-kiosk-mode"), arg], env=env, capture_output=True, text=True)


def _read(env_file):
    return dict(ln.split("=", 1) for ln in env_file.read_text().splitlines() if "=" in ln and not ln.startswith("#"))


def test_the_mode_switch_writes_what_it_says_and_single_always_clears_the_rest(tmp_path):
    f = tmp_path / "kiosk.env"
    assert _mode("dual", f).returncode == 0
    assert _read(f) == {"OKAE_KIOSK_MODE": "dual", "OKAE_KIOSK_SWAP": "0", "OKAE_KIOSK_CROSS": "0"}
    assert _mode("swap", f).returncode == 0 and _read(f)["OKAE_KIOSK_SWAP"] == "1"
    assert _mode("cross", f).returncode == 0 and _read(f) == {"OKAE_KIOSK_MODE": "dual", "OKAE_KIOSK_SWAP": "1", "OKAE_KIOSK_CROSS": "1"}
    assert _mode("swap", f).returncode == 0 and _read(f)["OKAE_KIOSK_SWAP"] == "0" and _read(f)["OKAE_KIOSK_CROSS"] == "1"
    assert _mode("dual", f).returncode == 0 and _read(f)["OKAE_KIOSK_CROSS"] == "1", "dual keeps the tested split"
    assert _mode("single", f).returncode == 0
    assert _read(f) == {"OKAE_KIOSK_MODE": "single", "OKAE_KIOSK_SWAP": "0", "OKAE_KIOSK_CROSS": "0"}


def test_the_mode_switch_refuses_an_unknown_word_and_changes_nothing(tmp_path):
    f = tmp_path / "kiosk.env"
    _mode("dual", f)
    before = f.read_text()
    r = _mode("quad", f)
    assert r.returncode == 2 and "usage" in r.stderr and f.read_text() == before


@pytest.mark.parametrize("name", ["okae-kiosk-mode", "okae-kiosk-start"])
def test_shell_scripts_parse(name):
    assert subprocess.run(["sh", "-n", str(PI / name)]).returncode == 0
