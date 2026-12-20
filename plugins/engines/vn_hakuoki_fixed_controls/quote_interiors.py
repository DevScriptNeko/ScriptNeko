# SPDX-License-Identifier: GPL-3.0-only
"""Exact Edo quote glyph boundaries and stock-only width-preserving punctuation."""
from collections import Counter
import re

from .native_stcm import fail
from .punctuation_admission import ADMITTED
from .punctuation_dialogue import EnglishStoryPunctuation
from .quote_interior_admission import QUOTED

FORMAT = "vn_hakuoki_fixed_controls:edo-exact-english-story-quote-interiors"
WRAPPED = re.compile(r"(['”]?)([.?!]{1,16})(['”]?)")


class EdoQuoteInteriors(EnglishStoryPunctuation):
    format_id = FORMAT
    replacement_error = "Replacement must preserve quote glyphs and the native punctuation advance"
    admission = {"edo": {pin: marks + QUOTED.get(pin, ()) for pin, marks in ADMITTED["edo"].items()}}

    def validate_config(self, config):
        if dict(config) != {"edition": "edo"}:
            fail("config", "Select the exact Edo English quote punctuation recipe")

    def valid_fragment(self, value):
        return WRAPPED.fullmatch(value) is not None

    def valid_replacement(self, source, value):
        before, after = WRAPPED.fullmatch(source), WRAPPED.fullmatch(value)
        if before is None or after is None:
            return False
        old_open, old_body, old_close = before.groups()
        new_open, new_body, new_close = after.groups()
        if not (old_open or old_close):
            return not (new_open or new_close)
        return (old_open, old_close, Counter(old_body)) == (new_open, new_close, Counter(new_body))
