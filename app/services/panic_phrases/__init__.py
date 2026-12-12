"""Per-language panic-phrase libraries.

Each module in this package defines a PHRASES dict of category → tuple of
phrases, plus an optional REPLIES dict of category → care-first message.
The English module is the canonical reference; other languages are
contributor-translated and may have smaller phrase coverage.

Adding a new language:
  1. Copy en.py to <iso>.py (e.g., ta.py for Tamil).
  2. Translate the phrases category-by-category.
  3. Translate the REPLIES (care-first messages).
  4. Append the new ISO code to TIER1_LANGUAGES in panic.py.
  5. Open a PR. Native speakers please review!
"""
