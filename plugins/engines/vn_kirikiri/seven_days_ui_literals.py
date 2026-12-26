# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed language-specific displays and explicit shared save-slot text."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit
from . import seven_days_saves as saves
from . import seven_days_messages as messages
from .seven_days_config_ui import encoding, valid_value


VARIANT = 'seven-days-stock-ui-v1'
_LIMIT = 512 * 1024
_SHAPE = {
    'en-choice': '7ae76f964aec46186e8325aac8fe999bcb83757df7b0c1cba9723c29eb540760',
    'ja-choice': '189189266ed230371fa139f5a77c49ee0c5e8b17ab088fa0f7d5683adaee730d',
    'ja-page': 'd316df2310edbc15be7d5ddcc4015a23008f5a6fd56e62d33b22e1470e44e637',
    'en-page': 'd6db690a7f5631f7fefaceb6a85123b54d7dbbf9bf78dae638077f10110ad22d',
    'ja-history': '3bfd833961c0867296a67ca7c7072a0a31681d2810470826524212c977acf761',
    'ja-config': '744b077e58ecc557207842a1a3131c9b788bd1e35c44ce1b9e1b0c336f76c141',
}
# Corresponding Jp tooltip, dynamic volume and confirmation slots. The
# controls are prescribed, never extracted from a user-edited file.
_OPTIONS = (115, 117, 119, 121, 124, 126, 131, 135, 140, 141, 149, 151, 155,
            161, 163, 165, 167, 173, 177, 183, 185, 189, 193, 200, 234, 242,
            246, 250, 254, 256, 260, 262, 264, 268, 304, 305, 306, 307, 309,
            311, 313, 358, 359, 361, 362, 363, 364, 365, 366, 367)
_NAMED = frozenset((135, 140, 193, 234, 242, 246, 250))
# One-based physical row, zero-based double-quoted value, fixed suffix width.
# The shared switch mapping bookmark names is not language-conditional.
_SLOTS = {
    'en-choice': ((169, 0, 5),),
    'ja-choice': ((174, 0, 6),),
    'ja-config': tuple((row, 1, 0) for row in _OPTIONS) + ((426, 0, 0),),
    'ja-history': ((2819, 0, 0),),
    'ja-page': ((517, 1, 0), (517, 3, 0), (518, 1, 0)),
    'en-page': ((512, 1, 0), (512, 3, 0), (513, 1, 1)),
}
_QUOTED = re.compile(r'"([^"\\\r\n]*)"')


def validate_config(config):
    if (not isinstance(config, Mapping) or set(config) != {'variant', 'dialect'}
            or type(config['variant']) is not str or config['variant'] != VARIANT
            or type(config['dialect']) is not str
            or config['dialect'] not in _SLOTS and config['dialect'] not in saves.DIALECTS
            and config['dialect'] not in messages.DIALECTS):
        raise FormatError('config', 'Select a reviewed Seven Days language and display surface')


def _require(ok):
    if not ok:
        raise FormatError('structure', 'Seven Days display layout, controls or labels changed')


def _check(value, row):
    controls = ('[name]',) if row in _NAMED else ('@',) if row == 426 else ()
    # Dynamic settings labels may be inserted into a single-quoted expression.
    _require(valid_value(value, controls) and not any(c in value for c in "'&%$;\x60{}"))


def parse(raw, config):
    validate_config(config)
    if config['dialect'] in saves.DIALECTS:
        return saves.parse(raw, config['dialect'])
    if config['dialect'] in messages.DIALECTS:
        return messages.parse(raw, config['dialect'])
    _require(type(raw) is bytes and len(raw) <= _LIMIT and raw.startswith(b'\xff\xfe'))
    try:
        text = raw[2:].decode('utf-16-le')
    except UnicodeError as exc:
        raise FormatError('encoding', 'Invalid UTF-16LE Seven Days interface script') from exc
    _require('\0' not in text and '\ufeff' not in text)
    lines = text.splitlines(keepends=True)
    surface = config['dialect']
    spans, units = [], []
    for row, index, tail in _SLOTS[surface]:
        _require(row <= len(lines))
        line = lines[row - 1]
        quotes = tuple(_QUOTED.finditer(line))
        _require(index < len(quotes))
        start, end = quotes[index].span(1)
        if surface in ('en-choice', 'ja-choice'):
            # Both formats have one opening delimiter. The punctuation,
            # sprintf placeholder and closing delimiter stay in the template.
            start += 1
        end -= tail
        _require(end > start)
        value = line[start:end]
        _check(value, row)
        units.append(Unit(f'ui-{surface}-{row}-{index}', value, order=len(units)))
        spans.append((row, start, end))
    for row, start, end in reversed(spans):
        line = lines[row - 1]
        lines[row - 1] = line[:start] + '\0' + line[end:]
    _require(sha256(encoding(lines)).hexdigest() == _SHAPE[surface])
    return Document('vn_kirikiri:kag', raw, tuple(units), tuple(spans))


def render(document, translations, config):
    from .scenario import KagScenario

    _require(type(document) is Document and isinstance(translations, Mapping))
    validate_config(config)
    if config['dialect'] in saves.DIALECTS:
        return saves.render(document, translations, config['dialect'])
    if config['dialect'] in messages.DIALECTS:
        return messages.render(document, translations, config['dialect'])
    before = parse(document.raw, config)
    _require(document == before and document.state == before.state)
    edits = KagScenario._capture_targets(translations, {u.key: u.source for u in before.units})
    _require(document == before and document.state == before.state)
    lines = before.raw[2:].decode('utf-16-le').splitlines(keepends=True)
    for unit, (row, start, end) in zip(reversed(before.units), reversed(before.state), strict=True):
        if unit.key in edits:
            value = edits[unit.key]
            _check(value, row)
            line = lines[row - 1]
            lines[row - 1] = line[:start] + value + line[end:]
    result = encoding(lines)
    fresh = parse(result, config)
    _require(fresh.units == tuple(replace(u, source=edits.get(u.key, u.source)) for u in before.units))
    return result
