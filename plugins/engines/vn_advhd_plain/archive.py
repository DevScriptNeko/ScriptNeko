# SPDX-License-Identifier: GPL-3.0-only
"""Independent raw WillV2 transport. Scripts and proprietary images stay opaque."""
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import os
import struct
from threading import RLock
from types import MappingProxyType
import unicodedata
import weakref

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

VARIANT = "will-v2-raw-utf16le-v1"
CONFIG = MappingProxyType({"variant": VARIANT})
CHUNK = 65536
MAX_BYTES = 0xffffffff
MAX_MEMBERS = 100000
MAX_METADATA = 4 * 1024**2
MAX_NAME_UNITS = 1024
MAX_MEMBER = 256 * 1024**2
MAX_PREPARED = 256 * 1024**2
MAX_PROOFS = 8
MAX_PROOF_BYTES = 32 * 1024**2
IMAGE_SUFFIXES = frozenset(("png", "jpg", "jpeg", "bmp", "mos", "msk"))


def fail(code, message):
    raise GameAssetError(code, message)


def length(stream):
    previous = stream.tell()
    stream.seek(0, 2)
    size = stream.tell()
    stream.seek(previous)
    if type(size) is not int or size < 0:
        fail("stream", "Expected a seekable binary stream")
    return size


def aliases(left, right):
    if left is right:
        return True
    try:
        a_fd, b_fd = left.fileno(), right.fileno()
        if a_fd == b_fd:
            return True
        a, b = os.fstat(a_fd), os.fstat(b_fd)
        return bool(a.st_ino and b.st_ino and (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino))
    except (AttributeError, OSError, TypeError, ValueError):
        return False


@dataclass(frozen=True)
class _Extent:
    offset: int
    size: int


@dataclass(frozen=True)
class _Snapshot:
    size: int
    header: bytes
    directory: bytes
    entries: tuple
    source_sha256: bytes


