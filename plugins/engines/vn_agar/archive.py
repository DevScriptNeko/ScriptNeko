"""Independent AGAR 1.1 raw container, not Doom/Nintendo WAD or inner codecs.

Structural facts: Spiral Formats.md (f43cfdc845deabaecfc1183a16f77370faf8ec60),
which credits TcT2k/HLMWadExplorer (b19bc753dd1043d657ccc042daeb7c34d81ac1e2).
Both repositories' GPL licenses/authorship were checked. No GPL implementation
is copied, translated or incorporated. Relative-offset semantics were checked
independently by arithmetic on local directory metadata, without payload reads.
"""
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

VARIANT = "agar-1.1-relative-v1"
CHUNK = 65536
MAX_INDEX = 32 * 1024**2
MAX_ARCHIVE = 16 * 1024**3
MAX_MEMBER = 256 * 1024**2
MAX_FILES = 100000
MAX_DIRECTORIES = 100000
MAX_CHILDREN = 200000
CACHE_RECORDS = 2
CACHE_METADATA_BUDGET = MAX_INDEX


def _same(actual, expected):
    return type(actual) is type(expected) and actual == expected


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
        raise GameAssetError("stream", "AGAR requires seekable binary streams") from error
    if type(length) is not int or length < 0:
        _fail("stream", "AGAR stream length is invalid")
    return length


def _write(output, data):
    try:
        if output.write(data) != len(data):
            _fail("stream", "AGAR output rejected a complete binary block")
    except GameAssetError:
        raise
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError("stream", "AGAR requires writable binary output") from error


@dataclass(frozen=True)
class _Entry:
    offset: int
    size: int
    field_position: int


@dataclass(frozen=True)
class _Snapshot:
    source_size: int
    metadata: bytes
    signature: bytes
    encoding: str
    directory_count: int
    child_count: int
    members: tuple


@dataclass(frozen=True, slots=True)
class _Canonical:
    """Private primitive values only; no caller-visible SDK record is retained."""
    source_size: int
    metadata: bytes
    signature: bytes
    encoding: str
    directory_count: int
    child_count: int
    records: tuple
    guard_ends: tuple


class _DirectoryReader:
    def __init__(self, codec, source, size, encoding):
        self.codec, self.source, self.size, self.encoding = codec, source, size, encoding
        self.raw = bytearray()
        self.guard_ends = []

    @property
    def position(self):
        return len(self.raw)

    def take(self, length):
        if length > MAX_INDEX - self.position:
            _fail("limit", "AGAR directory exceeds the 32 MiB budget")
        if length > self.size - self.position:
            _fail("truncated", "AGAR directory is truncated")
        data = self.codec._read(self.source, self.position, length)
        self.raw += data
        return data

    def uint32(self):
        value = struct.unpack("<I", self.take(4))[0]
        self.guard_ends.append(self.position)
        return value

    def uint64(self):
        return struct.unpack("<Q", self.take(8))[0]

    def name(self, *, allow_empty=False):
        length = self.uint32()
        if length > 1024:
            _fail("limit", "AGAR name exceeds its byte budget")
        try:
            name = self.take(length).decode(self.encoding, errors="strict")
        except UnicodeError as error:
            raise GameAssetError("name", "AGAR name does not match the explicit encoding") from error
        if name or not allow_empty:
            ArchiveMember("metadata-name", name, 0)
        return name


