"""Independent ARC7 PC container, using only documented format facts.

This is an explicit 128-byte-name/0x40/41-size-field subset. No Kuriimu code,
extension database, keys, console variant, GMD or game data is incorporated.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import struct
import tempfile
from types import MappingProxyType
import zlib

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, GameAssetError

MAGIC = b'ARC\0'
VARIANT = 'arc7-pc-le-name128-size40-41-v1'
HEADER_SIZE, NAME_SIZE, ENTRY_SIZE = 8, 128, 144
DATA_ALIGNMENT = 32768
CHUNK = 65536
MAX_ARCHIVE = (1 << 31) - 1
MAX_MEMBER = 0x1ffffff
MAX_MEMBERS = 32767
SIZE_PREFIX = 0x40000000


def _fail(code, message):
    raise GameAssetError(code, message)


def _size(stream):
    try:
        position = stream.tell()
        stream.seek(0, 2)
        length = stream.tell()
        stream.seek(position)
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError('stream', 'ARC requires seekable binary streams') from error
    if type(length) is not int or length < 0:
        _fail('stream', 'ARC stream length is invalid')
    return length


def _read(stream, length, cancellation):
    result = bytearray()
    while len(result) < length:
        cancellation.check()
        count = min(CHUNK, length - len(result))
        data = stream.read(count)
        if type(data) is not bytes or len(data) != count:
            _fail('truncated', 'ARC data ended before its declared boundary')
        result.extend(data)
    return bytes(result)


def _write(output, data, cancellation):
    cancellation.check()
    count = output.write(data)
    if type(count) is not int or count != len(data):
        _fail('stream', 'ARC output rejected a complete binary block')


def _emit(output, data, cancellation):
    for position in range(0, len(data), CHUNK):
        _write(output, data[position:position + CHUNK], cancellation)


def _copy(source, output, length, cancellation):
    while length:
        count = min(CHUNK, length)
        _write(output, _read(source, count, cancellation), cancellation)
        length -= count


@dataclass(frozen=True)
class _Entry:
    key: str
    slot: int
    offset: int
    stored: int
    expanded: int
    raw: bytes

    @property
    def compressed(self):
        return self.stored != self.expanded


@dataclass(frozen=True)
class _Snapshot:
    size: int
    header: bytes
    directory: bytes
    entries: tuple
    by_key: Mapping
    members: tuple


class _Discard:
    def write(self, data):
        return len(data)


class _Compare:
    def __init__(self, replacement, cancellation):
        self.replacement, self.cancellation, self.same = replacement, cancellation, True

    def write(self, data):
        if _read(self.replacement, len(data), self.cancellation) != data:
            self.same = False
        return len(data)


class Arc7Codec:
    api_version = 1
    codec_id = 'vn_gaa_chronicles:arc'
    version = '1.0.0'
    can_write = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()

    def validate_config(self, config):
        if not isinstance(config, Mapping) or set(config) != {'variant'} or config['variant'] != VARIANT:
            _fail('config', 'Select the explicit PC ARC7 name128/size40 variant')

    def inspect(self, source, config):
        self.validate_config(config)
        self.cancellation.check()
        size = _size(source)
        if not HEADER_SIZE <= size <= MAX_ARCHIVE:
            _fail('limit', 'ARC file exceeds the supported PC archive budget')
        source.seek(0)
        header = _read(source, HEADER_SIZE, self.cancellation)
        signature, version, count = struct.unpack('<4sHH', header)
        if signature != MAGIC or version != 7:
            _fail('variant', 'Only plain little-endian PC ARC version 7 is supported')
        if not 1 <= count <= MAX_MEMBERS or HEADER_SIZE + count * ENTRY_SIZE > size:
            _fail('limit', 'ARC directory is truncated or exceeds its member budget')
        directory = _read(source, count * ENTRY_SIZE, self.cancellation)
        first_data = (HEADER_SIZE + len(directory) + DATA_ALIGNMENT - 1) // DATA_ALIGNMENT * DATA_ALIGNMENT
        entries, members, spans = [], [], []
        for slot in range(count):
            self.cancellation.check()
            raw = directory[slot * ENTRY_SIZE:(slot + 1) * ENTRY_SIZE]
            tag, stored, packed, offset = struct.unpack_from('<4I', raw, NAME_SIZE)
            if packed & 0xfe000000 != SIZE_PREFIX:
                _fail('unsupported_size_field', 'ARC packed-size variant is not confirmed for this codec')
            expanded = packed & MAX_MEMBER
            if (offset < first_data or offset > size or stored > size - offset
                    or offset > MAX_ARCHIVE or stored > MAX_ARCHIVE or expanded > MAX_MEMBER):
                _fail('bounds', 'ARC member offset or lengths exceed their declared boundaries')
            field = raw[:NAME_SIZE]
            stop = field.find(b'\0')
            if stop <= 0 or any(field[stop + 1:]):
                _fail('name', 'ARC requires a terminated ASCII path with zero filename padding')
            try:
                native_name = field[:stop].decode('ascii')
            except UnicodeError:
                _fail('name', 'ARC member name is outside the explicit ASCII variant')
            # Native ARC names use backslash separators and a separate type
            # tag. Expose a portable path plus its opaque numeric tag, without
            # guessing an extension or adopting an upstream extension table.
            name = native_name.replace('\\', '/') + f'.{tag:08x}'
            key = str(slot)
            members.append(ArchiveMember(key, name, expanded))
            entries.append(_Entry(key, slot, offset, stored, expanded, raw))
            if stored:
                spans.append((offset, offset + stored))
        spans.sort()
        if any(left[1] > right[0] for left, right in zip(spans, spans[1:])):
            _fail('overlap', 'ARC member payloads overlap')
        members = tuple(members)
        state = _Snapshot(size, header, directory, tuple(entries),
                          MappingProxyType({entry.key: entry for entry in entries}), members)
        return ArchiveIndex(self.codec_id, members, state)

    def _snapshot(self, source, index, config, *, key=None):
        self.validate_config(config)
        self.cancellation.check()
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id or index.api_version != 1
                or type(index.state) is not _Snapshot or index.members != index.state.members):
            _fail('snapshot', 'ARC index does not belong to this immutable codec snapshot')
        snapshot = index.state
        if _size(source) != snapshot.size:
            _fail('snapshot', 'ARC source size changed after inspection')
        source.seek(0)
        if _read(source, HEADER_SIZE, self.cancellation) != snapshot.header:
            _fail('snapshot', 'ARC header changed after inspection')
        # A retained raw record does not authenticate its replaceable derived
        # offset/slot. Reparse bounded metadata without caller-derived reads.
        # ArchiveMember equality intentionally excludes its opaque .state.
        try:
            canonical = self.inspect(source, config).state
        except GameAssetError as error:
            raise GameAssetError('snapshot', 'ARC source directory changed after inspection') from error
        if (snapshot != canonical
                or any(member.state is not None for member in index.members)
                or any(member.state is not None for member in snapshot.members)):
            _fail('snapshot', 'ARC derived snapshot does not match the source directory')
        if key is not None and (type(key) is not str or key not in canonical.by_key):
            _fail('unknown_member', 'ARC member key is absent from the snapshot')
        return canonical

    @staticmethod
    def _output(source, output):
        if source is output or _size(output) != 0 or output.tell() != 0:
            _fail('stream', 'ARC requires a separate empty output stream')

    def _decode(self, source, entry, output):
        source.seek(entry.offset)
        if not entry.compressed:
            _copy(source, output, entry.expanded, self.cancellation)
            return
        decoder, remaining, produced = zlib.decompressobj(), entry.stored, 0
        try:
            while remaining:
                count = min(CHUNK, remaining)
                pending = _read(source, count, self.cancellation)
                remaining -= count
                while pending:
                    self.cancellation.check()
                    data = decoder.decompress(pending, min(CHUNK, entry.expanded - produced + 1))
                    pending = decoder.unconsumed_tail
                    produced += len(data)
                    if produced > entry.expanded:
                        _fail('compression', 'ARC zlib stream exceeds its declared expanded size')
                    if data:
                        _write(output, data, self.cancellation)
                    if decoder.eof:
                        if decoder.unused_data or pending or remaining:
                            _fail('compression', 'ARC zlib stream has trailing or concatenated data')
                        break
            if not decoder.eof or produced != entry.expanded:
                _fail('compression', 'ARC zlib stream is incomplete or has the wrong expanded size')
        except zlib.error:
            raise GameAssetError('compression', 'ARC member is not a complete standard zlib stream') from None

    def read_member(self, source, index, member_key, output, config):
        snapshot = self._snapshot(source, index, config, key=member_key)
        self._output(source, output)
        self._decode(source, snapshot.by_key[member_key], output)

    def _stage(self, replacement, length, staging, *, compressed, level=9):
        start = staging.tell()
        replacement.seek(0)
        if compressed:
            encoder = zlib.compressobj(level)
            remaining = length
            while remaining:
                count = min(CHUNK, remaining)
                _emit(staging, encoder.compress(_read(replacement, count, self.cancellation)), self.cancellation)
                remaining -= count
            _emit(staging, encoder.flush(), self.cancellation)
        else:
            _copy(replacement, staging, length, self.cancellation)
        if replacement.read(1) != b'':
            _fail('stream', 'ARC replacement grew during export planning')
        stored = staging.tell() - start
        if staging.tell() > MAX_ARCHIVE:
            _fail('limit', 'ARC replacement spool exceeds the archive budget')
        return stored

    def rebuild(self, source, index, replacements, output, config):
        snapshot = self._snapshot(source, index, config)
        self._output(source, output)
        if not isinstance(replacements, Mapping) or any(type(key) is not str or key not in snapshot.by_key for key in replacements):
            _fail('unknown_member', 'ARC replacements must name existing stable member keys')
        directory, cursor = bytearray(snapshot.directory), snapshot.size
        # One bounded private spool freezes changed replacement bytes before
        # admission. It is closed on every exit and never targets a game path.
        with tempfile.SpooledTemporaryFile(max_size=2 * 1024**2, mode='w+b') as staging:
            for entry in snapshot.entries:
                self.cancellation.check()
                if entry.key not in replacements:
                    continue
                replacement = replacements[entry.key]
                if replacement is source or replacement is output:
                    _fail('stream', 'ARC replacements must be independent streams')
                length = _size(replacement)
                if length > MAX_MEMBER:
                    _fail('limit', 'ARC replacement exceeds the confirmed 25-bit size field')
                replacement.seek(0)
                comparison = _Compare(replacement, self.cancellation) if length == entry.expanded else None
                self._decode(source, entry, comparison if comparison is not None else _Discard())
                if comparison is not None and comparison.same:
                    continue
                start = staging.tell()
                stored = self._stage(replacement, length, staging, compressed=entry.compressed)
                if entry.compressed and stored == length:
                    # The PC representation distinguishes raw by equal sizes.
                    # Standard zlib level 0 avoids an ambiguous compressed size.
                    staging.seek(start)
                    staging.truncate()
                    stored = self._stage(replacement, length, staging, compressed=True, level=0)
                if cursor > MAX_ARCHIVE or stored > MAX_ARCHIVE - cursor:
                    _fail('limit', 'Rebuilt ARC exceeds its PC offset budget')
                struct.pack_into('<III', directory, entry.slot * ENTRY_SIZE + NAME_SIZE + 4,
                                 stored, SIZE_PREFIX | length, cursor)
                cursor += stored
            # Copy original gaps, opaque data and old selected streams in place;
            # only selected size/offset fields change, followed by appended data.
            _emit(output, snapshot.header, self.cancellation)
            _emit(output, directory, self.cancellation)
            source.seek(HEADER_SIZE + len(snapshot.directory))
            _copy(source, output, snapshot.size - HEADER_SIZE - len(snapshot.directory), self.cancellation)
            staging.seek(0)
            _copy(staging, output, cursor - snapshot.size, self.cancellation)
