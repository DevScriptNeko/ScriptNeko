# SPDX-License-Identifier: GPL-3.0-only
"""Bounded IGA0 wire transport with deterministic member byte representation."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import os

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

CONFIG = {'variant': 'iga0-v2-ascii-positional-v1'}
MAX_SOURCE = 0xFFFFFFFF
MAX_MEMBER = 128 * 1024**2
MAX_INDEX = 4 * 1024**2
MAX_MEMBERS = 32768
CHUNK = 256 * 1024
HEADER_SIZE = 16
MASK = bytes((i + 2) & 255 for i in range(256))
REVERSED = bytes(i ^ 255 for i in MASK)


def fail(code, message):
    raise GameAssetError(code, message)


def length(stream):
    old = stream.tell()
    stream.seek(0, 2)
    end = stream.tell()
    stream.seek(old)
    return end


def exact(stream, count):
    raw = stream.read(count)
    if type(raw) is not bytes or len(raw) != count:
        fail('truncated', 'IGA source ended before its declared extent')
    return raw


def emit(stream, raw):
    if stream.write(raw) != len(raw):
        fail('stream', 'IGA destination rejected bytes')


def aliases(first, second):
    if first is second:
        return True
    try:
        return os.path.samestat(os.fstat(first.fileno()), os.fstat(second.fileno()))
    except (AttributeError, OSError, ValueError):
        return False


def integer(next_byte):
    value = 0
    for index in range(5):
        byte = next_byte()
        if index == 0 and byte == 0:
            fail('layout', 'IGA packed integer is not canonical')
        value = value << 7 | byte >> 1
        if byte & 1:
            if value > MAX_SOURCE:
                fail('limit', 'IGA packed integer exceeds uint32')
            return value
    fail('layout', 'IGA packed integer exceeds five bytes')


def packed(value):
    wire = bytearray(((value & 127) * 2 + 1,))
    value >>= 7
    while value:
        wire.append((value & 127) * 2)
        value >>= 7
    return bytes(reversed(wire))


def encoded_block(raw, mask, offset):
    if not raw:
        return raw
    start = offset & 255
    wire = (mask * ((len(raw) + start + 255) // 256))[start:start + len(raw)]
    return (int.from_bytes(raw, 'little') ^ int.from_bytes(wire, 'little')).to_bytes(len(raw), 'little')


@dataclass(frozen=True)
class Entry:
    relative: int
    name_offset: int
    mask: bytes


@dataclass(frozen=True)
class Snapshot:
    length: int
    header: bytes
    directory: bytes
    names: bytes
    body: int


class IgaArchive:
    api_version = 1
    codec_id = 'vn_innocent_grey:iga'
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
            fail('config', 'Select the explicit plain IGA0 v2 representation')

    def inspect(self, source, config):
        self.validate_config(config)
        end = length(source)
        source.seek(0)
        if not HEADER_SIZE + 2 < end <= MAX_SOURCE:
            fail('limit', 'IGA source exceeds its native bounds')
        header = exact(source, HEADER_SIZE)
        if header[:4] != b'IGA0' or header[8:] != b'\x02\0\0\0\x02\0\0\0':
            fail('variant', 'IGA requires the witnessed version-2 header')
        read_byte = lambda: exact(source, 1)[0]
        index_size = integer(read_byte)
        if not 3 <= index_size <= MAX_INDEX:
            fail('limit', 'IGA directory exceeds its bound')
        directory = exact(source, index_size)
        names_size = integer(read_byte)
        if not 1 <= names_size <= MAX_INDEX:
            fail('limit', 'IGA names exceed their bound')
        names = exact(source, names_size)
        body = source.tell()

        def consume(values):
            byte = next(values, None)
            if byte is None:
                fail('layout', 'IGA directory record is truncated')
            return byte

        rows, chars = [], iter(directory)
        offset = 0
        while offset < index_size:
            self.check()
            if len(rows) >= MAX_MEMBERS:
                fail('limit', 'IGA directory exceeds its member bound')
            row = tuple(integer(lambda: consume(chars)) for _ in range(3))
            offset += sum(len(packed(field)) for field in row)
            rows.append(row)
        if offset != index_size or rows[0][0] != 0:
            fail('layout', 'IGA directory length or first name position is invalid')

        members, unique, ranges = [], set(), []
        for ordinal, (name_offset, relative, size) in enumerate(rows):
            self.check()
            name_end = rows[ordinal + 1][0] if ordinal + 1 < len(rows) else names_size
            if (not 0 <= name_offset < name_end <= names_size or name_end - name_offset > 255
                    or not 0 < size <= MAX_MEMBER or body + relative + size > end):
                fail('layout', 'IGA name or member extent exceeds its bound')
            encoded = names[name_offset:name_end]
            if any(not b & 1 or not 0x20 <= b >> 1 <= 0x7e for b in encoded):
                fail('name', 'IGA requires literal printable ASCII filenames')
            name = bytes(b >> 1 for b in encoded).decode('ascii')
            if '/' in name or '\\' in name or name.casefold() in unique:
                fail('name', 'IGA requires unique flat portable filenames')
            unique.add(name.casefold())
            mask = REVERSED if name.lower().endswith('.s') else MASK
            members.append(ArchiveMember(f'member-{ordinal:06d}', name, size, state=Entry(relative, name_offset, mask)))
            ranges.append((relative, relative + size))
        ranges.sort()
        if any(end > start for (_, end), (start, _) in zip(ranges, ranges[1:])):
            fail('layout', 'IGA contains overlapping native members')
        return ArchiveIndex(self.codec_id, tuple(members), Snapshot(end, header, directory, names, body))

    def checked(self, source, index, config):
        fresh = self.inspect(source, config)
        if (type(index) is not ArchiveIndex or fresh != index or type(index.state) is not Snapshot
                or fresh.state != index.state
                or any(a.state != b.state for a, b in zip(fresh.members, index.members, strict=True))):
            fail('snapshot', 'IGA native directory changed')
        return fresh

    def transfer(self, stream, start, count, output=None, mask=None):
        stream.seek(start)
        digest = sha256()
        offset = 0
        while offset < count:
            self.check()
            raw = exact(stream, min(count - offset, CHUNK))
            if mask is not None:
                raw = encoded_block(raw, mask, offset)
            digest.update(raw)
            if output is not None:
                emit(output, raw)
            offset += len(raw)
        return digest.digest()

    def read_member(self, source, index, key, output, config):
        fresh = self.checked(source, index, config)
        member = fresh.member(key)
        if aliases(source, output):
            fail('stream', 'IGA source and output alias')
        self.transfer(source, fresh.state.body + member.state.relative, member.size, output, member.state.mask)

    def read_members(self, source, index, keys, open_output, config):
        if (type(keys) is not tuple or len(keys) > MAX_MEMBERS or any(type(key) is not str for key in keys)
                or len(set(keys)) != len(keys) or not callable(open_output)):
            fail('contract', 'IGA extraction requires a bounded unique member batch')
        fresh = self.checked(source, index, config)
        members = [fresh.member(key) for key in keys]
        body = fresh.state.body
        expected = [self.transfer(source, body + m.state.relative, m.size, mask=m.state.mask) for m in members]
        for member, digest in zip(members, expected, strict=True):
            with open_output(member.key) as output:
                if aliases(source, output):
                    fail('stream', 'IGA source and output alias')
                if self.transfer(source, body + member.state.relative, member.size, output, member.state.mask) != digest:
                    fail('conflict', 'IGA native member changed during extraction')
        self.checked(source, fresh, config)

    def rebuild(self, source, index, replacements, output, config):
        if not isinstance(replacements, Mapping) or aliases(source, output) or length(output):
            fail('stream', 'IGA rebuild requires independent streams and an empty output')
        fresh = self.checked(source, index, config)
        snapshot = fresh.state
        current = snapshot.length - snapshot.body
        chosen, additions = {}, []
        for key, replacement in replacements.items():
            member = fresh.member(key)
            if aliases(source, replacement) or aliases(output, replacement):
                fail('stream', 'IGA replacement aliases a native stream')
            size = length(replacement)
            if not 0 < size <= MAX_MEMBER or current + size > MAX_SOURCE:
                fail('limit', 'IGA replacement exceeds its native bounds')
            mask = member.state.mask
            candidate = self.transfer(replacement, 0, size, mask=mask)
            if size == member.size and candidate == self.transfer(source, snapshot.body + member.state.relative, size):
                continue
            chosen[key] = (current, size)
            additions.append((replacement, size, mask, candidate))
            current += size
        directory = snapshot.directory
        if chosen:
            blocks = []
            for member in fresh.members:
                relative, size = chosen.get(member.key, (member.state.relative, member.size))
                blocks.extend((packed(member.state.name_offset), packed(relative), packed(size)))
            directory = b''.join(blocks)
        prefix = snapshot.header + packed(len(directory)) + directory + packed(len(snapshot.names)) + snapshot.names
        if len(directory) > MAX_INDEX or len(prefix) + current > MAX_SOURCE:
            fail('limit', 'IGA rebuilt directory or output exceeds its native bounds')
        self.checked(source, fresh, config)
        count = snapshot.length - snapshot.body
        expected = self.transfer(source, snapshot.body, count)
        emit(output, prefix)
        if self.transfer(source, snapshot.body, count, output) != expected:
            fail('conflict', 'IGA original payload changed during output')
        for replacement, size, mask, digest in additions:
            if self.transfer(replacement, 0, size, output, mask) != digest or length(replacement) != size:
                fail('conflict', 'IGA replacement changed during output')
        self.checked(source, fresh, config)
