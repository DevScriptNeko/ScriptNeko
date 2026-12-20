"""Own fixed-table SEEN transport; scenario transforms deliberately absent.

Facts: libreallive archive.cc ReadTOC, RLVM e38cda7783dc67539ce27901596ed93a2bb5c826.
That file carries Peter Jolly's MIT notice, separate from RLVM's GPL license.
No upstream implementation, key table, scenario code or game bytes are copied.
"""
from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass
from hashlib import sha256
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

DIRECTORY_BYTES = 10000 * 8
CHUNK = 65536
MAX_SIZE = 0xFFFFFFFF
MAX_MEMBER = 256 * 1024**2
VARIANT = 'seen-fixed-table-opaque-v1'


def _canonical_equal(actual, expected):
    """Compare derived records too, including SDK fields marked compare=False."""
    if type(actual) is not type(expected):
        return False
    if is_dataclass(expected):
        return all(_canonical_equal(getattr(actual, field.name), getattr(expected, field.name))
                   for field in fields(expected))
    if type(expected) is tuple:
        return len(actual) == len(expected) and all(_canonical_equal(a, b) for a, b in zip(actual, expected))
    return actual == expected


def fail(code, message):
    raise GameAssetError(code, message)


def size(stream):
    try:
        position = stream.tell()
        stream.seek(0, 2)
        count = stream.tell()
        stream.seek(position)
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError('stream', 'SEEN requires a seekable binary stream') from error
    if type(count) is not int or count < 0:
        fail('stream', 'SEEN requires a seekable binary stream')
    return count


def write(stream, raw):
    try:
        count = stream.write(raw)
        if type(count) is not int or count != len(raw):
            fail('stream', 'SEEN output did not accept a complete block')
    except (AttributeError, OSError, TypeError, ValueError) as error:
        if isinstance(error, GameAssetError):
            raise
        raise GameAssetError('stream', 'SEEN requires a writable binary output') from error


def empty_output(source, output):
    if source is output or size(output) != 0 or output.tell() != 0:
        fail('stream', 'SEEN requires a separate empty output stream at position zero')


@dataclass(frozen=True)
class Snapshot:
    source_size: int
    directory: bytes
    digest: bytes
    members: tuple


class SeenArchiveCodec:
    api_version = 1
    codec_id = 'vn_reallive:seen'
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
            fail('config', 'SEEN requires its explicit fixed-table opaque variant')

    def blocks(self, stream, offset, count):
        try:
            stream.seek(offset)
            while count:
                self.check()
                requested = min(CHUNK, count)
                raw = stream.read(requested)
                if type(raw) is not bytes or not 0 < len(raw) <= requested:
                    fail('truncated', 'SEEN stream ended before its declared extent')
                count -= len(raw)
                yield raw
        except (AttributeError, OSError, TypeError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError('stream', 'SEEN binary source cannot be read') from error

    def inspect(self, stream, config):
        self.validate_config(config)
        self.check()
        length = size(stream)
        if not DIRECTORY_BYTES <= length <= MAX_SIZE:
            fail('limit', 'SEEN source is outside its supported byte budget')
        directory = b''.join(self.blocks(stream, 0, DIRECTORY_BYTES))
        members, spans = [], []
        for ordinal in range(10000):
            self.check()
            offset, count = struct.unpack_from('<II', directory, ordinal * 8)
            if not offset:
                if count:
                    fail('index', 'SEEN absent slot has a nonzero length')
                continue
            if not DIRECTORY_BYTES <= offset <= length or count > length - offset:
                fail('bounds', 'SEEN member extends beyond the source or overlaps its directory')
            if count > MAX_MEMBER:
                fail('limit', 'SEEN member exceeds the supported byte budget')
            members.append(ArchiveMember(f'seen-{ordinal:04d}', f'SEEN{ordinal:04d}.TXT', count, (ordinal, offset)))
            if count:
                spans.append((offset, offset + count))
        previous = DIRECTORY_BYTES
        for start, end in sorted(spans):
            if start < previous:
                fail('overlap', 'SEEN members overlap; this variant is not supported')
            previous = end
        members = tuple(members)
        return ArchiveIndex(self.codec_id, members, Snapshot(length, directory, sha256(directory).digest(), members))

    def checked(self, stream, index, config):
        self.validate_config(config)
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id
                or type(index.state) is not Snapshot or index.members is not index.state.members):
            fail('index', 'SEEN needs its original inspected index')
        state = index.state
        if size(stream) != state.source_size or sha256(b''.join(self.blocks(stream, 0, DIRECTORY_BYTES))).digest() != state.digest:
            fail('conflict', 'SEEN source changed after inspection')
        canonical = self.inspect(stream, config).state
        if not _canonical_equal(state, canonical):
            fail('index', 'SEEN derived index differs from its canonical source metadata')
        return canonical

    def read_member(self, stream, index, key, output, config):
        self.checked(stream, index, config)
        empty_output(stream, output)
        member = index.member(key)
        for block in self.blocks(stream, member.state[1], member.size):
            write(output, block)
        self.checked(stream, index, config)

    def rebuild(self, stream, index, replacements, output, config):
        state = self.checked(stream, index, config)
        empty_output(stream, output)
        if not isinstance(replacements, Mapping):
            fail('stream', 'SEEN requires a separate output and replacement stream mapping')
        end, changes = state.source_size, []
        for key, replacement in replacements.items():
            member = index.member(key)
            if replacement is stream or replacement is output:
                fail('stream', 'SEEN replacement must be a separate stream')
            count = size(replacement)
            if count > MAX_MEMBER:
                fail('limit', 'SEEN replacement exceeds the supported format size')
            before, after = sha256() if count == member.size else None, sha256()
            if count == member.size:
                for block in self.blocks(stream, member.state[1], member.size):
                    before.update(block)
            for block in self.blocks(replacement, 0, count):
                after.update(block)
            if size(replacement) != count:
                fail('conflict', 'SEEN replacement size changed during planning')
            if before is not None and before.digest() == after.digest():
                continue
            if end + count > MAX_SIZE:
                fail('limit', 'SEEN replacement exceeds the supported format size')
            changes.append((member, replacement, count, after.digest()))
            end += count
        # Deterministic append order independent of dictionary insertion order.
        changes.sort(key=lambda value: value[0].state[0])
        self.checked(stream, index, config)
        for block in self.blocks(stream, 0, state.source_size):
            write(output, block)
        directory, cursor = bytearray(state.directory), state.source_size
        for member, replacement, count, expected in changes:
            if size(replacement) != count:
                fail('conflict', 'SEEN replacement size changed during rebuilding')
            digest = sha256()
            for block in self.blocks(replacement, 0, count):
                digest.update(block)
                write(output, block)
            if digest.digest() != expected or size(replacement) != count:
                fail('conflict', 'SEEN replacement changed while rebuilding')
            struct.pack_into('<II', directory, member.state[0] * 8, cursor, count)
            cursor += count
        if changes:
            output.seek(0)
            write(output, directory)
            output.seek(cursor)
        self.checked(stream, index, config)

