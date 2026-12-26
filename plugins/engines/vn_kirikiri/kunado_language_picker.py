# SPDX-License-Identifier: GPL-3.0-only
"""Shared Kunado picker captions in one stock UTF-16LE document.

Only literal interiors at the eight reviewed positions can change. Masking
them must recover the exact pre-reviewed structure, including the hidden
language, button-to-locale assignments, conditions, and all other statements.
"""
from collections.abc import Mapping
from hashlib import sha256
from unicodedata import category

from scriptneko.sdk import Document, FormatError, Unit
from .kunado_punctuation import LOCAL_PUNCTUATION


VARIANT = 'kunado-language-picker-v1'
PATH = 'macro/YesNoDialogLayer.ks'
TABLE = '_languagePicker'
_BOM = b'\xff\xfe'
_MASKED = '9f2e84406aec464e19c7f5c1dc803d88a00b6a4aa8ccd08519ddc02920fec45d'
# Line numbers are 1-based. The first unit accepts the scanner's target probes.
_FIELDS = (
    ('picker-heading', 56, (700,)),
    ('picker-confirm', 12, (697,)),
    ('picker-en', 24, (739, 743)),
    ('picker-zh-TW', 24, (753, 757)),
    ('picker-zh-CN', 24, (766, 770)),
)


def _require(ok, reason='integrity'):
    if not ok:
        raise FormatError(reason, 'Expected only the reviewed Kunado language picker captions')


def _valid(value, limit):
    return (type(value) is str and 0 < len(value) <= limit and value == value.strip()
            and any(category(c)[0] in 'LN' for c in value)
            and all(ord(c) < 0x10000 and (c in ' .,!?-' + LOCAL_PUNCTUATION or category(c)[0] in 'LMN')
                    for c in value))


def _encode(lines):
    return _BOM + '\r\n'.join(lines).encode('utf-16-le')


def _lines(raw):
    _require(type(raw) is bytes and len(raw) <= 96 * 1024 and raw.startswith(_BOM), 'encoding')
    try:
        lines = raw[2:].decode('utf-16-le', 'strict').split('\r\n')
    except UnicodeError as error:
        raise FormatError('encoding', 'Invalid Kunado picker UTF-16LE') from error
    _require(len(lines) == 1445 and not lines[-1])
    return lines


def parse(raw, format_id):
    lines = _lines(raw)
    units = []
    for key, limit, rows in _FIELDS:
        seen = set()
        for row in rows:
            parts = lines[row-1].split('"')
            _require(len(parts) == 3 and _valid(parts[1], limit), 'unsafe_text')
            seen.add(parts[1])
            lines[row-1] = parts[0] + '""' + parts[2]
        _require(len(seen) == 1)
        units.append(Unit(key, seen.pop(), order=len(units)))
    _require(sha256(_encode(lines)).hexdigest() == _MASKED)
    _require(len({u.source.casefold() for u in units[2:]}) == 3, 'ambiguous')
    return Document(format_id, raw, tuple(units), sha256(raw).digest())


def render(document, translations, format_id):
    _require(type(document) is Document and isinstance(translations, Mapping)
             and len(translations) <= len(_FIELDS), 'contract')
    original = parse(document.raw, format_id)
    _require(original == document and type(document.state) is bytes and document.state == original.state, 'snapshot')
    updates = dict(translations)
    known = {unit.key: unit.source for unit in original.units}
    _require(all(type(key) is str and key in known for key in updates), 'unknown_key')
    lines = _lines(document.raw)
    for key, limit, rows in _FIELDS:
        if key not in updates:
            continue
        value = updates[key]
        _require(_valid(value, limit), 'unsafe_text')
        for row in rows:
            left, _, right = lines[row-1].split('"')
            lines[row-1] = left + '"' + value + '"' + right
    raw = _encode(lines)
    fresh = parse(raw, format_id)
    _require({unit.key: unit.source for unit in fresh.units} == {**known, **updates})
    return raw
