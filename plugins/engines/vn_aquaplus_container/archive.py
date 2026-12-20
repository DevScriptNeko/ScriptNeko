"""Own raw Steam SDAT transport; no inner codec or protection transform.

Field facts reviewed before coding: scientificworld/GARbro-Mod d2882f03,
ArcFormats/Leaf/ArcSDAT.cs (MIT; commit scientificworld, header morkt 2026).
No external implementation is incorporated. See README for provenance/scope.
"""
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

VARIANT = 'steam-filename-pack-v1'
CHUNK = 65536
MAX_INDEX = 32 * 1024**2
MAX_MEMBER = 256 * 1024**2
MAX_ARCHIVE = 16 * 1024**3
MAX_FILES = 100000


def _fail(code, message):
    raise GameAssetError(code, message)


def _length(stream):
    try:
        position = stream.tell()
        stream.seek(0, 2)
        length = stream.tell()
        stream.seek(position)
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError('stream', 'SDAT requires seekable binary streams') from error
    if type(length) is not int or length < 0:
        _fail('stream', 'SDAT stream length is invalid')
    return length


def _aliases(first, second):
    if first is second:
        return True
    try:
        return first.fileno() == second.fileno()
    except (AttributeError, OSError, TypeError, ValueError):
        return False


def _write(stream, block):
    try:
        if stream.write(block) != len(block):
            _fail('stream', 'SDAT output rejected a complete binary block')
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError('stream', 'SDAT requires writable binary output') from error


@dataclass(frozen=True)
class _Entry:
    offset: int
    size: int
    fields_at: int


@dataclass(frozen=True)
class _Snapshot:
    size: int
    metadata: bytes
    members: tuple


