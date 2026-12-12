"""Cut a reply that hit the token limit back to its last complete sentence.

A reply that stops at the generation cap ends mid-word ("This is why you"),
which reads as a broken tutor to a child. The model's teaching content is not
touched: only the dangling fragment after the last finished sentence is dropped,
and only when that keeps at least half the reply. Math (`$...$`, `$$...$$`),
code fences and unfinished list lines are never cut inside.
"""
from __future__ import annotations

import re

_DANGLING_MARKER = re.compile(r"(?:\n|^)[ \t]*(?:\d{1,2}[.)]|[-*\u2022])[ \t]*$")
_END = re.compile(r'[.!?…](?:["\')\]*_`]*)(?=\s|$)')
# The text itself ends with sentence punctuation (and closing quotes or emphasis). Checking the last few characters with
# _END was not enough: ". F" (a full stop, a space, one stray letter) matched it and the fragment stayed on screen.
_ENDS = re.compile(r'[.!?…]["\')\]*_`]*$')


def _unbalanced(s: str) -> bool:
    return s.count("```") % 2 == 1 or s.count("$$") % 2 == 1 or s.replace("$$", "").count("$") % 2 == 1


def trim_to_sentence(text: str, *, min_keep: float = 0.5) -> str:
    """Return text cut after its last complete sentence, else text plus an ellipsis."""
    if not text:
        return text
    body = text.rstrip()
    # A list number or bullet with nothing after it ("...water.\n\n3.") is a cut
    # mid-list, not a finished sentence: drop the dangling marker first.
    stripped = _DANGLING_MARKER.sub("", body).rstrip()
    if stripped != body:
        body = stripped
        text = body
    if _ENDS.search(body) or body.endswith(("```", "$$")):
        return text
    ends = [m.end() for m in _END.finditer(body)]
    for cut in reversed(ends):
        # "3." that opens a list item is not a finished sentence: drop the bare
        # marker and require the text before it to end properly.
        head = _DANGLING_MARKER.sub("", body[:cut]).rstrip()
        if not head or not _ENDS.search(head):
            continue
        if _unbalanced(head):
            continue
        if len(head) >= min_keep * len(body):
            return head
        break
    return body + " …"
