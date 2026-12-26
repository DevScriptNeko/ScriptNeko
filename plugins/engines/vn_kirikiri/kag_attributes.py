# SPDX-License-Identifier: GPL-3.0-only
"""Separate literal ruby and ending-title fields in two reviewed KAG files.

Use the stock scenario reader to identify and protect dialogue. Only the
command layouts confirmed on the source are eligible. No macro evaluation.
"""
from codecs import BOM_UTF16_LE
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
import re
from unicodedata import category

from scriptneko.sdk import Document, FormatError, Unit


VARIANT = 'kag-exruby-endtitle-v1'
FORMAT_ID = 'vn_kirikiri:kag-attributes'
_LIMIT = 4 * 1024**2
_MAX_FIELDS = 128
_MAX_SEGMENTS = 16
_MAX_VALUE = 128
_PAIR = re.compile(r'\[exruby ruby=([^ \t\r\n\[\]]{1,128}) text=([^ \t\r\n\[\]]{1,128})\]')
_TITLE = re.compile(r'\[endtitle text="([^"\r\n\[\]]{1,128})"\]')
_LAYOUTS = frozenset((
    '603413ab5f885f4cbfb81e75b5406ffff582f6668e34c25cce06331a5c591659',
    '772ca5c59a8790538d730c5fa7697bb9d81842c412f88e55a72e2967cc9741e7',
))


@dataclass(frozen=True)
class Field:
    kind: str
    line: int
    ordinal: int
    key: str
    reading_key: str | None
    speaker: str | None


@dataclass(frozen=True)
class _State:
    layout: str
    encoding: str
    fields: tuple[Field, ...]
    spans: tuple


def config():
    return {'variant': VARIANT}


def validate_config(settings):
    if (type(settings) is not dict or tuple(settings) != ('variant',)
            or type(next(iter(settings))) is not str
            or type(settings['variant']) is not str or settings['variant'] != VARIANT):
        raise FormatError('config', 'Choose the KAG ruby and ending title variant')


def _validate_value(value, *, ending=False):
    if type(value) is not str or not 1 <= len(value) <= _MAX_VALUE or value.strip() != value:
        raise FormatError('text', 'Expected a short literal KAG attribute')
    items = [value] if ending else value.split(',')
    if len(items) > _MAX_SEGMENTS:
        raise FormatError('limit', 'Too many ruby segments')
    punctuation = ' .!?,-…' if ending else '-'
    for item in items:
        if (not item or not any(c.isalnum() for c in item)
                or any(c not in punctuation and category(c)[0] not in 'LMN' for c in item)):
            raise FormatError('text', 'Expected literal attribute segments without KAG controls')
    return len(items)


def _check_values(fields, values):
    for field in fields:
        if field.kind == 'endtitle':
            _validate_value(values[field.key], ending=True)
        elif _validate_value(values[field.key]) != _validate_value(values[field.reading_key]):
            raise FormatError('segments', 'Keep the same number of text and reading segments')


def _layout(text, gaps):
    """Fingerprint immutable syntax with distinct markers for each field."""
    digest = sha256()
    previous = 0
    for start, end, key in sorted(gaps):
        if not previous <= start < end <= len(text):
            raise FormatError('structure', 'Overlapping attribute or dialogue positions')
        before = text[previous:start].encode()
        digest.update(len(before).to_bytes(4, 'little'))
        digest.update(before)
        digest.update(key.encode('ascii') + b'\0')
        previous = end
    digest.update(text[previous:].encode())
    return digest.hexdigest()


