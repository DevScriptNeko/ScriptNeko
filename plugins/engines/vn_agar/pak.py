"""Independent Danganronpa offset-list PAK transport, not an inner decoder.

Facts: Spiral Formats.md credits AdmiralCurtiss/HyoutaTools; its MIT-licensed
Pak/Program.cs at fe3d23dd0094c20ecee7e078d27e015a1fbf0d32 was reviewed.
No upstream implementation, executable-patching path or game asset is copied.
Only this raw container is registered, without inner decoding or a game profile.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

VARIANT = 'dangan-pak-offset-list-v1'
CHUNK = 65536
MAX_COUNT = 65536
MAX_INDEX = 1024**2
MAX_ARCHIVE = 0x7FFFFFFF
MAX_MEMBER = 256 * 1024**2


def _fail(code, message):
    raise GameAssetError(code, message)


def _length(stream):
    try:
        saved = stream.tell()
        stream.seek(0, 2)
        count = stream.tell()
        stream.seek(saved)
    except GameAssetError:
        raise
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError('stream', 'PAK requires a seekable binary stream') from error
    if type(count) is not int or count < 0:
        _fail('stream', 'PAK stream reported an invalid length')
    return count


@dataclass(frozen=True)
class _Span:
    offset: int
    length: int


@dataclass(frozen=True)
class _Snapshot:
    size: int
    metadata: bytes
    digest: bytes
    first_offset: int
    changed_safe: bool
    members: tuple


@dataclass(frozen=True)
class _Replacement:
    stream: object
    length: int
    digest: bytes
    changed: bool


class DanganPakCodec:
    api_version = 1
    codec_id = 'vn_agar:pak'
    version = '1.0.0'
    can_write = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            _fail('config', 'PAK requires its explicit untransformed offset-list variant')

    def _blocks(self, source, offset, count):
        try:
            source.seek(offset)
            while count:
                self.check()
                requested = min(CHUNK, count)
                block = bytearray()
                while len(block) < requested:
                    self.check()
                    data = source.read(requested - len(block))
                    if type(data) is not bytes or not 1 <= len(data) <= requested - len(block):
                        _fail('stream', 'PAK input is truncated or violates bounded binary reads')
                    block += data
                count -= requested
                yield bytes(block)
        except GameAssetError:
            raise
        except (AttributeError, OSError, TypeError, ValueError) as error:
            raise GameAssetError('stream', 'PAK requires readable seekable binary input') from error

    def _read(self, source, offset, count):
        return b''.join(self._blocks(source, offset, count))

    def _hash(self, source, offset, count):
        digest = sha256()
        for block in self._blocks(source, offset, count):
            digest.update(block)
        return digest.digest()

    @staticmethod
    def _write(output, block):
        try:
            written = output.write(block)
            if type(written) is not int or written != len(block):
                _fail('stream', 'PAK output rejected a complete binary block')
        except GameAssetError:
            raise
        except (AttributeError, OSError, TypeError, ValueError) as error:
            raise GameAssetError('stream', 'PAK requires writable binary output') from error

    def _copy(self, source, offset, count, output, expected=None):
        digest = sha256()
        for block in self._blocks(source, offset, count):
            digest.update(block)
            self._write(output, block)
        if expected is not None and digest.digest() != expected:
            _fail('conflict', 'PAK replacement changed while it was copied')

    def inspect(self, source, config):
        self.validate_config(config)
        self.check()
        size = _length(source)
        if not 8 <= size <= MAX_ARCHIVE:
            _fail('limit', 'PAK native size is outside its supported budget')
        count = struct.unpack('<I', self._read(source, 0, 4))[0]
        if not 1 <= count <= MAX_COUNT or 4 + count * 4 > size:
            _fail('limit', 'PAK offset count exceeds its index budget')
        table = self._read(source, 4, count * 4)
        offsets = struct.unpack('<' + 'I' * count, table)
        first = offsets[0]
        if not 4 + count * 4 <= first <= min(size, MAX_INDEX):
            _fail('index', 'PAK initial data offset lies outside its metadata budget')
        if offsets[-1] > size or any(a > b for a, b in zip(offsets, offsets[1:])):
            _fail('index', 'PAK offsets are outside their native extent or order')
        metadata = struct.pack('<I', count) + table + self._read(source, 4 + count * 4, first - 4 - count * 4)
        members = []
        for ordinal, (begin, end) in enumerate(zip(offsets, (*offsets[1:], size))):
            self.check()
            length = end - begin
            if length > MAX_MEMBER:
                _fail('limit', 'PAK blob exceeds the SDK member byte budget')
            members.append(ArchiveMember(f'blob-{ordinal:06d}', f'{ordinal:06d}.bin', length, _Span(begin, length)))
        members = tuple(members)
        changed_safe = not any(metadata[4 + count * 4:])
        snapshot = _Snapshot(size, metadata, sha256(metadata).digest(), first, changed_safe, members)
        return ArchiveIndex(self.codec_id, members, snapshot)

    def _checked(self, source, index, config):
        self.validate_config(config)
        self.check()
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id
                or type(index.state) is not _Snapshot or index.members is not index.state.members):
            _fail('snapshot', 'PAK requires its original inspected index')
        state = index.state
        if (type(state.size) is not int or type(state.metadata) is not bytes
                or type(state.first_offset) is not int or type(state.changed_safe) is not bool
                or not 8 <= len(state.metadata) <= min(MAX_INDEX, state.size)
                or type(state.digest) is not bytes or sha256(state.metadata).digest() != state.digest):
            _fail('snapshot', 'PAK recorded metadata proof is invalid')
        if _length(source) != state.size or self._hash(source, 0, len(state.metadata)) != state.digest:
            _fail('conflict', 'PAK metadata or source size changed after inspection')
        canonical = self.inspect(source, config)
        if (state != canonical.state or len(index.members) != len(canonical.members)
                or any(type(a.state) is not _Span or type(a.state.offset) is not int
                       or type(a.state.length) is not int or a.state != b.state
                       for a, b in zip(index.members, canonical.members))):
            _fail('snapshot', 'PAK derived snapshot no longer matches the canonical native index')
        return state

    def metadata_summary(self, source, config):
        index = self.inspect(source, config)
        state = index.state
        return {'members': len(index.members), 'native_size': state.size,
                'metadata_bytes': len(state.metadata), 'zero_header_padding': state.changed_safe,
                'empty_blobs': sum(not member.size for member in index.members), 'payload_decoded': False}

    def read_member(self, source, index, member_key, output, config):
        self._checked(source, index, config)
        member = index.member(member_key)
        if source is output or _length(output) != 0 or output.tell() != 0:
            _fail('stream', 'PAK member output must be a separate empty stream at position zero')
        self._write(output, b'')
        self._copy(source, member.state.offset, member.size, output)
        self._checked(source, index, config)

    def _verify_replacements(self, plans):
        for plan in plans.values():
            self.check()
            if _length(plan.stream) != plan.length or self._hash(plan.stream, 0, plan.length) != plan.digest:
                _fail('conflict', 'PAK replacement changed after admission')

    def rebuild(self, source, index, replacements, output, config):
        state = self._checked(source, index, config)
        if not isinstance(replacements, Mapping):
            _fail('contract', 'PAK replacements must be a member mapping')
        if source is output or _length(output) != 0 or output.tell() != 0:
            _fail('stream', 'PAK rebuild output must be a separate empty stream at position zero')
        admitted, total = {}, state.first_offset
        for key, stream in replacements.items():
            member = index.member(key)
            if stream is source or stream is output:
                _fail('stream', 'PAK replacement streams must not alias source or output')
            length = _length(stream)
            if length > MAX_MEMBER:
                _fail('limit', 'PAK replacement exceeds its member byte budget')
            admitted[key] = (stream, length)
        for member in index.members:
            total += admitted[member.key][1] if member.key in admitted else member.size
            if total > MAX_ARCHIVE:
                _fail('limit', 'PAK rebuilt native file exceeds its offset budget')
        plans = {}
        for key, (stream, length) in admitted.items():
            member = index.member(key)
            digest = self._hash(stream, 0, length)
            equal = length == member.size and digest == self._hash(source, member.state.offset, member.size)
            plans[key] = _Replacement(stream, length, digest, not equal)
        changed = any(plan.changed for plan in plans.values())
        if changed and not state.changed_safe:
            _fail('variant', 'PAK unknown nonzero header padding blocks changed reconstruction')
        self._verify_replacements(plans)
        self._checked(source, index, config)
        self._write(output, b'')
        if not changed:
            self._copy(source, 0, state.size, output)
        else:
            header = bytearray(state.metadata)
            cursor = state.first_offset
            for ordinal, member in enumerate(index.members):
                self.check()
                struct.pack_into('<I', header, 4 + ordinal * 4, cursor)
                plan = plans.get(member.key)
                cursor += plan.length if plan and plan.changed else member.size
            for at in range(0, len(header), CHUNK):
                self.check()
                self._write(output, bytes(header[at:at + CHUNK]))
            for member in index.members:
                plan = plans.get(member.key)
                if plan and plan.changed:
                    self._copy(plan.stream, 0, plan.length, output, plan.digest)
                else:
                    self._copy(source, member.state.offset, member.size, output)
        self._verify_replacements(plans)
        self._checked(source, index, config)
        self.check()
