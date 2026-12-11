"""Release notes come from CHANGELOG.md, not from commit titles.

A tag v1.2.3 publishes the CHANGELOG section headed "## 1.2.3" (a date or text after the number is allowed);
if there is none, the top "## Unreleased" section. An empty or missing section fails the release closed, so a
release can never go out with blank notes."""
import pytest

from scripts import release_notes as rn

LOG = """# Changelog

## Unreleased: since v4.3

Body of the unreleased work.

### Safety
- one

## 4.4.0 (2026-11-13)

Body of 4.4.0.

## v2.2 | 2026

old
"""


def test_the_section_for_the_tag_is_returned_without_its_neighbours():
    out = rn.extract(LOG, "4.4.0")
    assert "Body of 4.4.0." in out and "old" not in out and "Unreleased" not in out


def test_a_tag_with_a_v_prefix_matches():
    assert "Body of 4.4.0." in rn.extract(LOG, "v4.4.0")


def test_without_a_matching_section_the_unreleased_section_is_used():
    out = rn.extract(LOG, "9.9.9")
    assert "Body of the unreleased work." in out and "### Safety" in out and "Body of 4.4.0." not in out


@pytest.mark.parametrize("text", ["", "# Changelog\n", "# Changelog\n\n## 1.0.0\n\n\n## 0.9\nx\n"])
def test_a_missing_or_empty_section_fails_closed(text):
    with pytest.raises(rn.NoNotes):
        rn.extract(text, "1.0.0")


def test_the_cli_writes_the_file_and_returns_2_on_failure(tmp_path):
    log = tmp_path / "CHANGELOG.md"
    log.write_text(LOG, encoding="utf-8")
    out = tmp_path / "notes.md"
    assert rn.main(["--changelog", str(log), "--tag", "v4.4.0", "--out", str(out)]) == 0
    assert "Body of 4.4.0." in out.read_text(encoding="utf-8")
    log.write_text("# Changelog\n", encoding="utf-8")
    assert rn.main(["--changelog", str(log), "--tag", "v4.4.0", "--out", str(out)]) == 2


def test_the_release_workflow_uses_it_and_the_real_changelog_has_notes():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    wf = (root / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "scripts/release_notes.py" in wf and "--notes-file" in wf and "--generate-notes" not in wf
    assert len(rn.extract((root / "CHANGELOG.md").read_text(encoding="utf-8"), "v1.0").split()) >= 5   # the latest release; "Unreleased" is empty right after a tag
