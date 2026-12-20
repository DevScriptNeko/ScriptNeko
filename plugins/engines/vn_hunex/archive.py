"""Own opaque HFA transport. Format facts and exclusions are in README.md.

Reuses ScriptNeko's new independent fixed-directory transport, not upstream
unpacker code or the archived historical plugins. No payload transform exists.
"""
from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass
from hashlib import sha256
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

MAGIC = b"HUNEXGGEFA10"
VARIANT = "hfa-1.0-opaque-v1"
CHUNK = 65536
MAX_ARCHIVE = 16 * 1024**3
MAX_MEMBER = 256 * 1024**2
MAX_MEMBERS = 100000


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


def _fail(code, message):
    raise GameAssetError(code, message)


def _size(stream):
    try:
        saved = stream.tell()
        stream.seek(0, 2)
        length = stream.tell()
        stream.seek(saved)
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError("stream", "HFA requires a seekable binary stream") from error
    if type(length) is not int or length < 0:
        _fail("stream", "HFA stream length is invalid")
    return length


def _write(output, data):
    try:
        count = output.write(data)
        if type(count) is not int or count != len(data):
            _fail("stream", "HFA output rejected a complete binary block")
    except (AttributeError, OSError, TypeError, ValueError) as error:
        if isinstance(error, GameAssetError):
            raise
        raise GameAssetError("stream", "HFA requires a writable binary output") from error


def _empty_output(source, output):
    if source is output or _size(output) != 0 or output.tell() != 0:
        _fail("stream", "HFA requires a separate empty output stream at position zero")


@dataclass(frozen=True)
class _Entry:
    ordinal: int
    offset: int
    size: int
    raw: bytes


@dataclass(frozen=True)
class _Snapshot:
    size: int
    data_offset: int
    metadata: bytes
    signature: bytes
    encoding: str
    members: tuple


