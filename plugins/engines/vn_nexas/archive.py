# SPDX-License-Identifier: GPL-3.0-only
"""NeXAS PAC variant 4, with the published keyless Huffman index representation."""
from collections import Counter
from collections.abc import Mapping
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
from heapq import heapify, heappop, heappush
import os
import re
import struct
from tempfile import SpooledTemporaryFile
import zlib

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

CODEC = 'vn_nexas:pac4'
VARIANT = 'nexas-pac4-contiguous-zlib-v1'
HEADER = struct.Struct('<4sII')
INDEX = struct.Struct('<64sIII')
U32 = struct.Struct('<I')
CHUNK = 1024**2
MAX_MEMBER = 128 * CHUNK
MAX_ARCHIVE = 8 * 1024**3
MAX_COUNT = 80000
PNG = b'\x89PNG\r\n\x1a\n'
COMPLEMENT = bytes(range(255, -1, -1))
_BAD_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]')


def fail(code, message):
    raise GameAssetError(code, message)


def size(stream):
    start = stream.tell()
    length = stream.seek(0, 2)
    stream.seek(start)
    if type(length) is not int or length < 0:
        fail('stream', 'Expected a bounded seekable NeXAS stream')
    return length


def read(stream, at, count):
    stream.seek(at)
    data = stream.read(count)
    if type(data) is not bytes or len(data) != count:
        fail('truncated', 'NeXAS PAC read did not close its extent')
    return data


def chunks(stream, at, count):
    for cursor in range(at, at + count, CHUNK):
        yield read(stream, cursor, min(CHUNK, at + count - cursor))


def write(stream, data):
    if stream.write(data) != len(data):
        fail('stream', 'NeXAS PAC write did not complete')


def aliases(first, second):
    if first is second:
        return True
    try:
        a, b = os.fstat(first.fileno()), os.fstat(second.fileno())
    except (AttributeError, OSError):
        return False
    return bool(a.st_ino and b.st_ino and (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino))


def fingerprint(source, total):
    digest = sha256()
    for block in chunks(source, 0, total):
        digest.update(block)
    return digest.digest()


class BitReader:
    def __init__(self, raw):
        self.raw = raw
        self.position = 0

    def bit(self):
        if self.position >= len(self.raw) * 8:
            fail('huffman', 'NeXAS index lacks enough Huffman bits')
        offset = self.position
        self.position += 1
        return (self.raw[offset >> 3] >> (7 - (offset & 7))) & 1

    def byte(self):
        value = 0
        for _ in range(8):
            value = (value << 1) | self.bit()
        return value


class BitWriter:
    def __init__(self):
        self.output = bytearray()
        self.pending = self.count = 0

    def put(self, value, length):
        self.pending = (self.pending << length) | value
        self.count += length
        while self.count >= 8:
            self.count -= 8
            self.output.append(self.pending >> self.count)
            self.pending &= (1 << self.count) - 1

    def finish(self):
        if self.count:
            self.output.append(self.pending << (8 - self.count))
        return bytes(self.output).translate(COMPLEMENT)


def decode_index(packed, expected):
    reader = BitReader(packed.translate(COMPLEMENT))
    leaves = set()
    branches = []

    def read_tree(depth):
        if depth > 32 or len(branches) > 255:
            fail('huffman', 'NeXAS Huffman tree exceeds its shape budget')
        if not reader.bit():
            value = reader.byte()
            if value in leaves:
                fail('huffman', 'NeXAS Huffman index contains a duplicate leaf')
            leaves.add(value)
            return value
        left = read_tree(depth + 1)
        right = read_tree(depth + 1)
        branches.append((left, right))
        return len(branches) + 255

    root = read_tree(0)
    output = bytearray(expected)
    for position in range(expected):
        leaf = root
        while leaf >= 256:
            leaf = branches[leaf - 256][reader.bit()]
        output[position] = leaf
    padding = len(reader.raw) * 8 - reader.position
    if padding > 7:
        fail('huffman', 'NeXAS index has more than one partial byte of padding')
    return bytes(output)


def encode_index(raw):
    symbols = [(count, value, value) for value, count in Counter(raw).items()]
    heapify(symbols)
    order = 256
    while len(symbols) > 1:
        a, _, left = heappop(symbols)
        b, _, right = heappop(symbols)
        heappush(symbols, (a + b, order, (left, right)))
        order += 1
    writer = BitWriter()
    codes = {}

    def put_tree(node, bits, length):
        if length > 32:
            fail('huffman', 'NeXAS output Huffman tree exceeds the native depth limit')
        if type(node) is int:
            writer.put(node, 9)
            codes[node] = bits, length
        else:
            writer.put(1, 1)
            put_tree(node[0], bits << 1, length + 1)
            put_tree(node[1], (bits << 1) | 1, length + 1)

    put_tree(symbols[0][2], 0, 0)
    for byte in raw:
        writer.put(*codes[byte])
    return writer.finish()


