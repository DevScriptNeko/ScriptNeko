"""Plain English subtitle tables in Zero Time Dilemma.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from struct import Struct
import json
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit

from .rtz import ENVELOPE

ID = 'vn_zero_escape_cfsi:subtitles'
VARIANT = 'ztd-en-subtitles-v1'
RECORD = Struct('<II')
MAX_BYTES = 1024 * 1024
MAX_TEXT = 8192
SLOT_LABELS = frozenset(f"RTZ slot {slot}" for slot in (14,15,16,17,18,20,21,22,23,24,26,27,28))


def fail(code, text):
    raise FormatError(code, text)


def visible(value):
    return any(c.isalnum() for c in value) and all(
        c in '\r\n\t' or not unicodedata.category(c).startswith('C') for c in value
    )


def unpack_source(raw):
    if not raw.startswith(ENVELOPE):
        return raw, {}
    position = len(ENVELOPE)
    size = int.from_bytes(raw[position:position + 4], 'little')
    end = position + 4 + size
    if not 2 <= size <= 64 * 1024 or end >= len(raw):
        fail('bounds', 'Invalid source speaker metadata size')
    try:
        names = json.loads(raw[position + 4:end].decode('ascii'))
    except (UnicodeError, ValueError) as error:
        raise FormatError('variant', 'Invalid source speaker metadata') from error
    if (type(names) is not dict or any(not key.isascii() or not key.isdecimal()
                                       or type(name) is not str or not name.isascii()
                                       or not (name.isalpha() or name in SLOT_LABELS) or len(name) > 32
                                       for key, name in names.items())):
        fail('variant', 'Invalid source speaker metadata')
    return raw[end:], names


class ZtdSubtitles:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit English ZTD subtitle variant')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES:
            fail('limit', 'Subtitle table exceeds its byte budget')
        native, speakers = unpack_source(raw)
        position, units, rows = 0, [], []
        occurrences = {}
        while position < len(native):
            start = position
            if len(native) - position < RECORD.size:
                fail('bounds', 'Incomplete subtitle record header')
            ident, length = RECORD.unpack_from(native, position)
            position += RECORD.size
            if length > MAX_TEXT or position + length > len(native):
                fail('bounds', 'Incomplete or oversized subtitle text')
            body = native[position:position + length]
            position += length
            occurrence = occurrences.get(ident, 0)
            occurrences[ident] = occurrence + 1
            key = f'line-{ident}-{occurrence}'
            try:
                text = body.decode('utf-8')
            except UnicodeDecodeError as error:
                raise FormatError('encoding', 'Invalid UTF-8 subtitle table') from error
            if visible(text):
                units.append(Unit(key, text, speaker=speakers.get(str(ident)), order=len(units)))
                rows.append((key, ident, start, position))
        return Document(ID, raw, tuple(units), tuple(rows))

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('contract', 'Expected a parsed subtitle table and translation mapping')
        before = self.parse(document.raw, config)
        if before != document:
            fail('snapshot', 'Subtitle table differs from its parsed projection')
        expected = {unit.key: unit.source for unit in before.units}
        encoded = {}
        for key, target in translations.items():
            if key not in expected or key in encoded or type(target) is not str or not visible(target):
                fail('literal', 'Invalid or repeated subtitle replacement')
            try:
                body = target.encode('utf-8')
            except UnicodeEncodeError as error:
                raise FormatError('encoding', 'Invalid subtitle replacement encoding') from error
            if len(body) > MAX_TEXT:
                fail('limit', 'Subtitle replacement exceeds its native byte budget')
            if target != expected[key]:
                encoded[key] = body
                expected[key] = target
        native, _ = unpack_source(before.raw)
        pieces, cursor = [], 0
        for key, ident, start, end in before.state:
            if key in encoded:
                body = encoded[key]
                pieces.extend((native[cursor:start], RECORD.pack(ident, len(body)), body))
                cursor = end
        pieces.append(native[cursor:])
        result = before.raw[:len(before.raw) - len(native)] + b''.join(pieces)
        if [(unit.key, unit.source, unit.speaker) for unit in self.parse(result, config).units] != [
            (unit.key, expected[unit.key], unit.speaker) for unit in before.units
        ]:
            fail('projection', 'Subtitle replacement changed table structure')
        return result
