"""Plain CFSI archive directory and aligned append-only rebuild.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import os
from struct import Struct
import zlib

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .rtz import subtitle_prefixes

ID = 'vn_zero_escape_cfsi:archive'
VARIANT = 'ztd-cfsi-v1'
ENTRY = Struct('<II')
MAX_SOURCE = 2**31 - 1
MAX_MEMBER = 64 * 1024 * 1024
MAX_COUNT = 25000
CHUNK = 1024 * 1024


def fail(code, message):
    raise GameAssetError(code, message)


def exact(stream, size):
    data = stream.read(size)
    if type(data) is not bytes or len(data) != size:
        fail('stream', 'Unexpected end of CFSI stream')
    return data


def put(stream, data):
    if stream.write(data) != len(data):
        fail('stream', 'CFSI output write was incomplete')


def size_of(stream):
    stream.seek(0, 2)
    return stream.tell()


def aliases(left, right):
    if left is right:
        return True
    try:
        return os.path.samestat(os.fstat(left.fileno()), os.fstat(right.fileno()))
    except (AttributeError, OSError, ValueError):
        return False


def copy_bytes(source, destination, count):
    for offset in range(0, count, CHUNK):
        put(destination, exact(source, min(count - offset, CHUNK)))


def variable_count(source):
    count = exact(source, 1)[0]
    if count == 252:
        return int.from_bytes(exact(source, 2), 'little')
    return count


def path_field(source):
    try:
        return exact(source, variable_count(source)).decode('ascii')
    except UnicodeDecodeError as error:
        raise GameAssetError('variant', 'Unsupported CFSI path encoding') from error


@dataclass(frozen=True, slots=True)
class Slot:
    name: str
    record: int
    offset: int
    size: int


def directory(source):
    size = size_of(source)
    if not 16 <= size <= MAX_SOURCE:
        fail('limit', 'CFSI source exceeds its byte budget')
    source.seek(0)
    entries = []
    names = set()
    folders = variable_count(source)
    if not 1 <= folders <= 4096:
        fail('variant', 'Invalid CFSI folder count')
    for _ in range(folders):
        folder = path_field(source)
        if folder and not folder.endswith('/'):
            fail('variant', 'Invalid CFSI folder path')
        count = variable_count(source)
        if len(entries) + count > MAX_COUNT:
            fail('limit', 'CFSI directory exceeds its member budget')
        for _ in range(count):
            leaf = path_field(source)
            name = folder + leaf
            if (not leaf or '/' in leaf or name.casefold() in names
                    or any(c in '\\:<>"|?*' or ord(c) < 32 for c in name)
                    or any(p in ('', '.', '..') for p in name.split('/'))):
                fail('path', 'Invalid or duplicate CFSI member path')
            names.add(name.casefold())
            record = source.tell()
            block, length = ENTRY.unpack(exact(source, ENTRY.size))
            entries.append(Slot(name, record, block * 16, length))
    base = (source.tell() + 15) & ~15
    if not entries or base > size:
        fail('variant', 'Invalid CFSI data boundary')
    used = sorted((e.offset, e.offset + e.size) for e in entries if e.size)
    if (any(e.size > MAX_MEMBER or e.offset + e.size > size - base for e in entries)
            or any(left[1] > right[0] for left, right in zip(used, used[1:]))):
        fail('bounds', 'CFSI member intervals are invalid or overlap')
    source.seek(0)
    state = (size, sha256(exact(source, base)).digest())
    return entries, base, state


def index_directory(entries, state, prefixes):
    members = tuple(ArchiveMember(f'member-{i:05d}', slot.name, slot.size + len(prefixes.get(slot.name, b'')))
                    for i, slot in enumerate(entries))
    return ArchiveIndex(ID, members, state)


def projected_index(source):
    entries, base, state = directory(source)
    try:
        prefixes = subtitle_prefixes(source, entries, base)
    except (ValueError, zlib.error) as error:
        raise GameAssetError('variant', 'Invalid source speaker metadata in CFSI events') from error
    return entries, base, state, prefixes


class CfsiArchive:
    api_version = 1
    batch_read_api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit plain CFSI variant')

    def inspect(self, source, config):
        self.validate_config(config)
        entries, _, state, prefixes = projected_index(source)
        return index_directory(entries, state, prefixes)

    def checked(self, source, index, config):
        self.validate_config(config)
        entries, base, state, prefixes = projected_index(source)
        fresh = index_directory(entries, state, prefixes)
        if type(index) is not ArchiveIndex or fresh != index or fresh.state != index.state:
            fail('conflict', 'CFSI directory changed after inspection')
        return dict(zip((member.key for member in fresh.members), entries, strict=True)), base, state, prefixes

    def read_member(self, source, index, key, output, config):
        @contextmanager
        def open_output(_key):
            yield output
        self.read_members(source, index, (key,), open_output, config)

    def read_members(self, source, index, keys, open_output, config):
        slots, base, _, prefixes = self.checked(source, index, config)
        if (type(keys) is not tuple or len(keys) > len(slots)
                or any(type(key) is not str or key not in slots for key in keys)
                or len(set(keys)) != len(keys)):
            fail('contract', 'Expected known unique CFSI member keys')
        for key in keys:
            slot = slots[key]
            with open_output(key) as target:
                if aliases(source, target) or size_of(target):
                    fail('stream', 'CFSI output must be empty and distinct')
                source.seek(base + slot.offset)
                put(target, prefixes.get(slot.name, b''))
                copy_bytes(source, target, slot.size)

    def rebuild(self, source, index, replacements, output, config):
        slots, base, (source_size, _), prefixes = self.checked(source, index, config)
        if (aliases(source, output) or size_of(output)
                or not isinstance(replacements, Mapping) or len(replacements) > len(slots)):
            fail('stream', 'CFSI rebuild requires empty distinct output and known replacements')
        edits = []
        end = source_size
        for key, replacement in replacements.items():
            if key not in slots or aliases(source, replacement) or aliases(output, replacement):
                fail('stream', 'Invalid CFSI replacement stream')
            length = size_of(replacement)
            if not 0 <= length <= MAX_MEMBER:
                fail('limit', 'CFSI replacement exceeds its byte budget')
            slot = slots[key]
            prefix = prefixes.get(slot.name, b'')
            if prefix:
                replacement.seek(0)
                if length <= len(prefix) or exact(replacement, len(prefix)) != prefix:
                    fail('conflict', 'Replacement altered original CFSI speaker metadata')
                length -= len(prefix)
            if length == slot.size:
                source.seek(base + slot.offset)
                replacement.seek(len(prefix))
                if all(exact(source, min(length - offset, CHUNK)) ==
                       exact(replacement, min(length - offset, CHUNK))
                       for offset in range(0, length, CHUNK)):
                    continue
            start = (end + 15) & ~15
            end = start + length
            if end > MAX_SOURCE:
                fail('limit', 'CFSI output exceeds its native byte budget')
            edits.append((slot, start, length, replacement, len(prefix)))
        source.seek(0)
        copy_bytes(source, output, source_size)
        for slot, start, length, replacement, prefix_size in edits:
            put(output, bytes(start - output.tell()))
            replacement.seek(prefix_size)
            copy_bytes(replacement, output, length)
            output.seek(slot.record)
            put(output, ENTRY.pack((start - base) // 16, length))
            output.seek(start + length)