def _project(base):
    from .kag_collage import _PS

    text = base.state.text
    fields, units, spans = [], [], []
    dialogue = iter(base.state.spans)
    current = next(dialogue, None)
    offset = 0
    for number, physical in enumerate(text.splitlines(keepends=True), 1):
        line = physical.rstrip('\r\n')
        if line.startswith(('[ps ', '[ps]')) and line.endswith('[pe]'):
            name = _PS.match(line)
            speaker = name[1] if name else None
            ordinal = 0
            for match in _PAIR.finditer(line):
                # A literal escaped bracket belongs to a base dialogue span.
                start = offset + match.start()
                while current and current[2] <= start:
                    current = next(dialogue, None)
                if current and current[1] < offset + match.end():
                    continue
                key = f'exruby-{number}-{ordinal}'
                main, reading = key + '-text', key + '-ruby'
                fields.append(Field('exruby', number, ordinal, main, reading, speaker))
                ordinal += 1
                for group, field_key in ((2, main), (1, reading)):
                    units.append(Unit(key=field_key, source=match[group], order=len(units), speaker=speaker))
                    spans.append((offset + match.start(group), offset + match.end(group), field_key))
                if len(fields) > _MAX_FIELDS:
                    raise FormatError('limit', 'Too many KAG attributes')
        elif match := _TITLE.fullmatch(line):
            key = f'endtitle-{number}'
            fields.append(Field('endtitle', number, 0, key, None, None))
            units.append(Unit(key=key, source=match[1], order=len(units)))
            spans.append((offset + match.start(1), offset + match.end(1), key))
        if len(fields) > _MAX_FIELDS:
            raise FormatError('limit', 'Too many KAG attributes')
        offset += len(physical)
    if not fields:
        raise FormatError('empty', 'No supported KAG attributes')
    _check_values(fields, {u.key: u.source for u in units})
    gaps = [(left, right, key) for key, left, right, _ in base.state.spans]
    fingerprint = _layout(text, gaps + spans)
    if fingerprint not in _LAYOUTS:
        raise FormatError('structure', 'Unrecognized KAG attribute layout')
    state = _State(fingerprint, base.state.encoding, tuple(fields), tuple(sorted(spans)))
    return Document(FORMAT_ID, base.raw, tuple(units), state)


def recognizes(base):
    """Allow the roles reader to verify the same immutable command layout."""
    try:
        _project(base)
    except FormatError:
        return False
    return True


def _inspect(raw):
    from .scenario import KagScenario

    if type(raw) is not bytes or not 0 < len(raw) <= _LIMIT:
        raise FormatError('limit', 'Expected a bounded KAG script')
    encoding = 'utf-16-le' if raw.startswith(BOM_UTF16_LE) else 'cp932'
    plain = KagScenario().parse(raw, {'variant': 'kag-text-v1', 'encoding': encoding})
    if (plain.state.bom + plain.state.text.encode(encoding) != raw or '\0' in plain.state.text
            or '\ufeff' in plain.state.text):
        raise FormatError('encoding', 'Expected reversible CP932 or UTF-16LE with BOM')
    return _project(plain), plain


def parse(raw, config):
    validate_config(config)
    return _inspect(raw)[0]


def render(document, translations, config):
    from .scenario import KagScenario

    validate_config(config)
    if type(document) is not Document or not isinstance(translations, Mapping):
        raise FormatError('snapshot', 'Expected a KAG attributes document')
    checked, base = _inspect(document.raw)

    def verify():
        if (type(document.raw) is not bytes or type(document.api_version) is not int
                or document != checked or type(document.state) is not _State
                or document.state != checked.state):
            raise FormatError('snapshot', 'KAG attribute snapshot has changed')

    verify()
    known = {u.key: u.source for u in checked.units}
    values = known | KagScenario._capture_targets(translations, known)
    verify()
    if known == values:
        return checked.raw
    _check_values(checked.state.fields, values)
    text = base.state.text
    parts = []
    previous = 0
    for left, right, key in checked.state.spans:
        parts.extend((text[previous:left], values[key]))
        previous = right
    output = ''.join(parts) + text[previous:]
    if checked.state.encoding == 'cp932':
        try:
            raw = output.encode('cp932')
            if raw.decode('cp932') != output:
                raw = BOM_UTF16_LE + output.encode('utf-16-le')
        except UnicodeEncodeError:
            raw = BOM_UTF16_LE + output.encode('utf-16-le')
    else:
        raw = BOM_UTF16_LE + output.encode('utf-16-le')
    fresh, actual = _inspect(raw)
    expected = tuple(replace(u, source=values[u.key]) for u in checked.units)
    if (fresh.units != expected or actual.units != base.units
            or fresh.state.layout != checked.state.layout or fresh.state.fields != checked.state.fields):
        raise FormatError('structure', 'KAG edits changed the dialogue, labels or attribute positions')
    return raw
