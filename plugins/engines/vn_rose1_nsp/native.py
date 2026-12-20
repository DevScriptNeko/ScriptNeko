"""Inert reader for the NSCRIPT! text tables and their literal bytecode references.

SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import dataclass
import re
from struct import Struct
import unicodedata

from scriptneko.sdk import FormatError

HEADER = Struct('<8s5I')
U32 = Struct('<I')
U16 = Struct('<H')
MAX_BYTES = 8 * 1024 * 1024
MAX_TABLE = 100000
MAX_LITERAL = 8192
ALIAS = re.compile(r'[a-z_][a-z_0-9]{0,39}')
LANGUAGES = {'en', 'jp', 'cns', 'cnt'}


def fail(code, message):
    raise FormatError(code, message)


def literal(value):
    return (type(value) is str and any(ch.isalnum() for ch in value)
            and all(not unicodedata.category(ch).startswith('C') for ch in value))


class Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def take(self, length):
        end = self.pos + length
        if not 0 <= length or end > len(self.data):
            fail('bounds', 'NScript field crosses its native boundary')
        value = self.data[self.pos:end]
        self.pos = end
        return value

    def number(self, field):
        return field.unpack(self.take(field.size))[0]

    def byte(self):
        return self.take(1)[0]

    def string(self):
        count = 0
        for shift in (0, 7, 14):
            octet = self.byte()
            count |= (octet & 127) << shift
            if octet < 128:
                break
        if octet >= 128 or not count <= MAX_LITERAL:
            fail('limit', 'NScript string exceeds its bounded UTF-8 range')
        try:
            return self.take(count).decode('utf-8')
        except UnicodeDecodeError as error:
            raise FormatError('encoding', 'Invalid NScript UTF-8 literal') from error


@dataclass(frozen=True, slots=True)
class Argument:
    kind: int
    value: int | None
    offset: int


@dataclass(frozen=True, slots=True)
class Instruction:
    offset: int
    end: int
    op: int
    action: str | int | None = None
    arguments: tuple = ()
    target: int | None = None


@dataclass(frozen=True, slots=True)
class Native:
    code: bytes
    strings: tuple
    string_end: int
    instructions: tuple
    labels: tuple


def encoded_string(text):
    try:
        payload = text.encode('utf-8')
    except UnicodeEncodeError as error:
        raise FormatError('encoding', 'Invalid NScript replacement encoding') from error
    count = len(payload)
    if count > MAX_LITERAL:
        fail('limit', 'NScript replacement exceeds its UTF-8 length budget')
    prefix = bytearray()
    while count > 127:
        prefix.append((count & 127) | 128)
        count >>= 7
    prefix.append(count)
    return bytes(prefix) + payload


def argument(reader, strings, depth=0):
    if depth >= 32:
        fail('limit', 'NScript argument nesting exceeds its budget')
    kind = reader.byte()
    offset = reader.pos
    value = None
    if kind <= 3:
        value = reader.number(U32)
        if kind != 2 and value >= len(strings):
            fail('reference', 'NScript string reference is out of range')
    elif kind == 4:
        count = reader.byte()
        if not 1 <= count <= 16:
            fail('variant', 'Unsupported NScript array rank')
        for _ in range(count + 1):
            argument(reader, strings, depth + 1)
    elif kind in (5, 6):
        argument(reader, strings, depth + 1)
    elif kind in (7, 8):
        if kind == 8 and reader.byte() > 11:
            fail('variant', 'Unsupported NScript arithmetic operand')
        argument(reader, strings, depth + 1)
        argument(reader, strings, depth + 1)
    else:
        fail('variant', 'Unknown NScript argument type')
    return Argument(kind, value, offset)


def instructions(code, strings, commands):
    reader = Reader(code)
    result = []
    while reader.pos < len(code):
        start = reader.pos
        op = reader.byte()
        action = target = None
        args = ()
        if op == 0:
            command = reader.number(U16)
            if command >= len(commands):
                fail('reference', 'NScript command reference is out of range')
            action = commands[command]
            args = tuple(argument(reader, strings) for _ in range(reader.byte()))
        elif op == 1:
            action = reader.byte()
            if action in (1, 5):
                args = (argument(reader, strings),)
            elif action not in (0, 2, 3, 4):
                fail('variant', 'Unsupported NScript text action')
        elif op == 2:
            reader.take(4)
        elif op == 3:
            target = reader.number(U32)
        elif op in (4, 8):
            args = (argument(reader, strings),)
            target = reader.number(U32)
        elif op == 5:
            args = (argument(reader, strings),)
            if args[0].kind != 4:
                fail('variant', 'Invalid NScript array declaration')
        elif op in (6, 7):
            action = reader.number(U16)
        else:
            fail('variant', 'Unknown NScript opcode')
        result.append(Instruction(start, reader.pos, op, action, args, target))
    return tuple(result)


def parse_native(raw):
    if type(raw) is not bytes or not HEADER.size <= len(raw) <= MAX_BYTES:
        fail('limit', 'NScript source exceeds its byte budget')
    reader = Reader(raw)
    magic, size, strings, commands, labels, anchors = HEADER.unpack(reader.take(HEADER.size))
    if magic != b'NSCRIPT!' or not 1 <= size <= MAX_BYTES or max(strings, commands, labels, anchors) > MAX_TABLE:
        fail('variant', 'Expected the bounded NSCRIPT! layout')
    code = reader.take(size)
    texts = tuple(reader.string() for _ in range(strings))
    string_end = reader.pos
    command_names = tuple(reader.string() for _ in range(commands))
    native_labels = tuple((reader.string(), reader.number(U32)) for _ in range(labels))
    anchor_positions = []
    for _ in range(anchors):
        reader.string()
        count = reader.number(U32)
        if count > MAX_TABLE:
            fail('limit', 'NScript anchor count exceeds its budget')
        anchor_positions.extend(reader.number(U32) for _ in range(count))
    rows = instructions(code, texts, command_names)
    boundaries = {row.offset for row in rows} | {len(code)}
    if (reader.pos != len(raw)
            or any(row.target not in boundaries for row in rows if row.target is not None)
            or any(offset not in boundaries for _, offset in native_labels)
            or any(offset not in boundaries for offset in anchor_positions)):
        fail('bounds', 'NScript jump, label or anchor boundary is invalid')
    return Native(code, texts, string_end, rows, native_labels)


def language_groups(native, locale):
    rows = native.instructions
    for position, row in enumerate(rows):
        if row.op != 8:
            continue
        arg = row.arguments[0]
        if (arg.kind != 3 or native.strings[arg.value] not in LANGUAGES
                or row.target < row.end):
            fail('variant', 'Unsupported NScript language branch')
        if native.strings[arg.value] != locale:
            continue
        group = []
        for cursor in range(position + 1, len(rows)):
            nested = rows[cursor]
            if nested.offset >= row.target:
                break
            group.append(nested)
        yield row, tuple(group)
