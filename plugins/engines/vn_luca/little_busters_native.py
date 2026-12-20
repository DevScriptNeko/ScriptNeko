# SPDX-License-Identifier: GPL-3.0-only
"""Original Little Busters clear SCRIPT records and authored English fields.

Format facts from MIT LuckSystem 8146592658f61cd4016464fa67da6348c6bbc3af
LB_EN operator and local source checks. No upstream implementation is copied.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import re

from scriptneko.sdk import Document, FormatError, Unit
from .loopers_dialogue import U16, U32, records
from .script import MAX_BYTES

ID = 'vn_luca:little-busters-english-dialogue'
CONFIG = {'variant': 'little-busters-message-choice-v1'}
SCENE = re.compile(r'SEEN[0-9]{4}')
CALL = re.compile(rb'seen[0-9]{4}')
BOOKMARK = re.compile(rb'([^:,\x00-\x1f\x7f]{1,80}):([0-9]{1,9}),')
CONTROLS = re.compile(r'(\$\([^\r\n$]{1,60}\)|\$[A-Za-z][0-9]{0,6}|[\[\]{}§%$@\\<>\r\n])')


def fail(code, message):
    raise FormatError(code, message)


def utf16z(raw, start, stop):
    for end in range(start, stop - 1, 2):
        if raw[end:end + 2] == b'\0\0':
            try:
                return end + 2, raw[start:end].decode('utf-16-le')
            except UnicodeError:
                fail('encoding', 'Malformed Little Busters UTF-16LE field')
    fail('bounds', 'Unterminated Little Busters UTF-16LE field')


def speaker_prefix(value):
    if value.startswith('`') and '@' in value:
        name, _, body = value[1:].partition('@')
        if 0 < len(name) <= 96 and name.isprintable():
            label = name if any(c.isalpha() for c in name) and not any(c in name for c in '$\\%[]{}<&>#') else None
            return '`' + name + '@', body, label
    return '', value, None


def valid_target(source, target):
    if type(target) is not str or not target or len(target) > 8192:
        return False
    if any(ord(c) < 32 and c not in '\n\r' for c in target):
        return False
    prefix, body, _ = speaker_prefix(source)
    target_prefix, target_body, _ = speaker_prefix(target)
    if prefix != target_prefix:
        return False
    before, after = CONTROLS.split(body), CONTROLS.split(target_body)
    return before[1::2] == after[1::2] and all(bool(a) == bool(b) for a, b in zip(before[::2], after[::2], strict=True))


@dataclass(frozen=True)
class Entry:
    order: int
    first: int
    last: int


def field(raw, row):
    first = row.params + (2 if row.opcode == 31 else 8)
    english, _ = utf16z(raw, first, row.stop)
    end, value = utf16z(raw, english, row.stop)
    widths = {31:(1,5),33:(6,),105:(0,)}[row.opcode]
    if row.stop - end not in widths:
        fail('variant', 'Unexpected Little Busters message or choice tail')
    return english, end - 2, value


def branch_positions(raw, row):
    opcode = row.opcode
    if opcode in (14, 16):
        if row.stop - row.params != (4 if opcode == 14 else 6):
            fail('branch', 'Unexpected Little Busters local branch width')
        return (row.stop - 4,)
    if opcode not in (15, 17, 18):
        return ()
    nul = raw.find(b'\0', row.params, row.stop)
    extent = row.stop - nul - 1
    if nul <= row.params or extent < 4 or extent % 4 or (opcode != 15 and extent != 4):
        fail('branch', 'Unexpected Little Busters expression or offset table')
    return range(nul + 1, row.stop, 4)


def external_reference(raw, row):
    if row.opcode not in (20, 21):
        return None
    start = row.params + 2 * (row.opcode == 21)
    stop = raw.find(b'\0', start, row.stop)
    if stop <= start or not CALL.fullmatch(raw[start:stop]):
        fail('branch', 'Unrecognized Little Busters cross-scene reference')
    name = raw[start:stop].decode('ascii')
    length = row.stop - stop - 1
    if not length and row.opcode == 20:
        return name, None, 0
    if length < 4 or (row.opcode == 20 and length != 4):
        fail('branch', 'Little Busters cross-scene offset has unexpected width')
    position = stop + 1
    return name, position, U32.unpack_from(raw, position)[0]


def relocate_label(data, offsets):
    output = []
    start = 0
    for entry in BOOKMARK.finditer(data):
        if entry.start() != start:
            fail('branch', 'Unknown Little Busters bookmark field')
        offset = int(entry[2])
        if offset not in offsets:
            fail('branch', 'Little Busters bookmark lacks an instruction boundary')
        output.append(entry[0] if offsets[offset] == offset else entry[1] + b':' + str(offsets[offset]).encode() + b',')
        start = entry.end()
    if start != len(data):
        fail('branch', 'Unqualified Little Busters bookmark suffix')
    return b''.join(output)


class LittleBustersEnglish:
    api_version = 1
    version = '1.0.0'
    format_id = ID

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the Little Busters English scenario variant')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 4 <= len(raw) <= MAX_BYTES:
            fail('bounds', 'Little Busters script exceeds its supported byte range')
        units = []
        fields = []
        rows = records(raw)
        for order, row in enumerate(rows):
            if row.opcode not in (31, 33, 105):
                continue
            first, end, value = field(raw, row)
            if not value:
                continue
            family = {31:'message',33:'choice',105:'saya-voice-caption'}[row.opcode]
            name = speaker_prefix(value)[2] if row.opcode in (31,105) else None
            units.append(Unit(f'{family}-{order:06d}', value, speaker=name, order=order))
            fields.append(Entry(order, first, end))
        return Document(ID, raw, tuple(units), (rows, tuple(fields)))

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('snapshot', 'Little Busters requires an original scenario document')
        before = self.parse(document.raw, config)
        if document != before:
            fail('snapshot', 'Little Busters inspected scenario changed')
        choices = dict(translations)
        if choices.keys() - {unit.key for unit in before.units}:
            fail('key', 'Translation refers to an absent Little Busters field')
        rows, fields = before.state
        changes = {}
        for unit, span in zip(before.units, fields, strict=True):
            value = choices.get(unit.key, unit.source)
            if value == unit.source:
                continue
            if not valid_target(unit.source, value):
                fail('control', 'Preserve Little Busters authored names and inline controls')
            try:
                changes[span.order] = (span, value.encode('utf-16-le', 'strict'))
            except UnicodeError:
                fail('encoding', 'Little Busters replacement requires valid UTF-16LE')
        if not changes:
            return before.raw
        raw = before.raw
        output = bytearray()
        offsets = {}
        for order, row in enumerate(rows):
            offsets[row.offset] = len(output)
            if order not in changes:
                output.extend(raw[row.offset:row.following])
                continue
            span, encoded = changes[order]
            width = row.stop - row.offset + len(encoded) - (span.last - span.first)
            if not 4 <= width <= 65535:
                fail('limit', 'Little Busters modified record exceeds its native width')
            output.extend(U16.pack(width) + raw[row.offset + 2:span.first] + encoded + raw[span.last:row.following])
        if len(output) > MAX_BYTES:
            fail('limit', 'Little Busters modified source exceeds its byte budget')
        for row in rows:
            for position in branch_positions(raw, row):
                target = U32.unpack_from(raw, position)[0]
                if target not in offsets:
                    fail('branch', 'Little Busters local target is not an instruction boundary')
                U32.pack_into(output, offsets[row.offset] + position - row.offset, offsets[target])
        result = bytes(output)
        fresh = self.parse(result, config)
        actual = [(u.key, u.source, u.speaker) for u in fresh.units]
        expected = [(u.key, choices.get(u.key, u.source), u.speaker) for u in before.units]
        if actual != expected:
            fail('projection', 'Little Busters edit changed source attribution or field keys')
        return result
