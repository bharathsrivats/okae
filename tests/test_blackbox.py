"""Flight recorder: after a reset that logs nothing, the next start reports the last numbers."""
import json

from app.services import blackbox as bb


def _rows(n, t0=1000.0, up0=500.0, v5=5.15, temp=60.0, thr="0x0"):
    return [{"t": t0 + 15 * i, "up": up0 + 15 * i, "v5": v5, "temp": temp, "thr": thr, "load": 3.0, "mem": 2500}
            for i in range(n)]


def test_host_reboot_is_told_from_an_app_restart():
    rows = _rows(10)                                  # last sample t=1135, host up 635 s
    # Host booted 40 s ago, 200 s after the last sample: a host reboot.
    assert bb.summarise_previous(rows, now=1335, uptime_now=40)["host_rebooted"] is True
    # Host uptime kept climbing (835 s): only the app restarted.
    assert bb.summarise_previous(rows, now=1335, uptime_now=835)["host_rebooted"] is False
    assert bb.summarise_previous([], now=1) is None


def test_voltage_dip_and_undervoltage_flag_are_reported():
    rows = _rows(10)
    rows[-2]["v5"] = 4.61
    rows[-1]["thr"] = "0x50005"
    s = bb.summarise_previous(rows, now=1200, uptime_now=900)
    assert s["min_v5"] == 4.61 and s["undervolt_seen"] is True and s["last_throttled"] == "0x50005"
    ok = bb.summarise_previous(_rows(10), now=1200, uptime_now=900)
    assert ok["undervolt_seen"] is False and ok["min_v5"] == 5.15


def test_log_survives_torn_line_and_rotates(tmp_path):
    p = tmp_path / "blackbox.log"
    for r in _rows(3):
        bb._append(p, r)
    with open(p, "a") as fh:
        fh.write('{"t":99,"v5":5.')                   # torn by the reset
    assert len(bb.read_tail(p)) == 3
    bb.MAX_BYTES, old = 50, bb.MAX_BYTES
    try:
        bb._append(p, _rows(1)[0])
        assert p.with_suffix(".log.1").exists()
    finally:
        bb.MAX_BYTES = old


def test_sample_holds_device_numbers_only():
    s = bb.take_sample(now=5.0)
    assert set(s) == {"t", "up", "temp", "v5", "thr", "load", "mem", "uv"}


def test_start_logs_previous_run_once(tmp_path, monkeypatch):
    monkeypatch.setattr(bb, "_path", lambda: tmp_path / "blackbox.log")
    monkeypatch.setattr(bb, "_under_test", lambda: False)
    bb._STOP.set()                                    # one sample, then the loop ends
    for r in _rows(5):
        bb._append(tmp_path / "blackbox.log", r)
    seen = []

    class L:
        def info(self, msg, **kw): seen.append((msg, kw))
    try:
        t = bb.start(L())
        t.join(2)
    finally:
        bb._STOP.clear()
    assert [m for m, _ in seen] == ["blackbox_previous_run"] and seen[0][1]["samples"] == 5


def test_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("OKAE_BLACKBOX", "0")
    assert bb.start() is None


def test_never_starts_under_pytest():
    assert bb._under_test() and bb.start() is None


def test_kernel_undervoltage_alarm_counts_even_without_vcgencmd():
    rows = _rows(6, v5=None, thr=None)
    rows[3]["uv"] = 1
    assert bb.summarise_previous(rows, now=1200, uptime_now=900)["undervolt_seen"] is True
