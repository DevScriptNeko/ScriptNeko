# SPDX-License-Identifier: GPL-3.0-only
"""English save-page captions following the first label of five known scripts."""
from hashlib import sha256
import re
import unicodedata

from scriptneko.sdk import FormatError

# Hash of the UTF-8 header including comments, label and exact separator.
# The opening labels and script identifiers are never translation fields.
_FIRST = '547b9e502cfb8a9618cc0caf3e21efa417ea6ba103109190e02b09277a234ec4'
_HEADERS = frozenset((
    _FIRST,
    '2256f39744a38b199c15d730b835f5e34b8edae20df1d3a9962e21ac53caf0af',
    'b02770000b82e3198c716a5e67143a037383c5587c9eeed9ab88d58e6c650f4e',
    'fdf14ce675eedf4d1cee926f24e9ed306f5f3f9448d279a7ba219fabbe856356',
    '753ad93a40b1c8e4edbafd4fe7baa4f8b7b3c06a0f9e7a22be3b52ccc567b468',
))
_HEADER = re.compile(r'(?:;[^\r\n]{0,255}\r\n){3,4}\*[^|\r\n]{1,48}\|')
_CALL = '26d67f117513149626a434b5a7647188fab92d5d5a681281c47648bb41010b30'


def _header(text):
    match = _HEADER.match(text)
    if not match:
        raise FormatError('syntax', 'Expected the opening KAG save label')
    return match.end(), sha256(match[0].encode()).hexdigest()


def literal(value):
    # MainWindow.onLabel treats a leading ampersand as an expression.
    # This field is for a short literal name, never a command or markup.
    if (not 1 <= len(value) <= 96 or value != value.strip()
            or not value[0].isalnum()
            or any(unicodedata.category(c)[0] not in 'LMN' and c not in " '-’·,.:!?()，。！？、：–—"
                   for c in value)):
        raise FormatError('text', 'Expected a literal single-line save caption')
    return value


def caption(text):
    start, digest = _header(text)
    end = text.find('\r\n', start, start + 98)
    if digest not in _HEADERS or end < 0:
        raise FormatError('structure', 'Unexpected Chrono chapter header or separator')
    return start, end, literal(text[start:end])


def speaker_line(text, lines):
    # One direct macro invocation additionally passes a numbered attribute.
    # The NPC caption still comes from its literal id. Match only the exact
    # command and row in this edition, never an arbitrary numbered argument.
    if (_header(text)[1] == _FIRST and len(lines) > 1551
            and sha256(lines[1550].encode()).hexdigest() == _CALL):
        return 1551
    return None
