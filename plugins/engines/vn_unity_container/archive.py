"""Own UnityFS6/7 raw/LZ4 container, with opaque node bodies.

Facts/licences and exact exclusions are in README. No UnityPy/AssetStudio code,
SerializedFile parser, textures, UnityCN, keys or payload transforms are used.
"""
from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass
from hashlib import sha256
import os
import re
import struct
import tempfile

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .lz4_block import decode as lz4_decode, literals as lz4_literals
from .freeze import mapping as capture_mapping, configuration as capture_configuration

VARIANT = 'unityfs-6-7-raw-lz4-v1'
CHUNK = 65536
MAX_INDEX = 32 * 1024**2
MAX_BLOCK = 4 * 1024**2
MAX_STORED_BLOCK = 8 * 1024**2
MAX_MEMBER = 256 * 1024**2
MAX_ARCHIVE = 16 * 1024**3
MAX_COUNT = 100000


def _fail(code, message):
    raise GameAssetError(code, message)


def _size(stream):
    try:
        previous = stream.tell()
        stream.seek(0, 2)
        size = stream.tell()
        stream.seek(previous)
    except GameAssetError:
        raise
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError('stream', 'UnityFS requires seekable binary streams') from error
    if type(size) is not int or size < 0:
        _fail('stream', 'UnityFS stream length is invalid')
    return size


def _aliases(first, second):
    if first is second:
        return True
    try:
        left, right = os.fstat(first.fileno()), os.fstat(second.fileno())
        return bool(left.st_ino and (left.st_dev, left.st_ino) == (right.st_dev, right.st_ino))
    except GameAssetError:
        raise
    except (AttributeError, OSError, TypeError, ValueError):
        return False


def _write(stream, block):
    try:
        written = stream.write(block)
    except GameAssetError:
        raise
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError('stream', 'UnityFS requires writable binary output') from error
    if type(written) is not int or written != len(block):
        _fail('stream', 'UnityFS output rejected a complete block')


def _same(first, second):
    """Include opaque dataclass fields and distinguish bool/int/float."""
    if type(first) is not type(second):
        return False
    if is_dataclass(first):
        return all(_same(getattr(first, field.name), getattr(second, field.name)) for field in fields(first))
    if isinstance(first, tuple):
        return len(first) == len(second) and all(_same(a, b) for a, b in zip(first, second))
    return first == second


@dataclass(frozen=True)
class _Block:
    physical: int
    virtual: int
    expanded: int
    stored: int
    flags: int


@dataclass(frozen=True)
class _Node:
    ordinal: int
    offset: int
    size: int
    flags: int
    name: bytes


@dataclass(frozen=True)
class _Snapshot:
    size: int
    prefix: bytes
    size_field: int
    flags: int
    format: int
    aligned: bool
    header_padding: bytes
    data_padding: bytes
    metadata_offset: int
    encoded_metadata: bytes
    metadata: bytes
    data_start: int
    data_end: int
    expanded: int
    blocks: tuple
    nodes: tuple
    members: tuple


