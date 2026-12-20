# SPDX-License-Identifier: GPL-3.0-only
"""Reversible literals for the authored Gahkthun font's private low codepoints."""

import re


VARIANT = 'gsc-modern-36-gahkthun-font-v2'
GLYPHS = dict(zip(range(0x10, 0x1a), 'çőéÉūàÜêáâ', strict=True))
REVERSED_GLYPHS = {value: chr(code) for code, value in GLYPHS.items()}
EXACT_MARKERS = frozenset((*range(1, 8), 11, 26))
MARKERS = {chr(value): f'[[GSC:{value:02X}]]' for value in EXACT_MARKERS}
MARKERS.update({'\x1b\x1c': '[[GSC:1B1C]]'})
REVERSED_MARKERS = {value: raw for raw, value in MARKERS.items()}
# Preserve observed Gahkthun caret sequences in order with native glyph markers.
# For ^d and ^s, retain the exact following digit run, including ambiguous tails.
TOKEN = re.compile(r'\^(?:[ds][0-9]+|[nNimb])?|\[\[GSC:[^\]\r\n]+\]\]|\\(?:[A-Za-z][0-9]*|.)|[\r\n\t]')
FIND_RESERVED = re.compile(r'\[\[GSC:', re.IGNORECASE)
MARKER_TOKEN = re.compile(r'\[\[GSC:[0-9A-F]+\]\]')


def render_text(raw):
    try:
        value = raw.decode('cp932', errors='strict')
    except UnicodeError:
        return None
    if FIND_RESERVED.search(value):
        return None
    value = value.replace('\x1b\x1c', MARKERS['\x1b\x1c'])
    value = ''.join(GLYPHS.get(ord(char), MARKERS.get(char, char)) for char in value)
    if any(ord(char) < 32 and char not in '\t\r\n' or ord(char) == 127 for char in value):
        return None
    if not MARKER_TOKEN.sub('', value).strip():
        return None
    return value


def invalid_edit(proposed, original):
    return (not MARKER_TOKEN.sub('', proposed).strip()
            or any(ord(char) < 32 and char not in '\t\r\n' or ord(char) == 127 for char in proposed)
            or TOKEN.findall(proposed) != TOKEN.findall(original)
            or FIND_RESERVED.search(TOKEN.sub('', proposed)) is not None)


def encode_text(text):
    value = MARKER_TOKEN.sub(lambda match: REVERSED_MARKERS[match.group()], text)
    return ''.join(REVERSED_GLYPHS.get(char, char) for char in value).encode('cp932', errors='strict')
