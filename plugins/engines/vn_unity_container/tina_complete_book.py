"""Native Tina Text-column strings with frozen escaped newline packets.

Voice labels remain exact native path prefixes, including the generic mob group.
No inferred character names or game implementation is included.
SPDX-License-Identifier: GPL-3.0-only
"""

import re
import unicodedata

from scriptneko.sdk import FormatError
from .freeze import configuration
from .tina_book import TinaAdvBook

VARIANT = "tina-adv-import-book-protected-newlines-en-v1"
FORMAT = "vn_unity_container:tina-complete-adv-book"
VOICE = re.compile(r"(kanna|jin|emi|sakura|kou|mob)/[A-Za-z0-9_]{1,96}\.(?:ogg|wav)")


def safe(value):
    if type(value) is not str or not 0 < len(value) <= 65536 or not value.strip():
        return False
    literal = value.replace("\\n", "")
    return not any(
        c in "[]<>\\{}#@|^~"
        or unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp")
        for c in literal
    )


class TinaCompleteBook(TinaAdvBook):
    format_id = FORMAT

    @staticmethod
    def validate_config(config):
        try:
            actual = configuration(config)
        except ValueError as error:
            raise FormatError(
                "config", "Invalid native Tina book configuration"
            ) from error
        if dict(actual) != {"variant": VARIANT}:
            raise FormatError(
                "config", "Select the exact protected-newline Tina book variant"
            )

    @staticmethod
    def _parse(raw):
        return TinaAdvBook._parse(
            raw, predicate=safe, voice_pattern=VOICE, format_id=FORMAT
        )

    @staticmethod
    def valid_target(value, source):
        return safe(value) and value.count("\\n") == source.count("\\n")
