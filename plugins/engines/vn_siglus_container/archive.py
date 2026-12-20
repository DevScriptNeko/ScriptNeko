"""Own Siglus header92 directory and strictly byte-preserving raw transport.

No scene decoding, masks, key recovery, game code or foreign implementation.
Field facts and the intentionally restricted rebuild are recorded separately.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import struct
import unicodedata

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

CODEC_ID = 'vn_siglus_container:scene-opaque'
VARIANT = 'siglus-scene-header92-opaque-v1'
MAX_SOURCE = 16 * 1024**3
MAX_METADATA = 32 * 1024**2
MAX_MEMBER = 256 * 1024**2
MAX_RECORDS = 100000
MAX_NAME_UNITS = 4096
CHUNK = 65536
HEADER = 92


def fail(code, message):
    raise GameAssetError(code, message)


def length(stream):
    try:
        position = stream.tell()
        stream.seek(0, 2)
        value = stream.tell()
        stream.seek(position)
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError('stream', 'SCENE requires seekable binary streams') from error
    if type(value) is not int or value < 0:
        fail('stream', 'SCENE stream length is invalid')
    return value


def aliases(first, second):
    if first is second:
        return True
    try:
        left, right = first.fileno(), second.fileno()
        return type(left) is int and type(right) is int and left >= 0 and left == right
    except (AttributeError, OSError, TypeError, ValueError):
        return False


def write(output, raw, offset):
    try:
        if length(output) != offset:
            fail('conflict', 'SCENE output extent changed during copying')
        output.seek(offset)
        count = output.write(raw)
        if output.tell() != offset + len(raw) or length(output) != offset + len(raw):
            fail('stream', 'SCENE output did not retain its addressed block')
    except (AttributeError, OSError, TypeError, ValueError) as error:
        if isinstance(error, GameAssetError):
            raise
        raise GameAssetError('stream', 'SCENE output cannot accept binary data') from error
    if type(count) is not int or count != len(raw):
        fail('stream', 'SCENE output rejected a complete block')


def empty_output(source, output):
    try:
        if aliases(source, output) or length(output) != 0 or output.tell() != 0:
            fail('stream', 'SCENE requires a separate empty output at position zero')
    except (AttributeError, OSError, TypeError, ValueError) as error:
        if isinstance(error, GameAssetError):
            raise
        raise GameAssetError('stream', 'SCENE output cannot report its position') from error


def finish(output, written):
    try:
        if length(output) != written:
            fail('conflict', 'SCENE output extent changed after copying')
        output.seek(written)
    except (AttributeError, OSError, TypeError, ValueError) as error:
        if isinstance(error, GameAssetError):
            raise
        raise GameAssetError('stream', 'SCENE output cannot retain its final position') from error


@dataclass(frozen=True)
class _Entry:
    ordinal: int
    offset: int


@dataclass(frozen=True)
class _Snapshot:
    size: int
    prefix: bytes
    members: tuple
    secondary_flag: int


def _member_values(member):
    if (type(member) is not ArchiveMember or type(member.key) is not str
            or type(member.name) is not str or type(member.size) is not int
            or type(member.state) is not _Entry
            or type(member.state.ordinal) is not int or type(member.state.offset) is not int):
        fail('index', 'SCENE index contains an invalid typed member')
    return (member.key, member.name, member.size, member.state.ordinal, member.state.offset)


def capture(index):
    """Capture only the fixed, bounded index shape; never walk arbitrary graphs."""
    if (type(index) is not ArchiveIndex or type(index.codec_id) is not str
            or index.codec_id != CODEC_ID or type(index.api_version) is not int or index.api_version != 1
            or type(index.members) is not tuple or not 1 <= len(index.members) <= MAX_RECORDS
            or type(index.state) is not _Snapshot):
        fail('index', 'SCENE needs its exact typed inspected index')
    state = index.state
    if (type(state.size) is not int or not HEADER <= state.size <= MAX_SOURCE
            or type(state.prefix) is not bytes or not HEADER <= len(state.prefix) <= min(MAX_METADATA, state.size)
            or type(state.members) is not tuple or len(state.members) != len(index.members)
            or type(state.secondary_flag) is not int or state.secondary_flag not in (0, 1)):
        fail('index', 'SCENE index contains an invalid typed snapshot')
    public = tuple(_member_values(member) for member in index.members)
    private = tuple(_member_values(member) for member in state.members)
    return (index.codec_id, index.api_version, public, state.size, state.prefix, private, state.secondary_flag)


class SceneOpaqueCodec:
    api_version = 1
    codec_id = CODEC_ID
    version = '1.0.0'
    can_write = True  # Only empty/equal byte-preserving rebuild is implemented.

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}
                or type(config.get('variant')) is not str):
            fail('config', 'SCENE requires the explicit header92 opaque variant')

    def blocks(self, source, offset, count):
        try:
            while count:
                self.check()
                # Hooks and reentrant readers may move a shared cursor. Every
                # read is addressed after the hook, never relative to it.
                source.seek(offset)
                requested = min(CHUNK, count)
                raw = source.read(requested)
                if type(raw) is not bytes or not 0 < len(raw) <= requested:
                    fail('truncated', 'SCENE source violates bounded binary reads')
                count -= len(raw)
                offset += len(raw)
                yield raw
        except (AttributeError, OSError, TypeError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError('stream', 'SCENE binary source cannot be read') from error

    def read(self, source, offset, count):
        return b''.join(self.blocks(source, offset, count))

    def _names(self, prefix, start, count, base, end, *, scene=False):
        names = []
        if not HEADER <= start <= base <= end <= len(prefix) or count * 8 > base - start:
            fail('bounds', 'SCENE name table exceeds its metadata area')
        for ordinal in range(count):
            self.check()
            offset, units = struct.unpack_from('<II', prefix, start + ordinal * 8)
            if offset >= 1 << 31 or not 0 <= units <= MAX_NAME_UNITS:
                fail('limit', 'SCENE name span exceeds the supported bounds')
            begin = base + offset * 2
            stop = begin + units * 2
            if not base <= begin <= stop <= end:
                fail('bounds', 'SCENE name extends beyond its own metadata area')
            try:
                name = prefix[begin:stop].decode('utf-16-le', errors='strict')
            except UnicodeError as error:
                raise GameAssetError('encoding', 'SCENE name is not strict UTF-16LE') from error
            if '\x00' in name:
                fail('encoding', 'SCENE indexed names cannot contain implicit terminators')
            if scene:
                if (not name or '/' in name or '\\' in name
                        or unicodedata.normalize('NFC', name) != name):
                    fail('name', 'SCENE needs portable flat scene identifiers')
                ArchiveMember(f'name-{ordinal:06d}', name, 0)
                names.append(name + '.scene-raw')
        return tuple(names)

    def inspect(self, source, config):
        self.validate_config(config)
        self.check()
        size = length(source)
        if not HEADER <= size <= MAX_SOURCE:
            fail('limit', 'SCENE source exceeds the supported size bounds')
        header = self.read(source, 0, HEADER)
        words = struct.unpack('<23I', header)
        if words[0] != HEADER or any(value >= 1 << 31 for value in words):
            fail('header', 'SCENE requires its nonnegative 92-byte header')
        if words[21] not in (0, 1):
            fail('variant', 'SCENE secondary flag is outside the opaque variant')
        if (not 0 <= words[2] <= MAX_RECORDS or words[2] != words[4] or words[2] != words[6]
                or not 0 <= words[8] <= MAX_RECORDS or words[8] != words[10] or words[8] != words[12]
                or not 1 <= words[14] <= MAX_RECORDS
                or any(words[index] != words[14] for index in (16, 18, 20))):
            fail('count', 'SCENE record and name counts disagree or exceed limits')
        starts = (HEADER, *(words[index] for index in (1, 3, 5, 7, 9, 11, 13, 15, 17, 19)))
        if tuple(sorted(starts)) != starts or not HEADER <= words[19] <= min(size, MAX_METADATA):
            fail('bounds', 'SCENE metadata groups are not ordered within their prefix')
        if (words[2] * 8 > words[3] - words[1]
                or words[8] * 8 > words[9] - words[7]
                or words[14] * 8 > words[19] - words[17]):
            fail('bounds', 'SCENE fixed records overlap another metadata table')
        prefix = header + self.read(source, HEADER, words[19] - HEADER)
        self._names(prefix, words[3], words[4], words[5], words[7])
        self._names(prefix, words[9], words[10], words[11], words[13])
        names = self._names(prefix, words[13], words[14], words[15], words[17], scene=True)
        members, spans = [], []
        for ordinal, name in enumerate(names):
            self.check()
            relative, count = struct.unpack_from('<II', prefix, words[17] + ordinal * 8)
            begin = words[19] + relative
            if relative >= 1 << 31 or count >= 1 << 31 or count > MAX_MEMBER or begin > size or count > size - begin:
                fail('bounds', 'SCENE stored member exceeds the supported source span')
            members.append(ArchiveMember(f'scene-{ordinal:06d}', name, count, _Entry(ordinal, begin)))
            if count:
                spans.append((begin, begin + count))
        previous = words[19]
        for begin, end in sorted(spans):
            if begin < previous:
                fail('overlap', 'SCENE stored members overlap')
            previous = end
        if length(source) != size or self.read(source, 0, words[19]) != prefix:
            fail('conflict', 'SCENE source metadata changed during inspection')
        members = tuple(members)
        return ArchiveIndex(CODEC_ID, members, _Snapshot(size, prefix, members, words[21]))

    def admitted(self, source, supplied, config):
        # Capture before inspect invokes any user-supplied cancellation hook.
        if type(supplied) is not ArchiveIndex:
            fail('index', 'SCENE needs its original inspected index')
        try:
            owned = capture(supplied)
        except (AttributeError, TypeError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError('index', 'SCENE index has incomplete typed fields') from error
        canonical = self.inspect(source, config)
        if capture(canonical) != owned:
            fail('index', 'SCENE index differs from its canonical source metadata')
        return canonical

    def read_member(self, source, index, key, output, config):
        self.validate_config(config)
        if type(key) is not str:
            fail('unknown_member', 'SCENE member key must be an exact string')
        canonical = self.admitted(source, index, {'variant': VARIANT})
        empty_output(source, output)
        member = canonical.member(key)
        written = 0
        for raw in self.blocks(source, member.state.offset, member.size):
            write(output, raw, written)
            written += len(raw)
        self.admitted(source, canonical, {'variant': VARIANT})
        finish(output, written)

    def rebuild(self, source, index, replacements, output, config):
        self.validate_config(config)
        if not isinstance(replacements, Mapping) or len(replacements) > MAX_RECORDS:
            fail('replacement', 'SCENE replacements require a bounded stream mapping')
        requested = []
        try:
            for item in replacements.items():
                if len(requested) >= MAX_RECORDS:
                    fail('limit', 'SCENE replacement selection exceeds its budget')
                key, stream = item
                requested.append((key, stream))
        except (TypeError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError('replacement', 'SCENE replacements need key/stream pairs') from error
        requested = tuple(requested)
        keys = [key for key, _ in requested]
        if any(type(key) is not str for key in keys) or len(set(keys)) != len(keys):
            fail('replacement', 'SCENE replacement keys must be unique strings')
        canonical = self.admitted(source, index, {'variant': VARIANT})
        empty_output(source, output)
        if len(requested) > len(canonical.members):
            fail('replacement', 'SCENE replacement mapping exceeds its member count')
        seen = set()
        for key, replacement in requested:
            if type(key) is not str or key in seen:
                fail('replacement', 'SCENE replacement keys must be unique strings')
            seen.add(key)
            member = canonical.member(key)
            if aliases(replacement, source) or aliases(replacement, output):
                fail('stream', 'SCENE replacements need separate binary streams')
            if length(replacement) != member.size:
                fail('readonly', 'SCENE opaque transport cannot change stored members')
            for at in range(0, member.size, CHUNK):
                count = min(CHUNK, member.size - at)
                if self.read(replacement, at, count) != self.read(source, member.state.offset + at, count):
                    fail('readonly', 'SCENE opaque transport cannot change stored members')
            if length(replacement) != member.size:
                fail('conflict', 'SCENE equal replacement changed during validation')
        self.admitted(source, canonical, {'variant': VARIANT})
        written = 0
        for raw in self.blocks(source, 0, canonical.state.size):
            write(output, raw, written)
            written += len(raw)
        self.admitted(source, canonical, {'variant': VARIANT})
        finish(output, written)
