# SPDX-License-Identifier: GPL-3.0-only
"""Plain ID-indexed CRI CPK containers from Iwaihime's Windows release."""

from collections.abc import Mapping
from dataclasses import dataclass
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from . import crilayla, texture


ARCHIVE = 'vn_cri_iwaihime:plain-itoc'
VARIANT = 'iwaihime-cpk-7-14-itoc-v1'
ALIGNMENT = 2048
MAX_ARCHIVE = 8 * 1024**3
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


def require_fields(row, fields):
    if any(name not in row or row[name] is None or row[name].kind != kind for name, kind in fields.items()):
        fail('variant', 'CPK table is missing an exact typed field')


def packet(raw, position, expected):
    magic, marker, length = PACKET.unpack_from(raw, position)
    if magic != expected or marker != 255:
        fail('variant', 'Expected a clear CPK table packet')
    return table(raw, position + PACKET.size, length)


def one_row_packet(raw, position, magic):
    rows, data_start = packet(raw, position, magic)
    if len(rows) != 1:
        fail('variant', 'Expected one row in a CPK metadata packet')
    return rows[0], data_start


@dataclass(frozen=True)
class Record:
    start: int
    stored: int
    native: int
    size_field: Cell
    native_field: Cell
    layout: texture.Layout | None


@dataclass(frozen=True)
class Snapshot:
    source_size: int
    prefix: bytes
    stored_total: Cell
    native_total: Cell
    aligned_total: Cell
    records: tuple[Record, ...]
    compressed: bool