@dataclass(frozen=True)
class Record:
    label: bytes
    offset: int
    expanded: int
    stored: int

    @property
    def compressed(self):
        return self.expanded != self.stored


@dataclass(frozen=True)
class Snapshot:
    header: bytes
    total: int
    digest: bytes
    records: tuple[Record, ...]
    projection: str


def header_bytes(source, record):
    packed = read(source, record.offset, min(record.stored, 4096))
    if not record.compressed:
        return packed[:54]
    try:
        return zlib.decompressobj().decompress(packed, 54)
    except zlib.error as error:
        raise GameAssetError('compression', 'Invalid NeXAS zlib member header') from error


def image_kind(raw, expanded):
    if len(raw) >= 33 and raw.startswith(PNG):
        width, height = struct.unpack_from('>II', raw, 16)
        return 'png' if width > 0 and height > 0 and width * height <= 64_000_000 else None
    if len(raw) != 54 or not raw.startswith(b'BM'):
        return None
    total, reserved, at, dib, width, height, planes, bits, compression, hinted = struct.unpack_from('<4I2i2H2I', raw, 2)
    if (total != expanded or reserved or at != 54 or dib != 40 or width <= 0 or height <= 0
            or width * height > 64_000_000 or planes != 1 or bits not in (24, 32) or compression):
        return None
    pixels = ((width * (bits // 8) + 3) & ~3) * height
    if expanded == at + pixels and hinted in (0, pixels):
        return 'bmp'
    if 2 <= expanded - at - pixels <= 65536 and hinted == expanded - at:
        return 'bmp-padded'
    return None


def view(source, record, ordinal, projection):
    label = record.label.split(b'\0', 1)[0]
    try:
        native = label.decode('cp932')
    except UnicodeError as error:
        raise GameAssetError('member_name', 'NeXAS member labels require native CP932') from error
    if not native or native.encode('cp932') != label:
        fail('member_name', 'NeXAS member label is not losslessly representable')
    stem, dot, ext = native.rpartition('.')
    display = _BAD_NAME.sub('_', stem if dot else native).rstrip(' .') or 'asset'
    extension = ext.lower() if dot else ''
    if projection == 'script' and extension == 'bin':
        return f'script/{ordinal:05d}-{display}.bin'
    if projection == 'graphics' and extension in ('png', 'bmp'):
        kind = image_kind(header_bytes(source, record), record.expanded)
        if kind:
            suffix = 'png' if kind == 'png' else 'bmp'
            return f'{kind}/{ordinal:05d}-{display}.{suffix}'
    return f'native/{ordinal:05d}-{display}.dat'


def compress_member(replacement, expanded, exit_stack):
    for level in (6, 9, 1, 0):
        spool = exit_stack.enter_context(SpooledTemporaryFile(max_size=8 * CHUNK, mode='w+b'))
        compressor = zlib.compressobj(level)
        for data in chunks(replacement, 0, expanded):
            write(spool, compressor.compress(data))
        write(spool, compressor.flush())
        stored = size(spool)
        if stored != expanded and stored <= MAX_MEMBER:
            return spool, stored
        spool.close()
    fail('representation', 'NeXAS changed member cannot retain its compressed representation')


class NexasPac4:
    api_version = 1
    codec_id = CODEC
    version = '1.0.0'
    can_write = True
    _header_storage = 4
    _record_type = Record

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'projection'}
                or config.get('variant') != VARIANT or config.get('projection') not in ('script', 'graphics')):
            fail('config', 'Select the explicit NeXAS PAC variant and projection')

    def inspect(self, source, config):
        self.validate_config(config)
        total = size(source)
        if not HEADER.size + 5 <= total <= MAX_ARCHIVE:
            fail('limit', 'NeXAS PAC exceeds its archive budget')
        header = read(source, 0, HEADER.size)
        tag, count, variant = HEADER.unpack(header)
        if tag[:3] != b'PAC' or variant != self._header_storage or not 1 <= count <= MAX_COUNT:
            fail('signature', 'Only the selected qualified NeXAS PAC storage method is supported')
        packed_length, = U32.unpack(read(source, total - 4, 4))
        index_start = total - 4 - packed_length
        if not 0 < packed_length <= count * INDEX.size * 2 or index_start < HEADER.size:
            fail('structure', 'NeXAS index does not fit the native suffix')
        body = decode_index(read(source, index_start, packed_length), count * INDEX.size)
        position = HEADER.size
        records, members, labels = [], [], set()
        projection = config['projection']
        for ordinal, (label, offset, expanded, stored) in enumerate(INDEX.iter_unpack(body)):
            key = label.split(b'\0', 1)[0].lower()
            if key in labels or offset != position or not 0 < expanded <= MAX_MEMBER or not 0 < stored <= MAX_MEMBER or position + stored > index_start:
                fail('structure', 'NeXAS PAC member does not match its contiguous native extent')
            labels.add(key)
            record = self._record_type(label, offset, expanded, stored)
            records.append(record)
            members.append(ArchiveMember(str(ordinal), view(source, record, ordinal, projection), expanded, ordinal))
            position += stored
        if position != index_start:
            fail('structure', 'NeXAS PAC data does not close at its Huffman directory')
        state = Snapshot(header, total, fingerprint(source, total), tuple(records), projection)
        return ArchiveIndex(self.codec_id, tuple(members), state)

    def _snapshot(self, source, index, config):
        self.validate_config(config)
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id or type(index.state) is not Snapshot
                or index.state.projection != config['projection'] or index.state.total != size(source)):
            fail('conflict', 'NeXAS PAC snapshot differs from its source')
        return index.state

    def read_member(self, source, index, key, output, config):
        state = self._snapshot(source, index, config)
        if aliases(source, output):
            fail('stream', 'NeXAS PAC input and output streams must be distinct')
        ordinal = index.member(key).state
        if type(ordinal) is not int or not 0 <= ordinal < len(state.records):
            fail('unknown_member', 'NeXAS PAC member has no qualified native extent')
        record = state.records[ordinal]
        if not record.compressed:
            for block in chunks(source, record.offset, record.stored):
                write(output, block)
            return
        reader = zlib.decompressobj()
        emitted = 0
        try:
            for block in chunks(source, record.offset, record.stored):
                data = reader.decompress(block, record.expanded - emitted + 1)
                emitted += len(data)
                if emitted > record.expanded or reader.unconsumed_tail or reader.unused_data:
                    fail('compression', 'NeXAS zlib member exceeds its native extent')
                write(output, data)
        except zlib.error as error:
            raise GameAssetError('compression', 'Invalid NeXAS zlib member') from error
        if emitted != record.expanded or not reader.eof:
            fail('compression', 'NeXAS zlib member did not close its native extent')

    def rebuild(self, source, index, replacements, output, config):
        state = self._snapshot(source, index, config)
        fresh = self.inspect(source, config)
        if fresh.state != state or fresh.members != index.members:
            fail('conflict', 'NeXAS PAC bytes differ from the captured snapshot')
        if (not isinstance(replacements, Mapping) or len(replacements) > len(fresh.members)
                or aliases(source, output) or size(output) or output.tell()):
            fail('contract', 'NeXAS PAC rebuild requires bounded inputs and a fresh output')
        if not replacements:
            for block in chunks(source, 0, state.total):
                write(output, block)
            return
        with ExitStack() as stack:
            changes = {}
            for key, replacement in replacements.items():
                ordinal = fresh.member(key).state
                if ordinal in changes or aliases(source, replacement) or aliases(output, replacement):
                    fail('contract', 'NeXAS PAC replacements require unique, separate streams')
                record = state.records[ordinal]
                expanded = size(replacement)
                if not 0 < expanded <= MAX_MEMBER:
                    fail('limit', 'NeXAS replacement exceeds its expanded member budget')
                stream, stored = compress_member(replacement, expanded, stack) if record.compressed else (replacement, expanded)
                changes[ordinal] = stream, expanded, stored
            if len(changes) != len(replacements):
                fail('contract', 'NeXAS replacement mapping changed during capture')
            table = bytearray()
            position = HEADER.size
            for ordinal, record in enumerate(state.records):
                item = changes.get(ordinal)
                expanded, stored = item[1:] if item else (record.expanded, record.stored)
                if position >= 1 << 32:
                    fail('limit', 'NeXAS rebuilt member offset exceeds its native 32-bit field')
                table.extend(INDEX.pack(record.label, position, expanded, stored))
                position += stored
            encoded = encode_index(table)
            if position >= 1 << 32 or position + len(encoded) + 4 > MAX_ARCHIVE or len(encoded) > len(table) * 2:
                fail('limit', 'NeXAS rebuilt PAC exceeds its native budget')
            write(output, state.header)
            for ordinal, record in enumerate(state.records):
                item = changes.get(ordinal)
                stream, offset, stored = (item[0], 0, item[2]) if item else (source, record.offset, record.stored)
                for block in chunks(stream, offset, stored):
                    write(output, block)
            write(output, encoded)
            write(output, U32.pack(len(encoded)))
