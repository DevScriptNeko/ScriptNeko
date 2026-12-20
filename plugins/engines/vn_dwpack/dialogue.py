"""Literal message and name calls in the two Hakuoki STCM2L script builds.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import dataclass
import re
from struct import Struct
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit

ID = 'vn_dwpack:hakuoki-dialogue'
VARIANT = 'hakuoki-stcm2l-en-v1'
U32 = Struct('<I')
INS = Struct('<4I')
ARG = Struct('<3I')
CODE = b'CODE_START_\0'
EXPORT = b'EXPORT_DATA\0'
IMMEDIATE_ZERO = 0x40000000
STACK_FIRST = (0xffffff00, IMMEDIATE_ZERO, IMMEDIATE_ZERO)
MAX_BYTES = 8 * 1024 * 1024
MAX_TEXT = 8192
CONTROL = re.compile(r'@|#[A-Za-z][A-Za-z0-9_]*(?:\[[^\[\]\r\n]{0,120}\])?')
NAME = re.compile(r'(?:#Name\[[0-9]+\] )?[\w .?!\x27-]{1,90}')


def fail(code, message):
    raise FormatError(code, message)


@dataclass(frozen=True, slots=True)
class Instruction:
    offset: int
    call: int
    opcode: int
    end: int
    args: tuple
    data_start: int


def instructions(raw):
    if type(raw) is not bytes or len(raw) > MAX_BYTES or not raw.startswith(b'STCM2L '):
        fail('variant', 'Expected a bounded Hakuoki STCM2L script')
    if len(raw) < 128 or raw[80:92] != b'GLOBAL_DATA\0':
        fail('variant', 'Unknown Hakuoki script header')
    export_offset, count, _, collection = INS.unpack_from(raw, 32)
    start = raw.find(CODE, 112, export_offset)
    end = export_offset - len(EXPORT)
    if (start < 0 or raw[end:export_offset] != EXPORT or not 0 < count <= 4096
            or not start < end < export_offset + 40 * count <= collection <= len(raw) - 64):
        fail('bounds', 'Hakuoki script has invalid code, export or collection ranges')
    position = start + len(CODE)
    result = []
    while position < end:
        if end - position < INS.size:
            fail('bounds', 'Incomplete Hakuoki instruction')
        call, opcode, count, size = INS.unpack_from(raw, position)
        data_start = position + INS.size + count * ARG.size
        if (call not in (0, 1) or count > 16 or size % 4
                or not data_start <= position + size <= end):
            fail('bounds', 'Hakuoki instruction has invalid parameters or extent')
        args = tuple(ARG.unpack_from(raw, position + INS.size + index * ARG.size) for index in range(count))
        result.append(Instruction(position, call, opcode, position + size, args, data_start))
        position += size
    return result


def data(raw, pointer):
    if pointer < 112 or pointer > len(raw) - INS.size or pointer % 4:
        return None
    kind, words, subtype, size = INS.unpack_from(raw, pointer)
    if (kind != 0 or subtype != 1 or not 0 < size <= MAX_TEXT or size % 4
            or words * 4 != size or pointer + INS.size + size > len(raw)):
        return None
    return raw[pointer + INS.size:pointer + INS.size + size]


def literal_argument(raw, instruction):
    if len(instruction.args) != 1:
        return None
    pointer, first, second = instruction.args[0]
    if first != IMMEDIATE_ZERO or second != IMMEDIATE_ZERO:
        return None
    body = data(raw, pointer)
    if body is None or b'\0' not in body:
        return None
    payload, padding = body.split(b'\0', 1)
    if any(padding):
        return None
    try:
        return payload.decode('utf-8')
    except UnicodeDecodeError:
        return None


def call_targets(raw, rows):
    # Both known scripts dispatch message and speaker-name commands through
    # a native action selector and a single forwarded literal argument.
    direct = {}
    for row in rows:
        if row.call or row.opcode != 550 or len(row.args) != 8:
            continue
        first = data(raw, row.args[0][0])
        if first in (U32.pack(101), U32.pack(201)) and STACK_FIRST in row.args[1:4]:
            direct[row.offset] = U32.unpack(first)[0]
    targets = dict(direct)
    for i, row in enumerate(rows):
        if row.call or row.opcode != 17:
            continue
        for child in rows[i + 1:i + 3]:
            if child.offset in direct:
                targets[row.offset] = direct[child.offset]
    for i, row in enumerate(rows[:-1]):
        next_row = rows[i + 1]
        if (row.call == 1 and row.args and row.args[0] == STACK_FIRST
                and row.opcode in targets and not next_row.call and next_row.opcode == 0):
            targets[row.offset] = targets[row.opcode]
    return targets


def segments(text):
    start = 0
    for marker in CONTROL.finditer(text):
        yield start, marker.start()
        start = marker.end()
    yield start, len(text)


def text_value(value):
    return (type(value) is str and any(c.isalnum() for c in value)
            and all(not unicodedata.category(c).startswith('C') for c in value))


def native_literal(text):
    try:
        raw = text.encode('utf-8') + b'\0'
    except UnicodeEncodeError as error:
        raise FormatError('encoding', 'Invalid Hakuoki replacement encoding') from error
    padded = raw + bytes(-len(raw) % 4)
    if len(padded) > MAX_TEXT:
        fail('limit', 'Hakuoki replacement exceeds the native literal budget')
    return INS.pack(0, len(padded) // 4, 1, len(padded)) + padded


class HakuokiDialogue:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit English Hakuoki STCM2L variant')

    def parse(self, raw, config):
        self.validate_config(config)
        rows = instructions(raw)
        targets = call_targets(raw, rows)
        units, states, speaker = [], [], None
        for row in rows:
            if not row.call:
                if row.opcode in (0, 3, 6, 500):
                    speaker = None
                continue
            kind = targets.get(row.opcode)
            if kind not in (101, 201):
                continue
            value = literal_argument(raw, row)
            if kind == 201:
                speaker = value if value and NAME.fullmatch(value) and text_value(value) else None
                continue
            if value is None:
                continue
            ranges = []
            for ordinal, (a, b) in enumerate(segments(value)):
                segment = value[a:b]
                text = segment.strip()
                if not text_value(text):
                    continue
                start = a + len(segment) - len(segment.lstrip())
                key = f'line-{row.offset:07d}-{ordinal}'
                units.append(Unit(key, text, speaker=speaker, order=len(units)))
                ranges.append((key, start, start + len(text)))
            if ranges:
                states.append((row.offset + INS.size, value, tuple(ranges)))
        return Document(ID, raw, tuple(units), tuple(states))

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('contract', 'Expected an inspected Hakuoki script and translation mapping')
        before = self.parse(document.raw, config)
        if before != document:
            fail('snapshot', 'Hakuoki document differs from its inspected projection')
        expected = {unit.key: unit.source for unit in before.units}
        changes = {}
        for key, value in translations.items():
            if (type(key) is not str or key not in expected or key in changes
                    or not text_value(value) or CONTROL.search(value) or value != value.strip()):
                fail('literal', 'Hakuoki translation must contain plain text without script commands')
            if expected[key] != value:
                changes[key] = value
                expected[key] = value
        if not changes:
            return before.raw
        out = bytearray(before.raw)
        out.extend(bytes(-len(out) % 4))
        for reference, value, ranges in before.state:
            if any(key in changes for key, _, _ in ranges):
                for key, start, end in reversed(ranges):
                    if key in changes:
                        value = value[:start] + changes[key] + value[end:]
                U32.pack_into(out, reference, len(out))
                out.extend(native_literal(value))
                if len(out) > MAX_BYTES:
                    fail('limit', 'Hakuoki translation exceeds its script budget')
        result = bytes(out)
        after = self.parse(result, config)
        if [(unit.key, unit.source, unit.speaker) for unit in after.units] != [
                (unit.key, expected[unit.key], unit.speaker) for unit in before.units]:
            fail('projection', 'Hakuoki translation altered text or speaker identities')
        return result