class UnityFSArchiveCodec:
    range_cache_limit = 64 * 1024**2
    api_version = 1
    codec_id = 'vn_unity_container:unityfs'
    version = '1.0.0'
    can_write = True
    variant = VARIANT
    formats = (6, 7)
    methods = (0, 2, 3)

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def _check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @classmethod
    def validate_config(cls, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': cls.variant}:
            _fail('config', 'Select the explicit UnityFS6/7 raw/LZ4 variant')

    def _ratio_allowed(self, source, physical, stored, plain, flags):
        return plain <= stored * 1024

    @staticmethod
    def _block_limit(method):
        return MAX_BLOCK

    @staticmethod
    def _stored_block_limit(method):
        return MAX_STORED_BLOCK

    @staticmethod
    def _encode_metadata(raw, method):
        return bytes(raw) if method == 0 else lz4_literals(raw)

    def _blocks(self, stream, offset, length):
        try:
            position = offset
            while length:
                self._check()
                stream.seek(position)
                requested = min(CHUNK, length)
                raw = stream.read(requested)
                if type(raw) is not bytes or not 0 < len(raw) <= requested:
                    _fail('truncated', 'UnityFS source violates its bounded binary extent')
                length -= len(raw)
                position += len(raw)
                yield raw
        except (AttributeError, OSError, TypeError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError('stream', 'UnityFS binary stream cannot be read') from error

    def _read(self, stream, offset, length):
        return b''.join(self._blocks(stream, offset, length))

    def _emit(self, stream, raw):
        for start in range(0, len(raw), CHUNK):
            self._check()
            _write(stream, raw[start:start + CHUNK])

    def _string(self, stream, offset):
        raw = bytearray()
        for _ in range(65):
            char = self._read(stream, offset + len(raw), 1)
            if char == b'\0':
                return bytes(raw), offset + len(raw) + 1
            raw += char
        _fail('version', 'UnityFS version string exceeds 64 bytes')

    def _decode(self, raw, expected, method, limit):
        if method == 0:
            if len(raw) != expected:
                _fail('compression', 'UnityFS raw block lengths differ')
            return raw
        return lz4_decode(raw, expected, limit, self._check)

    @staticmethod
    def engine_version(player, engine):
        match = re.fullmatch(rb'(\d+)\.(\d+)\.(\d+)[fabp]\d+', engine)
        if match is None:
            _fail('version', 'UnityFS requires a fully specified supported engine version')
        return tuple(map(int, match.groups()))

    def inspect(self, source, config):
        return self._inspect(source, config)

    def _inspect(self, source, config, *, private_node_limit=MAX_MEMBER):
        try:
            config = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'UnityFS configuration cannot be captured safely') from error
        self.validate_config(config)
        self._check()
        size = _size(source)
        if not 32 <= size <= MAX_ARCHIVE:
            _fail('limit', 'UnityFS archive exceeds its explicit size budget')
        if self._read(source, 0, 8) != b'UnityFS\0':
            _fail('variant', 'Only standalone UnityFS is supported')
        format_version, = struct.unpack('>I', self._read(source, 8, 4))
        if format_version not in self.formats:
            _fail('version', 'Only UnityFS container versions 6 and 7 are supported')
        player, position = self._string(source, 12)
        engine, position = self._string(source, position)
        if not re.fullmatch(rb'[0-9A-Za-z.\-]+', player):
            _fail('version', 'UnityFS player version is outside the explicit ASCII variant')
        version = self.engine_version(player, engine)
        old = (version[0] < 2020 or version[0] == 2020 and version < (2020, 3, 34)
               or version[0] == 2021 and version < (2021, 3, 2)
               or version[0] == 2022 and version < (2022, 1, 1))
        size_field = position
        declared, packed, expanded, flags = struct.unpack('>QIII', self._read(source, position, 20))
        position += 20
        if declared != size:
            _fail('bounds', 'UnityFS declared size differs from the exact source extent')
        if flags & (0x200 if old else 0x1400):
            _fail('unsupported', 'UnityFS encryption flag is outside this codec')
        allowed = 0x3f | 0x40 | 0x80 | (0 if old else 0x200)
        if flags & ~allowed or not flags & 0x40 or flags & 0x3f not in self.methods:
            _fail('variant', 'UnityFS archive flags or compression are unsupported')
        if not 24 <= expanded <= MAX_INDEX or not 1 <= packed <= MAX_INDEX:
            _fail('limit', 'UnityFS metadata exceeds its explicit byte budget')
        prefix = self._read(source, 0, position)
        aligned = format_version >= 7 or version[0] == 2019 and version >= (2019, 4, 15)
        header_end = (position + 15) & ~15 if aligned else position
        header_padding = self._read(source, position, header_end - position)
        metadata_offset = size - packed if flags & 0x80 else header_end
        if metadata_offset < header_end or packed > size - metadata_offset:
            _fail('bounds', 'UnityFS metadata lies outside its archive')
        encoded_metadata = self._read(source, metadata_offset, packed)
        metadata = self._decode(encoded_metadata, expanded, flags & 0x3f, MAX_INDEX)
        data_start = header_end if flags & 0x80 else header_end + packed
        padded_start = (data_start + 15) & ~15 if flags & 0x200 else data_start
        data_padding = self._read(source, data_start, padded_start - data_start)
        data_start = padded_start
        data_end = metadata_offset if flags & 0x80 else size
        if data_start > data_end:
            _fail('bounds', 'UnityFS data overlaps its metadata')
        count, = struct.unpack_from('>i', metadata, 16)
        if not 0 <= count <= MAX_COUNT or 24 + count * 10 > len(metadata):
            _fail('limit', 'UnityFS storage block table exceeds its metadata budget')
        blocks, physical, virtual, cursor = [], data_start, 0, 20
        for _ in range(count):
            self._check()
            plain, stored, block_flags = struct.unpack_from('>IIH', metadata, cursor)
            cursor += 10
            method = block_flags & 0x3f
            if block_flags & ~0x7f or method not in self.methods:
                _fail('variant', 'UnityFS storage block flags or compression are unsupported')
            if (not plain or not stored or method == 0 and stored != plain
                    or stored > data_end - physical or virtual + plain > MAX_ARCHIVE):
                _fail('limit', 'UnityFS storage block extent exceeds the supported budget')
            # Raw blocks are streamed by range; their uint32 lengths do not
            # imply allocation. Only an LZ4 block needs a bounded decode buffer.
            if method and (plain > self._block_limit(method) or stored > self._stored_block_limit(method)
                           or not self._ratio_allowed(source, physical, stored, plain, block_flags)):
                _fail('limit', 'UnityFS compressed block exceeds its bounded decode budget')
            blocks.append(_Block(physical, virtual, plain, stored, block_flags))
            physical += stored
            virtual += plain
        if physical != data_end:
            _fail('bounds', 'UnityFS data has trailing bytes or disagrees with its block table')
        node_count, = struct.unpack_from('>i', metadata, cursor)
        cursor += 4
        if not 0 <= node_count <= MAX_COUNT:
            _fail('limit', 'UnityFS node count exceeds its budget')
        nodes, members, spans = [], [], []
        for ordinal in range(node_count):
            self._check()
            if cursor + 21 > len(metadata):
                _fail('index', 'UnityFS node record is truncated')
            offset, length, node_flags = struct.unpack_from('>qqI', metadata, cursor)
            cursor += 20
            end = metadata.find(b'\0', cursor, min(len(metadata), cursor + 1025))
            if end <= cursor:
                _fail('name', 'UnityFS node requires a bounded terminated name')
            name = metadata[cursor:end]
            cursor = end + 1
            if node_flags not in (0, 4):
                _fail('variant', 'UnityFS directory/deleted/unknown node flags are unsupported')
            if length > private_node_limit:
                message = ('UnityFS node exceeds the 256 MiB member budget' if private_node_limit == MAX_MEMBER
                           else 'UnityFS node exceeds the selected private node budget')
                _fail('limit', message)
            if length < 0 or not 0 <= offset <= virtual or length > virtual - offset:
                _fail('bounds', 'UnityFS node lies outside its declared virtual stream')
            try:
                text = name.decode('utf-8', errors='strict')
            except UnicodeError as error:
                raise GameAssetError('name', 'UnityFS names require strict UTF-8') from error
            node = _Node(ordinal, offset, length, node_flags, name)
            nodes.append(node)
            # Nested codecs may stream an outer node without publishing it as
            # a member. Every public member keeps the SDK's original bound.
            if length <= MAX_MEMBER:
                members.append(ArchiveMember(f'node-{ordinal:06d}', text, length, node))
            if length:
                spans.append((offset, offset + length))
        if cursor != len(metadata):
            _fail('variant', 'UnityFS metadata has an unknown trailing extension')
        spans.sort()
        if any(left[1] > right[0] for left, right in zip(spans, spans[1:])):
            _fail('overlap', 'UnityFS aliased or overlapping nodes are unsupported')
        members = tuple(members)
        state = _Snapshot(size, prefix, size_field, flags, format_version, aligned, header_padding,
                          data_padding, metadata_offset, encoded_metadata, metadata, data_start,
                          data_end, virtual, tuple(blocks), tuple(nodes), members)
        return ArchiveIndex(self.codec_id, members, state)

    def _checked(self, source, index, config):
        self.validate_config(config)
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id
                or type(index.state) is not _Snapshot or index.members is not index.state.members
                or len(index._members_by_key) != len(index.members)
                or any(index._members_by_key.get(member.key) is not member for member in index.members)):
            _fail('index', 'UnityFS requires its original inspected index')
        canonical = self.inspect(source, config)
        if not _same(index.state, canonical.state) or not _same(index.members, canonical.members):
            _fail('conflict', 'UnityFS source metadata or derived snapshot changed after inspection')
        return canonical

    def _plain_range(self, source, state, node):
        if not node.size:
            return
        end = node.offset + node.size
        for block in state.blocks:
            self._check()
            if block.virtual >= end:
                break
            if block.virtual + block.expanded <= node.offset:
                continue
            lower, upper = max(node.offset - block.virtual, 0), min(end - block.virtual, block.expanded)
            if block.flags & 0x3f == 0:
                yield from self._blocks(source, block.physical + lower, upper - lower)
            else:
                raw = self._read(source, block.physical, block.stored)
                decoded = self._decode(raw, block.expanded, block.flags & 0x3f, self._block_limit(block.flags & 0x3f))
                for start in range(lower, upper, CHUNK):
                    self._check()
                    yield decoded[start:min(start + CHUNK, upper)]

    @staticmethod
    def _output(source, output):
        if _aliases(source, output) or _size(output) != 0 or output.tell() != 0:
            _fail('stream', 'UnityFS requires a separate empty output at position zero')
        _write(output, b'')

    def read_member(self, source, index, key, output, config):
        try:
            config = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'UnityFS configuration cannot be captured safely') from error
        canonical = self._checked(source, index, config)
        self._output(source, output)
        node = canonical.member(key).state
        for block in self._plain_range(source, canonical.state, node):
            self._check()
            _write(output, block)
        self._checked(source, index, config)

    def rebuild(self, source, index, replacements, output, config):
        try:
            config = capture_configuration(config)
            replacements = capture_mapping(replacements)
        except ValueError as error:
            raise GameAssetError('mapping', 'UnityFS inputs cannot be captured safely') from error
        canonical = self._checked(source, index, config)
        state = canonical.state
        self._output(source, output)
        if not isinstance(replacements, Mapping):
            _fail('stream', 'UnityFS replacements require a stable-key mapping')
        for key in replacements:
            canonical.member(key)
        changes, new_blocks, expanded, staged = {}, [], state.expanded, 0
        with tempfile.SpooledTemporaryFile(max_size=2 * 1024**2, mode='w+b') as spool:
            for member in canonical.members:
                if member.key not in replacements:
                    continue
                stream = replacements[member.key]
                if _aliases(source, stream) or _aliases(output, stream):
                    _fail('stream', 'UnityFS replacements must be independent binary streams')
                length = _size(stream)
                if length > MAX_MEMBER:
                    _fail('limit', 'UnityFS replacement exceeds its explicit byte budget')
                digest = sha256()
                for raw in self._blocks(stream, 0, length):
                    digest.update(raw)
                    _write(spool, raw)
                if _size(stream) != length:
                    _fail('conflict', 'UnityFS replacement changed during planning')
                repeated = sha256()
                for raw in self._blocks(stream, 0, length):
                    repeated.update(raw)
                if repeated.digest() != digest.digest() or _size(stream) != length:
                    _fail('conflict', 'UnityFS replacement bytes changed during freezing')
                original = sha256()
                for raw in self._plain_range(source, state, member.state):
                    original.update(raw)
                if length == member.size and original.digest() == digest.digest():
                    spool.seek(staged)
                    spool.truncate()
                    continue
                if length > MAX_ARCHIVE - expanded:
                    _fail('limit', 'UnityFS appended replacement exceeds its virtual-stream budget')
                changes[member.key] = (expanded, length)
                expanded += length
                staged += length
                remaining = length
                while remaining:
                    take = min(MAX_BLOCK, remaining)
                    new_blocks.append((take, take, 0))
                    remaining -= take
            self._checked(source, index, config)
            if not changes:
                for raw in self._blocks(source, 0, state.size):
                    self._check()
                    _write(output, raw)
                self._checked(source, index, config)
                return
            if any(state.metadata[:16]):
                _fail('hash', 'UnityFS nonzero opaque data hash forbids changed rebuilding')
            if any(state.header_padding) or any(state.data_padding):
                _fail('variant', 'UnityFS nonzero alignment bytes forbid changed rebuilding')
            if len(state.blocks) + len(new_blocks) > MAX_COUNT:
                _fail('limit', 'UnityFS appended storage table exceeds its count budget')
            metadata = bytearray(state.metadata[:16] + struct.pack('>i', len(state.blocks) + len(new_blocks)))
            for block in state.blocks:
                metadata += struct.pack('>IIH', block.expanded, block.stored, block.flags)
            for record in new_blocks:
                metadata += struct.pack('>IIH', *record)
            metadata += struct.pack('>i', len(state.nodes))
            for member in canonical.members:
                node = member.state
                offset, length = changes.get(member.key, (node.offset, node.size))
                metadata += struct.pack('>qqI', offset, length, node.flags) + node.name + b'\0'
            if len(metadata) > MAX_INDEX:
                _fail('limit', 'UnityFS rebuilt metadata exceeds its byte budget')
            encoded = self._encode_metadata(metadata, state.flags & 0x3f)
            if len(encoded) > MAX_INDEX:
                _fail('limit', 'UnityFS rebuilt compressed metadata exceeds its byte budget')
            prefix = bytearray(state.prefix)
            header_size = len(prefix) + len(state.header_padding)
            data_start = header_size if state.flags & 0x80 else header_size + len(encoded)
            padding = bytes((-data_start) % 16) if state.flags & 0x200 else b''
            final_size = header_size + len(encoded) + len(padding) + state.data_end - state.data_start + staged
            if final_size > MAX_ARCHIVE:
                _fail('limit', 'UnityFS rebuilt archive exceeds its byte budget')
            struct.pack_into('>QIII', prefix, state.size_field, final_size, len(encoded), len(metadata), state.flags)
            from .projection import Projection
            parts = [(bytes(prefix), 0, len(prefix)), (state.header_padding, 0, len(state.header_padding))]
            if not state.flags & 0x80:
                parts.append((encoded, 0, len(encoded)))
            parts.extend([(padding, 0, len(padding)),
                          (source, state.data_start, state.data_end-state.data_start), (spool, 0, staged)])
            if state.flags & 0x80:
                parts.append((encoded, 0, len(encoded)))
            plan = Projection(parts)
            verified = self.inspect(plan, config)
            if ([(m.key, m.name) for m in verified.members] != [(m.key, m.name) for m in canonical.members]
                    or plan.size != final_size):
                _fail('index', 'UnityFS write plan changed its declared node identities/size')
            for raw in self._blocks(plan, 0, final_size):
                _write(output, raw)
            self._checked(source, index, config)
