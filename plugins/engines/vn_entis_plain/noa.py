# SPDX-License-Identifier: GPL-3.0-only
"""Bounded flat NOA filedata archive with ordinary raw native rebuilds."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import os
from struct import Struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .nemesis import LIMIT as MAX_PACKED, decompress

CONFIG = {'variant': 'entis-noa-v20400-flat-ascii-v1'}
HEADER = Struct('<8sII40sQ')
SECTION = Struct('<8sQ')
ENTRY = Struct('<QIIQQI')
U32 = Struct('<I')
U64 = Struct('<Q')
MAX_SOURCE = 16 * 1024**3
MAX_MEMBER = 128 * 1024**2
MAX_DIRECTORY = 8 * 1024**2
MAX_MEMBERS = 32768
CHUNK = 256 * 1024
ERISA = 0x80000010
FILE = 0x01000000


def fail(code, message):
    raise GameAssetError(code, message)


def length(stream):
    current = stream.tell()
    stream.seek(0, 2)
    result = stream.tell()
    stream.seek(current)
    return result


def read(stream, offset, count):
    stream.seek(offset)
    raw = stream.read(count)
    if type(raw) is not bytes or len(raw) != count:
        fail('truncated', 'NOA source ended before its declared extent')
    return raw


def emit(stream, raw):
    if stream.write(raw) != len(raw):
        fail('stream', 'NOA destination rejected bytes')


def aliases(first, second):
    if first is second:
        return True
    try:
        return os.path.samestat(os.fstat(first.fileno()), os.fstat(second.fileno()))
    except (AttributeError, OSError, ValueError):
        return False


@dataclass(frozen=True)
class Entry:
    record: int
    position: int
    stored: int
    compression: int


@dataclass(frozen=True)
class Snapshot:
    length: int
    prefix: bytes


class NoaArchive:
    api_version = 1
    codec_id = 'vn_entis_plain:noa'
    version = '1.0.0'
    can_write = True
    batch_read_api_version = 1

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(value):
        if not isinstance(value, Mapping) or dict(value) != CONFIG:
            fail('config', 'Select the explicit plain flat NOA representation')

    def inspect(self, source, config):
        self.validate_config(config)
        end = length(source)
        if not 84 <= end <= MAX_SOURCE:
            fail('limit', 'NOA source exceeds its native byte bounds')
        header = read(source, 0, HEADER.size)
        signature, version, reserved, name, declared = HEADER.unpack(header)
        if (signature != b'Entis\x1a\0\0' or version != 0x02000400 or reserved
                or name.rstrip(b'\0') != b'ERISA-Archive file' or declared != end - HEADER.size):
            fail('variant', 'NOA requires the exact Entis ERISA Archive header')
        root = read(source, HEADER.size, SECTION.size)
        label, index_size = SECTION.unpack(root)
        body = HEADER.size + SECTION.size + index_size
        if label != b'DirEntry' or not 4 <= index_size <= MAX_DIRECTORY or body > end:
            fail('layout', 'NOA directory exceeds its native bounds')
        prefix = header + root + read(source, HEADER.size + SECTION.size, index_size)
        pos = HEADER.size + SECTION.size
        count = U32.unpack_from(prefix, pos)[0]
        pos += U32.size
        if not 1 <= count <= MAX_MEMBERS:
            fail('limit', 'NOA directory exceeds its member bound')
        names, ranges, members = set(), [], []
        for i in range(count):
            self.check()
            record = pos
            if pos + ENTRY.size + 4 > body:
                fail('truncated', 'NOA member metadata is incomplete')
            size, attrs, compression, relative, _, extra = ENTRY.unpack_from(prefix, pos)
            if attrs != FILE or compression not in (0, ERISA):
                fail('variant', 'NOA member needs an unsupported storage or protection variant')
            pos += ENTRY.size + extra
            if pos + 4 > body:
                fail('layout', 'NOA metadata extra exceeds the directory')
            name_len = U32.unpack_from(prefix, pos)[0]
            pos += U32.size
            position = HEADER.size + relative
            if (not 2 <= name_len <= 256 or pos + name_len > body or not body <= position <= end - SECTION.size
                    or not 0 < size <= MAX_MEMBER):
                fail('layout', 'NOA member or name exceeds its native bounds')
            native_name = prefix[pos:pos + name_len]
            pos += name_len
            try:
                name = native_name[:-1].decode('ascii')
            except UnicodeError as error:
                raise GameAssetError('name', 'NOA requires printable ASCII filenames') from error
            if (native_name[-1] != 0 or not name.isprintable() or '/' in name or '\\' in name
                    or name.casefold() in names):
                fail('name', 'NOA requires unique flat portable filenames')
            names.add(name.casefold())
            wire_type, stored = SECTION.unpack(read(source, position, SECTION.size))
            if (wire_type != b'filedata' or not 0 < stored <= min(MAX_MEMBER, end - position - SECTION.size)
                    or (compression == 0 and stored != size)
                    or (compression == ERISA and (not 8 <= stored <= MAX_PACKED or size > MAX_PACKED))):
                fail('layout', 'NOA filedata extent disagrees with its directory')
            ranges.append((position, position + SECTION.size + stored))
            state = Entry(record, position, stored, compression)
            members.append(ArchiveMember(f'member-{i:06d}', name, size, state=state))
        ranges.sort()
        if pos != body or any(a > b for (_, a), (b, _) in zip(ranges, ranges[1:])):
            fail('layout', 'NOA directory or filedata overlap is invalid')
        return ArchiveIndex(self.codec_id, tuple(members), Snapshot(end, prefix))

    def checked(self, source, index, config):
        fresh = self.inspect(source, config)
        if (type(index) is not ArchiveIndex or fresh != index or type(index.state) is not Snapshot
                or fresh.state != index.state
                or any(a.state != b.state for a, b in zip(fresh.members, index.members, strict=True))):
            fail('snapshot', 'NOA native directory or filedata changed')
        return fresh

    def transfer(self, source, position, count, output=None):
        digest = sha256()
        while count:
            self.check()
            raw = read(source, position, min(count, CHUNK))
            digest.update(raw)
            if output is not None:
                emit(output, raw)
            position += len(raw)
            count -= len(raw)
        return digest.digest()

    def extract(self, source, member, output):
        state = member.state
        pos = state.position + SECTION.size
        if state.compression == ERISA:
            raw = read(source, pos, state.stored - 4)
            emit(output, decompress(raw, member.size, self.cancellation))
        else:
            self.transfer(source, pos, state.stored, output)

    def read_member(self, source, index, key, output, config):
        if aliases(source, output):
            fail('stream', 'NOA source and destination alias')
        member = self.checked(source, index, config).member(key)
        self.extract(source, member, output)

    def read_members(self, source, index, keys, open_output, config):
        if (type(keys) is not tuple or len(keys) > MAX_MEMBERS or any(type(key) is not str for key in keys)
                or len(set(keys)) != len(keys) or not callable(open_output)):
            fail('contract', 'NOA extraction requires a bounded unique member batch')
        fresh = self.checked(source, index, config)
        members = [fresh.member(key) for key in keys]
        witnesses = [self.transfer(source, m.state.position, SECTION.size + m.state.stored) for m in members]
        for member, digest in zip(members, witnesses, strict=True):
            with open_output(member.key) as output:
                if aliases(source, output):
                    fail('stream', 'NOA source and destination alias')
                self.extract(source, member, output)
                if self.transfer(source, member.state.position, SECTION.size + member.state.stored) != digest:
                    fail('conflict', 'NOA source changed during extraction')
        self.checked(source, fresh, config)

    def rebuild(self, source, index, replacements, output, config):
        if not isinstance(replacements, Mapping) or aliases(source, output) or length(output):
            fail('stream', 'NOA rebuild requires independent streams and an empty output')
        fresh = self.checked(source, index, config)
        snapshot = fresh.state
        prefix, position, additions = bytearray(snapshot.prefix), snapshot.length, []
        for key, replacement in replacements.items():
            member = fresh.member(key)
            state = member.state
            if aliases(source, replacement) or aliases(output, replacement):
                fail('stream', 'NOA replacement aliases a native stream')
            size = length(replacement)
            if not 0 < size <= MAX_MEMBER or position + SECTION.size + size > MAX_SOURCE:
                fail('limit', 'NOA replacement exceeds its native bounds')
            candidate = self.transfer(replacement, 0, size)
            if size == member.size:
                if state.compression == ERISA:
                    native = read(source, state.position + SECTION.size, state.stored - 4)
                    original = sha256(decompress(native, size, self.cancellation)).digest()
                else:
                    original = self.transfer(source, state.position + SECTION.size, size)
                if original == candidate:
                    continue
            U64.pack_into(prefix, state.record, size)
            U32.pack_into(prefix, state.record + 12, 0)
            U64.pack_into(prefix, state.record + 16, position - HEADER.size)
            additions.append((replacement, size, candidate))
            position += SECTION.size + size
        U64.pack_into(prefix, HEADER.size - U64.size, position - HEADER.size)
        self.checked(source, fresh, config)
        count = snapshot.length - len(prefix)
        expected = self.transfer(source, len(prefix), count)
        emit(output, bytes(prefix))
        if self.transfer(source, len(prefix), count, output) != expected:
            fail('conflict', 'NOA original filedata changed during output')
        for replacement, size, candidate in additions:
            emit(output, SECTION.pack(b'filedata', size))
            if self.transfer(replacement, 0, size, output) != candidate or length(replacement) != size:
                fail('conflict', 'NOA replacement changed during output')
        self.checked(source, fresh, config)

