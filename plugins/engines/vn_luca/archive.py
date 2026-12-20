"""Independent explicit LUCA PAK transports; no script/CZ/XOR transforms.

Structural facts reviewed in G2's lbee-utils mirror, commit
69a238702a83690a4da53fb8611206b496fdd150, luca_pak package. Its per-crate
GPL-3.0-or-later Cargo/license notices were checked. No GPL implementation,
external asset, old plugin, image fixture or LB_repack content is incorporated.
The separately qualified one-descriptor variant uses own XXH64 seed-zero
payload sums. Other descriptors and flag combinations remain unsupported.
"""
from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass
from hashlib import sha256
import os
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .checksum import XXH64

VARIANT = "luca-pak-clear-v1"
HASH_VARIANT = "luca-pak-xxh64-v1"
CHUNK = 65536
MAX_INDEX = 32 * 1024**2
MAX_ARCHIVE = 16 * 1024**3
MAX_MEMBER = 256 * 1024**2
MAX_MEMBERS = 100000


def _fail(code, message):
    raise GameAssetError(code, message)


def _length(stream):
    try:
        saved = stream.tell()
        stream.seek(0, 2)
        length = stream.tell()
        stream.seek(saved)
    except GameAssetError:
        raise
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError("stream", "LUCA PAK requires seekable binary streams") from error
    if type(length) is not int or length < 0:
        _fail("stream", "LUCA PAK stream length is invalid")
    return length


def _write(output, data):
    try:
        count = output.write(data)
        if type(count) is not int or count != len(data):
            _fail("stream", "LUCA PAK output rejected a complete binary block")
    except GameAssetError:
        raise
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError("stream", "LUCA PAK requires writable binary output") from error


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


def _empty_output(source, output):
    if _aliases(source, output) or _length(output) != 0:
        _fail("stream", "LUCA PAK requires separate empty output at position zero")
    try:
        position = output.tell()
    except GameAssetError:
        raise
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError("stream", "LUCA PAK requires seekable binary output") from error
    if type(position) is not int or position != 0:
        _fail("stream", "LUCA PAK requires separate empty output at position zero")
    _write(output, b"")


def _same(actual, expected):
    """Include compare=False dataclass fields and exact bool/int/float types."""
    if type(actual) is not type(expected):
        return False
    if is_dataclass(expected):
        return all(_same(getattr(actual, field.name), getattr(expected, field.name))
                   for field in fields(expected))
    if type(expected) is tuple:
        return len(actual) == len(expected) and all(_same(a, b) for a, b in zip(actual, expected))
    if isinstance(expected, Mapping):
        return (len(actual) == len(expected)
                and all(_same(a, b) and _same(actual[a], expected[b]) for a, b in zip(actual, expected)))
    return actual == expected


@dataclass(frozen=True)
class _Entry:
    offset: int
    length: int
    ordinal: int
    native_id: int


@dataclass(frozen=True)
class _Snapshot:
    size: int
    metadata: bytes
    signature: bytes
    block_size: int
    flags: int
    unknown_padding: bool
    members: tuple
    table_at: int
    checksum_at: int | None


