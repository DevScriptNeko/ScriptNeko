# SPDX-License-Identifier: GPL-3.0-only
"""Plain Propeller MPK bodies with the fixed directory wire representation."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import os
from struct import Struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

CONFIG = {'variant': 'propeller-mpk-terminal-58-v1'}
ID = 'vn_propeller_plain:mpk'
HEADER = Struct('<II')
ENTRY = Struct('<32sII')
CHUNK = 256 * 1024
MAX_MEMBER = 256 * 1024**2
MAX_ARCHIVE = 2**32 - 1
MAX_COUNT = 20000
MASK = bytes(value ^ 0x58 for value in range(256))


def fail(code, text):
    raise GameAssetError(code, text)


def length(stream):
    position = stream.tell()
    stream.seek(0, 2)
    end = stream.tell()
    stream.seek(position)
    return end


def read(stream, position, size):
    stream.seek(position)
    data = stream.read(size)
    if type(data) is not bytes or len(data) != size:
        fail('truncated', 'MPK data ended before the declared extent')
    return data


def emit(stream, raw):
    if stream.write(raw) != len(raw):
        fail('stream', 'MPK destination rejected bytes')


def aliases(first, second):
    if first is second:
        return True
    try:
        return os.path.samestat(os.fstat(first.fileno()), os.fstat(second.fileno()))
    except (AttributeError, OSError, ValueError):
        return False


@dataclass(frozen=True)
class Member:
    record: int
    position: int


@dataclass(frozen=True)
class Layout:
    index: int
    directory: bytes


class PropellerMpk:
    api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True
    batch_read_api_version = 1

    def __init__(self, checkpoint=None):
        self.check = checkpoint or (lambda: None)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the exact Propeller terminal-directory MPK representation')

    def inspect(self, source, config):
        self.validate_config(config)
        end = length(source)
        if not 48 <= end <= MAX_ARCHIVE:
            fail('limit', 'MPK source exceeds its native byte bounds')
        index, count = HEADER.unpack(read(source, 0, HEADER.size))
        if not 1 <= count <= MAX_COUNT or index < HEADER.size or end - index != count * ENTRY.size:
            fail('layout', 'MPK requires an exact terminal directory')
        directory = read(source, index, count * ENTRY.size).translate(MASK)
        names, ranges, members = set(), [], []
        for n in range(count):
            self.check()
            record = n * ENTRY.size
            field, position, size = ENTRY.unpack_from(directory, record)
            name, terminator, padding = field.partition(b'\0')
            if name.startswith(b'\\'):
                name = name[1:]
            if (not terminator or any(padding) or not name or b'\\' in name or b'/' in name
                    or any(not 32 <= b < 127 for b in name)):
                fail('name', 'MPK requires flat printable native names and zero padding')
            if name.lower() in names or not 0 < size <= MAX_MEMBER or not HEADER.size <= position <= index - size:
                fail('layout', 'MPK member overlaps metadata or exceeds its bounds')
            names.add(name.lower())
            ranges.append((position, position + size))
            members.append(ArchiveMember(f'file-{n:05d}', name.decode('ascii'), size,
                                         state=Member(record, position)))
        ranges.sort()
        if any(last > first for (_, last), (first, _) in zip(ranges, ranges[1:])):
            fail('layout', 'MPK member extents overlap')
        return ArchiveIndex(ID, tuple(members), Layout(index, directory))

    def current(self, source, index, config):
        fresh = self.inspect(source, config)
        if (type(index) is not ArchiveIndex or fresh != index or fresh.state != index.state
                or any(a.state != b.state for a, b in zip(fresh.members, index.members, strict=True))):
            fail('snapshot', 'MPK native directory changed')
        return fresh

    def transfer(self, source, offset, size, output=None):
        digest = sha256()
        while size:
            self.check()
            block = read(source, offset, min(size, CHUNK))
            digest.update(block)
            if output is not None:
                emit(output, block)
            offset += len(block)
            size -= len(block)
        return digest.digest()

    def plain_payload(self, source, member):
        if member.name.lower().endswith('.msc') and (
                member.size < 2 or read(source, member.state.position, 2) != b'\0\0'):
            fail('protection', 'MPK selected script does not have a plain MSC header')

    def read_member(self, source, index, key, output, config):
        if aliases(source, output):
            fail('stream', 'MPK source and destination alias')
        member = self.current(source, index, config).member(key)
        self.plain_payload(source, member)
        expected = self.transfer(source, member.state.position, member.size)
        if self.transfer(source, member.state.position, member.size, output) != expected:
            fail('conflict', 'MPK member changed during extraction')
        self.current(source, index, config)

    def read_members(self, source, index, keys, open_output, config):
        if (type(keys) is not tuple or len(keys) > MAX_COUNT or any(type(k) is not str for k in keys)
                or len(set(keys)) != len(keys) or not callable(open_output)):
            fail('contract', 'MPK extraction requires bounded unique member keys')
        fresh = self.current(source, index, config)
        members = {m.key: m for m in fresh.members}
        for key in keys:
            member = members.get(key)
            if member is None:
                fail('key', 'MPK member key does not exist')
            self.plain_payload(source, member)
            expected = self.transfer(source, member.state.position, member.size)
            with open_output(key) as output:
                if aliases(source, output):
                    fail('stream', 'MPK source and destination alias')
                if self.transfer(source, member.state.position, member.size, output) != expected:
                    fail('conflict', 'MPK member changed during extraction')
        self.current(source, fresh, config)

    def rebuild(self, source, index, replacements, output, config):
        if not isinstance(replacements, Mapping) or aliases(source, output) or length(output):
            fail('stream', 'MPK rebuild requires independent streams and an empty output')
        fresh = self.current(source, index, config)
        layout = fresh.state
        directory = bytearray(layout.directory)
        additions = []
        position = layout.index
        for key, stream in replacements.items():
            member = fresh.member(key)
            self.plain_payload(source, member)
            if aliases(source, stream) or aliases(output, stream):
                fail('stream', 'MPK replacement aliases a native stream')
            size = length(stream)
            if not 0 < size <= MAX_MEMBER or position + size + len(directory) > MAX_ARCHIVE:
                fail('limit', 'MPK replacement exceeds its native bounds')
            if member.name.lower().endswith('.msc') and (size < 2 or read(stream, 0, 2) != b'\0\0'):
                fail('protection', 'MPK replacement must be a plain MSC script')
            digest = self.transfer(stream, 0, size)
            if size == member.size and digest == self.transfer(source, member.state.position, size):
                continue
            HEADER.pack_into(directory, member.state.record + 32, position, size)
            additions.append((stream, size, digest))
            position += size
        self.current(source, fresh, config)
        body = layout.index - HEADER.size
        witness = self.transfer(source, HEADER.size, body)
        emit(output, HEADER.pack(position, len(fresh.members)))
        if self.transfer(source, HEADER.size, body, output) != witness:
            fail('conflict', 'MPK source changed during rebuild')
        for stream, size, digest in additions:
            if self.transfer(stream, 0, size, output) != digest or length(stream) != size:
                fail('conflict', 'MPK replacement changed during rebuild')
        emit(output, bytes(directory).translate(MASK))
        self.current(source, fresh, config)
