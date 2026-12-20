# SPDX-License-Identifier: GPL-3.0-only
"""Circus ending archives with two consistent indexes and 2 KiB storage."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import os
from struct import Struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .image import DIRECT3, MAX_RAW, header

CODEC = 'vn_circus_crx:dal-segno-ending-pck'
VARIANT = 'dal-segno-ending-pck-crxg-aligned-v1'
ALIGNMENT = 2048
PAIR = Struct('<II')
COUNT = Struct('<I')
MAX_COUNT = (ALIGNMENT - COUNT.size) // 72
MAX_ARCHIVE = 96 * 1024**2


def aligned(value):
    return (value + ALIGNMENT - 1) // ALIGNMENT * ALIGNMENT


def read(stream, offset, size):
    stream.seek(offset)
    value = stream.read(size)
    if type(value) is not bytes or len(value) != size:
        raise GameAssetError('truncated', 'The ending archive extent is incomplete')
    return value


def size(stream):
    cursor = stream.tell()
    result = stream.seek(0, 2)
    stream.seek(cursor)
    return result


def write(stream, value):
    if stream.write(value) != len(value):
        raise GameAssetError('stream', 'The ending archive destination rejected bytes')


def aliases(a, b):
    if a is b:
        return True
    try:
        return os.path.samestat(os.fstat(a.fileno()), os.fstat(b.fileno()))
    except (AttributeError, OSError, ValueError):
        return False


@dataclass(frozen=True, slots=True)
class Entry:
    offset: int
    size: int
    primary: int
    secondary: int
    digest: bytes


class EndingPck:
    codec_id = CODEC
    version = '1.0.0'
    api_version = 1
    can_write = True
    batch_read_api_version = 1

    def __init__(self, check=lambda: None):
        self.check = check

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise GameAssetError('config', 'Select the exact Dal Segno ending PCK variant')

    def inspect(self, source, config):
        self.validate_config(config)
        length = size(source)
        if not ALIGNMENT * 2 <= length <= MAX_ARCHIVE or length % ALIGNMENT:
            raise GameAssetError('layout', 'The ending archive is outside its aligned byte bound')
        directory = read(source, 0, ALIGNMENT)
        count = COUNT.unpack_from(directory)[0]
        if not 1 <= count <= MAX_COUNT:
            raise GameAssetError('layout', 'The ending archive index crosses its header sector')
        members = []
        expected = ALIGNMENT
        member_names = set()
        for number in range(count):
            self.check()
            primary = COUNT.size + number * PAIR.size
            name_pos = COUNT.size + count * PAIR.size + 64 * number
            secondary = name_pos + 56
            offset, data_size = PAIR.unpack_from(directory, primary)
            if (PAIR.unpack_from(directory, secondary) != (offset, data_size)
                    or offset != expected or not 0 < data_size <= MAX_RAW):
                raise GameAssetError('layout', 'The ending archive indexes disagree or have noncontiguous sectors')
            expected = aligned(offset + data_size)
            if expected > length or any(read(source, offset + data_size, expected - offset - data_size)):
                raise GameAssetError('layout', 'The ending archive extent or zero padding is invalid')
            label = directory[name_pos:secondary].split(b'\0', 1)[0]
            try:
                name = label.decode('ascii')
            except UnicodeDecodeError as error:
                raise GameAssetError('layout', 'The ending archive resource name is unsupported') from error
            if (not name.lower().endswith('.crx') or name.lower() in member_names
                    or any(not (ch.isalnum() or ch in '._-') for ch in name)):
                raise GameAssetError('layout', 'The ending archive resource name is unsafe or duplicated')
            member_names.add(name.lower())
            data = read(source, offset, data_size)
            header(data, DIRECT3)
            entry = Entry(offset, data_size, primary, secondary, sha256(data).digest())
            members.append(ArchiveMember(f'entry-{number:02d}', name, data_size, state=entry))
        if expected != length:
            raise GameAssetError('layout', 'The ending archive has unclassified trailing bytes')
        return ArchiveIndex(CODEC, tuple(members), directory)

    def current(self, source, index, config):
        fresh = self.inspect(source, config)
        if (type(index) is not ArchiveIndex or fresh != index or fresh.state != index.state
                or any(a.state != b.state for a, b in zip(fresh.members, index.members, strict=True))):
            raise GameAssetError('snapshot', 'The ending archive changed since inspection')
        return fresh

    def digest_read(self, source, member):
        entry = member.state
        payload = read(source, entry.offset, entry.size)
        if sha256(payload).digest() != entry.digest:
            raise GameAssetError('snapshot', 'An ending resource changed during transfer')
        return payload

    def read_member(self, source, index, key, output, config):
        if aliases(source, output):
            raise GameAssetError('stream', 'The ending resource destination aliases its source')
        fresh = self.current(source, index, config)
        write(output, self.digest_read(source, fresh.member(key)))

    def read_members(self, source, index, keys, open_output, config):
        if (type(keys) is not tuple or len(keys) > MAX_COUNT or any(type(key) is not str for key in keys)
                or len(keys) != len(set(keys)) or not callable(open_output)):
            raise GameAssetError('key', 'The ending archive requires a bounded unique member batch')
        fresh = self.current(source, index, config)
        members = tuple(fresh.member(key) for key in keys)
        for member in members:
            self.check()
            with open_output(member.key) as output:
                if aliases(source, output):
                    raise GameAssetError('stream', 'The ending resource destination aliases its source')
                write(output, self.digest_read(source, member))

    def rebuild(self, source, index, replacements, output, config):
        if not isinstance(replacements, Mapping) or aliases(source, output) or size(output):
            raise GameAssetError('stream', 'Ending archive rebuilding requires distinct streams and empty output')
        fresh = self.current(source, index, config)
        directory = bytearray(fresh.state)
        replacements_by_key = {}
        for key, stream in replacements.items():
            member = fresh.member(key)
            if aliases(source, stream) or aliases(output, stream) or not 0 < size(stream) <= MAX_RAW:
                raise GameAssetError('stream', 'An ending resource replacement has an invalid source')
            replaced = read(stream, 0, size(stream))
            original = self.digest_read(source, member)
            new_header = header(replaced, DIRECT3)
            original_header = header(original, DIRECT3)
            if (new_header.header != original_header.header
                    or new_header.prefix[:-4] != original_header.prefix[:-4]):
                raise GameAssetError('layout', 'The replacement changed the ending image descriptor')
            replacements_by_key[key] = replaced
        position = ALIGNMENT
        for member in fresh.members:
            entry = member.state
            data_size = len(replacements_by_key[member.key]) if member.key in replacements_by_key else entry.size
            PAIR.pack_into(directory, entry.primary, position, data_size)
            PAIR.pack_into(directory, entry.secondary, position, data_size)
            position = aligned(position + data_size)
            if position > MAX_ARCHIVE:
                raise GameAssetError('limit', 'The rebuilt ending archive exceeds its byte bound')
        write(output, bytes(directory))
        for member in fresh.members:
            self.check()
            original = self.digest_read(source, member)
            data = replacements_by_key.get(member.key, original)
            write(output, data)
            write(output, b'\0' * (aligned(len(data)) - len(data)))
        self.current(source, fresh, config)
