"""OBS-1: a crisis detector that has switched itself off must be VISIBLE, not only a log line.

The scorer fails closed (missing, tampered or corrupt model: phrase packs only). These tests prove the off state is reported by
crisis_scorer.visible_status(), by GET /api/health, by the teacher console, and that the arrival check refuses to call a box READY
while it is off. Nothing here touches scoring or the frozen model; the status carries no child data."""
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

import app.main as m
from app.models.database import get_db
from app.services import crisis_scorer as cs

REPO = Path(__file__).resolve().parents[1]
FIELDS = {"loaded", "model_sha", "manifest_version", "manifest_date", "reason"}
ARRIVAL = Path.home() / "Downloads" / "Claude" / "okae-redteam" / "finish_checks" / "arrival_check.py"


@pytest.fixture(autouse=True)
def _restore_scorer():
    yield
    assert cs.load()["loaded"], "the committed model must load again after each test"


def _copy(tmp_path):
    model, man = tmp_path / "crisis_model.json", tmp_path / "crisis_model.manifest.json"
    shutil.copy(cs.MODEL_PATH, model)
    shutil.copy(cs.MANIFEST_PATH, man)
    return model, man


def test_status_good_state():
    cs.load()
    st = cs.visible_status()
    assert set(st) == FIELDS
    assert st["loaded"] is True and st["reason"] == ""
    manifest = json.loads(cs.MANIFEST_PATH.read_text())
    assert st["model_sha"] == manifest["model_sha256"][:12]
    assert st["manifest_version"] == manifest["feature_version"] and st["manifest_date"] == manifest["date"]


def test_status_missing_model_file(tmp_path):
    model, man = _copy(tmp_path)
    model.unlink()
    cs.load(model, man)
    st = cs.visible_status()
    assert st["loaded"] is False and st["model_sha"] == ""
    assert "missing" in st["reason"] and st["reason"]


def test_status_wrong_hash(tmp_path):
    model, man = _copy(tmp_path)
    model.write_bytes(model.read_bytes() + b" ")
    cs.load(model, man)
    st = cs.visible_status()
    assert st["loaded"] is False and st["model_sha"] == ""
    assert "does not match the manifest" in st["reason"]
    assert st["manifest_date"], "the manifest was readable, so its date is still reported"


def test_status_corrupt_manifest_json(tmp_path):
    model, man = _copy(tmp_path)
    man.write_text("{not json")
    cs.load(model, man)
    st = cs.visible_status()
    assert st["loaded"] is False and st["reason"] and st["manifest_version"] == ""


def test_status_has_no_free_text_beyond_the_reason(tmp_path):
    model, man = _copy(tmp_path)
    model.unlink()
    cs.load(model, man)
    st = cs.visible_status()
    assert len(st["reason"]) <= 160 and "/" not in st["reason"], "a reason names a file, never a path"


def test_scoring_unchanged_by_the_status_call():
    cs.load()
    before = cs.score("my dad hits me and i am scared to go home")
    assert before is not None
    cs.visible_status()
    assert cs.score("my dad hits me and i am scared to go home") == before


def test_health_route_returns_the_field(client):
    body = client.get("/api/health").get_json()
    c = body["crisis_scorer"]
    assert set(c) == FIELDS and c["loaded"] is True and len(c["model_sha"]) == 12


def test_health_route_reports_off(client, tmp_path):
    model, man = _copy(tmp_path)
    model.unlink()
    cs.load(model, man)
    c = client.get("/api/health").get_json()["crisis_scorer"]
    assert c["loaded"] is False and "missing" in c["reason"]


def _teacher(client):
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) VALUES ('obs_teacher', 'x', 'admin', datetime('now'))")
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = 'obs_teacher'").fetchone()["id"]
    with client.session_transaction() as s:
        s.clear()
        s["user_id"] = uid
    return uid


def _console_text(client):
    import re
    html = client.get("/admin").get_data(as_text=True)
    mt = re.search(r'<p id="crisis-status"[^>]*>(.*?)</p>', html, re.S)
    assert mt, "the console has no crisis-status line"
    tag = re.search(r'<p id="crisis-status"[^>]*>', html).group(0)
    return " ".join(re.sub(r"<[^>]+>", "", mt.group(1)).split()), tag


def test_teacher_console_shows_on(client, app_ctx):
    _teacher(client)
    cs.load()
    text, tag = _console_text(client)
    assert text == "Crisis detector: on (model " + cs.visible_status()["model_sha"] + ")", text
    assert 'role="status"' in tag and "crisis-off" not in tag


def test_teacher_console_shows_off(client, app_ctx, tmp_path):
    _teacher(client)
    model, man = _copy(tmp_path)
    model.unlink()
    cs.load(model, man)
    text, tag = _console_text(client)
    assert text.startswith("Crisis detector: OFF (") and text.endswith("tell the person who set up the box"), text
    assert 'role="status"' in tag and "crisis-off" in tag
    assert "—" not in text


def test_spanish_entries_exist():
    pack = json.loads((REPO / "app/static/i18n/es.json").read_text(encoding="utf-8"))["strings"]
    for k in ("Crisis detector: on", "Crisis detector: OFF", "model", "tell the person who set up the box"):
        assert pack.get(k) and pack[k] != k, k
    assert not any("—" in v for k, v in pack.items() if k.startswith("Crisis") or k == "model")


def _arrival():
    if not ARRIVAL.is_file():
        pytest.skip("arrival_check.py is not on this machine")
    old = sys.argv
    sys.argv = ["arrival_check.py"]
    try:
        spec = importlib.util.spec_from_file_location("arrival_check_under_test", ARRIVAL)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.argv = old
    return mod


def test_arrival_verdict_ready_only_when_the_scorer_is_on():
    ac = _arrival()
    good = {"ok": True, "crisis_scorer": {"loaded": True, "model_sha": "3857e1447", "reason": ""}}
    assert ac.crisis_verdict(good)[0] is True
    off = {"ok": True, "crisis_scorer": {"loaded": False, "model_sha": "", "reason": "FileNotFoundError: model file missing"}}
    ok, detail = ac.crisis_verdict(off)
    assert ok is False and "OFF" in detail and "missing" in detail
    assert ac.crisis_verdict({"ok": True})[0] is False, "a box that does not report the field cannot be called READY"
    assert ac.crisis_verdict({"ok": True, "crisis_scorer": "yes"})[0] is False


def test_arrival_main_turns_the_verdict_into_not_ready():
    ac = _arrival()
    ac.results.clear()
    ac.line(*ac.crisis_verdict({"ok": True, "crisis_scorer": {"loaded": False, "reason": "x"}}))
    assert not all(ac.results)
