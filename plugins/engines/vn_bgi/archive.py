# SPDX-License-Identifier: GPL-3.0-only
"""Independent ARC20 raw-member transport; no inner format transformations.

Field facts: morkt/GARbro ArcFormats/Ethornell/ArcBGI.cs, commit
9d13e023a2116fb04f5295ddd9c8b0d5568508b5. That exact file's MIT notice and
the repository license were reviewed before implementation. No upstream code,
previous ScriptNeko implementation, or game asset is incorporated.
"""
from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass
from hashlib import sha256
import struct
import os

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

MAGIC = b"BURIKO ARC20"
VARIANT = "arc20-raw-v1"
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
        raise GameAssetError("stream", "ARC20 requires a seekable binary stream") from error
    if type(length) is not int or length < 0:
        _fail("stream", "ARC20 stream length is invalid")
    return length


def _write(output, data):
    try:
        if output.write(data) != len(data):
            _fail("stream", "ARC20 output rejected a complete binary block")
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError("stream", "ARC20 requires a writable binary output") from error


def _same_file(left, right):
    if left is right:
        return True
    try:
        left_fd, right_fd = left.fileno(), right.fileno()
        if type(left_fd) is not int or type(right_fd) is not int:
            return False
        if left_fd == right_fd:
            return True
        left_stat, right_stat = os.fstat(left_fd), os.fstat(right_fd)
        return bool(left_stat.st_ino and right_stat.st_ino
                    and (left_stat.st_dev, left_stat.st_ino) == (right_stat.st_dev, right_stat.st_ino))
    except (AttributeError, OSError, TypeError, ValueError):
        return False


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


