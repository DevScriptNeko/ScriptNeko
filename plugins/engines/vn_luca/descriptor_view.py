"""Own read-only view of explicitly qualified clear LUCA descriptor PAKs.

Format facts/provenance: SUMMER_POCKETS_INNER_SOURCE_FACTS.md and the earlier
Summer source gates (morkt ArcPAK.cs MIT2018, G2 GPL3+ facts only, own raw
XXH64 verification). Opaque descriptor arrays are retained, never interpreted
as protection, decoded or rewritten. No upstream implementation is included.
This module uses the package's own MIT license and no additional dependency.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import struct
from types import MappingProxyType

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .archive import (MAX_ARCHIVE, MAX_INDEX, MAX_MEMBER, MAX_MEMBERS, LucaPakCodec,
                      _empty_output, _fail, _length, _write)
from .checksum import XXH64

VARIANT = 'luca-pak-descriptor-view-v1'
CACHE_RECORDS = 2
CACHE_METADATA_BUDGET = MAX_INDEX
KNOWN_DESCRIPTORS = frozenset(((0, 4), (1, 2), (2, 1), (3, 1), (4, 2), (11, 8)))


@dataclass(frozen=True)
class _Descriptor:
    kind: int
    width: int
    offset: int


@dataclass(frozen=True)
class _Entry:
    offset: int
    length: int
    ordinal: int
    native_id: int
    checksum_at: int
    checksum: int


@dataclass(frozen=True)
class _Snapshot:
    size: int
    metadata: bytes
    signature: bytes
    block_size: int
    flags: int
    descriptors: tuple
    table_at: int
    names_at: int
    optional_at: int
    optional_size: int
    subdir_at: int
    members: tuple


@dataclass(frozen=True, slots=True)
class _Canonical:
    """Private immutable primitive facts; never retain a caller-visible object."""
    size: int
    metadata: bytes
    signature: bytes
    config: tuple
    block_size: int
    flags: int
    descriptors: tuple
    table_at: int
    names_at: int
    optional_at: int
    optional_size: int
    subdir_at: int
    records: tuple


class DescriptorViewCodec:
    """Container transport only: canonical metadata and checked raw reads."""
    api_version = 1
    codec_id = 'vn_luca:pak-descriptor-view'
    version = '1.0.0'
    can_write = False

    def __init__(self, cancellation=None):
        self.cancellation = cancellation
        self._canonical_cache = ()

    # Reuse this package's independently authored bounded stream primitives.
    # No base transport parser, transform, rebuild or policy is inherited.
    _check = LucaPakCodec._check
    _blocks = LucaPakCodec._blocks
    _read = LucaPakCodec._read

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'name_encoding'}
                or type(config['variant']) is not str or config['variant'] != VARIANT
                or type(config['name_encoding']) is not str or config['name_encoding'] != 'utf-8'):
            _fail('config', 'Select the explicit read-only LUCA descriptor variant and utf-8 names')

    def _canonical(self, source, config):
        """Fresh header and literal bounded metadata are authoritative each time."""
        self.validate_config(config)
        self._check()
        size = _length(source)
        if not 40 <= size <= MAX_ARCHIVE:
            _fail('limit', 'LUCA descriptor source is outside its archive budget')
        header = self._read(source, 0, 40)
        data_at, count, id_start, block_size, subdir_at, *reserved = struct.unpack_from('<8I', header)
        descriptor_count, flags = header[32:34]
        if not 1 <= descriptor_count <= 4 or flags not in (6, 7):
            _fail('variant', 'LUCA descriptor view requires N1..4 and exactly flags 6 or 7')
        if block_size not in (4, 2048) or any(reserved):
            _fail('variant', 'LUCA descriptor block or reserved fields have an unsupported layout')
        if not 1 <= count <= MAX_MEMBERS or id_start + count - 1 > 0xffffffff:
            _fail('limit', 'LUCA descriptor count or native ID exceeds its budget')
        descriptors_end = 34 + descriptor_count * 6
        names_word_at = (descriptors_end + 3) // 4 * 4
        table_at = names_word_at + 4
        directory_end = table_at + count * 8
        optional_size = count * 12 if flags == 7 else 0
        after_optional = directory_end + optional_size
        if (data_at < after_optional or data_at > min(size, MAX_INDEX)
                or data_at % block_size):
            _fail('bounds', 'LUCA descriptor metadata extent exceeds its boundary or budget')
        # Derive this extent from the freshly read header, never a cached or
        # caller-controlled data_at: a shorter new index must not expose payload.
        metadata = header + self._read(source, len(header), data_at - len(header))
        configuration = (config['variant'], config['name_encoding'])
        for cached in reversed(self._canonical_cache):
            self._check()
            if cached.size == size and cached.config == configuration and cached.metadata == metadata:
                self._remember(cached)
                return cached
        canonical = self._parse_metadata(size, metadata, configuration, block_size, flags,
                                         descriptor_count, count, id_start, subdir_at,
                                         names_word_at, table_at, directory_end, optional_size)
        self._remember(canonical)
        return canonical

    def _remember(self, canonical):
        # Clamp on hit promotion too: a stream callback/concurrent reader could
        # have replaced the current cache while fresh metadata was being read.
        entries = tuple(item for item in self._canonical_cache if item is not canonical) + (canonical,)
        while len(entries) > CACHE_RECORDS or sum(len(item.metadata) for item in entries) > CACHE_METADATA_BUDGET:
            entries = entries[1:]
        self._canonical_cache = entries

    def _parse_metadata(self, size, metadata, configuration, block_size, flags,
                        descriptor_count, count, id_start, subdir_at,
                        names_word_at, table_at, directory_end, optional_size):
        data_at = len(metadata)
        after_optional = directory_end + optional_size
        descriptors, kinds = [], set()
        for ordinal in range(descriptor_count):
            self._check()
            kind, width, offset = struct.unpack_from('<BBI', metadata, 34 + ordinal * 6)
            if (kind, width) not in KNOWN_DESCRIPTORS or kind in kinds:
                _fail('variant', 'LUCA descriptor type/width is unknown or duplicated')
            kinds.add(kind)
            descriptors.append(_Descriptor(kind, width, offset))
        if 11 not in kinds:
            _fail('variant', 'LUCA descriptor view requires exactly one raw XXH64 array')
        # Known arrays and names are a contiguous sequence. Their function,
        # except for XXH64, remains opaque; no table value is silently updated.
        ordered = sorted(descriptors, key=lambda item: item.offset)
        names_limit = ordered[0].offset
        previous_end = names_limit
        for descriptor in ordered:
            self._check()
            if descriptor.offset != previous_end or descriptor.offset < after_optional:
                _fail('bounds', 'LUCA descriptor arrays overlap or contain an unqualified gap')
            previous_end = descriptor.offset + count * descriptor.width
            if previous_end > data_at:
                _fail('bounds', 'LUCA descriptor array crosses the metadata boundary')
        if (previous_end + block_size - 1) // block_size * block_size != data_at:
            _fail('bounds', 'LUCA descriptor final extent does not meet its aligned data boundary')
        names_at, = struct.unpack_from('<I', metadata, names_word_at)
        if subdir_at:
            gap = metadata[after_optional:names_at]
            if (subdir_at != after_optional or names_at != after_optional + 7
                    or len(gap) != 7 or gap[-1:] != b'\0'
                    or any(not 32 <= value <= 126 for value in gap[:-1])):
                _fail('variant', 'LUCA descriptor subdirectory label has an unqualified shape')
        elif names_at != after_optional:
            _fail('variant', 'LUCA descriptor names do not directly follow the qualified directory metadata')
        if names_at > names_limit:
            _fail('bounds', 'LUCA descriptor names overlap an additional array')
        if optional_size:
            for at in range(directory_end, after_optional, 12):
                self._check()
                if struct.unpack_from('<I', metadata, at + 8)[0] != 0:
                    _fail('variant', 'LUCA descriptor optional twelve-byte record has an unsupported tail')
        checksum_at = next(item.offset for item in descriptors if item.kind == 11)
        cursor, members = names_at, []
        for ordinal in range(count):
            self._check()
            end = metadata.find(b'\0', cursor, min(names_limit, cursor + 1025))
            if end < 0:
                _fail('name', 'LUCA descriptor name is unterminated or exceeds its byte budget')
            try:
                name = metadata[cursor:end].decode('utf-8', 'strict')
            except UnicodeError:
                raise GameAssetError('name', 'LUCA descriptor name requires strict UTF-8') from None
            cursor = end + 1
            units, length = struct.unpack_from('<II', metadata, table_at + ordinal * 8)
            offset = units * block_size
            position = checksum_at + ordinal * 8
            checksum, = struct.unpack_from('<Q', metadata, position)
            if length > MAX_MEMBER:
                _fail('limit', 'LUCA descriptor member exceeds its byte budget')
            if length and (offset < data_at or offset > size or length > size - offset):
                _fail('bounds', 'LUCA descriptor member lies outside its payload region')
            if not length and (offset or checksum):
                _fail('variant', 'LUCA descriptor empty placeholder requires zero offset and checksum')
            entry = _Entry(offset, length, ordinal, id_start + ordinal, position, checksum)
            members.append(ArchiveMember(f'member-{ordinal:06d}', name, length, entry))
        if cursor != names_limit:
            _fail('variant', 'LUCA descriptor names must end exactly at its first additional array')
        previous_end, first = data_at, True
        for entry in sorted((member.state for member in members if member.size), key=lambda item: item.offset):
            self._check()
            if entry.offset < previous_end or first and not self._admit_first_payload_gap(entry.offset, data_at):
                _fail('bounds', 'LUCA descriptor payloads overlap or have an unqualified first extent')
            previous_end, first = entry.offset + entry.length, False
        member_tuple = tuple(members)
        # Public SDK validation (including safe names/collisions/total size) is
        # performed once on a miss, but none of these mutable API objects is kept.
        ArchiveIndex(self.codec_id, member_tuple)
        records = tuple((m.key, m.name, m.size, m.state.offset, m.state.ordinal,
                         m.state.native_id, m.state.checksum_at, m.state.checksum)
                        for m in member_tuple)
        return _Canonical(size, metadata, sha256(metadata).digest(), configuration,
                          block_size, flags, tuple((d.kind, d.width, d.offset) for d in descriptors),
                          table_at, names_at, directory_end, optional_size, subdir_at, records)

    @staticmethod
    def _admit_first_payload_gap(start, data_at):
        return start == data_at

    def inspect(self, source, config):
        """Read declared metadata only; return fresh, caller-owned SDK records."""
        canonical = self._canonical(source, config)
        members = tuple(ArchiveMember(key, name, length,
                                     _Entry(offset, length, ordinal, native_id, checksum_at, checksum))
                        for key, name, length, offset, ordinal, native_id, checksum_at, checksum in canonical.records)
        state = _Snapshot(canonical.size, canonical.metadata, canonical.signature,
                          canonical.block_size, canonical.flags,
                          tuple(_Descriptor(*row) for row in canonical.descriptors),
                          canonical.table_at, canonical.names_at, canonical.optional_at,
                          canonical.optional_size, canonical.subdir_at, members)
        return ArchiveIndex(self.codec_id, members, state)

    def _checked(self, source, index, config):
        self.validate_config(config)
        if (type(index) is not ArchiveIndex or type(index.codec_id) is not str or index.codec_id != self.codec_id
                or type(index.api_version) is not int or index.api_version != 1
                or type(index.state) is not _Snapshot or type(index.members) is not tuple
                or index.members is not index.state.members):
            _fail('index', 'LUCA descriptor view requires its original inspected index')
        state = index.state
        if (type(state.size) is not int or type(state.metadata) is not bytes
                or not 40 <= len(state.metadata) <= MAX_INDEX or type(state.signature) is not bytes
                or state.signature != sha256(state.metadata).digest()):
            _fail('index', 'LUCA descriptor recorded snapshot fields are invalid')
        if _length(source) != state.size:
            _fail('conflict', 'LUCA descriptor source size changed after inspection')
        try:
            canonical = self._canonical(source, config)
        except GameAssetError as error:
            if error.code == 'cancelled':
                raise
            raise GameAssetError('conflict', 'LUCA descriptor source metadata changed after inspection') from error
        if canonical.metadata != state.metadata:
            _fail('conflict', 'LUCA descriptor source metadata changed after inspection')
        if (state.signature != canonical.signature
                or type(state.block_size) is not int or state.block_size != canonical.block_size
                or type(state.flags) is not int or state.flags != canonical.flags
                or type(state.table_at) is not int or state.table_at != canonical.table_at
                or type(state.names_at) is not int or state.names_at != canonical.names_at
                or type(state.optional_at) is not int or state.optional_at != canonical.optional_at
                or type(state.optional_size) is not int or state.optional_size != canonical.optional_size
                or type(state.subdir_at) is not int or state.subdir_at != canonical.subdir_at
                or type(state.descriptors) is not tuple or len(state.descriptors) != len(canonical.descriptors)
                or len(index.members) != len(canonical.records)
                or type(index._members_by_key) is not MappingProxyType
                or len(index._members_by_key) != len(canonical.records)):
            _fail('index', 'LUCA descriptor private snapshot differs from its canonical metadata')
        for descriptor, (kind, width, offset) in zip(state.descriptors, canonical.descriptors):
            if (type(descriptor) is not _Descriptor
                    or type(descriptor.kind) is not int or descriptor.kind != kind
                    or type(descriptor.width) is not int or descriptor.width != width
                    or type(descriptor.offset) is not int or descriptor.offset != offset):
                _fail('index', 'LUCA descriptor fields differ from canonical metadata')
        # Explicit checks include compare=False state and the SDK lookup map.
        # Avoid recursive dataclass introspection in the per-member hot path.
        for member, row, mapped_key in zip(index.members, canonical.records, index._members_by_key):
            self._check()
            key, name, length, offset, ordinal, native_id, checksum_at, checksum = row
            if (type(member) is not ArchiveMember or type(member.key) is not str or member.key != key
                    or type(member.name) is not str or member.name != name
                    or type(member.size) is not int or member.size != length
                    or type(member.state) is not _Entry
                    or type(member.state.offset) is not int or member.state.offset != offset
                    or type(member.state.length) is not int or member.state.length != length
                    or type(member.state.ordinal) is not int or member.state.ordinal != ordinal
                    or type(member.state.native_id) is not int or member.state.native_id != native_id
                    or type(member.state.checksum_at) is not int or member.state.checksum_at != checksum_at
                    or type(member.state.checksum) is not int or member.state.checksum != checksum
                    or type(mapped_key) is not str or mapped_key != key
                    or index._members_by_key.get(key) is not member):
                _fail('index', 'LUCA descriptor member differs from canonical metadata')
        return canonical

    @staticmethod
    def _member(canonical, key):
        if (type(key) is not str or len(key) != 13 or not key.startswith('member-')
                or not key[7:].isascii() or not key[7:].isdigit()):
            _fail('unknown_member', 'LUCA descriptor member key is absent')
        ordinal = int(key[7:])
        if ordinal >= len(canonical.records) or canonical.records[ordinal][0] != key:
            _fail('unknown_member', 'LUCA descriptor member key is absent')
        return canonical.records[ordinal]

    def read_member(self, source, index, member_key, output, config):
        canonical = self._checked(source, index, config)
        # Copy immutable primitive values from the private parse. An output
        # callback cannot redirect this operation by mutating a public snapshot.
        _key, _name, length, offset, _ordinal, _id, _at, expected_checksum = self._member(canonical, member_key)
        _empty_output(source, output)
        checksum = XXH64()
        for raw in self._blocks(source, offset, length):
            checksum.update(raw)
            _write(output, raw)
        actual = checksum.intdigest() if length else 0
        if actual != expected_checksum:
            _fail('integrity', 'LUCA descriptor member differs from its raw XXH64 checksum')
        after = self._checked(source, index, config)
        if after.size != canonical.size or after.metadata != canonical.metadata:
            _fail('conflict', 'LUCA descriptor source changed while reading its member')

    def rebuild(self, source, index, replacements, output, config):
        _fail('read_only', 'LUCA descriptor view does not support native export')

    def metadata_summary(self, source, config):
        index = self.inspect(source, config)
        return {'member_count': len(index.members), 'member_bytes': sum(member.size for member in index.members),
                'metadata_bytes': len(index.state.metadata), 'block_size': index.state.block_size,
                'flags': index.state.flags,
                'descriptor_types': [[item.kind, item.width] for item in index.state.descriptors],
                'optional_twelve_byte_records': bool(index.state.optional_size),
                'subdirectory_label_present': bool(index.state.subdir_at),
                'payload_checksum': 'xxh64-seed0-le-with-zero-empty-sentinel',
                'payload_read': False, 'inner_formats_decoded': 0, 'native_export': False}