class AgarWadCodec:
    api_version = 1
    codec_id = "vn_agar:wad"
    version = "1.0.0"
    can_write = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation
        self._canonical_cache = ()  # LRU, at most two entries / 32 MiB metadata total.

    def _check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {"variant", "name_encoding"}
                or type(config['variant']) is not str or type(config['name_encoding']) is not str
                or config["variant"] != VARIANT or config["name_encoding"] not in ("utf-8", "cp932")):
            _fail("config", "AGAR requires agar-1.1-relative-v1 and an explicit name encoding")

    def _blocks(self, source, offset, length):
        try:
            source.seek(offset)
            while length:
                self._check()
                requested = min(CHUNK, length)
                block = source.read(requested)
                if type(block) is not bytes or not 0 < len(block) <= requested:
                    _fail("truncated", "AGAR source is truncated or violates bounded binary reads")
                length -= len(block)
                yield block
        except (AttributeError, OSError, TypeError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError("stream", "AGAR binary source cannot be read") from error

    def _read(self, source, offset, length):
        return b"".join(self._blocks(source, offset, length))

    def _canonical(self, source, config):
        """Fresh literal metadata bytes/size/config are checked on every call."""
        self.validate_config(config)
        self._check()
        size = _length(source)
        if not 24 <= size <= MAX_ARCHIVE:
            _fail("limit", "AGAR archive length is outside the supported bounds")
        for cached in reversed(self._canonical_cache):
            if size == cached.source_size and config['name_encoding'] == cached.encoding:
                # Check each structural count/length before its dependent extent.
                # A different shorter directory must never cause a read into its
                # payload merely because an old canonical metadata span was longer.
                if self._same_metadata(source, cached):
                    self._remember(cached)
                    return cached
        canonical = self._parse_metadata(source, size, config['name_encoding'])
        self._remember(canonical)
        return canonical

    def _remember(self, canonical):
        # Apply both limits on promotion too: another caller may have replaced
        # the current cache while this caller was comparing fresh source bytes.
        entries = tuple(row for row in self._canonical_cache if row is not canonical) + (canonical,)
        while len(entries) > CACHE_RECORDS or sum(len(row.metadata) for row in entries) > CACHE_METADATA_BUDGET:
            entries = entries[1:]
        self._canonical_cache = entries

    def _same_metadata(self, source, canonical):
        position = 0
        try:
            source.seek(0)
            for end in (*canonical.guard_ends, len(canonical.metadata)):
                while position < end:
                    self._check()
                    requested = min(CHUNK, end - position)
                    current = source.read(requested)
                    if type(current) is not bytes or not 0 < len(current) <= requested:
                        _fail('truncated', 'AGAR canonical metadata probe was truncated')
                    if current != canonical.metadata[position:position + len(current)]:
                        return False
                    position += len(current)
        except GameAssetError:
            raise
        except (AttributeError, OSError, TypeError, ValueError) as error:
            raise GameAssetError('stream', 'AGAR canonical metadata probe cannot read its source') from error
        return True

    def _parse_metadata(self, source, size, encoding):
        """Cache miss: validate the complete directory before retaining facts."""
        reader = _DirectoryReader(self, source, size, encoding)
        if reader.take(4) != b"AGAR":
            _fail("variant", "AGAR raw-container signature is required")
        if (reader.uint32(), reader.uint32()) != (1, 1):
            _fail("variant", "Only the explicit AGAR 1.1 variant is supported")
        if reader.uint32() != 0:
            _fail("variant", "AGAR extra headers are unsupported for this Danganronpa variant")
        count = reader.uint32()
        if count > MAX_FILES:
            _fail("limit", "AGAR exceeds the file-count budget")
        pending = []
        for ordinal in range(count):
            self._check()
            name = reader.name()
            field_position = reader.position
            length, relative_offset = reader.uint64(), reader.uint64()
            if length > MAX_MEMBER:
                _fail("limit", "AGAR member exceeds the 256 MiB byte budget")
            pending.append((ordinal, name, length, relative_offset, field_position))
        directory_count = reader.uint32()
        if directory_count > MAX_DIRECTORIES:
            _fail("limit", "AGAR exceeds the directory-count budget")
        child_count = 0
        for _ in range(directory_count):
            self._check()
            reader.name(allow_empty=True)
            children = reader.uint32()
            child_count += children
            if child_count > MAX_CHILDREN:
                _fail("limit", "AGAR exceeds the directory-child budget")
            for _ in range(children):
                reader.name()
                if reader.take(1)[0] not in (0, 1):
                    _fail("variant", "AGAR directory child has an unknown kind flag")
        metadata = bytes(reader.raw)
        members = []
        for ordinal, name, length, relative, field_position in pending:
            offset = len(metadata) + relative
            if offset > size or length > size - offset:
                _fail("bounds", "AGAR member lies outside its archive")
            state = _Entry(offset, length, field_position)
            members.append(ArchiveMember(f"member-{ordinal:06d}", name, length, state))
        previous_end = len(metadata)
        for entry in sorted((m.state for m in members if m.size), key=lambda entry: entry.offset):
            self._check()
            if entry.offset < previous_end:
                _fail("overlap", "Overlapping or aliased AGAR payload spans are unsupported")
            previous_end = entry.offset + entry.size
        # ArchiveIndex enforces duplicate/case-colliding names, keys and the
        # aggregate size on every full parse, before any cache entry is stored.
        member_tuple = ArchiveIndex(self.codec_id, tuple(members)).members
        records = tuple((m.key, m.name, m.size, m.state.offset, m.state.size, m.state.field_position)
                        for m in member_tuple)
        return _Canonical(size, metadata, sha256(metadata).digest(), encoding,
                          directory_count, child_count, records, tuple(reader.guard_ends))

    def inspect(self, source, config):
        """Parse only bounded directory metadata; inner bytes remain opaque."""
        canonical = self._canonical(source, config)
        member_tuple = tuple(ArchiveMember(key, name, size, _Entry(offset, stored_size, field))
                             for key, name, size, offset, stored_size, field in canonical.records)
        state = _Snapshot(canonical.source_size, canonical.metadata, canonical.signature,
                          canonical.encoding, canonical.directory_count, canonical.child_count, member_tuple)
        return ArchiveIndex(self.codec_id, member_tuple, state)

    def metadata_summary(self, source, config):
        index = self.inspect(source, config)
        extensions = Counter(m.name.rsplit(".", 1)[-1].lower() if "." in m.name else "<none>" for m in index.members)
        return {"version": [1, 1], "extra_header_bytes": 0, "member_count": len(index.members),
                "member_bytes": sum(m.size for m in index.members), "directory_count": index.state.directory_count,
                "child_count": index.state.child_count, "metadata_bytes": len(index.state.metadata),
                "extension_counts": dict(sorted(extensions.items())), "payload_read": False,
                "inner_formats_decoded": 0, "offset_base": "complete metadata end"}

    def _checked(self, source, index, config):
        self.validate_config(config)
        if (type(index) is not ArchiveIndex or not _same(index.codec_id, self.codec_id)
                or type(index.api_version) is not int or index.api_version != 1
                or type(index.state) is not _Snapshot or index.members is not index.state.members
                or type(index.members) is not tuple):
            _fail("index", "AGAR requires its original inspected index")
        state = index.state
        if (type(state.source_size) is not int or type(state.encoding) is not str
                or type(state.metadata) is not bytes or not 24 <= len(state.metadata) <= MAX_INDEX
                or type(state.signature) is not bytes or state.signature != sha256(state.metadata).digest()
                or type(state.directory_count) is not int or type(state.child_count) is not int):
            _fail('index', 'AGAR recorded snapshot fields are invalid')
        if _length(source) != state.source_size or config["name_encoding"] != state.encoding:
            _fail("conflict", "AGAR source length or name encoding changed after inspection")
        try:
            canonical = self._canonical(source, config)
        except GameAssetError as error:
            if error.code == 'cancelled':
                raise
            raise GameAssetError('conflict', 'AGAR source metadata is no longer valid') from error
        if canonical.signature != state.signature:
            _fail("conflict", "AGAR directory changed after inspection")
        if (not all(_same(getattr(state, field), getattr(canonical, field))
                    for field in ('source_size', 'metadata', 'signature', 'encoding', 'directory_count', 'child_count'))
                or len(state.members) != len(canonical.records)):
            _fail('index', 'AGAR derived index differs from its canonical source metadata')
        # Compare all SDK-visible fields, including compare=False member.state.
        # No caller-supplied record or lookup map is a cache authority.
        for member, record in zip(state.members, canonical.records):
            self._check()
            if (type(member) is not ArchiveMember or type(member.state) is not _Entry
                    or not all(_same(actual, expected) for actual, expected in zip(
                        (member.key, member.name, member.size, member.state.offset,
                         member.state.size, member.state.field_position), record))):
                _fail('index', 'AGAR member fields differ from canonical source metadata')
        return state

    @staticmethod
    def _member(state, key):
        # Native offsets are selected from the fully checked tuple, without
        # trusting an API object's independently mutable derived lookup map.
        if type(key) is not str or len(key) != 13 or not key.startswith('member-') or not key[7:].isascii() or not key[7:].isdigit():
            _fail('unknown_member', 'AGAR member key is absent from the canonical directory')
        ordinal = int(key[7:])
        if ordinal >= len(state.members) or state.members[ordinal].key != key:
            _fail('unknown_member', 'AGAR member key is absent from the canonical directory')
        return state.members[ordinal]

    def read_member(self, source, index, member_key, output, config):
        state = self._checked(source, index, config)
        member = self._member(state, member_key)
        if source is output:
            _fail("stream", "AGAR member output must differ from its source")
        _write(output, b"")
        for block in self._blocks(source, member.state.offset, member.size):
            _write(output, block)
        self._checked(source, index, config)

    def rebuild(self, source, index, replacements, output, config):
        state = self._checked(source, index, config)
        if source is output or not isinstance(replacements, Mapping):
            _fail("stream", "AGAR rebuild needs separate output and replacement streams")
        changed = {}
        for key, replacement in replacements.items():
            member = self._member(state, key)
            if replacement is source or replacement is output:
                _fail("stream", "AGAR replacements must use separate streams")
            length = _length(replacement)
            if length > MAX_MEMBER:
                _fail("limit", "AGAR replacement exceeds the member budget")
            equal, position, digest = length == member.size, 0, sha256()
            for block in self._blocks(source, member.state.offset, member.size):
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
            for block in self._blocks(source, 0, state.source_size):
                _write(output, block)
            self._checked(source, index, config)
            return
        metadata = bytearray(state.metadata)
        position = state.source_size
        for member in index.members:
            if member.key in changed:
                length = changed[member.key][1]
                if position + length > MAX_ARCHIVE:
                    _fail("limit", "AGAR rebuilt archive exceeds the archive budget")
                struct.pack_into("<QQ", metadata, member.state.field_position, length, position - len(metadata))
                position += length
        _write(output, bytes(metadata))
        for block in self._blocks(source, len(metadata), state.source_size - len(metadata)):
            _write(output, block)
        for member in index.members:
            if member.key in changed:
                replacement, length, expected = changed[member.key]
                digest = sha256()
                for block in self._blocks(replacement, 0, length):
                    digest.update(block)
                    _write(output, block)
                if digest.digest() != expected or _length(replacement) != length:
                    _fail("conflict", "AGAR replacement changed while rebuilding")
        self._checked(source, index, config)
