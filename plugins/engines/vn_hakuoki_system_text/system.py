# SPDX-License-Identifier: GPL-3.0-only
"""Bounded, inert English SMSG string table projection."""
from collections.abc import Mapping
from dataclasses import dataclass
import re
from struct import Struct

from scriptneko.sdk import Document, FormatError, Unit

CODEC_ID = 'vn_hakuoki_system_text:english'
VARIANT = 'hakuoki-native-smsg-trilingual-english-v1'
HEADER = Struct('>4s7I')
OFFSET = Struct('>I')
MAX_BYTES = 8 * 1024 * 1024
MAX_TEXT = 8192
MAX_ROWS = 1024
TOKEN = re.compile(r'#Icon\[[0-9]{1,3}\]|#FontPos\[[0-9]{1,4},[0-9]{1,4}\]|#n|%s|\n')
CONTROL_CHAR = re.compile(r'[#%\x00-\x1f\x7f-\x9f\ud800-\udfff]')


def fail(code, message):
    raise FormatError(code, message)


def text_tokens(value):
    if type(value) is not str or len(value) > MAX_TEXT:
        fail('limit', 'Native SMSG text exceeds the bounded size')
    if CONTROL_CHAR.search(TOKEN.sub('', value)):
        fail('control', 'Native SMSG text contains an unsupported engine control')
    return tuple(match.group() for match in TOKEN.finditer(value))


@dataclass(frozen=True, slots=True)
class Table:
    values: tuple
    # Declared slots can differ from physical storage order in the format.
    # Preserve both indexes explicitly even though the pinned files are linear.
    physical_slots: tuple
    payload_start: int


def parse_table(raw):
    if type(raw) is not bytes or not HEADER.size < len(raw) <= MAX_BYTES:
        fail('limit', 'Expected bounded original SMSG bytes')
    magic, r1, count, r2, table, data, r3, r4 = HEADER.unpack_from(raw)
    if (magic != b'SMSG' or (r1, r2, r3, r4) != (0, 0, 0, 0)
            or not 1 <= count <= MAX_ROWS or table != HEADER.size
            or data != table + 12 * count or data >= len(raw)):
        fail('format', 'Unqualified SMSG header or table layout')
    offsets = tuple(OFFSET.unpack_from(raw, table + 4 * i)[0] for i in range(count * 3))
    order = tuple(sorted(range(len(offsets)), key=offsets.__getitem__))
    buffer = memoryview(raw)[data:]
    values = [''] * len(offsets)
    next_offset = 0
    for slot in order:
        at = offsets[slot]
        if at != next_offset:
            fail('format', 'SMSG storage must be contiguous without aliased pointers')
        end = raw.find(b'\0', data + at)
        if end < 0:
            fail('format', 'Missing native SMSG terminator')
        end -= data
        if end - at > MAX_TEXT * 4:
            fail('limit', 'Native SMSG field exceeds the bounded UTF-8 length')
        try:
            values[slot] = bytes(buffer[at:end]).decode('utf-8')
        except UnicodeDecodeError:
            fail('format', 'Native SMSG string is not UTF-8')
        next_offset = end + 1
    if next_offset != len(buffer):
        fail('format', 'SMSG has unqualified trailing bytes')
    return Table(tuple(values), order, data)


class SystemText:
    api_version = 1
    format_id = CODEC_ID
    version = '1.0.0'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the qualified native English SMSG dialect')

    def parse(self, raw, config):
        self.validate_config(config)
        table = parse_table(raw)
        units = []
        for row, source in enumerate(table.values[2::3]):
            if not source:
                continue
            text_tokens(source)
            units.append(Unit(f'row-{row:05d}', source, order=row))
        return Document(CODEC_ID, raw, tuple(units), table)

    def render(self, document, translations, config):
        if type(document) is not Document or type(document.raw) is not bytes:
            fail('snapshot', 'Expected the original SMSG document')
        original = self.parse(document.raw, config)
        if original != document or type(document.state) is not Table or original.state != document.state:
            fail('snapshot', 'SMSG source lineage changed')
        if not isinstance(translations, Mapping) or len(translations) > len(original.units):
            fail('mapping', 'Expected bounded SMSG target map')
        known = {unit.key: unit for unit in original.units}
        changes = {}
        for count, (key, value) in enumerate(translations.items()):
            if count >= len(known) or type(key) is not str or key not in known or key in changes:
                fail('mapping', 'Unknown or repeated SMSG key')
            source = known[key].source
            if text_tokens(value) != text_tokens(source) or not value.strip():
                fail('control', 'Preserve every ordered native SMSG control')
            changes[key] = value
        if len(changes) != len(translations) or original != document or original.state != document.state:
            fail('mapping', 'SMSG mapping or snapshot changed during capture')
        if all(known[key].source == value for key, value in changes.items()):
            return original.raw
        table = original.state
        values = list(table.values)
        for key, value in changes.items():
            values[3 * known[key].order + 2] = value
        total = table.payload_start + sum(len(text.encode('utf-8')) + 1 for text in values)
        if total > MAX_BYTES:
            fail('limit', 'Rendered SMSG exceeds its native byte budget')
        out = bytearray(original.raw[:table.payload_start])
        for slot in table.physical_slots:
            OFFSET.pack_into(out, HEADER.size + 4 * slot, len(out) - table.payload_start)
            out.extend(values[slot].encode('utf-8') + b'\0')
        result = bytes(out)
        fresh = parse_table(result)
        if fresh.values != tuple(values) or fresh.physical_slots != table.physical_slots or len(result) != total:
            fail('verification', 'Native SMSG values or storage order changed outside targets')
        return result