class SteamSDATCodec:
    api_version = 1
    codec_id = 'vn_aquaplus_container:sdat'
    version = '1.0.0'
    can_write = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def _check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            _fail('config', 'SDAT requires the explicit steam-filename-pack-v1 variant')

    def _blocks(self, source, offset, length):
        try:
            source.seek(offset)
            while length:
                self._check()
                requested = min(CHUNK, length)
                block = source.read(requested)
                if type(block) is not bytes or not 0 < len(block) <= requested:
                    _fail('truncated', 'SDAT source is truncated or violates bounded binary reads')
                length -= len(block)
                yield block
        except (AttributeError, OSError, TypeError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError('stream', 'SDAT binary source cannot be read') from error

    def _read(self, source, offset, length):
        return b''.join(self._blocks(source, offset, length))

    def inspect(self, source, config):
        self.validate_config(config)
        self._check()
        size = _length(source)
        if not 48 <= size <= MAX_ARCHIVE:
            _fail('limit', 'SDAT length is outside supported bounds')
        header = self._read(source, 0, 20)
        if header[:12] != b'Filename    ':
            _fail('variant', 'SDAT requires the readable Steam Filename section')
        names_length, first_name = struct.unpack_from('<II', header, 12)
        if not 20 <= names_length <= min(size, MAX_INDEX):
            _fail('bounds', 'SDAT name section length is invalid')
        if first_name < 4 or first_name % 4 or first_name > names_length - 16:
            _fail('index', 'SDAT first name does not bound a valid offset table')
        count = first_name // 4
        if count > MAX_FILES:
            _fail('limit', 'SDAT exceeds the file-count budget')
        pack_start = (names_length + 7) & ~7
        if pack_start + 20 > min(size, MAX_INDEX):
            _fail('bounds', 'SDAT Pack section lies outside metadata bounds')
        pack_header = self._read(source, pack_start, 20)
        if pack_header[:12] != b'Pack        ':
            _fail('variant', 'SDAT requires the readable Steam Pack section')
        pack_length, pack_count = struct.unpack_from('<II', pack_header, 12)
        if pack_count != count or pack_length < 20 + count * 8:
            _fail('index', 'SDAT section counts or Pack length disagree')
        metadata_end = (pack_start + pack_length + 7) & ~7
        if metadata_end > min(size, MAX_INDEX):
            _fail('limit', 'SDAT complete metadata exceeds its bounds or 32 MiB budget')
        metadata = self._read(source, 0, metadata_end)
        members, names_seen, ranges = [], set(), []
        for ordinal in range(count):
            self._check()
            relative = struct.unpack_from('<I', metadata, 16 + ordinal * 4)[0]
            if not first_name <= relative < names_length - 16:
                _fail('bounds', 'SDAT name points outside its name data')
            name_at = 16 + relative
            nul = metadata.find(b'\0', name_at, names_length)
            if nul < 0 or nul - name_at > 4096:
                _fail('name', 'SDAT name is unterminated or exceeds its byte budget')
            try:
                name = metadata[name_at:nul].decode('utf-8', errors='strict')
            except UnicodeError as error:
                raise GameAssetError('name', 'SDAT name is not strict UTF-8') from error
            if name.startswith('\\'):
                name = name[1:]
            name = name.replace('\\', '/')
            fields_at = pack_start + 20 + ordinal * 8
            offset, length = struct.unpack_from('<II', metadata, fields_at)
            if length > MAX_MEMBER:
                _fail('limit', 'SDAT member exceeds 256 MiB')
            if offset < metadata_end or offset > size or length > size - offset:
                _fail('bounds', 'SDAT member overlaps metadata or extends beyond the source')
            member = ArchiveMember(f'member-{ordinal:06d}', name, length, _Entry(offset, length, fields_at))
            folded = name.casefold()
            if folded in names_seen:
                _fail('name', 'SDAT duplicate or case-colliding names are unsupported')
            names_seen.add(folded)
            members.append(member)
            if length:
                ranges.append((offset, offset + length))
        end = metadata_end
        for start, next_end in sorted(ranges):
            if start < end:
                _fail('overlap', 'SDAT overlapping or aliased payload ranges are unsupported')
            end = next_end
        members = tuple(members)
        return ArchiveIndex(self.codec_id, members, _Snapshot(size, metadata, members))

    def metadata_summary(self, source, config):
        index = self.inspect(source, config)
        extensions = Counter(m.name.rsplit('.', 1)[-1].lower() if '.' in m.name else '<none>'
                             for m in index.members)
        return {'variant': VARIANT, 'member_count': len(index.members),
                'metadata_bytes': len(index.state.metadata), 'archive_bytes': index.state.size,
                'member_bytes': sum(m.size for m in index.members),
                'extension_counts': dict(sorted(extensions.items())),
                'payload_read': False, 'inner_formats_decoded': 0}

    def _checked(self, source, index, config):
        self.validate_config(config)
        self._check()
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id
                or type(index.state) is not _Snapshot or index.members is not index.state.members):
            _fail('index', 'SDAT requires its original inspected index')
        state = index.state
        if (type(state.size) is not int or not 48 <= state.size <= MAX_ARCHIVE
                or type(state.metadata) is not bytes
                or not 48 <= len(state.metadata) <= min(state.size, MAX_INDEX)):
            _fail('index', 'SDAT recorded metadata extent is invalid')
        if (_length(source) != state.size
                or self._read(source, 0, len(state.metadata)) != state.metadata):
            _fail('conflict', 'SDAT source metadata changed after inspection')
        canonical = self.inspect(source, config)
        # ArchiveMember's public equality excludes its opaque native state.
        if (state != canonical.state or len(index.members) != len(canonical.members)
                or any(type(a.state) is not _Entry
                       or any(type(value) is not int for value in
                              (a.state.offset, a.state.size, a.state.fields_at))
                       or a.state != b.state
                       for a, b in zip(index.members, canonical.members))):
            _fail('index', 'SDAT derived entries no longer match the canonical native sections')
        return state

    @staticmethod
    def _output(output):
        if _length(output) != 0 or output.tell() != 0:
            _fail('stream', 'SDAT output must be a fresh empty stream')
        _write(output, b'')

    def read_member(self, source, index, member_key, output, config):
        self._checked(source, index, config)
        member = index.member(member_key)
        if _aliases(source, output):
            _fail('stream', 'SDAT source and output must be separate')
        self._output(output)
        for block in self._blocks(source, member.state.offset, member.size):
            _write(output, block)
        self._checked(source, index, config)

    def rebuild(self, source, index, replacements, output, config):
        state = self._checked(source, index, config)
        if not isinstance(replacements, Mapping) or _aliases(source, output):
            _fail('stream', 'SDAT needs a replacement mapping and a separate output')
        changed = {}
        for key, stream in replacements.items():
            member = index.member(key)
            if _aliases(source, stream) or _aliases(output, stream):
                _fail('stream', 'SDAT replacement streams must be separate')
            length = _length(stream)
            if length > MAX_MEMBER:
                _fail('limit', 'SDAT replacement exceeds 256 MiB')
            digest, position, equal = sha256(), 0, length == member.size
            for block in self._blocks(stream, 0, length):
                digest.update(block)
                if equal and self._read(source, member.state.offset + position, len(block)) != block:
                    equal = False
                position += len(block)
            if not equal:
                changed[key] = (stream, length, digest.digest())
        metadata, ending = bytearray(state.metadata), state.size
        for member in index.members:
            if member.key in changed:
                length = changed[member.key][1]
                if ending > 0xffffffff:
                    _fail('limit', 'SDAT appended offset exceeds its uint32 field')
                struct.pack_into('<II', metadata, member.state.fields_at, ending, length)
                ending += length
        if ending > MAX_ARCHIVE:
            _fail('limit', 'SDAT rebuilt archive exceeds 16 GiB')
        self._output(output)
        _write(output, bytes(metadata))
        for block in self._blocks(source, len(metadata), state.size - len(metadata)):
            _write(output, block)
        for member in index.members:
            if member.key in changed:
                stream, length, expected = changed[member.key]
                actual = sha256()
                for block in self._blocks(stream, 0, length):
                    actual.update(block)
                    _write(output, block)
                if actual.digest() != expected or _length(stream) != length:
                    _fail('conflict', 'SDAT replacement changed during rebuild')
        self._checked(source, index, config)
