"""Original SerializedFile object transport. SPDX-License-Identifier: GPL-3.0-only

Structural facts: AssetStudio d158e864b556b5970709c2a52e47944d53aa98a2
SerializedFile.cs (MIT). No source implementation copied or translated.
Object bodies and type-tree strings remain opaque. No runtime/engine loading.
"""
from collections.abc import Mapping
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
import struct
import tempfile

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .archive import _aliases, _size, _write
from .snapshot import same
from .freeze import mapping as capture_mapping, configuration as capture_configuration

VARIANT = "serialized-v17-v21-v22-windows-little-v1"
CHUNK = 65536
MAX_META = 32 * 1024**2
MAX_FILE = 16 * 1024**3
MAX_OBJECT = 256 * 1024**2
MAX_COUNT = 100000


def fail(code, message):
    raise GameAssetError(code, message)


class Reader:
    def __init__(self, raw, base):
        self.raw, self.base, self.pos = raw, base, 0
    def take(self, count):
        if type(count) is not int or count < 0 or count > len(self.raw) - self.pos:
            fail("metadata", "SerializedFile metadata is truncated or over budget")
        value = self.raw[self.pos:self.pos + count]
        self.pos += count
        return value
    def number(self, fmt):
        return struct.unpack("<" + fmt, self.take(struct.calcsize("<" + fmt)))[0]
    def count(self, maximum=MAX_COUNT):
        value = self.number("i")
        if not 0 <= value <= maximum:
            fail("limit", "SerializedFile count exceeds its admitted budget")
        return value
    def align(self):
        self.take((-self.base - self.pos) % 4)
    def boolean(self):
        value = self.number("B")
        if value not in (0, 1):
            fail("metadata", "SerializedFile boolean is not canonical")
        return bool(value)
    def zero_string(self, maximum=4096):
        end = self.raw.find(b"\0", self.pos, min(len(self.raw), self.pos + maximum + 1))
        if end < 0:
            fail("metadata", "SerializedFile string exceeds the admitted bound")
        return self.take(end - self.pos + 1)[:-1]


@dataclass(frozen=True)
class ObjectRecord:
    ordinal: int
    path_id: int
    class_id: int
    type_id: int
    relative_offset: int
    size: int
    offset_field: int
    size_field: int


@dataclass(frozen=True)
class Snapshot:
    size: int
    format: int
    unity_version: str
    target: int
    data_offset: int
    header_size: int
    metadata: bytes
    prefix: bytes
    records: tuple


