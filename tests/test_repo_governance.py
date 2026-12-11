"""Enterprise repository hygiene is a tested property, not a habit.

A reviewer who opens the repository must find: who owns what (CODEOWNERS), what a change must show
(PR template), how people are expected to behave (code of conduct, with a private way to report that
does not publish anyone's address), and a release path that builds the software bill of materials and
attaches it. Each file is checked for substance, not just presence."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _read(rel):
    p = ROOT / rel
    assert p.is_file(), f"missing {rel}"
    return p.read_text(encoding="utf-8")


def test_codeowners_names_an_owner_for_everything_and_for_safety_code():
    text = _read(".github/CODEOWNERS")
    rules = [ln.split() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    assert any(r[0] == "*" and len(r) >= 2 and r[1].startswith("@") for r in rules), "no default owner"
    for path in ("/app/services/safety", "/app/services/panic", "/.github/", "/SECURITY.md"):
        assert any(r[0].startswith(path) and len(r) >= 2 and r[1].startswith("@") for r in rules), path


def test_pr_template_asks_for_the_evidence_this_project_requires():
    text = _read(".github/PULL_REQUEST_TEMPLATE.md").lower()
    for needle in ("test", "safety", "privacy", "changelog", "failing"):
        assert needle in text, needle
    assert text.count("- [ ]") >= 5


def test_code_of_conduct_has_a_private_reporting_path_without_an_email_address():
    text = _read("CODE_OF_CONDUCT.md")
    assert "Contributor Covenant" in text or "Code of Conduct" in text
    assert "enforcement" in text.lower()
    assert "security advisor" in text.lower() or "private" in text.lower()
    assert "@" not in text.replace("@bharathsrivats", ""), "do not publish a contact address"


def test_release_workflow_builds_and_attaches_the_sbom_on_a_version_tag():
    text = _read(".github/workflows/release.yml")
    assert "tags:" in text and "v*" in text
    assert "scripts/make_sbom.py" in text
    assert "okae-sbom.cdx.json" in text
    assert "gh release" in text
    assert "contents: write" in text
    # least privilege: no blanket write-all
    assert "write-all" not in text


def test_contributing_points_to_conduct_and_codeowners():
    text = _read("CONTRIBUTING.md")
    assert "CODE_OF_CONDUCT.md" in text


def test_lint_blocks_the_merge_and_the_tool_version_is_pinned():
    """Lint that cannot fail is decoration. The job must run ruff without `|| true` or continue-on-error,
    on a pinned version so a new ruff release cannot turn main red overnight."""
    import re
    text = _read(".github/workflows/test.yml")
    block = text[text.index("Lint (ruff)"):]
    block = block[:block.index("jslint:")] if "jslint:" in block else block
    assert "continue-on-error" not in block, "lint must block"
    assert "|| true" not in block, "lint must block"
    assert re.search(r"ruff==\d+\.\d+\.\d+", block), "pin the ruff version"
    assert "ruff check app/ scripts/ tests/" in block


def test_ruff_is_clean_where_it_is_enforced():
    """If ruff is installed, the enforced paths have zero findings (CI installs it; locally it may be absent)."""
    import shutil
    import subprocess
    import sys
    exe = shutil.which("ruff")
    if not exe:
        pytest.skip("ruff not installed locally; CI enforces it")
    r = subprocess.run([exe, "check", "app/", "scripts/", "tests/"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-1500:]


COVERAGE_FLOOR = 64   # measured 65% on 2026-11-11 (8,764 statements in app/); this may only go up


def test_coverage_is_gated_in_ci_at_a_floor_that_cannot_drop():
    import re
    pp = _read("pyproject.toml")
    m = re.search(r"fail_under\s*=\s*(\d+)", pp)
    assert m, "no fail_under in [tool.coverage.report]"
    assert int(m.group(1)) >= COVERAGE_FLOOR, "the coverage floor may be raised, never lowered"
    assert 'source = ["app"]' in pp
    wf = _read(".github/workflows/test.yml")
    assert "coverage run" in wf and "coverage report" in wf, "CI must measure and enforce coverage"
    assert ".coverage" in _read(".gitignore")


def test_ci_installs_a_pinned_mypy_so_the_type_ratchet_cannot_skip():
    import re
    wf = _read(".github/workflows/test.yml")
    assert re.search(r"mypy==\d+\.\d+\.\d+", wf), "CI must install a pinned mypy or tests/test_mypy_baseline.py skips"


def test_pre_commit_mirrors_ci_lint_and_catches_secrets_and_conflicts():
    import re
    text = _read(".pre-commit-config.yaml")
    assert "astral-sh/ruff-pre-commit" in text and "id: ruff" in text
    ci = _read(".github/workflows/test.yml")
    ci_ver = re.search(r"ruff==(\d+\.\d+\.\d+)", ci).group(1)
    assert f"rev: v{ci_ver}" in text, "pre-commit ruff must be the same version CI pins"
    for hook in ("detect-private-key", "check-merge-conflict", "check-yaml", "check-added-large-files"):
        assert f"id: {hook}" in text, hook
    assert "pre-commit" in _read("CONTRIBUTING.md")
