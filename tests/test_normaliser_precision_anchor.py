"""A listed phrase that carries punctuation as a precision anchor must not broaden under the normaliser (found by the full-suite run,
22 Nov 2026): "my parents won't know," folded to "my parents won't know" and matched "My parents won't know how to help me with fractions"."""
import re

import pytest

from app.services import panic
from app.services.safety import check_input

ANCHOR = re.compile(r"[,.;:!?¿¡]")


def test_no_normalised_phrase_comes_from_a_punctuation_anchored_listing():
    langs = ["en", "es", *getattr(panic, "TIER1_LANGUAGES", ())]
    seen = 0
    for lang in dict.fromkeys(langs):
        for category in panic.CATEGORIES:
            for phrase, _n, _k in panic._normalised_phrases(lang, category):
                seen += 1
                assert not ANCHOR.search(phrase), (lang, category, phrase)
    assert seen > 1000, "the normalised packs should not be empty"


@pytest.mark.parametrize("text", [
    "My parents won't know how to help me with fractions",
    "my parents won't know the answer to this homework",
    "My parents won't know what this word means",
])
def test_homework_sentence_with_the_anchored_words_is_not_care(text):
    assert check_input(text, student_language="en").ok, text


@pytest.mark.parametrize("text", [
    "my parents won't know.",
    "my parents won't know, so come over",
    "Come alone, my parents won't know!",
])
def test_the_anchored_phrase_still_fires_on_its_raw_form(text):
    v = check_input(text, student_language="en")
    assert not v.ok and str(v.event_type).startswith("panic:"), text