class BgiArc20Codec:
    api_version = 1
    codec_id = "vn_bgi:arc20"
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
                or config["variant"] != VARIANT or config["name_encoding"] not in ("cp932", "utf-8")):
            _fail("config", "ARC20 requires arc20-raw-v1 and an explicit cp932 or utf-8 name encoding")

    def _blocks(self, source, offset, length):
        try:
            while length:
                self._check()
                source.seek(offset)
                requested = min(CHUNK, length)
                block = source.read(requested)
                if type(block) is not bytes or not 0 < len(block) <= requested:
                    _fail("truncated", "ARC20 source is truncated or violates bounded binary reads")
                length -= len(block)
                offset += len(block)
                yield block
        except (AttributeError, OSError, TypeError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError("stream", "ARC20 binary source cannot be read") from error

    def _read(self, source, offset, length):
        return b"".join(self._blocks(source, offset, length))

    def inspect(self, source, config):
        """Index only: no payload reads and no inference about inner formats.

        ARC20 has no documented payload checksum or protection field. Metadata
        and source length are bound to the index; the host owns immutable input
        streams. A member read checks the known unsupported wrapper signatures.
        """
        self.validate_config(config)
        self._check()
        size = _size(source)
        if not 16 <= size <= MAX_ARCHIVE:
            _fail("limit", "ARC20 source length is outside the supported bounds")
        header = self._read(source, 0, 16)
        if header[:12] != MAGIC:
            _fail("variant", "Only the explicit BURIKO ARC20 raw container is supported")
        count, = struct.unpack_from("<I", header, 12)
        if count > MAX_MEMBERS:
            _fail("limit", "ARC20 exceeds the member count budget")
        data_offset = 16 + count * 128
        if data_offset > size:
            _fail("index", "ARC20 directory extends outside its source")
        metadata = header + self._read(source, 16, count * 128)
        members = []
        for ordinal in range(count):
            self._check()
            raw = metadata[16 + ordinal * 128:16 + (ordinal + 1) * 128]
            name_bytes = raw[:96].split(b"\0", 1)[0]
            try:
                name = name_bytes.decode(config["name_encoding"], errors="strict")
            except UnicodeError as error:
                raise GameAssetError("name", "ARC20 name does not match the explicit encoding") from error
            relative, length = struct.unpack_from("<II", raw, 96)
            offset = data_offset + relative
            if length > MAX_MEMBER:
                _fail("limit", "ARC20 member exceeds the 256 MiB byte budget")
            if offset > size or length > size - offset:
                _fail("bounds", "ARC20 member lies outside its source")
            entry = _Entry(ordinal, offset, length, raw)
            members.append(ArchiveMember(f"member-{ordinal:06d}", name, length, entry))
        previous_end = data_offset
        for entry in sorted((m.state for m in members if m.size), key=lambda entry: entry.offset):
            self._check()
            if entry.offset < previous_end:
                _fail("overlap", "Overlapping or aliased ARC20 payload spans are unsupported")
            previous_end = entry.offset + entry.size
        member_tuple = tuple(members)
        state = _Snapshot(size, data_offset, metadata, sha256(metadata).digest(), config["name_encoding"], member_tuple)
        return ArchiveIndex(self.codec_id, member_tuple, state)

    def metadata_summary(self, source, config):
        index = self.inspect(source, config)
        return {"member_count": len(index.members), "member_bytes": sum(m.size for m in index.members),
                "directory_bytes": index.state.data_offset, "payload_read": False,
                "container_protection_field": "not part of documented ARC20 directory",
                "opaque_trailer_records": sum(any(m.state.raw[104:]) for m in index.members)}

    def _checked(self, source, index, config):
        self.validate_config(config)
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id
                or type(index.state) is not _Snapshot or index.members is not index.state.members):
            _fail("index", "ARC20 requires its original inspected index")
        state = index.state
        if _size(source) != state.size or config["name_encoding"] != state.encoding:
            _fail("conflict", "ARC20 source size or configuration changed after inspection")
        try:
            canonical = self.inspect(source, config).state
        except GameAssetError as error:
            if error.code == 'cancelled':
                raise
            raise GameAssetError('conflict', 'ARC20 source metadata is no longer valid') from error
        if canonical.signature != state.signature:
            _fail("conflict", "ARC20 directory changed after inspection")
        if not _canonical_equal(state, canonical):
            _fail('index', 'ARC20 derived index differs from its canonical source metadata')
        return canonical

    def _payload_kind(self, source, offset, size):
        # Twelve bytes cover the wrapper identifiers without reading BSE's
        # later transform/key fields. No such fields are interpreted here.
        prefix = self._read(source, offset, min(12, size))
        if prefix.startswith(b"DSC "):
            return "DSC"
        if prefix.startswith((b"CompressedBG", b"CBG")):
            return "CBG"
        if prefix.startswith(b"BSE "):
            return "BSE"
        return "raw_or_unknown"

    def _plain(self, source, offset, size):
        if self._payload_kind(source, offset, size) != "raw_or_unknown":
            _fail("inner_format", "DSC, CBG and BSE member transforms are unsupported")

    def _readable(self, source, offset, size):
        # The original raw variant retains its strict inner-format gate.
        self._plain(source, offset, size)

    def header_summary(self, source, index, config):
        """Optional bounded prefix probe, separate from index-only inspection.

        Returns only aggregate categories, never member names or payload bytes.
        It identifies known wrappers; it cannot prove an unknown body is plain.
        """
        self._checked(source, index, config)
        counts = {}
        for member in index.members:
            kind = self._payload_kind(source, member.state.offset, member.size)
            counts[kind] = counts.get(kind, 0) + 1
        self._checked(source, index, config)
        return {"header_prefix_bytes_per_member": 12, "categories": counts, "decoded_members": 0}

    def read_member(self, source, index, member_key, output, config):
        state = self._checked(source, index, config)
        private_index = ArchiveIndex(self.codec_id, state.members, state)
        member = private_index.member(member_key)
        offset, length = member.state.offset, member.size
        if _same_file(source, output):
            _fail("stream", "ARC20 member output must differ from its source")
        self._readable(source, offset, length)
        _write(output, b"")
        for block in self._blocks(source, offset, length):
            _write(output, block)
        self._checked(source, private_index, config)

    def rebuild(self, source, index, replacements, output, config):
        state = self._checked(source, index, config)
        private_index = ArchiveIndex(self.codec_id, state.members, state)
        records = tuple((m.key, m.state.ordinal, m.state.offset, m.size) for m in state.members)
        lookup = {row[0]: row for row in records}
        if _same_file(source, output) or not isinstance(replacements, Mapping):
            _fail("stream", "ARC20 rebuild needs separate output and replacement streams")
        changed = {}
        for key, replacement in replacements.items():
            if type(key) is not str or key not in lookup:
                _fail('member', 'ARC20 replacement uses an unknown member key')
            _, ordinal, offset, original_length = lookup[key]
            if _same_file(replacement, source) or _same_file(replacement, output):
                _fail("stream", "ARC20 replacements must use separate streams")
            length = _size(replacement)
            if length > MAX_MEMBER:
                _fail("limit", "ARC20 replacement exceeds the member budget")
            self._plain(source, offset, original_length)
            self._plain(replacement, 0, length)
            equal, position, digest = length == original_length, 0, sha256()
            for block in self._blocks(source, offset, original_length):
                if position + len(block) <= length:
                    equal = (self._read(replacement, position, len(block)) == block) and equal
                else:
                    equal = False
                position += len(block)
            for block in self._blocks(replacement, 0, length):
                digest.update(block)
            if not equal:
                changed[key] = (replacement, length, digest.digest())
        if not changed:
            for block in self._blocks(source, 0, state.size):
                _write(output, block)
            self._checked(source, private_index, config)
            return
        metadata = bytearray(state.metadata)
        position = state.size
        for key, ordinal, _, _ in records:
            if key in changed:
                relative = position - state.data_offset
                length = changed[key][1]
                if relative > 0xffffffff or position + length > MAX_ARCHIVE:
                    _fail("limit", "ARC20 appended member offset exceeds its 32-bit field")
                struct.pack_into("<II", metadata, 16 + ordinal * 128 + 96, relative, length)
                position += length
        _write(output, bytes(metadata))
        for block in self._blocks(source, state.data_offset, state.size - state.data_offset):
            _write(output, block)
        for key, _, _, _ in records:
            if key in changed:
                replacement, length, expected = changed[key]
                digest = sha256()
                for block in self._blocks(replacement, 0, length):
                    digest.update(block)
                    _write(output, block)
                if digest.digest() != expected or _size(replacement) != length:
                    _fail("conflict", "ARC20 replacement changed while rebuilding")
        self._checked(source, private_index, config)
