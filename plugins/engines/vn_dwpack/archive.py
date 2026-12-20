"""Plain DW_PACK archive directory and native compressed rebuild.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import os
from struct import Struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .huffman import MAX_BYTES, compress, decompress

ID = 'vn_dwpack:archive'
VARIANT = 'dw-pack-divide-huffman-v1'
HEADER = Struct('<8s3I')
ROW = Struct('<2I260s5I')
PAYLOAD_FIELDS = Struct('<4I')
MAX_SOURCE = 2**32 - 1
MAX_COUNT = 32768
CHUNK = 1024 * 1024


def fail(code, message):
    raise GameAssetError(code, message)


def size(stream):
    return stream.seek(0, 2)


def exact(stream, amount):
    data = stream.read(amount)
    if type(data) is not bytes or len(data) != amount:
        fail('stream', 'DW_PACK stream ended early')
    return data


def alias(left, right):
    if left is right:
        return True
    try:
        return os.path.samestat(os.fstat(left.fileno()), os.fstat(right.fileno()))
    except (AttributeError, OSError, ValueError):
        return False


def put(stream, data):
    if stream.write(data) != len(data):
        fail('stream', 'DW_PACK output write was incomplete')


def copy(source, output, count):
    for offset in range(0, count, CHUNK):
        put(output, exact(source, min(CHUNK, count - offset)))


@dataclass(frozen=True, slots=True)
class Slot:
    name: str
    record: int
    offset: int
    stored: int
    expanded: int
    compressed: int


def directory(stream):
    count_bytes = size(stream)
    if not HEADER.size <= count_bytes <= MAX_SOURCE:
        fail('limit', 'DW_PACK archive exceeds the source byte budget')
    stream.seek(0)
    header = exact(stream, HEADER.size)
    magic, _, count, _ = HEADER.unpack(header)
    if magic != b'DW_PACK\0' or not 1 <= count <= MAX_COUNT:
        fail('variant', 'Expected a bounded DW_PACK member directory')
    table = exact(stream, ROW.size * count)
    base = HEADER.size + len(table)
    entries, names = [], set()
    for i in range(count):
        _, _, field, _, stored, expanded, compressed, relative = ROW.unpack_from(table, ROW.size * i)
        encoded = field.split(b'\0', 1)[0]
        try:
            name = encoded.decode('ascii')
        except UnicodeDecodeError:
            try:
                name = encoded.decode('cp932')
            except UnicodeDecodeError as error:
                raise GameAssetError('variant', 'Unknown DW_PACK path encoding') from error
        name = name.replace('\\', '/')
        actual = stored if compressed else expanded
        if (not name or name.casefold() in names or any(ord(c) < 32 or c in ':<>"|?*' for c in name)
                or any(p in ('', '.', '..') for p in name.split('/'))
                or compressed not in (0, 1) or not 1 <= actual <= MAX_BYTES
                or not 1 <= expanded <= MAX_BYTES or relative + actual > count_bytes - base):
            fail('variant', 'Invalid DW_PACK path, compression flag or member range')
        names.add(name.casefold())
        entries.append(Slot(name, HEADER.size + ROW.size * i + 272, base + relative,
                            actual, expanded, compressed))
    intervals = sorted((entry.offset, entry.offset + entry.stored) for entry in entries)
    if any(a[1] > b[0] for a, b in zip(intervals, intervals[1:])):
        fail('bounds', 'DW_PACK member extents overlap')
    return entries, base, (count_bytes, sha256(header + table).digest())


def index_entries(entries, state):
    return ArchiveIndex(ID, tuple(ArchiveMember(f'member-{i:05d}', entry.name, entry.expanded)
                                  for i, entry in enumerate(entries)), state)


def member_data(source, slot):
    source.seek(slot.offset)
    raw = exact(source, slot.stored)
    return decompress(raw, slot.expanded) if slot.compressed else raw


class DwPackArchive:
    api_version = 1
    batch_read_api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit DW_PACK Huffman variant')

    def inspect(self, source, config):
        self.validate_config(config)
        entries, _, state = directory(source)
        return index_entries(entries, state)

    def checked(self, source, index, config):
        self.validate_config(config)
        entries, base, state = directory(source)
        fresh = index_entries(entries, state)
        if type(index) is not ArchiveIndex or fresh != index or fresh.state != index.state:
            fail('conflict', 'DW_PACK source directory changed')
        return dict(zip((member.key for member in fresh.members), entries, strict=True)), base, state

    def read_member(self, source, index, key, output, config):
        @contextmanager
        def target(_key):
            yield output
        self.read_members(source, index, (key,), target, config)

    def read_members(self, source, index, keys, open_output, config):
        entries, _, _ = self.checked(source, index, config)
        if (type(keys) is not tuple or len(keys) > len(entries)
                or any(type(key) is not str or key not in entries for key in keys)
                or len(set(keys)) != len(keys)):
            fail('members', 'Expected unique indexed DW_PACK member keys')
        for key in keys:
            data = member_data(source, entries[key])
            with open_output(key) as target:
                if alias(source, target) or size(target):
                    fail('stream', 'DW_PACK member output must be empty and distinct')
                for offset in range(0, len(data), CHUNK):
                    put(target, data[offset:offset + CHUNK])

    def rebuild(self, source, index, replacements, output, config):
        entries, base, (total, _) = self.checked(source, index, config)
        if (alias(source, output) or size(output) or not isinstance(replacements, Mapping)
                or len(replacements) > len(entries)):
            fail('stream', 'DW_PACK rebuild requires distinct output and indexed replacements')
        for key, stream in replacements.items():
            if type(key) is not str or key not in entries or alias(stream, source) or alias(stream, output):
                fail('stream', 'Unknown or aliased DW_PACK replacement')
        source.seek(0)
        copy(source, output, total)
        for key, stream in replacements.items():
            expanded = size(stream)
            if not 1 <= expanded <= MAX_BYTES:
                fail('limit', 'DW_PACK replacement exceeds its native byte budget')
            stream.seek(0)
            data = exact(stream, expanded)
            slot = entries[key]
            if expanded == slot.expanded and data == member_data(source, slot):
                continue
            packed = compress(data) if slot.compressed else data
            if total + len(packed) > MAX_SOURCE:
                fail('limit', 'DW_PACK rebuild exceeds its native byte budget')
            put(output, packed)
            output.seek(slot.record)
            put(output, PAYLOAD_FIELDS.pack(len(packed), expanded, slot.compressed, total - base))
            total += len(packed)
            output.seek(total)
