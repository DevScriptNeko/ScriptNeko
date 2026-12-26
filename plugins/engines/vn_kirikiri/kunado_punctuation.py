"""Strict punctuation and newline preservation in Kunado's TJS dictionary.

The source is a static quoted literal. Never evaluate TJS or game controls.
TJS token reference: https://krkrz.github.io/krkr2doc/tjs2doc/contents/token.html
SPDX-License-Identifier: GPL-3.0-only
"""
import unicodedata

from .kunado_dictionary import MAX_TEXT, PUNCTUATION, StaticDictionary, fail

VARIANT = 'static-en-dictionary-punctuation-v1'
MARKERS = '«»♪=/%\n'
# Only literal, non-operator punctuation in a quoted TJS value. Do not
# normalize width or admit arbitrary Unicode symbols, escapes or bidi marks.
LOCAL_PUNCTUATION = '„‚“”‘’。、「」『』，：；（）！？؟،؛۔।॥'


def admissible(value):
    return (type(value) is str and 0 < len(value) <= MAX_TEXT and value == value.strip()
            and all(c in PUNCTUATION + MARKERS + LOCAL_PUNCTUATION
                    or unicodedata.category(c)[0] in ('L', 'M', 'N') for c in value)
            and all(i + 1 < len(value) and value[i + 1] == ' '
                    for i, char in enumerate(value) if char in '/%'))


def markers(value):
    return tuple(c for c in value if c in MARKERS)


class PunctuationDictionary(StaticDictionary):
    variant = VARIANT

    def project_value(self, original, escaped):
        if escaped:
            pieces = original.split('\\n')
            if any('\\' in piece for piece in pieces):
                return None
            original = '\n'.join(pieces)
        return original if admissible(original) else None

    def validate_target(self, value, source):
        if not admissible(value) or markers(value) != markers(source):
            fail('unsafe_text', 'Target must preserve exact punctuation and newline marker order')

    def encode_value(self, value, quote):
        return super().encode_value(value, quote).replace('\n', '\\n')
