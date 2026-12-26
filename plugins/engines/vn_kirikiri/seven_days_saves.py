# SPDX-License-Identifier: GPL-3.0-only
"""Seven Days save-slot captions and active tooltips for one stock edition.

The switch outputs are shared across languages. Never change its cases,
the fallback or a scenario's existing bookmark identifiers.
"""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit
from .seven_days_config_ui import ROWS, decode, encoding, inspect_rows, valid_value
from .seven_days_dynamic_config_ui import projected_labels


DIALECTS = frozenset(('en-bookmark', 'ja-bookmark', 'en-options', 'ja-options'))
_SHAPES = {
    'en-bookmark': '341e828bcb8d6e5bcad9fa79e3689501c934a96bd5ef195cbb7ab1035dd80523',
    'en-options': 'c37bf33799d7681bac57cf475e072d43e277b779bf1a751e914021ba51335a90',
    'ja-bookmark': '8e05a704ff75025f5675c2c99fddd0ba4519701fe3a038b5b2324e32075b434a',
    'ja-options': '5a8911a33ce0216a0210613327a060e70b57e208b6917d7cf9d11f874c2274db',
}
_DUPLICATES = {369: 305, 377: 301, 379: 297}
_CASE = re.compile(r'[ \t]*case "([^"\\\r\n]+)":\s*')
_RETURN = re.compile(r'[ \t]*return "([^"\\\r\n]+)";\s*')
_TIPS = ('back', 'savepage', 'loaddata', 'savedata')


def _require(ok):
    if not ok:
        raise FormatError('structure', 'Unexpected Seven Days save interface layout or caption')


def _caption(value):
    _require(type(value) is str and 0 < len(value) <= 128 and value.strip() == value
             and value.isprintable() and any(c.isalnum() for c in value)
             and not any(c in value for c in '"\\[]&%{}$@;\x60'))


def _check(key, row, value):
    from . import seven_days_ui_literals as ui

    if key.startswith('shared-save-caption-'):
        _caption(value)
    elif key.startswith('save-tip-'):
        controls = () if key == 'save-tip-back' else ('[name]',)
        _require(valid_value(value, controls) and not any(c in value for c in "'&%$;\x60{}"))
    elif key.startswith('ui-'):
        ui._check(value, row)
    else:
        controls = ROWS[row][1] if row in ROWS else ()
        _require(valid_value(value, controls) and not any(c in value for c in "'&%$;\x60{}"))


def _slots(lines, dialect):
    from . import seven_days_ui_literals as ui

    lang, kind = dialect.split('-')
    slots = []
    if kind == 'options' and lang == 'en':
        fields = inspect_rows(lines) | projected_labels(lines)
        slots.extend((key, index + 1, start, end) for key, (index, start, end, _) in fields.items())
    else:
        legacy = lang + ('-page' if kind == 'bookmark' else '-config')
        for row, index, tail in ui._SLOTS[legacy]:
            _require(row <= len(lines))
            quotes = tuple(ui._QUOTED.finditer(lines[row - 1]))
            _require(index < len(quotes))
            start, end = quotes[index].span(1)
            _require(end - tail > start)
            slots.append((f'ui-{legacy}-{row}-{index}', row, start, end - tail))
    if kind == 'options':
        # saveComment and saveEdit are disabled in this edition.
        suffix = 'Eng' if lang == 'en' else 'Jp'
        for key, first in zip(_TIPS, (553, 563, 565, 567), strict=True):
            row = first + (lang == 'en')
            _require(row <= len(lines))
            quotes = tuple(ui._QUOTED.finditer(lines[row - 1]))
            _require(len(quotes) == 2 and quotes[0][1] == key + suffix)
            slots.append(('save-tip-' + key, row, *quotes[1].span(1)))
        return tuple(slots)
    seen, repeats = {}, {}
    for row in range(257, 384, 2):
        test = _CASE.fullmatch(lines[row - 2])
        result = _RETURN.fullmatch(lines[row - 1])
        _require(test and result)
        origin = seen.setdefault(test[1], row)
        if origin != row:
            repeats[row] = origin
        slots.append((f'shared-save-caption-{origin}', row, *result.span(1)))
    _require(repeats == _DUPLICATES and len(seen) == 61)
    return tuple(slots)


def _masked(lines, slots):
    masked = lines.copy()
    for _, row, start, end in reversed(slots):
        line = masked[row - 1]
        masked[row - 1] = line[:start] + '\0' + line[end:]
    return sha256(encoding(masked)).hexdigest()


def parse(raw, dialect):
    _require(dialect in DIALECTS)
    lines = decode(raw)
    _require(all('\0' not in line and '\ufeff' not in line for line in lines))
    slots = _slots(lines, dialect)
    _require(_masked(lines, slots) == _SHAPES[dialect])
    values = {}
    for key, row, start, end in slots:
        value = lines[row - 1][start:end]
        _check(key, row, value)
        _require(values.setdefault(key, value) == value)
    units = tuple(Unit(k, value, order=i) for i, (k, value) in enumerate(values.items()))
    return Document('vn_kirikiri:kag', raw, units, slots)


def render(document, translations, dialect):
    from .scenario import KagScenario

    _require(type(document) is Document and isinstance(translations, Mapping))
    before = parse(document.raw, dialect)
    _require(document == before and document.state == before.state)
    edits = KagScenario._capture_targets(translations, {u.key: u.source for u in before.units})
    _require(document == before and document.state == before.state)
    lines = decode(before.raw)
    for key, row, start, end in reversed(before.state):
        if key in edits:
            value = edits[key]
            _check(key, row, value)
            line = lines[row - 1]
            lines[row - 1] = line[:start] + value + line[end:]
    result = encoding(lines)
    fresh = parse(result, dialect)
    _require(fresh.units == tuple(replace(u, source=edits.get(u.key, u.source)) for u in before.units))
    return result
