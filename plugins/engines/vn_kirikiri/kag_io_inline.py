# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed link hints and ruby readings attached to existing io KAG spans."""
from dataclasses import dataclass, replace
import re

from scriptneko.sdk import Document, FormatError, Unit

from . import kag_attributes, kag_ioce

# A visible span immediately follows each complete tag. Both the span
# identifier and the normalized command layout must match after an edit.
_HINTS = (('line-19-span-1', 'hint-19'), ('line-23-span-1', 'hint-23'))
_LAYOUTS = {
    'io-ja-about': ('0a01d5d348633b0f1bed25ccfbd731d81b10676965047e1ff8dba0c11e1dea00', _HINTS),
    'io-en-about': ('67e9030bd876e7cd34796059daf754ea48b0df96e4e5b097ce7366287caea260', _HINTS),
    'io-ja-eve': ('e55380a756adbba0f026a5ec8652b839777611cb537f9f23bcf55ec16debca4d', (
        ('line-902-span-1', 'ruby-902-0'),
        ('line-2795-span-4', 'ruby-2795-0'),
        ('line-2795-span-5', 'ruby-2795-1'),
    )),
}
_HINT = re.compile(r'\[link hint="([^"\r\n]{1,128})" exp="')
_RUBY = re.compile(r'\[ruby text="([^"\r\n]{1,128})"\]')


@dataclass(frozen=True)
class _State:
    plain: Document
    attrs: tuple


def _project(plain, fields):
    from .scenario import KagScenario

    text = plain.state.text
    rows = {u.key: u for u in plain.units if '\\' not in u.source}
    gaps = [(a, b, k) for k, a, b, _ in plain.state.spans if k in rows]
    positions = {key: left for left, _, key in gaps}
    spans = []
    for anchor, key in fields:
        if anchor not in positions:
            raise FormatError('structure', 'Missing text following a reviewed KAG attribute')
        end = positions[anchor]
        start = text.rfind('[', max(0, end - 512), end)
        ruby = key.startswith('ruby-')
        match = (_RUBY if ruby else _HINT).match(text, start, end) if start >= 0 else None
        name = 'ruby' if ruby else 'link'
        if (not match or (ruby and match.end() != end)
                or KagScenario._tag(text, start) != (end, name)):
            raise FormatError('structure', 'Unexpected KAG attribute boundary')
        kag_ioce._literal(match[1])
        spans.append((*match.span(1), key))
        rows[key] = Unit(key, match[1])
        positions[key] = match.start(1)
    ordered = sorted(rows.values(), key=lambda unit: positions[unit.key])
    return (kag_attributes._layout(text, gaps + spans),
            tuple(replace(u, order=i) for i, u in enumerate(ordered)), tuple(sorted(spans)))


def parse(raw, config, dialect):
    from .scenario import KagScenario

    plain = KagScenario().parse(raw, config)
    expected, fields = _LAYOUTS[dialect]
    digest, units, spans = _project(plain, fields)
    if digest != expected:
        raise FormatError('structure', 'Unrecognized io KAG command layout')
    return Document(plain.format_id, raw, units, _State(plain, spans))


def render(document, edits, config, dialect):
    """Apply edits captured by kag_unicode, recalculate moved offsets, then verify."""
    from .scenario import KagScenario

    before = parse(document.raw, config, dialect)
    if document != before or document.state != before.state:
        raise FormatError('snapshot', 'Unexpected io KAG snapshot')
    values = {u.key: edits.get(u.key, u.source) for u in before.units}
    if not edits.keys() <= values.keys():
        raise FormatError('unknown_key', 'Unknown io KAG field')
    fields = {key for _, _, key in before.state.attrs}
    for key in fields:
        kag_ioce._literal(values[key])
    rows = {k: v for k, v in edits.items() if k not in fields}
    changed = KagScenario().render(before.state.plain, rows, config)
    middle = parse(changed, config, dialect)
    state = middle.state.plain.state
    text = state.text
    for start, end, key in reversed(middle.state.attrs):
        text = text[:start] + values[key] + text[end:]
    result = state.bom + text.encode(state.encoding)
    actual = parse(result, config, dialect)
    if actual.units != tuple(replace(u, source=values[u.key]) for u in before.units):
        raise FormatError('structure', 'An io KAG edit changed the underlying layout')
    return result
