"""Independent raw MPK 2.0 container; format facts and exclusions in README.

No upstream implementation, game content, keys, character tables or fonts are
included. Only ordinary absolute offsets, lengths and bounded raw streams are
used. Compressed entries and other variants are deliberately unsupported.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import struct
from types import MappingProxyType

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, GameAssetError

MAGIC = b'MPK\0'
VARIANT = 'mpk-2.0-raw-aligned2048-v1'
HEADER_SIZE, ENTRY_SIZE, ALIGNMENT = 64, 256, 2048
CHUNK = 65536
MAX_ARCHIVE = 16 * 1024**3
MAX_MEMBER = 256 * 1024**2
MAX_MEMBERS = 100000


def _fail(code, message):
    raise GameAssetError(code, message)


def _size(stream):
    try:
        position = stream.tell()
        stream.seek(0, 2)
        length = stream.tell()
        stream.seek(position)
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError('stream', 'MPK requires seekable binary streams') from error
    if type(length) is not int or length < 0:
        _fail('stream', 'MPK stream length is invalid')
    return length


def _read(stream, length, cancellation):
    result = bytearray()
    while len(result) < length:
        cancellation.check()
        count = min(CHUNK, length - len(result))
        part = stream.read(count)
        if type(part) is not bytes or len(part) != count:
            _fail('truncated', 'MPK data ended before its declared boundary')
        result.extend(part)
    return bytes(result)


def _write(stream, data, cancellation):
    cancellation.check()
    written = stream.write(data)
    if type(written) is not int or written != len(data):
        _fail('stream', 'MPK output rejected a complete binary block')


def _copy(source, output, count, cancellation):
    while count:
        size = min(CHUNK, count)
        _write(output, _read(source, size, cancellation), cancellation)
        count -= size


def _emit(output, data, cancellation):
    for position in range(0, len(data), CHUNK):
        _write(output, data[position:position + CHUNK], cancellation)


def _align(position):
    return (position + ALIGNMENT - 1) // ALIGNMENT * ALIGNMENT


@dataclass(frozen=True)
class _Entry:
    key: str
    slot: int
    offset: int
    size: int
    raw: bytes
    stored: int
    compression: int


@dataclass(frozen=True)
class _Snapshot:
    size: int
    header: bytes
    directory: bytes
    entries: tuple
    by_key: Mapping
    members: tuple


class MpkArchiveCodec:
    api_version = 1
    codec_id = 'vn_mages_container:mpk'
    version = '1.0.0'
    can_write = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant'}
                or config['variant'] != VARIANT):
            _fail('config', 'Select the explicit raw MPK 2.0 aligned-2048 variant')

    def _compression_allowed(self, flag):
        return flag == 0

    def _valid_lengths(self, flag, stored, original):
        return original == stored

    def inspect(self, source, config):
        self.validate_config(config)
        self.cancellation.check()
        size = _size(source)
        if not HEADER_SIZE <= size <= MAX_ARCHIVE:
            _fail('limit', 'MPK archive size is outside the supported budget')
        source.seek(0)
        header = _read(source, HEADER_SIZE, self.cancellation)
        signature, minor, major, count = struct.unpack_from('<4sHHI', header)
        if signature != MAGIC or (minor, major) != (0, 2):
            _fail('variant', 'Only the explicit MPK 2.0 container is supported')
        if count > MAX_MEMBERS or HEADER_SIZE + count * ENTRY_SIZE > size:
            _fail('limit', 'MPK directory is truncated or exceeds the member budget')
        directory = _read(source, count * ENTRY_SIZE, self.cancellation)
        directory_end = HEADER_SIZE + len(directory)
        entries, members, spans, identities = [], [], [], set()
        unused = False
        for slot in range(count):
            self.cancellation.check()
            raw = directory[slot * ENTRY_SIZE:(slot + 1) * ENTRY_SIZE]
            if raw == bytes(ENTRY_SIZE):
                unused = True
                continue
            if unused:
                _fail('directory', 'MPK unused directory slots must form a completely zero tail')
            flag, identity, offset, stored, original = struct.unpack_from('<IIQQQ', raw)
            if not self._compression_allowed(flag):
                _fail('unsupported_compression', 'Compressed or unknown MPK members are outside the raw-only variant')
            if identity in identities:
                _fail('duplicate', 'MPK member identities must be unique')
            identities.add(identity)
            if (offset < directory_end or offset % ALIGNMENT or not self._valid_lengths(flag, stored, original)
                    or original > MAX_MEMBER or offset > size or stored > size - offset):
                _fail('bounds', 'MPK member offset or lengths are inconsistent with the raw-only variant')
            field = raw[32:]
            terminator = field.find(b'\0')
            if terminator <= 0:
                _fail('name', 'MPK requires a terminated nonempty ASCII member name')
            try:
                name = field[:terminator].decode('ascii')
            except UnicodeError:
                _fail('name', 'MPK member name is outside the explicit ASCII variant')
            key = str(identity)
            members.append(ArchiveMember(key, name, original))
            entries.append(_Entry(key, slot, offset, original, raw, stored, flag))
            if stored:
                spans.append((offset, offset + stored))
        spans.sort()
        if any(left[1] > right[0] for left, right in zip(spans, spans[1:])):
            _fail('overlap', 'MPK member payloads overlap')
        members = tuple(members)
        snapshot = _Snapshot(size, header, directory, tuple(entries),
                             MappingProxyType({entry.key: entry for entry in entries}), members)
        return ArchiveIndex(self.codec_id, members, snapshot)

    def _snapshot(self, source, index, config, *, key=None):
        self.validate_config(config)
        self.cancellation.check()
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id
                or type(index.state) is not _Snapshot or index.api_version != 1
                or index.members != index.state.members):
            _fail('snapshot', 'MPK index does not belong to this immutable codec snapshot')
        snapshot = index.state
        if _size(source) != snapshot.size:
            _fail('snapshot', 'MPK source size changed after inspection')
        source.seek(0)
        if _read(source, HEADER_SIZE, self.cancellation) != snapshot.header:
            _fail('snapshot', 'MPK header changed after inspection')
        # Raw metadata equality alone does not bind replaceable derived entry
        # offsets/slots or lookup maps. Reparse only metadata, then compare all
        # of that state; no caller-provided slot/length controls these reads.
        # ArchiveMember equality deliberately excludes .state.
        try:
            canonical = self.inspect(source, config).state
        except GameAssetError as error:
            raise GameAssetError('snapshot', 'MPK source directory changed after inspection') from error
        if (snapshot != canonical
                or any(member.state is not None for member in index.members)
                or any(member.state is not None for member in snapshot.members)):
            _fail('snapshot', 'MPK derived snapshot does not match the source directory')
        if key is not None and (type(key) is not str or key not in canonical.by_key):
            _fail('unknown_member', 'MPK member key is absent from the snapshot')
        return canonical

    @staticmethod
    def _output(source, output):
        if source is output or _size(output) != 0 or output.tell() != 0:
            _fail('stream', 'MPK requires a separate empty output stream')

    def read_member(self, source, index, member_key, output, config):
        snapshot = self._snapshot(source, index, config, key=member_key)
        self._output(source, output)
        entry = snapshot.by_key[member_key]
        source.seek(entry.offset)
        _copy(source, output, entry.size, self.cancellation)

    def rebuild(self, source, index, replacements, output, config):
        snapshot = self._snapshot(source, index, config)
        self._output(source, output)
        if not isinstance(replacements, Mapping) or any(type(key) is not str or key not in snapshot.by_key for key in replacements):
            _fail('unknown_member', 'MPK replacements must name existing stable member keys')
        changes, cursor = [], snapshot.size
        directory = bytearray(snapshot.directory)
        for entry in snapshot.entries:
            self.cancellation.check()
            if entry.key not in replacements:
                continue
            replacement = replacements[entry.key]
            if replacement is source or replacement is output:
                _fail('stream', 'MPK replacements must be independent streams')
            length = _size(replacement)
            if length > MAX_MEMBER:
                _fail('limit', 'MPK replacement exceeds the member budget')
            same = length == entry.size
            if same:
                source.seek(entry.offset)
                replacement.seek(0)
                remaining = length
                while remaining:
                    count = min(CHUNK, remaining)
                    if _read(source, count, self.cancellation) != _read(replacement, count, self.cancellation):
                        same = False
                        break
                    remaining -= count
            if same:
                continue
            offset = _align(cursor)
            if offset > MAX_ARCHIVE or length > MAX_ARCHIVE - offset:
                _fail('limit', 'Rebuilt MPK exceeds the archive budget')
            struct.pack_into('<QQQ', directory, entry.slot * ENTRY_SIZE + 8, offset, length, length)
            changes.append((replacement, length, offset))
            cursor = offset + length
        # Plan admission finishes before any output write. Keep all original
        # data/gaps/trailers, patch only selected directory offset/size fields,
        # then append changed raw streams in original directory order.
        _emit(output, snapshot.header, self.cancellation)
        _emit(output, directory, self.cancellation)
        source.seek(HEADER_SIZE + len(snapshot.directory))
        _copy(source, output, snapshot.size - HEADER_SIZE - len(snapshot.directory), self.cancellation)
        position = snapshot.size
        for replacement, length, offset in changes:
            if offset > position:
                _write(output, bytes(offset - position), self.cancellation)
            replacement.seek(0)
            _copy(replacement, output, length, self.cancellation)
            if replacement.read(1) != b'':
                _fail('stream', 'MPK replacement grew after export planning')
            position = offset + length