class IwaihimeCpk:
    api_version, version, can_write = 1, '1.0.0', True
    codec_id = ARCHIVE
    batch_read_api_version = 1
    allow_low_table = False

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'compressed'}
                or config.get('variant') != VARIANT or type(config['compressed']) is not bool):
            fail('config', 'Select the explicit Iwaihime plain ITOC variant')

    @staticmethod
    def describe(source, offset, stored, native, compressed):
        if compressed:
            original, stream = crilayla.header(read(source, offset, crilayla.HEADER.size), stored)
            if original + crilayla.PREFIX != native or stored == native:
                fail('bounds', 'CPK CRILAYLA entry differs from its extracted extent')
            offset += crilayla.HEADER.size + stream
        elif stored != native:
            fail('bounds', 'CPK raw XTX size differs from its extracted extent')
        return texture.layout(read(source, offset, min(native, 48)), native)

    def inspect(self, source, config):
        self.validate_config(config)
        length = size(source)
        if not ALIGNMENT * 2 < length <= MAX_ARCHIVE:
            fail('limit', 'CPK native length exceeds its bounded extent')
        first = read(source, 0, ALIGNMENT)
        head, _ = one_row_packet(first, 0, b'CPK ')
        require_fields(head, {'ContentOffset': 6, 'ContentSize': 6, 'ItocOffset': 6, 'ItocSize': 6,
                             'EnabledPackedSize': 6, 'EnabledDataSize': 6, 'Files': 4,
                             'Version': 2, 'Revision': 2, 'Align': 2})
        blocked = ('TocOffset', 'EtocOffset', 'HtocOffset', 'GtocOffset', 'HgtocOffset',
                   'EnableTocCrc', 'EnableFileCrc', 'CrcMode', 'CrcTable', 'Codec')
        if (any(head.get(key) and head[key].value for key in blocked)
                or tuple(head[key].value for key in ('Version', 'Revision', 'Align', 'ItocOffset')) != (7, 14, ALIGNMENT, ALIGNMENT)):
            fail('variant', 'CPK requires the exact unprotected ITOC-only revision')
        content = head['ContentOffset'].value
        if not ALIGNMENT * 2 <= content <= min(length, CHUNK) or content % ALIGNMENT:
            fail('variant', 'CPK content start is outside its qualified alignment')
        if not PACKET.size <= head['ItocSize'].value <= content - ALIGNMENT:
            fail('variant', 'CPK ITOC extent exceeds its original directory')
        prefix = read(source, 0, content)
        if head['ItocSize'].value != PACKET.size + PACKET.unpack_from(prefix, ALIGNMENT)[2]:
            fail('variant', 'CPK ITOC packet extent differs from the primary header')
        index, data_start = one_row_packet(prefix, ALIGNMENT, b'ITOC')
        require_fields(index, {'FilesL': 4, 'FilesH': 4, 'DataL': 11, 'DataH': 11})
        low, high = index['FilesL'].value, index['FilesH'].value
        if (low and not self.allow_low_table) or low + high != head['Files'].value or not 1 <= high <= 4000:
            fail('variant', 'CPK requires the native 32-bit size index')
        low_offset, low_size = struct.unpack_from('>II', prefix, index['DataL'].position)
        low_rows, _ = table(prefix, data_start + low_offset, low_size)
        high_offset, high_size = struct.unpack_from('>II', prefix, index['DataH'].position)
        rows, _ = table(prefix, data_start + high_offset, high_size)
        if (len(low_rows) != low or len(rows) != high or low_offset + low_size > high_offset
                or data_start + high_offset + high_size > ALIGNMENT + head['ItocSize'].value):
            fail('variant', 'CPK ITOC nested directory has unexpected rows or extent')
        cursor, records, members = content, [], []
        compressed = config['compressed']
        typed_rows = [(row, width) for entries, width in ((low_rows, 2), (rows, 4)) for row in entries]
        for row, width in typed_rows:
            require_fields(row, {'ID': 2, 'FileSize': width, 'ExtractSize': width})
        typed_rows.sort(key=lambda entry: entry[0]['ID'].value)
        for ordinal, (row, _) in enumerate(typed_rows):
            self.check()
            if row['ID'].value != ordinal:
                fail('variant', 'CPK native member IDs must be contiguous and ordered')
            stored, native = row['FileSize'].value, row['ExtractSize'].value
            if not 48 <= stored <= MAX_MEMBER or not 48 <= native <= MAX_MEMBER or cursor + stored > length:
                fail('bounds', 'CPK member extent is outside its physical source')
            layout = self.describe(source, cursor, stored, native, compressed)
            members.append(ArchiveMember(f'image-{ordinal:05d}', f'images/{ordinal:05d}.xtx', stored, ordinal))
            records.append(Record(cursor, stored, native, row['FileSize'], row['ExtractSize'], layout))
            cursor += aligned(stored)
        if (len({entry.size_field.position for entry in records}) != high + low
                or cursor - content != head['ContentSize'].value or records[-1].start + records[-1].stored != length
                or sum(entry.stored for entry in records) != head['EnabledDataSize'].value
                or sum(entry.native for entry in records) != head['EnabledPackedSize'].value):
            fail('bounds', 'CPK directory totals do not match the exact native container')
        state = Snapshot(length, prefix, head['EnabledDataSize'], head['EnabledPackedSize'], head['ContentSize'], tuple(records), compressed)
        return ArchiveIndex(self.codec_id, tuple(members), state)

    def checked(self, source, index, config):
        self.validate_config(config)
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id or type(index.state) is not Snapshot
                or index.state.compressed != config['compressed'] or size(source) != index.state.source_size
                or read(source, 0, len(index.state.prefix)) != index.state.prefix):
            fail('conflict', 'CPK source no longer matches the indexed metadata')
        return index.state

    def copy(self, source, output, start, count):
        for cursor in range(start, start + count, CHUNK):
            self.check()
            write(output, read(source, cursor, min(CHUNK, start + count - cursor)))

    def read_member(self, source, index, member_key, output, config):
        record = self.checked(source, index, config).records[index.member(member_key).state]
        self.copy(source, output, record.start, record.stored)

    def read_members(self, source, index, keys, open_output, config):
        state = self.checked(source, index, config)
        for key in keys:
            record = state.records[index.member(key).state]
            with open_output(key) as output:
                self.copy(source, output, record.start, record.stored)

    def rebuild(self, source, index, replacements, output, config):
        state = self.checked(source, index, config)
        updated = {}
        for key, stream in replacements.items():
            ordinal = index.member(key).state
            record = state.records[ordinal]
            amount = size(stream)
            if not 48 <= amount <= MAX_MEMBER:
                fail('limit', 'Replacement CPK image exceeds its bounded extent')
            native = read(stream, 0, amount)
            if state.compressed:
                native = crilayla.unpack(native, self.check)
            if len(native) != record.native or texture.layout(native, len(native)) != record.layout:
                fail('variant', 'CPK image replacement changes its native XTX layout')
            updated[ordinal] = (stream, amount, record.native)
        self.rebuild_entries(source, state, updated, output)

    def rebuild_entries(self, source, state, updated, output):
        if not updated:
            self.copy(source, output, 0, state.source_size)
            return
        prefix = bytearray(state.prefix)
        delta_stored = delta_native = delta_aligned = 0
        for ordinal, (_, amount, native) in updated.items():
            entry = state.records[ordinal]
            old_padding, new_padding = aligned(entry.stored) - entry.stored, aligned(amount) - amount
            if ordinal != len(state.records) - 1 and old_padding != new_padding and any(read(source, entry.start + entry.stored, old_padding)):
                fail('variant', 'Cannot resize a CPK entry with opaque alignment bytes')
            entry.size_field.patch(prefix, amount)
            entry.native_field.patch(prefix, native)
            delta_stored += amount - entry.stored
            delta_native += native - entry.native
            delta_aligned += aligned(amount) - aligned(entry.stored)
        state.stored_total.patch(prefix, state.stored_total.value + delta_stored)
        state.native_total.patch(prefix, state.native_total.value + delta_native)
        state.aligned_total.patch(prefix, state.aligned_total.value + delta_aligned)
        write(output, prefix)
        for ordinal, entry in enumerate(state.records):
            last = ordinal == len(state.records) - 1
            changed = updated.get(ordinal)
            if changed is None:
                self.copy(source, output, entry.start, entry.stored if last else aligned(entry.stored))
                continue
            stream, amount, _ = changed
            self.copy(stream, output, 0, amount)
            if not last:
                old_padding, new_padding = aligned(entry.stored) - entry.stored, aligned(amount) - amount
                if old_padding == new_padding:
                    self.copy(source, output, entry.start + entry.stored, old_padding)
                else:
                    write(output, bytes(new_padding))
