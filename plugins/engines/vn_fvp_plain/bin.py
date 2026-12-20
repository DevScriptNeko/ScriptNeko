# SPDX-License-Identifier: GPL-3.0-only
"""Plain FVP BIN directory with ordinal-preserving append-only writes."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import os
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

CONFIG = {'variant': 'fvp-bin-plain-offset12-cp932-v1'}
FIELDS = struct.Struct('<III')
MAX_INDEX = 4 * 1024**2
MAX_SOURCE = 0xFFFFFFFF
MAX_MEMBER = 128 * 1024**2
MAX_COUNT = 32768
CHUNK = 256 * 1024


def fail(code, message):
    raise GameAssetError(code, message)


def extent(stream):
    try:
        position = stream.tell()
        stream.seek(0, 2)
        length = stream.tell()
        stream.seek(position)
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError('stream', 'FVP BIN needs seekable binary streams') from error
    if type(length) is not int or length < 0:
        fail('stream', 'Invalid FVP BIN stream length')
    return length


def read(stream, offset, count):
    stream.seek(offset)
    block = stream.read(count)
    if type(block) is not bytes or len(block) != count:
        fail('truncated', 'FVP BIN source returned incomplete binary data')
    return block


def emit(stream, raw):
    if stream.write(raw) != len(raw):
        fail('stream', 'FVP BIN destination rejected bytes')


def aliases(first, second):
    if first is second:
        return True
    try:
        a, b = os.fstat(first.fileno()), os.fstat(second.fileno())
    except (AttributeError, OSError, ValueError):
        return False
    return os.path.samestat(a, b)


@dataclass(frozen=True)
class Entry:
    record: int
    position: int


@dataclass(frozen=True)
class Snapshot:
    length: int
    metadata: bytes


class FvpBin:
    api_version = 1
    codec_id = 'vn_fvp_plain:bin'
    version = '1.0.0'
    can_write = True
    batch_read_api_version = 1

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the explicit plain FVP BIN format')

    def inspect(self, source, config):
        self.validate_config(config)
        length = extent(source)
        if not 20 < length <= MAX_SOURCE:
            fail('limit', 'FVP BIN exceeds its native size bound')
        head = read(source, 0, 8)
        count, names_size = struct.unpack('<II', head)
        name_base = 8 + count * FIELDS.size
        body = name_base + names_size
        if not 1 <= count <= MAX_COUNT or not 2 <= names_size <= MAX_INDEX or body > min(MAX_INDEX, length):
            fail('layout', 'FVP BIN directory exceeds its native bounds')
        prefix = head + read(source, 8, body - 8)
        names, members, ranges = set(), [], []
        for i in range(count):
            self.check()
            record = 8 + i * FIELDS.size
            name_offset, position, size = FIELDS.unpack_from(prefix, record)
            if not name_offset < names_size or not body <= position <= length or not 0 < size <= min(MAX_MEMBER, length - position):
                fail('layout', 'FVP BIN member escapes its name or payload area')
            first = name_base + name_offset
            if first > name_base and prefix[first - 1] != 0:
                fail('layout', 'FVP BIN filename reference is not at a string boundary')
            stop = prefix.find(b'\0', first, min(body, first + 513))
            if stop <= first:
                fail('layout', 'FVP BIN filename is not bounded and terminated')
            try:
                name = prefix[first:stop].decode('cp932', errors='strict')
            except UnicodeError as error:
                raise GameAssetError('name', 'FVP BIN names must be CP932') from error
            if '/' in name or '\\' in name or name.casefold() in names:
                fail('name', 'FVP BIN requires unique flat portable names')
            names.add(name.casefold())
            members.append(ArchiveMember(f'member-{i:06d}', name + '.hzc', size, state=Entry(record, position)))
            ranges.append((position, position + size))
        ordered = sorted(ranges)
        if any(end > following for (_, end), (following, _) in zip(ordered, ordered[1:])):
            fail('layout', 'FVP BIN contains overlapping native members')
        return ArchiveIndex(self.codec_id, tuple(members), Snapshot(length, prefix))

    def checked(self, source, index, config):
        fresh = self.inspect(source, config)
        if (type(index) is not ArchiveIndex or fresh != index or type(index.state) is not Snapshot
                or fresh.state != index.state
                or any(a.state != b.state for a, b in zip(fresh.members, index.members, strict=True))):
            fail('snapshot', 'FVP BIN native directory or index changed')
        return fresh

    def transfer(self, source, offset, count, output=None):
        result = sha256()
        while count:
            self.check()
            block = read(source, offset, min(count, CHUNK))
            result.update(block)
            if output is not None:
                emit(output, block)
            offset += len(block)
            count -= len(block)
        return result.digest()

    def read_member(self, source, index, key, output, config):
        member = self.checked(source, index, config).member(key)
        if aliases(source, output):
            fail('stream', 'FVP BIN source and destination alias')
        self.transfer(source, member.state.position, member.size, output)

    def read_members(self, source, index, keys, open_output, config):
        if type(keys) is not tuple or len(keys) > MAX_COUNT or any(type(key) is not str for key in keys):
            fail('contract', 'FVP BIN needs a bounded member batch')
        if len(set(keys)) != len(keys) or not callable(open_output):
            fail('contract', 'FVP BIN batch keys must be unique')
        fresh = self.checked(source, index, config)
        members = [fresh.member(key) for key in keys]
        witness = [self.transfer(source, m.state.position, m.size) for m in members]
        for member, digest in zip(members, witness, strict=True):
            with open_output(member.key) as output:
                if aliases(source, output):
                    fail('stream', 'FVP BIN source and destination alias')
                if self.transfer(source, member.state.position, member.size, output) != digest:
                    fail('conflict', 'FVP BIN member changed during extraction')
        self.checked(source, fresh, config)

    def rebuild(self, source, index, replacements, output, config):
        if not isinstance(replacements, Mapping) or aliases(source, output) or extent(output):
            fail('stream', 'FVP BIN requires an empty independent destination')
        changes = dict(replacements)
        fresh = self.checked(source, index, config)
        native = fresh.state
        length = native.length
        metadata = bytearray(native.metadata)
        additions = []
        for key, stream in changes.items():
            member = fresh.member(key)
            if aliases(source, stream) or aliases(output, stream):
                fail('stream', 'FVP BIN replacement aliases a native stream')
            count = extent(stream)
            if not 0 < count <= MAX_MEMBER or length + count > MAX_SOURCE:
                fail('limit', 'FVP BIN replacement exceeds its native bounds')
            candidate = self.transfer(stream, 0, count)
            if count == member.size and candidate == self.transfer(source, member.state.position, count):
                continue
            struct.pack_into('<II', metadata, member.state.record + 4, length, count)
            additions.append((stream, count, candidate))
            length += count
        self.checked(source, fresh, config)
        body = len(metadata)
        expected = self.transfer(source, body, native.length - body)
        emit(output, bytes(metadata))
        if self.transfer(source, body, native.length - body, output) != expected:
            fail('conflict', 'FVP BIN original payload changed during rebuild')
        for stream, count, candidate in additions:
            if self.transfer(stream, 0, count, output) != candidate or extent(stream) != count:
                fail('conflict', 'FVP BIN replacement changed during output')
        self.checked(source, fresh, config)
