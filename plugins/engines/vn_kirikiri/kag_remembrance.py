# SPDX-License-Identifier: GPL-3.0-only
"""True Remembrance. English UI values and two source-reviewed quotation spans."""
from dataclasses import replace
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit
from . import kag_ioce, kag_wrap


STORY = 'remembrance-quoted'
MENU = 'ui-remembrance-en-controls'

# The existing parser verifies the command skeleton, the complete sequence of
# name blocks and exact wrap pairs. Do not extrapolate line-wait semantics to
# other quotes. These two source triples contain no other commands, names or
# redirects between the opening and closing double quotes. The er after each
# quote clears the current message before a new explicit name block.
_QUOTES = {
    'wrap-3035-992': (('wrap-3036-993', 'wrap-3036-994'), ('[l]\r\n', '[l]  '), (True, False), '[p]'),
    'wrap-2625-728': (('wrap-2625-729', 'wrap-2625-730'), ('[l] ', '[l]  '), (False, False), '[l]'),
}
# Count of physical lines (split on LF), full template hash, and for each
# literal: one-based row, first editable column, immutable suffix width.
_CONTROLS = {
    16: ('16855ae56745ec930ccf3337c6c1b084c2fb44aac9caaeb4d231d271868233d0', (
        (2, 13, 3),
    )),
    46: ('7171d56de7b0acbc709161f052d2502cf913b53e7e70c65c9d701fed4f6feeaa', (
        (15, 99, 3), (19, 107, 3), (23, 102, 3), (27, 86, 3),
    )),
    158: ('dafb66006e0c2a0ad2a032ba0898a8a33ae6ef92a3d5cd294b05df824b44884e', (
        (28, 16, 22), (30, 16, 21), (99, 109, 3), (107, 144, 3), (113, 89, 3),
        (120, 89, 3),
    )),
    300: ('c168737d74588034cbb49725ea99e55a13b8327d5d356d6e5721742e0f42cb41', (
        (84, 108, 3),
    )),
    110: ('9af0f80694f100f5ae01673ad399330cccc6fcd222cf1703ce43a39a58fc3f0a', (
        (25, 60, 25), (70, 32, 35),
    )),
    743: ('7ba5895d14ff940c66a1a0d3829a4a2acdaddeb1cfdc4220bda94c49662b6945', (
        (102, 21, 38), (132, 24, 35), (137, 10, 71), (139, 10, 51), (144, 21, 44),
    )),
    222: ('06718169d190966289bce8c2be9f24c04e1d59d9fdbaa65528dbfe902983f4f8', (
        (9, 106, 3), (14, 87, 3), (25, 106, 4), (29, 87, 4), (33, 88, 3),
        (49, 106, 4), (53, 87, 4), (57, 87, 4), (72, 106, 4), (76, 87, 4),
        (80, 87, 4), (95, 106, 4), (99, 87, 4), (103, 87, 4), (118, 106, 4),
        (122, 87, 4), (126, 87, 4), (141, 106, 4), (145, 87, 4), (149, 87, 4),
        (164, 106, 4), (168, 87, 4), (172, 87, 4), (187, 106, 4), (191, 88, 4),
        (195, 87, 4), (210, 106, 4), (214, 87, 4),
    )),
    281: ('aa4b767ea2cc5390460034bbe7b0ad8d6e2f522b4a687fdb0ef0ea0e7f245ed3', (
        (167, 16, 49),
    )),
}


def _require(ok):
    if not ok:
        raise FormatError('structure', 'Unexpected True Remembrance literal or quotation layout')


def _story(raw, cfg):
    doc = kag_wrap.parse_extended(raw, cfg)
    text = raw[2:].decode('utf-16-le')
    units = list(doc.units)
    spans = doc.state.spans
    for i, unit in enumerate(doc.units):
        if unit.key not in _QUOTES:
            continue
        keys, waits, indents, end = _QUOTES[unit.key]
        _require(unit.speaker and i + 3 < len(units) and doc.units[i + 3].speaker
                 and not any(u.speaker for u in doc.units[i + 1:i + 3])
                 and tuple(u.key for u in doc.units[i + 1:i + 3]) == keys
                 and doc.state.indents[i + 1:i + 3] == indents
                 and text[:spans[i][0]].endswith(kag_wrap._AFTER_NAME)
                 and tuple(text[spans[j][1]:spans[j + 1][0]] for j in (i, i + 1)) == waits)
        following = text[spans[i + 2][1]:spans[i + 3][0]]
        _require(following.startswith(end)
                 and re.match(r'\r\n\*[a-z]+[0-9]+\|\r\n\[er\]\\\r\n\[nowait\]\\\r\n', following[len(end):])
                 and following.endswith(kag_wrap._AFTER_NAME))
        for j in (i + 1, i + 2):
            units[j] = replace(doc.units[j], speaker=unit.speaker)
    return replace(doc, units=tuple(units))


def _literal(value):
    kag_ioce._literal(value)
    _require("'" not in value)


def _controls(raw, cfg):
    _require(kag_wrap._settings(cfg) == 'utf-16-le' and len(raw) <= 96 * 1024)
    text, _ = kag_wrap._decode(raw, 'utf-16-le')
    _require('\0' not in text)
    lines = text.split('\n')
    _require(len(lines) in _CONTROLS)
    expected, slots = _CONTROLS[len(lines)]
    units, spans = [], []
    for row, col, tail in slots:
        original = lines[row - 1]
        end = len(original) - tail
        _require(col < end)
        value = original[col:end]
        _literal(value)
        units.append(Unit(f'ui-{row}', value, order=len(units)))
        spans.append((row - 1, col, end))
        lines[row - 1] = original[:col] + '\0' + original[end:]
    _require(sha256('\n'.join(lines).encode()).hexdigest() == expected)
    return Document('vn_kirikiri:kag', raw, tuple(units), tuple(spans))


def parse(raw, cfg, dialect):
    _require(dialect in (STORY, MENU))
    return _controls(raw, cfg) if dialect == MENU else _story(raw, cfg)


def render(doc, edits, cfg, dialect):
    if dialect == STORY:
        return kag_wrap._render(doc, edits, cfg, _story)
    checked = parse(doc.raw, cfg, dialect)
    _require(doc == checked and doc.state == checked.state)
    lines = checked.raw[2:].decode('utf-16-le').split('\n')
    for unit, (i, col, end) in zip(checked.units, checked.state, strict=True):
        if unit.key in edits:
            value = edits[unit.key]
            _literal(value)
            lines[i] = lines[i][:col] + value + lines[i][end:]
    return b'\xff\xfe' + '\n'.join(lines).encode('utf-16-le')
