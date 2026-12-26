# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed English title links, their literal tooltips and a shared system menu.

Protect the entire script outside the ordinary KAG spans and 20 pinned fields.
Commands and expressions inside link tags are never evaluated or rewritten.
"""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256

from scriptneko.sdk import Document, FormatError, Unit

from . import kag_wrap
from .kag_ioce import _literal


_MASK = '3687224fd48ac5627dff449588c828f89bb8e34452b6033d1ba69d7d62910ccc'
_MACRO = (279, 281, 283, 285, 287)
_VISIBLE = (514, 515, 516, 517, 518, 520, 845, 862, 863, 867)
_ORDINARY = 76
_MAX = 512 * 1024


@dataclass(frozen=True)
class _State:
    digest: str
    encoding: str
    extras: tuple


def _require(ok):
    if not ok:
        raise FormatError('structure', 'Expected the reviewed Collage title and menu layout')


def _inspect(raw, encoding):
    from .scenario import KagScenario

    _require(type(raw) is bytes and len(raw) <= _MAX)
    text, bom = kag_wrap._decode(raw, encoding)
    _require('\0' not in text)
    base = KagScenario().parse(raw, {'variant': 'kag-text-v1', 'encoding': encoding})
    _require(len(base.units) == len(base.state.spans) == _ORDINARY)
    slots = []
    ordinary = {}
    for unit, (key, a, b, _) in zip(base.units, base.state.spans, strict=True):
        _require(key == unit.key and '\\' not in unit.source)
        slots.append((a, b, unit))
        ordinary[a, b] = key

    extras = []

    def add(key, a, b):
        value = text[a:b]
        _literal(value)
        slots.append((a, b, Unit(key, value, order=0)))
        extras.append((key, a, b))

    offset = 0
    for i, line in enumerate(text.split('\n'), 1):
        if i in _MACRO or i in _VISIBLE:
            marker = ' hint="'
            opening = line.find(marker)
            _require(opening >= 0 and '[link ' in line[:opening])
            start = opening + len(marker)
            stop = line.find('"]', start)
            _require(stop > start)
            add(f'collage-hint-{i}', offset + start, offset + stop)
            start = stop + 2
            end = line.rfind('[endlink]')
            _require(end > start)
            if i in _MACRO:
                add(f'collage-label-{i}', offset + start, offset + end)
            else:
                _require((offset + start, offset + end) in ordinary)
        offset += len(line) + 1
    _require(len(extras) == 2 * len(_MACRO) + len(_VISIBLE))
    parts, units = [], []
    cursor = 0
    for start, end, unit in sorted(slots, key=lambda span: span[0]):
        _require(cursor <= start < end <= len(text))
        parts.append(text[cursor:start])
        units.append(replace(unit, order=len(units)))
        cursor = end
    parts.append(text[cursor:])
    _require(sha256('\0'.join(parts).encode()).hexdigest() == _MASK)
    state = _State(sha256(raw).hexdigest(), encoding, tuple(extras))
    return Document(base.format_id, raw, tuple(units), state), base, text, bom


def parse(raw, config):
    return _inspect(raw, kag_wrap._settings(config))[0]


def render(doc, edits, config):
    from .scenario import KagScenario

    _require(type(doc) is Document and isinstance(edits, Mapping))
    raw = doc.raw
    enc = kag_wrap._settings(config)
    checked, base, text, bom = _inspect(raw, enc)

    def verify():
        _require(doc.raw == raw and doc == checked and doc.state == checked.state
                 and type(doc.api_version) is int and doc.api_version == 1)

    verify()
    known = {u.key: u.source for u in checked.units}
    captured = KagScenario._capture_targets(edits, known)
    verify()
    changes = {k: v for k, v in captured.items() if v != known[k]}
    if not changes:
        return raw
    _require(all(changes.values()) and sum(map(len, changes.values())) <= _MAX)
    ordinary = {u.key: changes[u.key] for u in base.units if u.key in changes}
    if ordinary:
        raw = KagScenario().render(base, ordinary, {'variant': 'kag-text-v1', 'encoding': enc})
        # Recapture physical offsets after ordinary edits of any length.
        checked, _, text, bom = _inspect(raw, enc)
    for key, start, end in reversed(checked.state.extras):
        if key in changes:
            value = changes[key]
            _literal(value)
            text = text[:start] + value + text[end:]
    try:
        result = bom + text.encode(enc)
    except UnicodeError as error:
        raise FormatError('encoding', 'Title label not representable in the source encoding') from error
    fresh = _inspect(result, enc)[0]
    _require(fresh.units == tuple(replace(u, source=changes.get(u.key, u.source)) for u in doc.units))
    return result