class WillV2ArchiveCodec:
    api_version = 1
    codec_id = "vn_advhd_plain:will-v2"
    version = "1.0.0"
    can_write = True
    exposed_suffixes = IMAGE_SUFFIXES

    def __init__(self, cancellation=None):
        self.cancellation = cancellation
        self._proofs = OrderedDict()
        self._proof_bytes = 0
        self._lock = RLock()

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def config(config):
        if not isinstance(config, Mapping):
            fail("config", "Select the explicit raw WillV2 variant")
        items = tuple(config.items())
        if (len(items) != 1 or type(items[0]) is not tuple or len(items[0]) != 2
                or any(type(v) is not str for v in items[0]) or items[0] != ("variant", VARIANT)):
            fail("config", "Select the explicit raw WillV2 variant")

    validate_config = config

    def blocks(self, source, offset, count):
        while count:
            self.check()
            wanted = min(count, CHUNK)
            # Cancellation and output callbacks may move any caller cursor.
            source.seek(offset)
            raw = source.read(wanted)
            if type(raw) is not bytes or not 0 < len(raw) <= wanted:
                fail("truncated", "WillV2 source is truncated")
            offset += len(raw)
            count -= len(raw)
            yield raw

    def read(self, source, offset, count):
        return b"".join(self.blocks(source, offset, count))

    def parse(self, size, header, directory):
        if not 18 <= size <= MAX_BYTES or len(header) != 8:
            fail("limit", "WillV2 exceeds the admitted native byte budget")
        count, table_size = struct.unpack("<iI", header)
        if not 1 <= count <= MAX_MEMBERS or not count * 12 <= table_size <= MAX_METADATA:
            fail("limit", "WillV2 directory exceeds its count or metadata budget")
        base = 8 + table_size
        if base > size or len(directory) != table_size:
            fail("bounds", "WillV2 directory extent is invalid")
        entries, names, ranges = [], set(), []
        position = 0
        for _ordinal in range(count):
            self.check()
            start = position
            if position + 10 > table_size:
                fail("truncated", "WillV2 record is incomplete")
            stored, relative = struct.unpack_from("<II", directory, position)
            position += 8
            name_start = position
            while position + 2 <= table_size and directory[position:position + 2] != b"\0\0":
                position += 2
                if position - name_start > MAX_NAME_UNITS * 2:
                    fail("limit", "WillV2 name exceeds the UTF-16 budget")
            if position + 2 > table_size or position == name_start:
                fail("name", "WillV2 requires a terminated nonempty UTF-16LE name")
            try:
                name = directory[name_start:position].decode("utf-16-le", "strict")
            except UnicodeError as error:
                raise GameAssetError("encoding", "WillV2 names require valid plain UTF-16LE") from error
            position += 2
            if "/" in name or "\\" in name:
                fail("name", "WillV2 admits only portable flat names")
            ArchiveMember("name-check", name, 0)
            folded = unicodedata.normalize("NFC", name).casefold()
            if folded in names:
                fail("duplicate", "WillV2 names collide")
            names.add(folded)
            offset = base + relative
            if stored == 0 or offset > size or stored > size - offset:
                fail("bounds", "WillV2 member extent is empty or outside the archive")
            exposed = name.rpartition(".")[2].lower() in self.exposed_suffixes
            if exposed and stored > MAX_MEMBER:
                fail("limit", "WillV2 image candidate exceeds the public member budget")
            ranges.append((offset, offset + stored))
            entries.append((name, offset, stored, start, directory[start:position], exposed, b""))
        if position != table_size:
            fail("variant", "WillV2 records must consume the exact declared directory")
        previous = base
        for begin, end in sorted(ranges):
            if begin < previous:
                fail("overlap", "WillV2 member extents overlap or alias")
            previous = end
        return size, header, directory, tuple(entries)

    def metadata(self, source, expected=None):
        self.check()
        size = length(source)
        if not 18 <= size <= MAX_BYTES:
            fail("limit", "WillV2 exceeds the admitted native byte budget")
        header = self.read(source, 0, 8)
        count, table_size = struct.unpack("<iI", header)
        if not 1 <= count <= MAX_MEMBERS or not count * 12 <= table_size <= MAX_METADATA or table_size > size - 8:
            fail("limit", "WillV2 directory exceeds native bounds")
        if expected is not None and (size != expected[0] or header != expected[1]):
            fail("conflict", "WillV2 source size or header changed")
        directory = self.read(source, 8, table_size)
        if expected is not None and directory != expected[2]:
            fail("conflict", "WillV2 literal directory changed")
        return self.parse(size, header, directory)

    def integrity(self, source, metadata):
        size, header, directory, entries = metadata
        whole, hashes, position = sha256(), {}, 0
        for ordinal, entry in sorted(enumerate(entries), key=lambda item: item[1][1]):
            if not entry[5]:
                continue
            for block in self.blocks(source, position, entry[1] - position):
                whole.update(block)
            member_hash = sha256()
            for block in self.blocks(source, entry[1], entry[2]):
                whole.update(block)
                member_hash.update(block)
            hashes[ordinal] = member_hash.digest()
            position = entry[1] + entry[2]
        for block in self.blocks(source, position, size - position):
            whole.update(block)
        if self.metadata(source, metadata) != metadata:
            fail("conflict", "WillV2 metadata changed during integrity validation")
        bound = tuple(entry[:-1] + (hashes.get(i, b""),) for i, entry in enumerate(entries))
        return size, header, directory, bound, whole.digest()

    @staticmethod
    def _weight(native):
        return 2 * len(native[2]) + sum(len(e[0].encode("utf-8")) + 256 for e in native[3]) + 512

    def retain(self, index, native):
        weight = self._weight(native)
        if weight > MAX_PROOF_BYTES:
            return
        with self._lock:
            old = self._proofs.pop(id(index), None)
            if old is not None:
                self._proof_bytes -= old[2]
            while self._proofs and (len(self._proofs) >= MAX_PROOFS or self._proof_bytes + weight > MAX_PROOF_BYTES):
                _key, removed = self._proofs.popitem(last=False)
                self._proof_bytes -= removed[2]
            self._proofs[id(index)] = (weakref.ref(index), native, weight)
            self._proof_bytes += weight

    def public(self, index):
        if (type(index) is not ArchiveIndex or type(index.codec_id) is not str or index.codec_id != self.codec_id
                or type(index.api_version) is not int or index.api_version != 1 or type(index.members) is not tuple
                or type(index.state) is not _Snapshot):
            fail("snapshot", "WillV2 requires a validated native snapshot")
        state = index.state
        values = (state.size, state.header, state.directory, state.entries, state.source_sha256)
        if (type(values[0]) is not int or any(type(v) is not bytes for v in values[1:3])
                or type(values[3]) is not tuple or type(values[4]) is not bytes or len(values[4]) != 32):
            fail("snapshot", "WillV2 snapshot scalar types changed")
        for entry in values[3]:
            if (type(entry) is not tuple or len(entry) != 7 or type(entry[0]) is not str
                    or any(type(v) is not int for v in entry[1:4]) or type(entry[4]) is not bytes
                    or type(entry[5]) is not bool or type(entry[6]) is not bytes):
                fail("snapshot", "WillV2 canonical entry types changed")
        lookup = getattr(index, "_members_by_key", None)
        if type(lookup) is not MappingProxyType or len(lookup) != len(index.members):
            fail("snapshot", "WillV2 derived lookup changed")
        members = []
        for member in index.members:
            if type(member) is not ArchiveMember or type(member.state) is not _Extent:
                fail("snapshot", "WillV2 public member type changed")
            value = (member.key, member.name, member.size, member.state.offset, member.state.size)
            if any(type(v) is not str for v in value[:2]) or any(type(v) is not int for v in value[2:]) or lookup.get(value[0]) is not member:
                fail("snapshot", "WillV2 member or derived lookup changed")
            members.append(value)
        return values, tuple(members)

    def inspect(self, source, config):
        self.config(config)
        native = self.integrity(source, self.metadata(source))
        members = tuple(ArchiveMember(f"member-{i:06d}", e[0], e[2], _Extent(e[1], e[2]))
                        for i, e in enumerate(native[3]) if e[5])
        entries = tuple(tuple(value for value in entry) for entry in native[3])
        index = ArchiveIndex(self.codec_id, members, _Snapshot(*native[:3], entries, native[4]))
        self.retain(index, native)
        return index

    def checked(self, source, index, captured):
        with self._lock:
            proof = self._proofs.get(id(index))
            native = proof[1] if proof is not None and proof[0]() is index else None
        if native is None:
            native = self.integrity(source, self.metadata(source))
        else:
            literal = self.metadata(source, native)
            if literal[:3] != native[:3] or tuple(e[:-1] for e in literal[3]) != tuple(e[:-1] for e in native[3]):
                fail("conflict", "WillV2 source metadata changed")
        expected = tuple((f"member-{i:06d}", e[0], e[2], e[1], e[2]) for i, e in enumerate(native[3]) if e[5])
        if captured != (native, expected):
            fail("snapshot", "WillV2 public snapshot differs from canonical native facts")
        self.retain(index, native)
        return native

    @staticmethod
    def ordinal(key, native):
        if type(key) is not str or len(key) != 13 or not key.startswith("member-") or not key[7:].isascii() or not key[7:].isdigit():
            fail("unknown_member", "WillV2 member key is absent")
        ordinal = int(key[7:])
        if ordinal >= len(native[3]) or not native[3][ordinal][5]:
            fail("unknown_member", "WillV2 opaque members are not exposed")
        return ordinal

    @staticmethod
    def output(source, output):
        if aliases(source, output) or length(output) != 0 or output.tell() != 0:
            fail("stream", "WillV2 output must be a separate empty stream")

    def member(self, source, entry):
        raw = self.read(source, entry[1], entry[2])
        if sha256(raw).digest() != entry[6]:
            fail("conflict", "WillV2 selected stored bytes changed")
        return raw

    def emitter(self, output):
        position = 0

        def emit(raw):
            nonlocal position
            self.check()
            output.seek(position)
            if output.write(raw) != len(raw):
                fail("stream", "WillV2 output rejected a complete block")
            position += len(raw)
        return emit

    def read_member(self, source, index, key, output, config):
        captured = self.public(index)
        self.config(config)
        native = self.checked(source, index, captured)
        entry = native[3][self.ordinal(key, native)]
        self.output(source, output)
        raw = self.member(source, entry)
        emit = self.emitter(output)
        for start in range(0, len(raw), CHUNK):
            emit(raw[start:start + CHUNK])
        self.member(source, entry)
        self.metadata(source, native)

    def rebuild(self, source, index, replacements, output, config):
        captured = self.public(index)
        self.config(config)
        if not isinstance(replacements, Mapping):
            fail("contract", "WillV2 replacements require a stream mapping")
        pairs = []
        for pair in replacements.items():
            if len(pairs) >= MAX_MEMBERS or type(pair) is not tuple or len(pair) != 2:
                fail("limit", "WillV2 replacement mapping exceeds its bounds")
            pairs.append(pair)
        native = self.checked(source, index, captured)
        self.output(source, output)
        plans, seen, prepared = {}, set(), 0
        for key, stream in pairs:
            ordinal = self.ordinal(key, native)
            if ordinal in seen or aliases(source, stream) or aliases(output, stream):
                fail("stream", "WillV2 replacements require unique independent streams")
            seen.add(ordinal)
            amount = length(stream)
            prepared += amount
            if not 1 <= amount <= MAX_MEMBER or prepared > MAX_PREPARED:
                fail("limit", "WillV2 replacements exceed the prepared byte budget")
            raw = self.read(stream, 0, amount)
            entry = native[3][ordinal]
            if amount != entry[2] or sha256(raw).digest() != entry[6]:
                plans[ordinal] = raw
        if self.integrity(source, self.metadata(source, native)) != native:
            fail("conflict", "WillV2 complete source changed before rebuild")
        directory, ending, base = bytearray(native[2]), native[0], 8 + len(native[2])
        for ordinal in sorted(plans):
            raw = plans[ordinal]
            if ending + len(raw) > MAX_BYTES:
                fail("limit", "WillV2 output exceeds native uint32 byte bounds")
            struct.pack_into("<II", directory, native[3][ordinal][3], len(raw), ending - base)
            ending += len(raw)
        # Independently parse the complete planned table before any caller write.
        projected = self.parse(ending, native[1], bytes(directory))
        for ordinal, entry in enumerate(projected[3]):
            old = native[3][ordinal]
            if entry[0] != old[0] or entry[3] != old[3] or entry[5] != old[5]:
                fail("conflict", "WillV2 projection changed native names/order/storage")
            if ordinal not in plans and entry[:-1] != old[:-1]:
                fail("conflict", "WillV2 projection changed an opaque or unselected record")
        emit, original_hash = self.emitter(output), sha256()
        for block in self.blocks(source, 0, base):
            original_hash.update(block)
        emit(native[1])
        for start in range(0, len(directory), CHUNK):
            emit(bytes(directory[start:start + CHUNK]))
        for block in self.blocks(source, base, native[0] - base):
            original_hash.update(block)
            emit(block)
        if original_hash.digest() != native[4]:
            fail("conflict", "WillV2 complete source changed while copying")
        for ordinal in sorted(plans):
            raw = plans[ordinal]
            for start in range(0, len(raw), CHUNK):
                emit(raw[start:start + CHUNK])
        if self.integrity(source, self.metadata(source, native)) != native:
            fail("conflict", "WillV2 complete source changed during rebuild")


PNAP_VARIANT = "will-v2-pnap-utf16le-v1"


class WillV2PnapArchiveCodec(WillV2ArchiveCodec):
    """Separate explicit admission for PNA; other opaque members stay opaque."""
    codec_id = "vn_advhd_plain:will-v2-pnap"
    exposed_suffixes = IMAGE_SUFFIXES | {"pna"}

    @staticmethod
    def config(config):
        if not isinstance(config, Mapping):
            fail("config", "Select the explicit WillV2 PNAP variant")
        pairs = []
        for pair in config.items():
            if len(pairs) >= 1 or type(pair) is not tuple or len(pair) != 2:
                fail("config", "Select the explicit WillV2 PNAP variant")
            pairs.append(pair)
        if (len(pairs) != 1 or any(type(value) is not str for value in pairs[0])
                or pairs[0] != ("variant", PNAP_VARIANT)):
            fail("config", "Select the explicit WillV2 PNAP variant")

    validate_config = config
