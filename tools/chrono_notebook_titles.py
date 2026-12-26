# SPDX-License-Identifier: GPL-3.0-only
"""Explicit data-only helper for three notebook titles, outside automatic import.

The title is passed to the three button surfaces by the notebook drawing
macro. Whether the story actually unlocks a particular note is unknown.
Only use after checking the exact original XP3 and notebook member.
"""
from collections.abc import Mapping
from hashlib import sha256
import re
import unicodedata

from scriptneko.sdk import FormatError

MEMBER = 'macro/notebook.tjs'
_ORIGINAL = '86760e4b38370212b3fc587d723af6f2015b1ff3be1dad53f4f354a2aa352ab9'
_MASK = '4f567db5d8f3c10e29d1f914a91dfad6119fe334c81e321817aaf286565ae6c8'
_TITLE = re.compile(r'(?<=title : ")[^"\r\n]{1,80}(?=")')


def _literal(title):
    if (type(title) is not str or not 1 <= len(title) <= 80 or title != title.strip()
            or not title[0].isalnum()
            or any(unicodedata.category(c)[0] not in 'LMN' and c not in ' .,-:!?()、。！？：–—' for c in title)):
        raise FormatError('text', 'Expected a short literal notebook title')
    return title


def _read(raw):
    if type(raw) is not bytes or len(raw) > 2048 or not raw.startswith(b'\xff\xfe'):
        raise FormatError('encoding', 'Expected the reviewed notebook encoding')
    try:
        text = raw[2:].decode('utf-16-le')
    except UnicodeError as exc:
        raise FormatError('encoding', 'Invalid notebook encoding') from exc
    if '\0' in text or sha256(_TITLE.sub('\0', text).encode()).hexdigest() != _MASK:
        raise FormatError('structure', 'Unexpected notebook table or non-title changes')
    matches = tuple(_TITLE.finditer(text))
    if len(matches) != 3:
        raise FormatError('structure', 'Expected the three original title slots')
    return text, matches, tuple(_literal(m[0]) for m in matches)


def read_titles(raw, *, original=False):
    """Read slot 0, 1 and 2 in array order. Optional original check for first import."""
    titles = _read(raw)[2]
    if original and sha256(raw).hexdigest() != _ORIGINAL:
        raise FormatError('structure', 'Unexpected original notebook identity')
    return titles


def render_titles(raw, changes):
    """Transform a member supplied in memory. Do not write to the install."""
    text, matches, before = _read(raw)
    if not isinstance(changes, Mapping) or any(type(i) is not int or i not in (0, 1, 2) for i in changes):
        raise FormatError('text', 'Specify zero-based notebook title indices')
    after = tuple(_literal(changes.get(i, old)) for i, old in enumerate(before))
    if after == before:
        return raw
    for m, new in reversed(tuple(zip(matches, after, strict=True))):
        text = text[:m.start()] + new + text[m.end():]
    result = b'\xff\xfe' + text.encode('utf-16-le')
    if read_titles(result) != after:
        raise FormatError('structure', 'Notebook title roundtrip mismatch')
    return result