class LucaPakCodec:
    api_version = 1
    codec_id = "vn_luca:pak"
    version = "1.1.0"
    can_write = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def _check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {"variant", "name_encoding"}
                or config["variant"] not in (VARIANT, HASH_VARIANT) or config["name_encoding"] != "utf-8"):
            _fail("config", "LUCA PAK requires an explicit supported variant and utf-8 names")

    def _blocks(self, source, offset, length):
        try:
            source.seek(offset)
            if not length:
                self._check()
                raw = source.read(0)
                if type(raw) is not bytes or raw:
                    _fail("stream", "LUCA PAK requires binary streams, including empty members")
            while length:
                self._check()
                requested = min(CHUNK, length)
                raw = source.read(requested)
                if type(raw) is not bytes or not 0 < len(raw) <= requested:
                    _fail("truncated", "LUCA PAK source is truncated or violates bounded binary reads")
                length -= len(raw)
                yield raw
        except (AttributeError, OSError, TypeError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError("stream", "LUCA PAK source cannot be read") from error

    def _read(self, source, offset, length):
        return b"".join(self._blocks(source, offset, length))

    def inspect(self, source, config):
        """Read only clear header/index/name metadata, never member payloads."""
        self.validate_config(config)
        self._check()
        size = _length(source)
        if not 40 <= size <= MAX_ARCHIVE:
            _fail("limit", "LUCA PAK source length is outside its supported bounds")
        header = self._read(source, 0, 40)
        data_offset, count, id_start, block_size, subdir, reserved1, reserved2, reserved3 = struct.unpack_from("<8I", header)
        hashed = config["variant"] == HASH_VARIANT
        flags = header[33] if hashed else struct.unpack_from("<I", header, 32)[0]
        checksum_at = None
        if hashed:
            if header[32:36] != bytes((1, 6, 11, 8)):
                _fail("variant", "LUCA PAK checksum variant requires exactly one type-11/8 descriptor and flags 6")
            checksum_at, = struct.unpack_from("<I", header, 36)
        elif flags not in (0, 0x200):
            _fail("variant", "LUCA PAK clear variant has unsupported flags or descriptors")
        if subdir or reserved1 or reserved2 or reserved3:
            _fail("variant", "LUCA PAK flags, subdirectory or reserved header variant is unsupported")
        if block_size not in (4, 2048):
            _fail("variant", "LUCA PAK clear variant supports only 4-byte or 2048-byte blocks")
        if count > MAX_MEMBERS or id_start + max(count - 1, 0) > 0xffffffff:
            _fail("limit", "LUCA PAK member count or native IDs exceed their budget")
        table_at = 44 if hashed else 40
        fixed_end = table_at + count * 8
        if data_offset < fixed_end or data_offset > size or data_offset > MAX_INDEX or data_offset % block_size:
            _fail("bounds", "LUCA PAK data/header boundary is invalid or exceeds the index budget")
        metadata = self._read(source, 0, data_offset)
        named = hashed or bool(flags & 0x200)
        extra_word, = struct.unpack_from("<I", metadata, table_at - 4)
        if extra_word != (fixed_end if named else 0):
            _fail("variant", "LUCA PAK extra metadata word has an unverified layout")
        names_limit = data_offset
        if hashed:
            checksum_end = checksum_at + count * 8
            aligned_end = ((checksum_end + block_size - 1) // block_size) * block_size
            if checksum_at < fixed_end or checksum_end > data_offset or aligned_end != data_offset:
                _fail("bounds", "LUCA PAK checksum array overlaps its index or exceeds its metadata boundary")
            names_limit = checksum_at
        cursor, names = fixed_end, []
        if named:
            for _ in range(count):
                self._check()
                end = metadata.find(b"\0", cursor, min(names_limit, cursor + 1025))
                if end < 0:
                    _fail("name", "LUCA PAK name is unterminated or exceeds its byte budget")
                try:
                    names.append(metadata[cursor:end].decode("utf-8", errors="strict"))
                except UnicodeError as error:
                    raise GameAssetError("name", "LUCA PAK name is not strict UTF-8") from error
                cursor = end + 1
        if hashed and cursor != checksum_at:
            _fail("variant", "LUCA PAK checksum variant requires contiguous names followed by its checksum array")
        members = []
        for ordinal in range(count):
            self._check()
            units, length = struct.unpack_from("<II", metadata, table_at + ordinal * 8)
            offset = units * block_size
            if length > MAX_MEMBER:
                _fail("limit", "LUCA PAK member exceeds the 256 MiB byte budget")
            if length and (offset < data_offset or offset > size or length > size - offset):
                _fail("bounds", "LUCA PAK member lies outside its payload region")
            if not length and offset > size:
                _fail("bounds", "LUCA PAK empty-member offset lies outside its source")
            if hashed and not length and offset != 0:
                _fail("variant", "LUCA PAK checksum variant requires a zero-offset empty placeholder")
            if hashed and not length and struct.unpack_from("<Q", metadata, checksum_at + ordinal * 8)[0] != 0:
                _fail("integrity", "LUCA PAK empty placeholder must have a zero checksum")
            native_id = id_start + ordinal
            name = names[ordinal] if named else f"entry-{native_id:010d}.bin"
            entry = _Entry(offset, length, ordinal, native_id)
            members.append(ArchiveMember(f"member-{ordinal:06d}", name, length, entry))
        previous_end = data_offset
        for entry in sorted((m.state for m in members if m.size), key=lambda entry: entry.offset):
            self._check()
            if entry.offset < previous_end:
                _fail("overlap", "Overlapping or aliased LUCA PAK payload spans are unsupported")
            previous_end = entry.offset + entry.length
        member_tuple = tuple(members)
        padding_at = checksum_at + count * 8 if hashed else cursor
        state = _Snapshot(size, metadata, sha256(metadata).digest(), block_size, flags,
                          any(metadata[padding_at:]), member_tuple, table_at, checksum_at)
        return ArchiveIndex(self.codec_id, member_tuple, state)

    def metadata_summary(self, source, config):
        index = self.inspect(source, config)
        return {"member_count": len(index.members), "member_bytes": sum(m.size for m in index.members),
                "metadata_bytes": len(index.state.metadata), "flags": f"0x{index.state.flags:08x}",
                "block_size": index.state.block_size,
                "named": index.state.checksum_at is not None or bool(index.state.flags & 0x200),
                "payload_checksum": "xxh64-seed0-le" if index.state.checksum_at is not None else None,
                "unknown_trailing_metadata": index.state.unknown_padding, "payload_read": False,
                "inner_formats_decoded": 0}

    def _checked(self, source, index, config):
        self.validate_config(config)
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id
                or type(index.state) is not _Snapshot or index.members is not index.state.members):
            _fail("index", "LUCA PAK requires its original inspected index")
        state = index.state
        if _length(source) != state.size:
            _fail("conflict", "LUCA PAK source length changed after inspection")
        # Bind policy flags, block size and derived offsets/ordinals to the
        # actual bounded metadata, not to caller-replaceable snapshot fields.
        try:
            canonical = self.inspect(source, config)
        except GameAssetError as error:
            if error.code == "cancelled":
                raise
            raise GameAssetError("conflict", "LUCA PAK source metadata changed after inspection") from error
        if canonical.state.signature != state.signature:
            _fail("conflict", "LUCA PAK source metadata changed after inspection")
        if not _same(index, canonical):
            _fail("index", "LUCA PAK derived snapshot does not match the source metadata")
        return canonical

    def read_member(self, source, index, member_key, output, config):
        canonical = self._checked(source, index, config)
        member = canonical.member(member_key)
        _empty_output(source, output)
        checksum = XXH64() if canonical.state.checksum_at is not None else None
        for raw in self._blocks(source, member.state.offset, member.size):
            if checksum is not None:
                checksum.update(raw)
            _write(output, raw)
        self._verify_checksum(canonical, member, checksum)
        self._checked(source, index, config)

    @staticmethod
    def _verify_checksum(index, member, checksum):
        if checksum is not None:
            position = index.state.checksum_at + member.state.ordinal * 8
            expected, = struct.unpack_from("<Q", index.state.metadata, position)
            # Native empty placeholder is (offset=0, length=0, checksum=0),
            # not XXH64(empty). Keep this container sentinel separate from
            # the independently tested standard hash algorithm.
            actual = checksum.intdigest() if member.size else 0
            if actual != expected:
                _fail("integrity", "LUCA PAK raw member does not match its XXH64 checksum")

    def _verify_source(self, source, index):
        if index.state.checksum_at is not None:
            for member in index.members:
                checksum = XXH64()
                for raw in self._blocks(source, member.state.offset, member.size):
                    checksum.update(raw)
                self._verify_checksum(index, member, checksum)

    def _copy_payload(self, source, index, output):
        """Preserve all original bytes; verify the actual member bytes copied."""
        if index.state.checksum_at is None:
            for raw in self._blocks(source, len(index.state.metadata), index.state.size - len(index.state.metadata)):
                _write(output, raw)
            return
        position = len(index.state.metadata)
        for member in sorted((m for m in index.members if m.size), key=lambda m: m.state.offset):
            for raw in self._blocks(source, position, member.state.offset - position):
                _write(output, raw)
            checksum = XXH64()
            for raw in self._blocks(source, member.state.offset, member.size):
                checksum.update(raw)
                _write(output, raw)
            self._verify_checksum(index, member, checksum)
            position = member.state.offset + member.size
        for raw in self._blocks(source, position, index.state.size - position):
            _write(output, raw)

    def rebuild(self, source, index, replacements, output, config):
        canonical = self._checked(source, index, config)
        state = canonical.state
        if not isinstance(replacements, Mapping):
            _fail("stream", "LUCA PAK rebuild needs separate output and replacement streams")
        _empty_output(source, output)
        self._verify_source(source, canonical)
        changed, equal_inputs = {}, {}
        for key, replacement in replacements.items():
            member = canonical.member(key)
            if _aliases(replacement, source) or _aliases(replacement, output):
                _fail("stream", "LUCA PAK replacements must use separate streams")
            length = _length(replacement)
            if length > MAX_MEMBER:
                _fail("limit", "LUCA PAK replacement exceeds the member budget")
            same_length, position, digest = length == member.size, 0, sha256()
            checksum = XXH64() if state.checksum_at is not None else None
            equal = same_length
            for raw in self._blocks(source, member.state.offset, member.size):
                if same_length:
                    requested = self._read(replacement, position, len(raw))
                    digest.update(requested)
                    if checksum is not None:
                        checksum.update(requested)
                    equal = (requested == raw) and equal
                position += len(raw)
            if not same_length or not length:
                for raw in self._blocks(replacement, 0, length):
                    digest.update(raw)
                    if checksum is not None:
                        checksum.update(raw)
            if _length(replacement) != length:
                _fail("conflict", "LUCA PAK replacement length changed during inspection")
            if not equal:
                changed[key] = (replacement, length, digest.digest(), checksum.intdigest() if checksum is not None else None)
            else:
                equal_inputs[key] = (replacement, length, digest.digest())
        # Equality and its digest come from the same read. Hashing only in a
        # later pass could silently accept a replacement that stopped matching
        # the source between comparison and hashing. Equal inputs also need a
        # post-copy check, even when another member is the only appended edit.
        self._verify_inputs(equal_inputs)
        if not changed:
            _write(output, state.metadata)
            self._copy_payload(source, canonical, output)
            self._checked(source, index, config)
            self._verify_inputs(equal_inputs)
            return
        if state.unknown_padding:
            _fail("variant", "LUCA PAK unknown trailing metadata may depend on offsets; changed rebuilding is unsupported")
        metadata, starts = bytearray(state.metadata), {}
        position = state.size
        for member in canonical.members:
            if member.key in changed:
                length = changed[member.key][1]
                start = ((position + state.block_size - 1) // state.block_size) * state.block_size if length else 0
                if start // state.block_size > 0xffffffff:
                    _fail("limit", "LUCA PAK appended offset exceeds its 32-bit block field")
                struct.pack_into("<II", metadata, state.table_at + member.state.ordinal * 8, start // state.block_size, length)
                if state.checksum_at is not None:
                    checksum = changed[member.key][3] if length else 0
                    struct.pack_into("<Q", metadata, state.checksum_at + member.state.ordinal * 8, checksum)
                starts[member.key] = start
                if length:
                    position = start + length
        padded_end = ((position + state.block_size - 1) // state.block_size) * state.block_size
        if padded_end > MAX_ARCHIVE:
            _fail("limit", "LUCA PAK rebuilt archive exceeds its byte budget")
        _write(output, bytes(metadata))
        self._copy_payload(source, canonical, output)
        position = state.size
        for member in canonical.members:
            if member.key in changed:
                replacement, length, expected, _ = changed[member.key]
                if length:
                    _write(output, bytes(starts[member.key] - position))
                    position = starts[member.key]
                digest = sha256()
                for raw in self._blocks(replacement, 0, length):
                    digest.update(raw)
                    _write(output, raw)
                if digest.digest() != expected or _length(replacement) != length:
                    _fail("conflict", "LUCA PAK replacement changed while rebuilding")
                position += length
        _write(output, bytes(padded_end - position))
        self._checked(source, index, config)
        self._verify_inputs(equal_inputs)

    def _verify_inputs(self, inputs):
        for replacement, length, expected in inputs.values():
            digest = sha256()
            if _length(replacement) != length:
                _fail("conflict", "LUCA PAK equal replacement changed while rebuilding")
            for raw in self._blocks(replacement, 0, length):
                digest.update(raw)
            if digest.digest() != expected or _length(replacement) != length:
                _fail("conflict", "LUCA PAK equal replacement changed while rebuilding")
