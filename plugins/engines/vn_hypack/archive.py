# SPDX-License-Identifier: GPL-3.0-only
"""Strict HyPack 0x300 raw-member editing; compressed entries stay opaque."""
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
from .crc16 import update as crc16

CONFIG = {"variant": "hypack-300-raw-crc16-v1"}
CHUNK = 65536
MAX_BYTES = 0xffffffff
MAX_MEMBERS = 100000
MAX_METADATA = 8 * 1024**2
MAX_MEMBER = 256 * 1024**2
MAX_PREPARED = 256 * 1024**2
MAX_PROOFS = 8
MAX_PROOF_BYTES = 32 * 1024**2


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
        left_fd, right_fd = left.fileno(), right.fileno()
        if left_fd == right_fd:
            return True
        a, b = os.fstat(left_fd), os.fstat(right_fd)
        return bool(a.st_ino and b.st_ino and (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino))
    except (AttributeError, OSError, TypeError, ValueError):
        return False


@dataclass(frozen=True)
class _Extent:
    offset: int
    size: int
    crc: int


@dataclass(frozen=True)
class _Snapshot:
    size: int
    header: bytes
    directory: bytes
    footer: bytes
    entries: tuple
    source_sha256: bytes


class HyPackArchiveCodec:
    api_version = 1
    codec_id = "vn_hypack:hypack"
    version = "1.0.0"
    can_write = True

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
            fail("config", "Select the explicit HyPack0x300 raw CRC16 variant")
        items = tuple(config.items())
        if (len(items) != 1 or type(items[0][0]) is not str or type(items[0][1]) is not str
                or items[0] != ("variant", CONFIG["variant"])):
            fail("config", "Select the explicit HyPack0x300 raw CRC16 variant")
        return dict(CONFIG)

    def blocks(self, source, offset, count):
        while count:
            self.check()
            wanted = min(count, CHUNK)
            source.seek(offset)
            raw = source.read(wanted)
            if type(raw) is not bytes or not 0 < len(raw) <= wanted:
                fail("truncated", "HyPack source is truncated")
            offset += len(raw)
            count -= len(raw)
            yield raw

    def read(self, source, offset, count):
        return b"".join(self.blocks(source, offset, count))

    @staticmethod
    def _name(raw):
        fields = []
        for value in (raw[:21], raw[21:24]):
            body, separator, padding = value.partition(b"\0")
            if separator and any(padding):
                fail("name", "HyPack name padding must be zero")
            try:
                fields.append(body.decode("cp932", "strict"))
            except UnicodeError as error:
                raise GameAssetError("encoding", "HyPack names require plain CP932") from error
        base, extension = fields
        name = base + ("." + extension if extension else "")
        if not base or name in (".", "..") or any(ord(c) < 32 or c in '/\\:*?"<>|' for c in name):
            fail("name", "HyPack requires portable flat native names")
        ArchiveMember("name-check", name, 0)
        return name

    def metadata(self, source, expected=None):
        self.check()
        size = length(source)
        if not 66 <= size <= MAX_BYTES:
            fail("limit", "HyPack archive exceeds its native size bounds")
        header = self.read(source, 0, 16)
        if expected is not None and (size != expected[0] or header != expected[1]):
            fail("conflict", "HyPack source header or size changed")
        if header[:6] != b"HyPack" or struct.unpack_from("<H", header, 6)[0] != 0x300:
            fail("variant", "Only plaintext HyPack0x300 records are admitted")
        relative, count = struct.unpack_from("<Ii", header, 8)
        start = 16 + relative
        if not 1 <= count <= MAX_MEMBERS or count * 48 > MAX_METADATA:
            fail("limit", "HyPack directory exceeds its count/metadata budget")
        if relative % 16 or start < 16 or start + count * 48 + 2 != size:
            fail("bounds", "HyPack requires an aligned directory and exact CRC footer extent")
        directory = self.read(source, start, count * 48)
        footer = self.read(source, size - 2, 2)
        if expected is not None and (directory != expected[2] or footer != expected[3]):
            fail("conflict", "HyPack literal directory or footer changed")
        entries, names, ranges = [], set(), []
        for ordinal in range(count):
            self.check()
            record = directory[ordinal * 48:(ordinal + 1) * 48]
            name = self._name(record)
            folded = unicodedata.normalize("NFC", name).casefold()
            if folded in names:
                fail("duplicate", "HyPack names collide")
            names.add(folded)
            relative_offset, unpacked, stored, method, flag, crc = struct.unpack_from("<IIIBBH", record, 24)
            offset = 16 + relative_offset
            if method not in (0, 1, 2) or flag != 1:
                fail("variant", "Unknown/transform storage method or checksum flag is refused")
            if relative_offset % 16 or stored > MAX_MEMBER or unpacked > MAX_MEMBER or offset > start or stored > start - offset:
                fail("bounds", "HyPack member extent exceeds native bounds or byte budget")
            if method == 0 and unpacked != stored:
                fail("variant", "HyPack raw member sizes must agree")
            if stored:
                ranges.append((offset, offset + stored))
            entries.append((name, offset, stored, unpacked, method, crc, record, b""))
        previous = 16
        for begin, end in sorted(ranges):
            if begin < previous:
                fail("overlap", "HyPack member ranges overlap or alias")
            previous = end
        return size, header, directory, footer, tuple(entries)

    def integrity(self, source, metadata):
        size, header, directory, footer, entries = metadata
        whole, state = sha256(), 0xffff
        hashes = {}

        def span(offset, count, member_crc=None, member_hash=None):
            nonlocal state
            for raw in self.blocks(source, offset, count):
                state = crc16(raw, state)
                whole.update(raw)
                if member_hash is not None:
                    member_hash.update(raw)
                    member_crc = crc16(raw, member_crc)
            return member_crc

        position = 0
        for ordinal, entry in sorted(enumerate(entries), key=lambda item: (item[1][1], item[0])):
            _name, offset, stored, _unpacked, method, expected_crc, _record, _hash = entry
            if method != 0:
                continue
            if offset < position:
                # Zero-byte records can share a boundary, never consume bytes.
                if stored:
                    fail("overlap", "HyPack raw member overlaps prior bytes")
                offset = position
            span(position, offset - position)
            member_hash = sha256()
            actual_crc = span(offset, stored, 0xffff, member_hash)
            if actual_crc != expected_crc:
                fail("checksum", "HyPack raw member CRC16 differs from its directory")
            hashes[ordinal] = member_hash.digest()
            position = offset + stored
        span(position, size - 2 - position)
        current_footer = self.read(source, size - 2, 2)
        if current_footer != footer or state != int.from_bytes(footer, "little"):
            fail("checksum", "HyPack whole-archive CRC16 does not match")
        whole.update(current_footer)
        if self.metadata(source, metadata) != metadata:
            fail("conflict", "HyPack metadata changed during integrity validation")
        bound = tuple(entry[:-1] + (hashes.get(i, b""),) for i, entry in enumerate(entries))
        return size, header, directory, footer, bound, whole.digest()

    @staticmethod
    def _weight(native):
        return len(native[2]) + sum(len(e[0].encode("utf-8")) + 256 for e in native[4]) + 512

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

    @staticmethod
    def public(index):
        if (type(index) is not ArchiveIndex or type(index.codec_id) is not str or index.codec_id != HyPackArchiveCodec.codec_id
                or type(index.api_version) is not int or index.api_version != 1 or type(index.members) is not tuple
                or type(index.state) is not _Snapshot):
            fail("snapshot", "HyPack requires a validated native snapshot")
        state = index.state
        values = (state.size, state.header, state.directory, state.footer, state.entries, state.source_sha256)
        if (type(values[0]) is not int or any(type(v) is not bytes for v in values[1:4])
                or type(values[4]) is not tuple or type(values[5]) is not bytes or len(values[5]) != 32):
            fail("snapshot", "HyPack snapshot scalar types changed")
        for entry in values[4]:
            if (type(entry) is not tuple or len(entry) != 8 or type(entry[0]) is not str
                    or any(type(v) is not int for v in entry[1:6])
                    or type(entry[6]) is not bytes or type(entry[7]) is not bytes):
                fail("snapshot", "HyPack canonical entry types changed")
        members = []
        lookup = getattr(index, "_members_by_key", None)
        if type(lookup) is not MappingProxyType or len(lookup) != len(index.members):
            fail("snapshot", "HyPack member lookup changed")
        for member in index.members:
            if type(member) is not ArchiveMember or type(member.state) is not _Extent:
                fail("snapshot", "HyPack member type changed")
            m = (member.key, member.name, member.size, member.state.offset, member.state.size, member.state.crc)
            if any(type(v) is not str for v in m[:2]) or any(type(v) is not int for v in m[2:]) or lookup.get(m[0]) is not member:
                fail("snapshot", "HyPack member or derived lookup changed")
            members.append(m)
        return values, tuple(members)

    def inspect(self, source, config):
        self.config(config)
        native = self.integrity(source, self.metadata(source))
        members = tuple(ArchiveMember(f"member-{i:06d}", e[0], e[2], _Extent(e[1], e[2], e[5]))
                        for i, e in enumerate(native[4]) if e[4] == 0)
        public_entries = tuple(tuple(value for value in entry) for entry in native[4])
        index = ArchiveIndex(self.codec_id, members, _Snapshot(*native[:4], public_entries, native[5]))
        self.retain(index, native)
        return index

    def checked(self, source, index, captured):
        public, members = captured
        with self._lock:
            proof = self._proofs.get(id(index))
            native = proof[1] if proof is not None and proof[0]() is index else None
        if native is None:
            native = self.integrity(source, self.metadata(source))
        else:
            literal = self.metadata(source, native)
            if literal[:4] != native[:4] or tuple(e[:-1] for e in literal[4]) != tuple(e[:-1] for e in native[4]):
                fail("conflict", "HyPack source metadata changed")
        expected = tuple((f"member-{i:06d}", e[0], e[2], e[1], e[2], e[5]) for i, e in enumerate(native[4]) if e[4] == 0)
        if public != native or members != expected:
            fail("snapshot", "HyPack public/private snapshot differs from canonical source facts")
        self.retain(index, native)
        return native

    @staticmethod
    def ordinal(key, native):
        if type(key) is not str or len(key) != 13 or not key.startswith("member-") or not key[7:].isascii() or not key[7:].isdigit():
            fail("unknown_member", "HyPack member key is absent")
        ordinal = int(key[7:])
        if ordinal >= len(native[4]) or native[4][ordinal][4] != 0:
            fail("unknown_member", "Compressed/unknown HyPack members are not exposed")
        return ordinal

    @staticmethod
    def output(source, output):
        if aliases(source, output) or length(output) != 0 or output.tell() != 0:
            fail("stream", "HyPack output must be a separate empty stream")

    def member(self, source, entry):
        data = self.read(source, entry[1], entry[2])
        if crc16(data) != entry[5] or sha256(data).digest() != entry[7]:
            fail("conflict", "HyPack selected raw bytes changed")
        return data

    def emitter(self, output):
        position, state = 0, 0xffff

        def emit(raw, checksum=True):
            nonlocal position, state
            self.check()
            output.seek(position)
            if output.write(raw) != len(raw):
                fail("stream", "HyPack output rejected a complete block")
            position += len(raw)
            if checksum:
                state = crc16(raw, state)
            return state
        return emit

    def read_member(self, source, index, key, output, config):
        captured = self.public(index)
        self.config(config)
        native = self.checked(source, index, captured)
        entry = native[4][self.ordinal(key, native)]
        self.output(source, output)
        data = self.member(source, entry)
        emit = self.emitter(output)
        for start in range(0, len(data), CHUNK):
            emit(data[start:start + CHUNK])
        self.member(source, entry)
        self.metadata(source, native)

    def rebuild(self, source, index, replacements, output, config):
        captured = self.public(index)
        self.config(config)
        if not isinstance(replacements, Mapping):
            fail("contract", "HyPack replacements require a stream mapping")
        pairs = tuple(replacements.items())
        native = self.checked(source, index, captured)
        self.output(source, output)
        plans, seen, prepared = {}, set(), 0
        for key, stream in pairs:
            ordinal = self.ordinal(key, native)
            if ordinal in seen or aliases(source, stream) or aliases(output, stream):
                fail("stream", "HyPack replacements require unique independent streams")
            seen.add(ordinal)
            amount = length(stream)
            prepared += amount
            if amount > MAX_MEMBER or prepared > MAX_PREPARED:
                fail("limit", "HyPack prepared replacements exceed their byte budget")
            data = self.read(stream, 0, amount)
            entry = native[4][ordinal]
            if amount != entry[2] or sha256(data).digest() != entry[7]:
                plans[ordinal] = data
        fresh = self.integrity(source, self.metadata(source, native))
        if fresh != native:
            fail("conflict", "HyPack original source changed before rebuild")
        directory = bytearray(native[2])
        ending = native[0]
        additions = []
        for ordinal in sorted(plans):
            padding = (-ending) % 16
            data = plans[ordinal]
            additions.extend((bytes(padding), data))
            ending += padding
            if ending - 16 > MAX_BYTES or len(data) > MAX_BYTES:
                fail("limit", "HyPack append exceeds uint32 offsets")
            struct.pack_into("<III", directory, ordinal * 48 + 24, ending - 16, len(data), len(data))
            struct.pack_into("<H", directory, ordinal * 48 + 38, crc16(data))
            ending += len(data)
        padding = (-ending) % 16 if plans else 0
        ending += padding
        if plans and ending + len(directory) + 2 > MAX_BYTES:
            fail("limit", "HyPack final archive exceeds native bounds")
        header = bytearray(native[1])
        if plans:
            struct.pack_into("<I", header, 8, ending - 16)
        emit = self.emitter(output)
        original_hash = sha256()
        original_header = self.read(source, 0, 16)
        original_hash.update(original_header)
        emit(bytes(header) if plans else original_header, checksum=bool(plans))
        for block in self.blocks(source, 16, native[0] - 16):
            original_hash.update(block)
            emit(block, checksum=bool(plans))
        if original_hash.digest() != native[5]:
            fail("conflict", "HyPack original source changed while copying")
        if plans:
            for block in additions:
                for start in range(0, len(block), CHUNK):
                    emit(block[start:start + CHUNK])
            emit(bytes(padding))
            state = 0xffff
            for start in range(0, len(directory), CHUNK):
                state = emit(bytes(directory[start:start + CHUNK]))
            emit(struct.pack("<H", state), checksum=False)
        if self.integrity(source, self.metadata(source, native)) != native:
            fail("conflict", "HyPack original source changed during rebuild")