class SerializedArchiveCodec:
    api_version = 1
    codec_id = "vn_unity_container:serialized"
    version = "1.0.0"
    can_write = True
    batch_read_api_version = 1
    admitted_versions = (17, 21, 22)
    admitted_targets = (5, 19)

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {"variant", "unity_version"}
                or config["variant"] != VARIANT or type(config["unity_version"]) is not str
                or not 4 <= len(config["unity_version"]) <= 64
                or not config["unity_version"].isascii()
                or any(ord(c) < 33 or ord(c) > 126 for c in config["unity_version"])):
            fail("config", "Pin the explicit little-endian Windows SerializedFile variant and Unity version")

    def blocks(self, source, offset, count):
        try:
            position = offset
            while count:
                self.check()
                source.seek(position)
                raw = source.read(min(CHUNK, count))
                if type(raw) is not bytes or not 0 < len(raw) <= min(CHUNK, count):
                    fail("stream", "SerializedFile source is truncated or violates bounded reads")
                count -= len(raw)
                position += len(raw)
                yield raw
        except GameAssetError:
            raise
        except (AttributeError, OSError, ValueError, TypeError) as error:
            raise GameAssetError("stream", "SerializedFile binary stream cannot be read") from error

    def read(self, source, offset, count):
        return b"".join(self.blocks(source, offset, count))

    @staticmethod
    def name(record):
        identity = ("n" if record.path_id < 0 else "p") + str(abs(record.path_id))
        extension = ".textasset" if record.class_id == 49 else ".texture2d" if record.class_id == 28 else ".object"
        return f"class-{record.class_id}/path-{identity}{extension}"

    def inspect(self, source, config):
        try:
            config = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError("config", "SerializedFile configuration cannot be captured safely") from error
        self.validate_config(config)
        self.check()
        size = _size(source)
        if not 20 <= size <= MAX_FILE:
            fail("limit", "SerializedFile source exceeds16GiB or lacks its header")
        initial = self.read(source, 0, 20)
        metadata_size, file32, version, data32 = struct.unpack_from(">4I", initial)
        if version not in self.admitted_versions or initial[16] != 0 or initial[17:20] != b"\0\0\0":
            fail("variant", "Only explicit v17/v21/v22 little-endian player files are admitted")
        header_size = 20
        if version == 22:
            extension = self.read(source, 20, 28)
            metadata_size, declared, data_offset, reserved = struct.unpack(">IQQQ", extension)
            header_size = 48
            if metadata_size <= 0 or reserved != 0:
                fail("variant", "Unknown large SerializedFile header")
        else:
            declared, data_offset = file32, data32
        if (declared != size or not 1 <= metadata_size <= MAX_META
                or not header_size + metadata_size <= data_offset <= size
                or data_offset > MAX_META + 65536):
            fail("bounds", "SerializedFile header, metadata or body bounds are inconsistent")
        metadata = self.read(source, header_size, metadata_size)
        prefix = self.read(source, 0, data_offset)
        reader = Reader(metadata, header_size)
        try:
            unity_version = reader.zero_string(64).decode("ascii", "strict")
        except UnicodeError as error:
            raise GameAssetError("variant", "SerializedFile Unity version must be explicit ASCII") from error
        if unity_version != config["unity_version"]:
            fail("variant", "SerializedFile Unity version differs from the pinned configuration")
        target = reader.number("i")
        if target not in self.admitted_targets:
            fail("variant", "Only Windows player metadata is admitted; editor layouts remain opaque")
        trees = reader.boolean()
        classes = []
        def serialized_type(reference=False):
            self.check()
            class_id = reader.number("i")
            reader.boolean()  # stripped-type bit is retained in raw metadata
            script_index = reader.number("h")
            if (reference and script_index >= 0) or (not reference and class_id == 114):
                reader.take(16)
            reader.take(16)  # original type hash, opaque and unchanged
            if trees:
                nodes, strings = reader.count(), reader.count(MAX_META)
                previous = 0
                for ordinal in range(nodes):
                    node = reader.take(32 if version >= 19 else 24)
                    level = node[2]
                    if level > 64 or (ordinal == 0 and level != 0) or (ordinal and level > previous + 1):
                        fail("metadata", "SerializedFile type-tree hierarchy exceeds the admitted bound")
                    previous = level
                reader.take(strings)
                if version >= 21:
                    if reference:
                        for _ in range(3):
                            reader.zero_string()
                    else:
                        reader.take(4 * reader.count())
            return class_id
        for _ in range(reader.count()):
            classes.append(serialized_type())
        records, path_ids, extents = [], set(), []
        for ordinal in range(reader.count()):
            self.check()
            reader.align()
            path_id = reader.number("q")
            offset_field = header_size + reader.pos
            relative = reader.number("Q" if version == 22 else "I")
            size_field = header_size + reader.pos
            count, type_id = reader.number("I"), reader.number("i")
            if (path_id in path_ids or not 0 <= type_id < len(classes) or count > MAX_OBJECT
                    or relative > size - data_offset or count > size - data_offset - relative):
                fail("bounds", "SerializedFile object identity/type/extent exceeds the admitted bounds")
            path_ids.add(path_id)
            record = ObjectRecord(ordinal, path_id, classes[type_id], type_id, relative, count, offset_field, size_field)
            records.append(record)
            if count:
                extents.append((relative, relative + count))
        extents.sort()
        if any(left[1] > right[0] for left, right in zip(extents, extents[1:])):
            fail("overlap", "Aliased or overlapping serialized objects are refused")
        for _ in range(reader.count()):
            reader.take(4)
            reader.align()
            reader.take(8)
        for _ in range(reader.count()):
            reader.zero_string()
            reader.take(20)
            reader.zero_string()
        if version >= 20:
            for _ in range(reader.count()):
                serialized_type(reference=True)
        reader.zero_string(65536)
        if reader.pos != len(metadata):
            fail("metadata", "Unknown bytes remain in the SerializedFile metadata table")
        state = Snapshot(size, version, unity_version, target, data_offset, header_size, metadata, prefix, tuple(records))
        members = tuple(ArchiveMember(f"object-{record.ordinal:06d}", self.name(record), record.size, record) for record in records)
        return ArchiveIndex(self.codec_id, members, state)

    def checked(self, source, index, config):
        fresh = self.inspect(source, config)
        if (type(index) is not ArchiveIndex or not same(index, fresh)
                or any(index._members_by_key.get(member.key) is not member for member in index.members)):
            fail("conflict", "SerializedFile public/opaque snapshot differs from its fresh metadata")
        return fresh

    def read_member(self, source, index, member_key, output, config):
        try:
            config = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError("config", "SerializedFile configuration cannot be captured safely") from error
        if type(member_key) is not str:
            fail("unknown_member", "SerializedFile member key must be a string")
        fresh = self.checked(source, index, config)
        member = fresh.member(member_key)
        offset, count = fresh.state.data_offset + member.state.relative_offset, member.size
        if _aliases(source, output):
            fail("stream", "Serialized object output must differ from source")
        for raw in self.blocks(source, offset, count):
            _write(output, raw)
        self.checked(source, index, config)

    def read_members(self, source, index, member_keys, open_output, config):
        """Read an explicitly bounded batch; results are provisional until return.

        Pin the complete native metadata and requested body digests before any
        output callback. Detect mutation while copying, after callbacks, and at
        metadata closure without reparsing the entire index for every member.
        """
        try:
            config = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'SerializedFile configuration cannot be captured safely') from error
        if (type(member_keys) is not tuple or len(member_keys) > MAX_COUNT
                or any(type(key) is not str or len(key) != 13 or not key.startswith('object-')
                       or not key[7:].isascii() or not key[7:].isdigit() for key in member_keys)
                or len(set(member_keys)) != len(member_keys) or not callable(open_output)):
            fail('contract', 'SerializedFile batch requires bounded unique member keys and an output factory')
        fresh = self.checked(source, index, config)
        facts = []
        for key in member_keys:
            member = fresh.member(key)
            facts.append((key, fresh.state.data_offset + member.state.relative_offset, member.size))

        def copy_digest(offset, count, output=None):
            result = sha256()
            for block in self.blocks(source, offset, count):
                result.update(block)
                if output is not None: _write(output, block)
            return result.digest()

        failure = None
        try:
            expected = tuple(copy_digest(offset, count) for _, offset, count in facts)
            for (key, offset, count), witness in zip(facts, expected, strict=True):
                self.check()
                with open_output(key) as output:
                    if _aliases(source, output):
                        fail('stream', 'SerializedFile batch output must differ from source')
                    if copy_digest(offset, count, output) != witness:
                        fail('conflict', 'SerializedFile member changed during batch output')
            for (_, offset, count), witness in zip(facts, expected, strict=True):
                if copy_digest(offset, count) != witness:
                    fail('conflict', 'SerializedFile member changed during batch callbacks')
        except BaseException as error:
            failure = error
            raise
        finally:
            try:
                self.checked(source, index, config)
            except BaseException as error:
                if failure is None: raise
                failure.add_note('SerializedFile batch metadata closure also failed: ' + type(error).__name__)

    def rebuild(self, source, index, replacements, output, config):
        try:
            config = capture_configuration(config)
            replacements = capture_mapping(replacements)
        except ValueError as error:
            raise GameAssetError("mapping", "SerializedFile inputs cannot be captured safely") from error
        fresh = self.checked(source, index, config)
        if not isinstance(replacements, Mapping) or _aliases(source, output):
            fail("stream", "SerializedFile rebuild needs a separate empty output and replacement mapping")
        if len(replacements) > MAX_COUNT or any(type(key) is not str for key in replacements):
            fail("unknown_member", "SerializedFile replacement map exceeds its admitted shape")
        try:
            output.seek(0, 2)
            if output.tell() != 0:
                fail("stream", "SerializedFile rebuild output must be empty")
        except AttributeError:
            pass
        with ExitStack() as owned:
            changes = {}
            for key, incoming in replacements.items():
                member = fresh.member(key)
                if _aliases(incoming, source) or _aliases(incoming, output):
                    fail("stream", "Serialized object replacement must be a separate stream")
                count = _size(incoming)
                if count > MAX_OBJECT:
                    fail("limit", "Serialized object replacement exceeds256MiB")
                frozen = owned.enter_context(tempfile.SpooledTemporaryFile(max_size=1024**2))
                digest, position, equal = sha256(), 0, count == member.size
                for raw in self.blocks(incoming, 0, count):
                    _write(frozen, raw)
                    digest.update(raw)
                    if equal:
                        equal = raw == self.read(source, fresh.state.data_offset + member.state.relative_offset + position, len(raw))
                    position += len(raw)
                repeated = sha256()
                for raw in self.blocks(incoming, 0, count):
                    repeated.update(raw)
                if _size(incoming) != count or repeated.digest() != digest.digest():
                    fail("conflict", "Serialized object replacement changed while freezing")
                if not equal:
                    changes[key] = (frozen, count, digest.digest())
            self.checked(source, index, config)
            if not changes:
                for raw in self.blocks(source, 0, fresh.state.size):
                    _write(output, raw)
                self.checked(source, index, config)
                return
            prefix = bytearray(fresh.state.prefix)
            cursor = fresh.state.size - fresh.state.data_offset
            appended = []
            for member in fresh.members:
                if member.key not in changes:
                    continue
                incoming, count, expected = changes[member.key]
                padding = (-cursor) % 8
                appended.append((None, padding))
                cursor += padding
                if fresh.state.format < 22 and cursor > 0xffffffff:
                    fail("limit", "SerializedFile uint32 object offset overflow")
                struct.pack_into("<Q" if fresh.state.format == 22 else "<I", prefix, member.state.offset_field, cursor)
                struct.pack_into("<I", prefix, member.state.size_field, count)
                check = sha256()
                for raw in self.blocks(incoming, 0, count):
                    check.update(raw)
                if check.digest() != expected:
                    fail("conflict", "Frozen serialized object bytes changed")
                appended.append((incoming, count))
                cursor += count
            output_size = fresh.state.data_offset + cursor
            if output_size > MAX_FILE or (fresh.state.format < 22 and output_size > 0xffffffff):
                fail("limit", "Rebuilt SerializedFile exceeds its explicit wire size")
            struct.pack_into(">Q" if fresh.state.format == 22 else ">I", prefix, 24 if fresh.state.format == 22 else 4, output_size)
            # Metadata is reparsed before publication using an immutable virtual
            # projection over the exact bytes that will subsequently be copied.
            parts = [(bytes(prefix), 0, len(prefix)), (source, fresh.state.data_offset, fresh.state.size - fresh.state.data_offset)]
            for incoming, count in appended:
                parts.append((b"\0" * count if incoming is None else incoming, 0, count))
            from .projection import Projection
            plan = Projection(parts)
            verified = self.inspect(plan, config)
            if [(m.key, m.name) for m in verified.members] != [(m.key, m.name) for m in fresh.members]:
                fail("metadata", "SerializedFile output plan changed object identities")
            for raw in self.blocks(plan, 0, output_size):
                _write(output, raw)
            self.checked(source, index, config)
