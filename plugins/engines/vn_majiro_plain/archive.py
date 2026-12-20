# SPDX-License-Identifier: GPL-3.0-only
"""Read and rebuild contiguous, unprotected Majiro V3 archive members."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import os
from struct import Struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .legacy_pixels import descriptor

CODEC = 'vn_majiro_plain:arc-v3'
MAGIC = b'MajiroArcV3.000\0'
HEADER = Struct('<16sIII')
ENTRY = Struct('<QII')
MAX_ARCHIVE = 512 * 1024**2
MAX_MEMBER = 32 * 1024**2
PNG = b'\x89PNG\r\n\x1a\n'


@dataclass(frozen=True, slots=True)
class Extent:
    offset: int
    size: int
    digest: bytes


def size(stream):
    position = stream.tell()
    total = stream.seek(0, 2)
    stream.seek(position)
    return total


def read(stream, offset, length):
    stream.seek(offset)
    data = stream.read(length)
    if type(data) is not bytes or len(data) != length:
        raise GameAssetError('truncated', 'Incomplete Majiro extent')
    return data


def write(stream, data):
    if stream.write(data) != len(data):
        raise GameAssetError('stream', 'Incomplete Majiro write')


def aliases(a, b):
    if a is b:
        return True
    try:
        return os.path.samestat(os.fstat(a.fileno()), os.fstat(b.fileno()))
    except (AttributeError, OSError, ValueError):
        return False


class MajiroV3:
    codec_id = CODEC
    api_version = 1
    version = '1.0.0'
    can_write = True
    batch_read_api_version = 1

    def __init__(self, check=lambda: None):
        self.check = check

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) not in (
            {'variant': 'contiguous-png-v1'}, {'variant': 'contiguous-clear-images-v1'}
        ):
            raise GameAssetError('config', 'Select a supported Majiro V3 archive variant')

    def inspect(self, source, config):
        self.validate_config(config)
        length = size(source)
        if not HEADER.size < length <= MAX_ARCHIVE:
            raise GameAssetError('limit', 'Majiro archive exceeds its size bounds')
        magic, count, names_offset, data_offset = HEADER.unpack(read(source, 0, HEADER.size))
        if (magic != MAGIC or not 1 <= count <= 4096 or names_offset != HEADER.size + count * ENTRY.size
                or not names_offset < data_offset < length or data_offset - names_offset > 1024**2):
            raise GameAssetError('layout', 'Unsupported Majiro V3 index')
        directory = read(source, 0, data_offset)
        names = directory[names_offset:].split(b'\0')
        if len(names) != count + 1 or names[-1]:
            raise GameAssetError('layout', 'Majiro name table count differs')
        members = []
        for i, raw_name in enumerate(names[:-1]):
            self.check()
            name = raw_name.decode('cp932', errors='strict')
            if not name or '/' in name or '\\' in name:
                raise GameAssetError('layout', 'Majiro member name must be flat')
            _, start, length_in_archive = ENTRY.unpack_from(directory, HEADER.size + i * ENTRY.size)
            if not (data_offset <= start and 0 < length_in_archive <= MAX_MEMBER
                    and start + length_in_archive <= length):
                raise GameAssetError('layout', 'Majiro member extent is outside its bounds')
            payload = read(source, start, length_in_archive)
            members.append(ArchiveMember(str(i), name, length_in_archive,
                           Extent(start, length_in_archive, sha256(payload).digest())))
        physical = sorted(members, key=lambda member: member.state.offset)
        cursor = data_offset
        for member in physical:
            if member.state.offset != cursor:
                raise GameAssetError('layout', 'Majiro member extents overlap or have a gap')
            cursor += member.size
        if cursor != length:
            raise GameAssetError('layout', 'Unclassified data follows the Majiro members')
        return ArchiveIndex(CODEC, tuple(members), (directory, tuple(member.key for member in physical)))

    def checked(self, source, index, config):
        fresh = self.inspect(source, config)
        if (type(index) is not ArchiveIndex or fresh != index or fresh.state != index.state
                or any(a.state != b.state for a, b in zip(fresh.members, index.members, strict=True))):
            raise GameAssetError('snapshot', 'Majiro archive differs from the original snapshot')
        return fresh

    def payload(self, source, member):
        extent = member.state
        data = read(source, extent.offset, extent.size)
        if sha256(data).digest() != extent.digest:
            raise GameAssetError('snapshot', 'Majiro resource changed during transfer')
        return data

    def transfer(self, source, member, output):
        if aliases(source, output) or size(output):
            raise GameAssetError('stream', 'Majiro member output must be separate and empty')
        write(output, self.payload(source, member))

    def read_member(self, source, index, key, output, config):
        fresh = self.checked(source, index, config)
        self.transfer(source, fresh.member(key), output)

    def read_members(self, source, index, keys, open_output, config):
        if type(keys) is not tuple or len(keys) > 4096 or any(type(key) is not str for key in keys) or len(set(keys)) != len(keys):
            raise GameAssetError('key', 'Majiro batch requires distinct member keys')
        fresh = self.checked(source, index, config)
        for member in tuple(fresh.member(key) for key in keys):
            self.check()
            with open_output(member.key) as output:
                self.transfer(source, member, output)

    def rebuild(self, source, index, replacements, output, config):
        if not isinstance(replacements, Mapping) or aliases(source, output) or size(output):
            raise GameAssetError('stream', 'Majiro rebuild requires a separate empty output')
        fresh = self.checked(source, index, config)
        directory, physical = fresh.state
        changes = {}
        total = size(source)
        for key, stream in replacements.items():
            self.check()
            member = fresh.member(key)
            length = size(stream)
            if not 20 < length <= MAX_MEMBER or aliases(source, stream) or aliases(output, stream):
                raise GameAssetError('stream', 'Majiro replacement has invalid storage')
            modified = read(stream, 0, length)
            original = self.payload(source, member)
            if member.name.lower().endswith('.png'):
                valid = length >= 33 and original.startswith(PNG) and modified[:24] == original[:24]
            elif config['variant'] == 'contiguous-clear-images-v1' and member.name.lower().endswith(('.rc8', '.rct')):
                original_layout = descriptor(original)
                valid = descriptor(modified) == original_layout and modified[20:original_layout[3]] == original[20:original_layout[3]]
            else:
                valid = False
            if not valid:
                raise GameAssetError('image', 'Majiro replacement changed an unsupported member or its native layout')
            changes[key] = modified
            total += length - member.size
        if total > MAX_ARCHIVE:
            raise GameAssetError('limit', 'Rebuilt Majiro archive exceeds its size bound')
        directory = bytearray(directory)
        position = len(directory)
        for key in physical:
            member = fresh.member(key)
            offset = HEADER.size + int(key) * ENTRY.size
            name_hash = ENTRY.unpack_from(directory, offset)[0]
            length = len(changes[key]) if key in changes else member.size
            ENTRY.pack_into(directory, offset, name_hash, position, length)
            position += length
        write(output, bytes(directory))
        for key in physical:
            self.check()
            write(output, changes[key] if key in changes else self.payload(source, fresh.member(key)))
        self.checked(source, fresh, config)
