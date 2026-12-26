# SPDX-License-Identifier: GPL-3.0-only
"""Explicit Japanese SCN variant for one synchronized four-glyph ruby run.

Do not use as automatic detection. Two additional units belong to the same
source row as the suffix. They are editorial fields, not separate dialogue.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit

from . import marco, psb_plain


VARIANT = 'marco-ruby-v1'
_STOCK_PATCH_SCN = 'ec7507399a28b0fa5c31b25c93d9b38e404b1b78fe2d7cfbf16dafa58a1817db'
_GLYPHS = re.compile(r'[\u4e00-\u9fff]{4}')
_READING = re.compile(r'[\u30A1-\u30FA\u30FC]{1,2}(?: [\u30A1-\u30FA\u30FC]{1,2}){3}')
_PAD = '\u3000' * 3


@dataclass(frozen=True)
class _State:
    source: marco._State
    tail: int


def config(locale='ja'):
    if type(locale) is not str or locale != 'ja':
        raise FormatError('config', 'Ruby annotations are available only in the Japanese source')
    return {'variant': VARIANT, 'locale': 'ja'}


def validate_config(settings):
    expected = config()
    if not isinstance(settings, Mapping):
        raise FormatError('config', 'Expected a Marco ruby selection')
    seen = set()
    for key in settings:
        if type(key) is not str or key not in expected or key in seen:
            raise FormatError('config', 'Invalid Marco ruby option')
        value = settings[key]
        if type(value) is not str or value != expected[key]:
            raise FormatError('config', 'Invalid Marco ruby setting')
        seen.add(key)
    if seen != expected.keys():
        raise FormatError('config', 'Incomplete Marco ruby settings')


def parse(raw, config):
    validate_config(config)
    base = marco._parse(raw, 'ja')
    tails = [order for order, entry in enumerate(base.state.ruby) if entry]
    if len(tails) != 1:
        raise FormatError('syntax', 'Expected exactly one synchronized Japanese ruby annotation')
    # Even a second desynchronized Japanese row must not silently disappear.
    root = psb_plain.parse(raw).root
    count = sum(lang == 0 for lang, *_ in marco._cells(root))
    if count != len(base.units) or any(base.state.percents):
        raise FormatError('syntax', 'Unexpected or unsupported Japanese text fields')
    tail = base.units[tails[0]]
    annotated, _, display = base.state.ruby[tail.order].prefixes
    reading = ' '.join(m[1][len(_PAD):] for m in marco._RUBY.finditer(annotated))
    prefix = tail.key.removesuffix('tail')
    units = (*base.units,
             Unit(key=prefix + 'base', source=display[1:], order=count, speaker=tail.speaker),
             Unit(key=prefix + 'reading', source=reading, order=count + 1, speaker=tail.speaker))
    if len(units) > marco._MAX_UNITS or sum(len(u.source) for u in units) > 8 * 1024**2:
        raise FormatError('limit', 'Marco text budget exceeded')
    return Document(base.format_id, raw, units, _State(base.state, tail.order))


def _matches(doc, checked):
    return (type(doc.raw) is bytes and doc.raw == checked.raw and doc.format_id == checked.format_id
            and type(doc.api_version) is int and doc.api_version == 1 and not doc.diagnostics
            and doc.units == checked.units and type(doc.state) is _State and doc.state == checked.state)


def _triplet(doc, edits):
    base, reading = doc.units[-2:]
    tail = doc.units[doc.state.tail]
    glyphs = edits.get(base.key, base.source)
    groups = edits.get(reading.key, reading.source)
    suffix = edits.get(tail.key, tail.source)
    if not (_GLYPHS.fullmatch(glyphs) and _READING.fullmatch(groups) and marco._tail(suffix)):
        raise FormatError('text', 'Keep four ideographs, four space-separated katakana groups and a plain suffix')
    old = reading.source.split(' ')
    new = groups.split(' ')
    # No automatic pronunciation or positional guessing, including homophones.
    if any(a != b and c == d for a, b, c, d in zip(base.source, glyphs, old, new, strict=True)):
        raise FormatError('text', 'Each changed ideograph needs a changed reading in the same position')
    spoken = [_PAD + group for group in new]
    annotated = ''.join(f'[{r}]{g}' for g, r in zip(glyphs, spoken, strict=True))
    if len(annotated) + len(suffix) + 2 > marco._MAX_TEXT:
        raise FormatError('limit', 'Annotated line exceeds the Marco text limit')
    return tuple(f'「{value}{suffix}」' for value in (annotated, ''.join(spoken), glyphs))


def render(doc, translations, config):
    if type(doc) is not Document or not isinstance(translations, Mapping):
        raise FormatError('snapshot', 'Expected a Marco ruby document')
    checked = parse(doc.raw, config)
    if not _matches(doc, checked):
        raise FormatError('snapshot', 'Source scenario or variant changed')
    keys = {unit.key: unit for unit in checked.units}
    edits = {}
    total = 0
    for key in translations:
        if type(key) is not str or len(key) > 96 or key not in keys or key in edits:
            raise FormatError('unknown_key', 'Unknown or duplicate Marco text cell')
        value = translations[key]
        if type(value) is not str or not marco._safe(value):
            raise FormatError('text', 'Expected plain Marco text')
        total += len(value)
        if total > 8 * 1024**2:
            raise FormatError('limit', 'Marco edits exceed the scenario budget')
        edits[key] = value
    if not _matches(doc, checked):
        raise FormatError('snapshot', 'Scenario changed while reading translations')
    changed = {key: value for key, value in edits.items() if value != keys[key].source}
    if not changed:
        return checked.raw
    paths = checked.state.source.paths
    tail = checked.state.tail
    changes = {paths[keys[key].order]: value for key, value in changed.items()
               if keys[key].order < len(paths) and keys[key].order != tail}
    if len(changed) != len(changes):
        for index, field in enumerate(_triplet(checked, changed), 1):
            changes[(*paths[tail][:-1], index)] = field
    output = psb_plain.rewrite_paths(checked.raw, changes)
    fresh = parse(output, {'variant': VARIANT, 'locale': 'ja'})
    if (fresh.state.source.paths != paths or fresh.state.tail != tail
            or any(a.key != b.key or a.speaker != b.speaker or changed.get(a.key, a.source) != b.source
                   for a, b in zip(checked.units, fresh.units, strict=True))):
        raise FormatError('structure', 'Translation changed scenario layout or speakers')
    return output


def replay(old, raw):
    """Additional archive replay path only for the known stock patch SCN."""
    if sha256(old).hexdigest() != _STOCK_PATCH_SCN:
        return False
    settings = config()
    before = parse(old, settings)
    after = parse(raw, settings)
    if [(u.key, u.speaker) for u in before.units] != [(u.key, u.speaker) for u in after.units]:
        return False
    changes = {a.key: b.source for a, b in zip(before.units, after.units, strict=True) if a.source != b.source}
    return (any(u.key in changes for u in before.units[-2:])
            and render(before, changes, settings) == raw)
