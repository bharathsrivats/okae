"""Library rows for reference collections (Wikipedia, Wiktionary from Kiwix) have no PDF behind them.

Found on 2026-11-15 in a headless walk of the box: five rows linked to /api/pdf/<name>, which answers
with a "no local PDF" page. The row must render the title as plain text for type "reference" and keep
the link for every other type.
"""
from pathlib import Path

JS = (Path(__file__).resolve().parent.parent / "app/static/js/library.js").read_text(encoding="utf-8")


def _row_function() -> str:
    start = JS.index("function renderSourceRow")
    return JS[start:start + 3500]


def test_reference_rows_are_not_links():
    body = _row_function()
    assert 's.type === "reference"' in body
    # the link form is only reachable when the row is not a reference collection
    assert "noPdf\n    ? `<span" in body
    assert ": `<a href=\"${localHref}\"" in body


def test_reference_row_tooltip_does_not_promise_a_pdf():
    body = _row_function()
    assert "there is no PDF to open" in body
