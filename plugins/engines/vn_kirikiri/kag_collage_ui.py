# SPDX-License-Identifier: GPL-3.0-only
"""Pinned display literals in the two reviewed Collage right-click menus.

Do not evaluate TJS. Everything except the 14 literal payloads, including
the date pattern, paging operators, values of tags and logic, is immutable.
"""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256

from scriptneko.sdk import Document, FormatError, Unit


VARIANT = 'collage-ui-literals-v1'
_LIMIT = 128 * 1024
_LAYOUTS = frozenset((
    'a2a26f9eb50511578e11a497713d2730d8ae54dc3e320c320560d4440552694e',
    '81408aea8ad2c3b05ff1f6ab931d6d5efff1df74894ab97cdc71b8cb98415c09',
))
# One-based physical line, zero-based opening content column, and
# immutable suffix length within that literal. There is one slot per line.
_FIELDS = (
    (101, 21, 0), (121, 14, 0), (135, 23, 0), (140, 10, 17), (142, 10, 1),
    (147, 21, 0), (330, 27, 0), (344, 26, 0), (359, 26, 0), (374, 33, 0),
    (441, 18, 1), (475, 27, 0), (495, 21, 0), (510, 21, 0),
)


def validate_config(config):
    if (not isinstance(config, Mapping) or set(config) != {'variant', 'encoding'}
            or type(config['variant']) is not str or config['variant'] != VARIANT
            or type(config['encoding']) is not str or config['encoding'] not in ('cp932', 'utf-16-le')):
        raise FormatError('config', 'Choose the exact Collage UI variant and encoding')


def _require(ok):
    if not ok:
        raise FormatError('structure', 'Expected unchanged authored Collage UI commands and safe labels')


def _literal(value, quote):
    _require(type(value) is str and 0 < len(value) <= 128 and value == value.strip()
             and all(c.isprintable() and c not in (quote, '\\', '[', ']', '&', '%', '$', '{', '}', chr(96))
                     for c in value))


def parse(raw, config):
    validate_config(config)
    _require(type(raw) is bytes and 0 < len(raw) <= _LIMIT)
    enc = config['encoding']
    bom = b'\xff\xfe' if enc == 'utf-16-le' else b''
    try:
        text = raw[len(bom):].decode(enc)
        _require(bom + text.encode(enc) == raw and '\0' not in text and '\ufeff' not in text)
    except UnicodeError as exc:
        raise FormatError('encoding', 'Invalid Collage UI source') from exc
    lines = text.split('\n')
    units, spans = [], []
    for line, col, tail in _FIELDS:
        _require(line <= len(lines) and len(lines[line - 1]) > col)
        original = lines[line - 1]
        quote = "'" if line == 135 else '"'
        _require(original[col - 1] == quote)
        end = original.find(quote, col) - tail
        _require(end > col)
        value = original[col:end]
        _literal(value, quote)
        units.append(Unit(f'collage-ui-{line}', value, order=len(units)))
        spans.append((line - 1, col, end, quote))
        lines[line - 1] = original[:col] + '\0' + original[end:]
    digest = sha256('\n'.join(lines).encode()).hexdigest()
    _require(digest in _LAYOUTS)
    return Document('vn_kirikiri:kag', raw, tuple(units), (enc, digest, tuple(spans)))


def render(doc, translations, config):
    from .scenario import KagScenario

    _require(type(doc) is Document and isinstance(translations, Mapping))
    before = parse(doc.raw, config)
    _require(before == doc and before.state == doc.state)
    edits = KagScenario._capture_targets(translations, {u.key: u.source for u in before.units})
    _require(before == doc and before.state == doc.state)
    enc, layout, spans = before.state
    bom = b'\xff\xfe' if enc == 'utf-16-le' else b''
    lines = before.raw[len(bom):].decode(enc).split('\n')
    for u, (i, start, end, quote) in zip(before.units, spans, strict=True):
        if u.key in edits:
            value = edits[u.key]
            _literal(value, quote)
            lines[i] = lines[i][:start] + value + lines[i][end:]
    try:
        result = bom + '\n'.join(lines).encode(enc)
    except UnicodeError as exc:
        raise FormatError('encoding', 'Invalid target for this Collage UI encoding') from exc
    after = parse(result, config)
    _require(after.state[1] == layout and after.units == tuple(
        replace(u, source=edits.get(u.key, u.source)) for u in before.units))
    return result