class HunexHfaCodec:
    api_version = 1
    codec_id = "vn_hunex:hfa"
    version = "1.0.0"
    can_write = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def _check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {"variant", "name_encoding"}
                or config["variant"] != VARIANT or config["name_encoding"] not in ("utf-8",)):
            _fail("config", "HFA requires hfa-1.0-opaque-v1 and an explicit utf-8 name encoding")

    def _blocks(self, source, offset, length):
        try:
            source.seek(offset)
            while length:
                self._check()
                requested = min(CHUNK, length)
                block = source.read(requested)
                if type(block) is not bytes or not 0 < len(block) <= requested:
                    _fail("truncated", "HFA source is truncated or violates bounded binary reads")
                length -= len(block)
                yield block
        except (AttributeError, OSError, TypeError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError("stream", "HFA binary source cannot be read") from error

    def _read(self, source, offset, length):
        return b"".join(self._blocks(source, offset, length))

    def inspect(self, source, config):
        """Index only: no payload reads and no inference about inner formats.

        The documented HFA directory contains no payload checksum or protection field. Metadata
        and source length are bound to the index; the host owns immutable input
        streams. Member bodies remain opaque; no inner format transformation is attempted.
        """
        self.validate_config(config)
        self._check()
        size = _size(source)
        if not 16 <= size <= MAX_ARCHIVE:
            _fail("limit", "HFA source length is outside the supported bounds")
        header = self._read(source, 0, 16)
        if header[:12] != MAGIC:
            _fail("variant", "Only the explicit HUNEXGGEFA10 raw container is supported")
        count, = struct.unpack_from("<I", header, 12)
        if count > MAX_MEMBERS:
            _fail("limit", "HFA exceeds the member count budget")
        data_offset = 16 + count * 128
        if data_offset > size:
            _fail("index", "HFA directory extends outside its source")
        metadata = header + self._read(source, 16, count * 128)
        members = []
        for ordinal in range(count):
            self._check()
            raw = metadata[16 + ordinal * 128:16 + (ordinal + 1) * 128]
            name_bytes = raw[:96].split(b"\0", 1)[0]
            try:
                name = name_bytes.decode(config["name_encoding"], errors="strict")
            except UnicodeError as error:
                raise GameAssetError("name", "HFA name does not match the explicit encoding") from error
            relative, length = struct.unpack_from("<II", raw, 96)
            offset = data_offset + relative
            if length > MAX_MEMBER:
                _fail("limit", "HFA member exceeds the 256 MiB byte budget")
            if offset > size or length > size - offset:
                _fail("bounds", "HFA member lies outside its source")
            entry = _Entry(ordinal, offset, length, raw)
            members.append(ArchiveMember(f"member-{ordinal:06d}", name, length, entry))
        previous_end = data_offset
        for entry in sorted((m.state for m in members if m.size), key=lambda entry: entry.offset):
            self._check()
            if entry.offset < previous_end:
                _fail("overlap", "Overlapping or aliased HFA payload spans are unsupported")
            previous_end = entry.offset + entry.size
        member_tuple = tuple(members)
        state = _Snapshot(size, data_offset, metadata, sha256(metadata).digest(), config["name_encoding"], member_tuple)
        return ArchiveIndex(self.codec_id, member_tuple, state)

    def metadata_summary(self, source, config):
        index = self.inspect(source, config)
        return {"member_count": len(index.members), "member_bytes": sum(m.size for m in index.members),
                "directory_bytes": index.state.data_offset, "payload_read": False,
                "container_protection_field": "not part of documented HFA directory",
                "opaque_trailer_records": sum(any(m.state.raw[104:]) for m in index.members)}

    def _checked(self, source, index, config):
        self.validate_config(config)
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id
                or type(index.state) is not _Snapshot or index.members is not index.state.members):
            _fail("index", "HFA requires its original inspected index")
        state = index.state
        if _size(source) != state.size or config["name_encoding"] != state.encoding:
            _fail("conflict", "HFA source size or configuration changed after inspection")
        try:
            canonical = self.inspect(source, config).state
        except GameAssetError as error:
            if error.code == 'cancelled':
                raise
            raise GameAssetError('conflict', 'HFA source metadata is no longer valid') from error
        if canonical.signature != state.signature:
            _fail("conflict", "HFA directory changed after inspection")
        if not _canonical_equal(state, canonical):
            _fail('index', 'HFA derived index differs from its canonical source metadata')
        return canonical

    def read_member(self, source, index, member_key, output, config):
        self._checked(source, index, config)
        member = index.member(member_key)
        _empty_output(source, output)
        for block in self._blocks(source, member.state.offset, member.size):
            _write(output, block)
        self._checked(source, index, config)

    def rebuild(self, source, index, replacements, output, config):
        state = self._checked(source, index, config)
        _empty_output(source, output)
        if not isinstance(replacements, Mapping):
            _fail("stream", "HFA rebuild needs separate output and replacement streams")
        changed = {}
        for key, replacement in replacements.items():
            member = index.member(key)
            if replacement is source or replacement is output:
                _fail("stream", "HFA replacements must use separate streams")
            length = _size(replacement)
            if length > MAX_MEMBER:
                _fail("limit", "HFA replacement exceeds the member budget")
            before, digest = sha256() if length == member.size else None, sha256()
            if before is not None:
                for block in self._blocks(source, member.state.offset, member.size):
                    before.update(block)
            for block in self._blocks(replacement, 0, length):
                digest.update(block)
            if _size(replacement) != length:
                _fail("conflict", "HFA replacement size changed during planning")
            if before is None or before.digest() != digest.digest():
                changed[key] = (replacement, length, digest.digest())
        self._checked(source, index, config)
        if not changed:
            for block in self._blocks(source, 0, state.size):
                _write(output, block)
            self._checked(source, index, config)
            return
        metadata = bytearray(state.metadata)
        position = state.size
        for member in index.members:
            if member.key in changed:
                relative = position - state.data_offset
                length = changed[member.key][1]
                if relative > 0xffffffff or position + length > MAX_ARCHIVE:
                    _fail("limit", "HFA appended member offset exceeds its 32-bit field")
                struct.pack_into("<II", metadata, 16 + member.state.ordinal * 128 + 96, relative, length)
                position += length
        _write(output, bytes(metadata))
        for block in self._blocks(source, state.data_offset, state.size - state.data_offset):
            _write(output, block)
        for member in index.members:
            if member.key in changed:
                replacement, length, expected = changed[member.key]
                digest = sha256()
                for block in self._blocks(replacement, 0, length):
                    digest.update(block)
                    _write(output, block)
                if digest.digest() != expected or _size(replacement) != length:
                    _fail("conflict", "HFA replacement changed while rebuilding")
        self._checked(source, index, config)
