"""Bounded HESL archive with source charset projections and native append rebuilds.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import os
from struct import Struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError

from .dialogue import MAX_GLYPH_TABLE, MAX_SCRIPT, envelope, script_header

ID = 'vn_hunex_pc:hesl'
VARIANT = 'hesl-pc-source-charset-v1'
ENTRY = Struct('<4I')
U32 = Struct('<I')
INDEX = 48
MAX_BYTES = 64 * 1024 * 1024
MAX_COUNT = 2048
CHUNK = 1024 * 1024


def fail(code, message):
    raise GameAssetError(code, message)


def alias(left, right):
    if left is right:
        return True
    try:
        return os.path.samestat(os.fstat(left.fileno()), os.fstat(right.fileno()))
    except (AttributeError, OSError, ValueError):
        return False


def read(stream, maximum):
    size = stream.seek(0, 2)
    if not 1 <= size <= maximum:
        fail('limit', 'HuneX stream exceeds its byte budget')
    stream.seek(0)
    chunks = []
    for offset in range(0, size, CHUNK):
        count = min(CHUNK, size - offset)
        chunk = stream.read(count)
        if type(chunk) is not bytes or len(chunk) != count:
            fail('stream', 'HuneX stream changed during read')
        chunks.append(chunk)
    return b''.join(chunks)


def write(stream, raw):
    if stream.seek(0, 2):
        fail('stream', 'HuneX output must start empty')
    for offset in range(0, len(raw), CHUNK):
        chunk = raw[offset:offset + CHUNK]
        if stream.write(chunk) != len(chunk):
            fail('stream', 'HuneX output write was incomplete')


@dataclass(frozen=True, slots=True)
class Entry:
    name: str
    index: int
    start: int
    size: int


def directory(raw):
    if type(raw) is not bytes or not INDEX <= len(raw) <= MAX_BYTES or raw[:8] != b'HESL\0\0\x01\0':
        fail('variant', 'Expected a bounded PC HESL archive')
    count, maximum = ENTRY.unpack_from(raw, 8)[:2]
    names_offset, first_data = ENTRY.unpack_from(raw, 32)[:2]
    if (not 2 <= count <= MAX_COUNT or INDEX + count * ENTRY.size > names_offset
            or not names_offset < first_data <= len(raw) or first_data % 32):
        fail('bounds', 'HuneX archive directory has an invalid range')
    names = raw[names_offset:first_data].split(b'\0', count)
    if len(names) != count + 1 or any(names[-1]):
        fail('variant', 'HuneX archive has invalid name table padding')
    result = []
    seen = set()
    for number, field in enumerate(names[:-1]):
        if not field or not field.isascii() or len(field) > 120:
            fail('path', 'HuneX archive member name is invalid')
        name = field.decode('ascii')
        if name.casefold() in seen or not all(char.isalnum() or char in '_.-' for char in name):
            fail('path', 'HuneX archive member name is unsafe or repeated')
        seen.add(name.casefold())
        record = INDEX + number * ENTRY.size
        _, start, size, flags = ENTRY.unpack_from(raw, record)
        if (flags or start < first_data or start % 32 or size % 32 or not 0 < size <= MAX_SCRIPT
                or start + size > len(raw)):
            fail('bounds', 'HuneX archive member has an invalid extent')
        result.append(Entry(name, record, start, size))
    used = sorted((row.start, row.start + row.size) for row in result)
    if (result[0].name != 'charset' or maximum != max(row.size for row in result)
            or any(a[1] > b[0] for a, b in zip(used, used[1:]))):
        fail('variant', 'HuneX charset, native maximum or member intervals differ')
    first = result[0]
    try:
        metadata = envelope(raw[first.start:first.start + first.size])
    except FormatError as error:
        raise GameAssetError('variant', 'HuneX archive contains an invalid native charset') from error
    if any(raw[row.start:row.start + 4] != b'HESE' for row in result[1:]):
        fail('variant', 'HuneX archive contains an unknown non-charset format')
    return tuple(result), metadata


class HeslArchive:
    api_version = 1
    batch_read_api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit PC HESL archive with its charset')

    def project(self, source, config):
        self.validate_config(config)
        raw = read(source, MAX_BYTES)
        rows, metadata = directory(raw)
        members = tuple(ArchiveMember(f'script-{i:03d}', row.name,
                                      row.size + (len(metadata) if i else 0))
                        for i, row in enumerate(rows))
        return ArchiveIndex(ID, members, sha256(raw).digest()), raw, rows, metadata

    def inspect(self, source, config):
        return self.project(source, config)[0]

    def checked(self, source, index, config):
        fresh, raw, rows, metadata = self.project(source, config)
        if type(index) is not ArchiveIndex or fresh != index or fresh.state != index.state:
            fail('conflict', 'HuneX source archive changed')
        return raw, dict(zip((member.key for member in fresh.members), rows, strict=True)), metadata

    def read_member(self, source, index, key, output, config):
        @contextmanager
        def target(_key):
            yield output
        self.read_members(source, index, (key,), target, config)

    def read_members(self, source, index, keys, open_output, config):
        raw, rows, metadata = self.checked(source, index, config)
        if (type(keys) is not tuple or len(keys) > len(rows)
                or any(type(key) is not str or key not in rows for key in keys)
                or len(set(keys)) != len(keys)):
            fail('members', 'HuneX read requires known distinct archive member keys')
        for key in keys:
            row = rows[key]
            projected = raw[row.start:row.start + row.size]
            if row.name != 'charset':
                projected = metadata + projected
            with open_output(key) as target:
                if alias(source, target):
                    fail('stream', 'HuneX member output aliases the native archive')
                write(target, projected)

    def rebuild(self, source, index, replacements, output, config):
        raw, rows, metadata = self.checked(source, index, config)
        if (alias(source, output) or not isinstance(replacements, Mapping) or set(replacements) - set(rows)):
            fail('stream', 'HuneX rebuild requires distinct output and known member keys')
        data = bytearray(raw)
        sizes = {key: row.size for key, row in rows.items()}
        for key, stream in replacements.items():
            row = rows[key]
            if row.name == 'charset' or alias(source, stream) or alias(output, stream):
                fail('read_only', 'HuneX original charset or aliased stream cannot be replaced')
            candidate = read(stream, MAX_SCRIPT + MAX_GLYPH_TABLE + 16)
            if not candidate.startswith(metadata):
                fail('conflict', 'HuneX replacement altered its source charset')
            native = candidate[len(metadata):]
            try:
                script_header(native)
            except FormatError as error:
                raise GameAssetError('variant', 'HuneX replacement has invalid native structure') from error
            if native == raw[row.start:row.start + row.size]:
                continue
            sizes[key] = len(native)
            if len(data) + len(native) > MAX_BYTES:
                fail('limit', 'HuneX rebuilt archive exceeds its native byte budget')
            U32.pack_into(data, row.index + 4, len(data))
            U32.pack_into(data, row.index + 8, len(native))
            data.extend(native)
        U32.pack_into(data, 12, max(sizes.values()))
        result = bytes(data)
        directory(result)
        write(output, result)
