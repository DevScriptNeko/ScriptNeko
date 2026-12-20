# SPDX-License-Identifier: GPL-3.0-only
"""Clear UTF directory primitives adapted from ScriptNeko vn_cri_iwaihime."""

from collections.abc import Mapping
from dataclasses import dataclass
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError




ALIGNMENT = 2048
MAX_ARCHIVE = 4 * 1024**3
MAX_MEMBER = 64 * 1024**2
CHUNK = 1024**2
PACKET = struct.Struct('<4sIQ')
UTF = struct.Struct('>4s5I2HI')
WIDTHS = (1, 1, 2, 2, 4, 4, 8, 8, 4, 8, 4, 8)


def fail(code, message):
    raise GameAssetError(code, message)


def size(stream):
    position = stream.tell()
    end = stream.seek(0, 2)
    stream.seek(position)
    return end


def read(stream, start, amount):
    if amount > CHUNK:
        return b''.join(read(stream, offset, min(CHUNK, start + amount - offset))
                        for offset in range(start, start + amount, CHUNK))
    stream.seek(start)
    data = stream.read(amount)
    if not isinstance(data, bytes) or len(data) != amount:
        fail('truncated', 'CPK native source returned an incomplete extent')
    return data


def write(stream, data):
    if stream.write(data) != len(data):
        fail('stream', 'CPK output returned an incomplete write')


def aligned(length):
    return (length + ALIGNMENT - 1) & -ALIGNMENT


@dataclass(frozen=True)
class Cell:
    kind: int
    position: int
    value: int

    def patch(self, target, value):
        width = WIDTHS[self.kind]
        if self.position < 0 or not 0 <= value < 1 << (8 * width):
            fail('bounds', 'CPK size cannot be represented in its existing field')
        target[self.position:self.position + width] = value.to_bytes(width, 'big')


def table(raw, start, length):
    limit = start + length
    if length < UTF.size or limit > len(raw):
        fail('variant', 'Truncated clear @UTF table')
    magic, used, rows, strings, data, _, columns, stride, count = UTF.unpack_from(raw, start)
    if (magic != b'@UTF' or used + 8 != length or not UTF.size - 8 <= rows <= strings <= data <= used
            or rows + stride * count > strings or not 1 <= columns <= 64 or count > 16000):
        fail('variant', 'CPK requires a bounded clear @UTF table')
    row_start, string_start, data_start = (start + 8 + relative for relative in (rows, strings, data))

    def label(relative):
        at = string_start + relative
        end = raw.find(b'\0', at, data_start)
        if not string_start <= at < end <= data_start:
            fail('variant', 'Invalid @UTF column label')
        try:
            return raw[at:end].decode('ascii')
        except UnicodeError as error:
            raise GameAssetError('variant', 'Expected a plain @UTF column label') from error

    cursor, schema = start + UTF.size, {}

    def get(position, kind):
        width = WIDTHS[kind]
        return Cell(kind, position, int.from_bytes(raw[position:position + width], 'big')), position + width

    for _ in range(columns):
        if cursor + 5 > row_start:
            fail('variant', 'Truncated @UTF column metadata')
        flag, name_index = struct.unpack_from('>BI', raw, cursor)
        cursor += 5
        mode, kind = divmod(flag, 16)
        name = label(name_index)
        if mode not in (1, 3, 5) or kind >= len(WIDTHS) or name in schema:
            fail('variant', 'Unsupported @UTF column metadata')
        constant = None
        if mode == 3:
            if cursor + WIDTHS[kind] > row_start:
                fail('variant', 'Truncated @UTF column constant')
            constant, cursor = get(cursor, kind)
        schema[name] = (mode, kind, constant)

    if sum(WIDTHS[kind] for mode, kind, _ in schema.values() if mode == 5) != stride:
        fail('variant', 'CPK @UTF row width does not match its fields')
    results = []
    for ordinal in range(count):
        row, cursor = {}, row_start + stride * ordinal
        for key, (mode, kind, constant) in schema.items():
            if mode == 5:
                constant, cursor = get(cursor, kind)
            row[key] = constant
        results.append(row)
    return results, data_start


