# SPDX-License-Identifier: GPL-3.0-only
"""Seven Days system alerts. Only literals inside the pinned calls are editable."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit
from .seven_days_config_ui import encoding, valid_value


# One-based physical row, quote ordinal, immutable prefix and suffix widths,
# width of each non-final chunk. TJS joins adjacent quoted literals. Preserve
# the split deterministically so replaying the net edits always gives the
# exact native bytes, even after several intermediate translations.
_WRITE = ((0, 0, 0, 0, 25), (1, 0, 0, 0, None))
_SLOTS = {
    'en-launch': ((178, ((0, 0, 1, 0, None),)),),
    'ja-copy': ((789, _WRITE),),
    'ja-audio': ((768, ((0, 0, 0, 0, None),)), (898, ((0, 0, 0, 0, None),))),
    'ja-save-errors': (
        (1944, _WRITE), (1972, _WRITE),
        (2036, ((0, 0, 0, 0, None),)), (2036, ((0, 1, 0, 0, None),)),
        (2056, ((0, 0, 0, 0, 12), (1, 0, 0, 0, 20), (2, 0, 0, 1, None))),
        (2058, ((0, 2, 0, 0, None),)),
    ),
}
DIALECTS = frozenset(_SLOTS)
ROUTES = {(3390, 'en'): 'en-launch', (2290, 'ja'): 'ja-copy',
          (2297, 'ja'): 'ja-audio', (3395, 'ja'): 'ja-save-errors'}
_SHAPE = {
    'ja-copy': '6420678549a6aadf8c64db014304fba1f8e47a9f5b7fe86ddfc1400b3d9cdc2a',
    'ja-audio': '98de1f4123a57e59afa287698395a62f04f4daae05989968a34f997c8a85c5a3',
    'en-launch': 'a9bb53ff956919c2ac58088190e744c93d96ef3a2a32260b04b9ab8f0a789709',
    'ja-save-errors': 'ce5ae938c1291ecced6476417427a7ffefd6bedf01759a64a9e99f97ae01c586',
}
_LITERAL = re.compile(r'"([^"\\\r\n]*)"')


def _require(ok):
    if not ok:
        raise FormatError('structure', 'Seven Days system alert, fixed token or layout changed')


def _chunks(value, row, slots):
    _require(valid_value(value, ()))
    if row == 898:
        _require(value.count('totalNumSEBuf') == 1)
    parts = []
    for *_, width in slots:
        parts.append(value[:width])
        value = value[width:]
    return tuple(parts)


def parse(raw, dialect):
    _require(type(raw) is bytes and len(raw) <= 512 * 1024 and raw.startswith(b'\xff\xfe'))
    try:
        text = raw[2:].decode('utf-16-le')
    except UnicodeError as exc:
        raise FormatError('encoding', 'Invalid UTF-16LE Seven Days system alert') from exc
    _require('\0' not in text and '\ufeff' not in text)
    lines = text.splitlines(keepends=True)
    units, layout = [], []
    for row, slots in _SLOTS[dialect]:
        parts, spans = [], []
        for offset, ordinal, head, tail, _ in slots:
            number = row - 1 + offset
            _require(number < len(lines))
            quotes = tuple(_LITERAL.finditer(lines[number]))
            _require(ordinal < len(quotes))
            start, end = quotes[ordinal].span(1)
            start += head
            end -= tail
            _require(start <= end)
            parts.append(lines[number][start:end])
            spans.append((number, start, end))
        value = ''.join(parts)
        _require(tuple(parts) == _chunks(value, row, slots))
        units.append(Unit(f'ui-{dialect}-{row}-{slots[0][1]}', value, order=len(units)))
        layout.append(tuple(spans))
    for spans in reversed(layout):
        for number, start, end in reversed(spans):
            line = lines[number]
            lines[number] = line[:start] + '\0' + line[end:]
    _require(sha256(encoding(lines)).hexdigest() == _SHAPE[dialect])
    return Document('vn_kirikiri:kag', raw, tuple(units), tuple(layout))


def render(document, translations, dialect):
    from .scenario import KagScenario

    _require(type(document) is Document and isinstance(translations, Mapping))
    before = parse(document.raw, dialect)
    _require(document == before and document.state == before.state)
    edits = KagScenario._capture_targets(translations, {u.key: u.source for u in before.units})
    _require(document == before and document.state == before.state)
    lines = before.raw[2:].decode('utf-16-le').splitlines(keepends=True)
    for unit, spans, (row, slots) in reversed(tuple(zip(before.units, before.state, _SLOTS[dialect], strict=True))):
        if unit.key in edits:
            parts = _chunks(edits[unit.key], row, slots)
            for (number, start, end), part in zip(spans, parts, strict=True):
                line = lines[number]
                lines[number] = line[:start] + part + line[end:]
    result = encoding(lines)
    fresh = parse(result, dialect)
    _require(fresh.units == tuple(replace(u, source=edits.get(u.key, u.source)) for u in before.units))
    return result
