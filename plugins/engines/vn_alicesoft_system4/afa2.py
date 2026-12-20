# SPDX-License-Identifier: GPL-3.0-only
"""Plain AFA2 with no file-number column and verified DUMM padding."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import os
import struct
import zlib

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .zlib_stream import expand

FORMAT = 'vn_alicesoft_system4:afa2'
CONFIG = {'variant': 'afa2-no-ids-zlib-info-dumm-v1'}
HEADER = struct.Struct('<4sI8sIII4sIII')
MAX_INDEX = 4 * 1024**2
MAX_MEMBER = 128 * 1024**2
MAX_SOURCE = 4 * 1024**3 - 1
MAX_MEMBERS = 32768
CHUNK = 65536


def size(stream):
    try:
        position = stream.tell()
        stream.seek(0, 2)
        length = stream.tell()
        stream.seek(position)
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError('stream', 'AFA2 requires a seekable binary stream') from error
    if type(length) is not int or length < 0:
        raise GameAssetError('stream', 'AFA2 stream length is invalid')
    return length


def read(stream, offset, count):
    stream.seek(offset)
    data = stream.read(count)
    if type(data) is not bytes or len(data) != count:
        raise GameAssetError('truncated', 'AFA2 source did not return its exact requested bytes')
    return data


def write(stream, data):
    if stream.write(data) != len(data):
        raise GameAssetError('stream', 'AFA2 destination rejected bytes')


def aliases(a, b):
    if a is b:
        return True
    try:
        a_stat, b_stat = os.fstat(a.fileno()), os.fstat(b.fileno())
    except (AttributeError, OSError, ValueError):
        return False
    return os.path.samestat(a_stat, b_stat)


@dataclass(frozen=True)
class Entry:
    table_pointer: int
    offset: int


@dataclass(frozen=True)
class Snapshot:
    length: int
    data_offset: int
    metadata_hash: bytes
    table: bytes


class Afa2Archive:
    api_version = 1
    codec_id = FORMAT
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
            raise GameAssetError('config', 'Select the explicit plain AFA2 variant')

    def inspect(self, source, config):
        self.validate_config(config)
        length = size(source)
        if not HEADER.size + 16 <= length <= MAX_SOURCE:
            raise GameAssetError('limit', 'AFA2 archive exceeds its bounds')
        header = read(source, 0, HEADER.size)
        tag, head_size, family, version, _field, data, info, info_size, table_size, count = HEADER.unpack(header)
        if ((tag, head_size, family, version, info) != (b'AFAH', 28, b'AlicArch', 2, b'INFO')
                or not 17 <= info_size <= MAX_INDEX or not 1 <= count <= MAX_MEMBERS):
            raise GameAssetError('variant', 'Expected a bounded AFA2 header and INFO section')
        info_end = 28 + info_size
        if not info_end + 8 <= data <= min(MAX_INDEX, length - 8):
            raise GameAssetError('layout', 'AFA2 INFO, DUMM and DATA ranges overlap')
        metadata = read(source, HEADER.size, data - HEADER.size + 8)
        compressed, padding, data_header = (
            metadata[:info_end - HEADER.size], metadata[info_end - HEADER.size:-8], metadata[-8:])
        if (padding[:4] != b'DUMM' or struct.unpack_from('<I', padding, 4)[0] != len(padding)
                or any(padding[8:]) or data_header != b'DATA' + struct.pack('<I', length - data)):
            raise GameAssetError('variant', 'Expected exact AFA2 padding and DATA bounds')
        table = expand(compressed, table_size, MAX_INDEX)
        members, ranges = [], []
        pos = 0
        names = set()
        for ordinal in range(count):
            self.check()
            if pos + 24 > len(table):
                raise GameAssetError('truncated', 'Truncated AFA2 entry')
            name_size, stored_size = struct.unpack_from('<II', table, pos)
            first, entry_end = pos + 8, pos + 24 + stored_size
            if not 1 <= name_size <= stored_size <= 1024 or entry_end > len(table):
                raise GameAssetError('layout', 'AFA2 entry name exceeds its bounds')
            if any(table[first + name_size:first + stored_size]):
                raise GameAssetError('variant', 'Unexpected AFA2 filename padding')
            try:
                name = table[first:first + name_size].decode('cp932', errors='strict')
            except UnicodeError as error:
                raise GameAssetError('name', 'AFA2 member name requires strict CP932') from error
            pointer = entry_end - 8
            offset, amount = struct.unpack_from('<II', table, pointer)
            if (name.casefold() in names or not 8 <= offset <= length - data
                    or not 0 < amount <= min(MAX_MEMBER, length - data - offset)):
                raise GameAssetError('layout', 'Duplicate AFA2 name or invalid member range')
            names.add(name.casefold())
            ranges.append((offset, offset + amount))
            members.append(ArchiveMember(f'member-{ordinal:06d}', name, amount, state=Entry(pointer, data + offset)))
            pos = entry_end
        ordered = sorted(ranges)
        if pos != len(table) or any(end > following for (_, end), (following, _) in zip(ordered, ordered[1:])):
            raise GameAssetError('layout', 'AFA2 contains overlapping members or unsupported table columns')
        return ArchiveIndex(self.codec_id, tuple(members), Snapshot(length, data, sha256(header + metadata).digest(), table))

    def checked(self, source, index, config):
        fresh = self.inspect(source, config)
        if (type(index) is not ArchiveIndex or fresh != index or fresh.state != index.state
                or any(a.state != b.state for a, b in zip(fresh.members, index.members, strict=True))):
            raise GameAssetError('snapshot', 'AFA2 source/index metadata changed')
        return fresh

    def copy(self, source, offset, count, output=None):
        digest = sha256()
        while count:
            self.check()
            block = read(source, offset, min(CHUNK, count))
            digest.update(block)
            if output is not None:
                write(output, block)
            offset += len(block)
            count -= len(block)
        return digest.digest()

    def read_member(self, source, index, key, output, config):
        fresh = self.checked(source, index, config)
        member = fresh.member(key)
        if aliases(source, output):
            raise GameAssetError('stream', 'AFA2 source and destination must differ')
        self.copy(source, member.state.offset, member.size, output)

    def read_members(self, source, index, keys, open_output, config):
        if type(keys) is not tuple or len(keys) > MAX_MEMBERS or any(type(key) is not str for key in keys):
            raise GameAssetError('contract', 'AFA2 requires a bounded member batch')
        if len(set(keys)) != len(keys) or not callable(open_output):
            raise GameAssetError('contract', 'AFA2 requires unique member keys and an output factory')
        fresh = self.checked(source, index, config)
        members = tuple(fresh.member(key) for key in keys)
        expected = tuple(self.copy(source, m.state.offset, m.size) for m in members)
        for m, digest in zip(members, expected, strict=True):
            with open_output(m.key) as output:
                if aliases(source, output):
                    raise GameAssetError('stream', 'AFA2 source and destination must differ')
                if self.copy(source, m.state.offset, m.size, output) != digest:
                    raise GameAssetError('conflict', 'AFA2 member changed during copy')
        for member, digest in zip(members, expected, strict=True):
            if self.copy(source, member.state.offset, member.size) != digest:
                raise GameAssetError('conflict', 'AFA2 member changed during batch output')
        self.checked(source, fresh, config)

    def rebuild(self, source, index, replacements, output, config):
        if not isinstance(replacements, Mapping) or aliases(source, output) or size(output):
            raise GameAssetError('stream', 'AFA2 needs an empty independent destination')
        fresh = self.checked(source, index, config)
        replacements = dict(replacements)
        if len(replacements) > len(fresh.members):
            raise GameAssetError('limit', 'Too many AFA2 replacements')
        snapshot = fresh.state
        table = bytearray(snapshot.table)
        append = []
        length = snapshot.length
        for key, candidate in replacements.items():
            member = fresh.member(key)
            if aliases(candidate, source) or aliases(candidate, output):
                raise GameAssetError('stream', 'AFA2 replacement aliases a source or destination')
            amount = size(candidate)
            if not 0 < amount <= MAX_MEMBER:
                raise GameAssetError('limit', 'AFA2 replacement exceeds its bound')
            changed = self.copy(candidate, 0, amount)
            if amount == member.size and changed == self.copy(source, member.state.offset, amount):
                continue
            if length + amount > MAX_SOURCE:
                raise GameAssetError('limit', 'AFA2 rebuilt archive exceeds its bound')
            struct.pack_into('<II', table, member.state.table_pointer, length - snapshot.data_offset, amount)
            append.append((candidate, amount, changed))
            length += amount
        self.checked(source, fresh, config)
        if not append:
            expected = self.copy(source, 0, snapshot.length)
            if self.copy(source, 0, snapshot.length, output) != expected:
                raise GameAssetError('conflict', 'AFA2 source changed during unchanged export')
            self.checked(source, fresh, config)
            return

        compressed = zlib.compress(table, 9)
        padding = snapshot.data_offset - HEADER.size - len(compressed)
        if padding < 8:
            raise GameAssetError('limit', 'AFA2 rebuilt table does not fit its original metadata area')
        header = bytearray(read(source, 0, HEADER.size))
        struct.pack_into('<I', header, 32, len(compressed) + 16)
        write(output, bytes(header))
        write(output, compressed)
        write(output, b'DUMM' + struct.pack('<I', padding) + bytes(padding - 8))
        write(output, b'DATA' + struct.pack('<I', length - snapshot.data_offset))
        payload_offset = snapshot.data_offset + 8
        payload_length = snapshot.length - payload_offset
        expected = self.copy(source, payload_offset, payload_length)
        if self.copy(source, payload_offset, payload_length, output) != expected:
            raise GameAssetError('conflict', 'AFA2 original data changed during rebuild')
        for candidate, amount, digest in append:
            if self.copy(candidate, 0, amount, output) != digest or size(candidate) != amount:
                raise GameAssetError('conflict', 'AFA2 replacement changed during copy')
        self.checked(source, fresh, config)
