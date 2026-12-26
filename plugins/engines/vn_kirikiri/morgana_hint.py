# SPDX-License-Identifier: GPL-3.0-only
"""Single literal used by ExtendedHistoryLayer. Never evaluate the TJS source."""
from hashlib import sha256
import re
import unicodedata


PATH = 'system/Override.tjs'
KEY = 'ui-history-close-hint'
_TEMPLATES = frozenset({
    '5f685e12e50375bfbaf81171780151e2b6db454aa2b066890bb7f9cb2d66d6e3',
    '4e1b7f87e7168e472a815826bd23a51d67ec840f386c343c02dc63fc87d0ca25',
    'fab4c7b6308de1195704675b3ea4891231e92311595f269342a5d8c6f08ca8e0',
})
_HINT = re.compile(r'^;closeButtonHint = "([^"\\\r\n]{1,96})";\r$', re.MULTILINE)


def literal(value):
    return (type(value) is str and 0 < len(value) <= 96 and value == value.strip()
            and any(c.isalnum() for c in value) and value.isprintable()
            and all(c in ' .,:!?()-–—…。、！？：，（）' or unicodedata.category(c)[0] in 'LMN'
                    for c in value))


def match(text):
    if len(text) > 8192 or '\0' in text or text.count(';closeButtonHint = "') != 1:
        return None
    hit = _HINT.search(text)
    if not hit or not literal(hit[1]):
        return None
    left, right = hit.span(1)
    skeleton = text[:left] + '\0' + text[right:]
    if sha256(skeleton.encode('utf-8')).hexdigest() in _TEMPLATES:
        return left, right, False
    return None
