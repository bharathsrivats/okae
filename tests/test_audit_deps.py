"""The dependency audit is a gate, not a habit: every known advisory is either triaged in
security/advisories.json or the audit fails.

Why: on 2026-11-11 pip-audit reported 35 advisories in the four hand-pinned ML packages. They are recorded as
not reachable at runtime, but nothing re-ran the audit, so a new advisory would have gone unseen, and nothing
tied each advisory to the reason it is tolerated. scripts/audit_deps.py compares a pip-audit report with the
triage file and fails closed: an unreadable or empty report is a failure, never a pass."""
import json
import re
from pathlib import Path

import pytest

from scripts import audit_deps as ad

ROOT = Path(__file__).resolve().parent.parent
TRIAGE = ROOT / "security" / "advisories.json"
SNAPSHOT = ROOT / "tests" / "fixtures" / "pip_audit_2026-11-11.json"


def _report(tmp_path, deps):
    p = tmp_path / "report.json"
    p.write_text(json.dumps({"dependencies": deps}), encoding="utf-8")
    return p


def _triage(tmp_path, advisories, classes=None):
    p = tmp_path / "triage.json"
    p.write_text(json.dumps({
        "classes": classes or {"A": {"status": "not_reachable_at_runtime", "justification": "x", "guards": ["t"]}},
        "advisories": advisories}), encoding="utf-8")
    return p


CLEAN = {"name": "flask", "version": "3.0.0", "vulns": []}
VULN = {"name": "torch", "version": "2.9.1", "vulns": [{"id": "PYSEC-1", "fix_versions": ["2.10.0"]}]}


def test_every_reported_advisory_triaged_passes(tmp_path, capsys):
    rc = ad.main(["--report", str(_report(tmp_path, [CLEAN, VULN])),
                  "--triage", str(_triage(tmp_path, {"PYSEC-1": {"package": "torch", "class": "A"}}))])
    assert rc == 0
    assert "1 advisor" in capsys.readouterr().out


def test_an_untriaged_advisory_fails_and_is_named(tmp_path, capsys):
    rc = ad.main(["--report", str(_report(tmp_path, [VULN])), "--triage", str(_triage(tmp_path, {}))])
    out = capsys.readouterr()
    assert rc == 1 and "PYSEC-1" in (out.out + out.err) and "torch" in (out.out + out.err)


def test_a_triage_entry_for_another_package_does_not_cover_it(tmp_path):
    rc = ad.main(["--report", str(_report(tmp_path, [VULN])),
                  "--triage", str(_triage(tmp_path, {"PYSEC-1": {"package": "numpy", "class": "A"}}))])
    assert rc == 1


def test_a_stale_triage_entry_is_reported_but_does_not_fail(tmp_path, capsys):
    rc = ad.main(["--report", str(_report(tmp_path, [CLEAN, VULN])),
                  "--triage", str(_triage(tmp_path, {"PYSEC-1": {"package": "torch", "class": "A"},
                                                     "PYSEC-OLD": {"package": "torch", "class": "A"}}))])
    assert rc == 0 and "PYSEC-OLD" in capsys.readouterr().out


@pytest.mark.parametrize("body", ["", "not json", "{}", '{"dependencies": []}', '{"dependencies": "x"}'])
def test_an_unreadable_or_empty_report_fails_closed(tmp_path, body):
    p = tmp_path / "report.json"
    p.write_text(body, encoding="utf-8")
    assert ad.main(["--report", str(p), "--triage", str(_triage(tmp_path, {}))]) == 2


def test_a_missing_report_fails_closed(tmp_path):
    assert ad.main(["--report", str(tmp_path / "nope.json"), "--triage", str(_triage(tmp_path, {}))]) == 2


def test_a_triage_entry_with_an_unknown_class_fails_closed(tmp_path):
    rc = ad.main(["--report", str(_report(tmp_path, [VULN])),
                  "--triage", str(_triage(tmp_path, {"PYSEC-1": {"package": "torch", "class": "Z"}}))])
    assert rc == 2


def test_the_real_triage_file_covers_what_pip_audit_reported_on_2026_11_11(capsys):
    assert ad.main(["--report", str(SNAPSHOT), "--triage", str(TRIAGE)]) == 0
    out = capsys.readouterr().out
    assert "35 advisor" in out and "4 package" in out, out


def test_every_class_in_the_real_triage_names_guards_that_exist():
    t = json.loads(TRIAGE.read_text(encoding="utf-8"))
    tests_src = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "tests").glob("test_*.py"))
    assert set(t["classes"]) == {a["class"] for a in t["advisories"].values()}, "an unused or undefined class"
    for name, c in t["classes"].items():
        assert c["status"] in ("not_reachable_at_runtime",), (name, c["status"])
        assert len(c["justification"]) > 60 and c["guards"], name
        for g in c["guards"]:
            assert re.search(rf"^def {re.escape(g)}\(", tests_src, re.M), f"class {name}: guard test {g} does not exist"
    assert t["residual_risks"], "the install-time download and the upgrade path must stay written down"


def test_the_audit_runs_on_a_schedule_with_a_pinned_tool():
    wf = (ROOT / ".github" / "workflows" / "audit.yml").read_text(encoding="utf-8")
    assert "schedule:" in wf and "cron:" in wf and "workflow_dispatch" in wf
    assert re.search(r"pip-audit==\d+\.\d+\.\d+", wf)
    assert "scripts/audit_deps.py" in wf and "requirements.lock" in wf
    assert "contents: read" in wf and "write" not in wf
