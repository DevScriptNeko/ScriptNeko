# SPDX-License-Identifier: GPL-3.0-only
"""Exact table indices and source-authored names for the plain Steam release."""

from collections import defaultdict
from dataclasses import dataclass
from struct import Struct, pack_into, unpack_from
from zlib import crc32

from .story_wire import WireError, cstring, require


TBL_HEADER = Struct('<4sI')
DESCRIPTOR = Struct('<64s4I')
LIMIT = 16 * 1024**2
NO_ACTOR = {65533, 65534, 65535}


@dataclass(frozen=True)
class Table:
    name: str
    at: int
    stride: int
    rows: int

    @property
    def end(self):
        return self.at + self.stride * self.rows


def index(raw):
    require(TBL_HEADER.size <= len(raw) <= LIMIT, 'Table input is outside its bound')
    magic, count = TBL_HEADER.unpack_from(raw)
    end = TBL_HEADER.size + count * DESCRIPTOR.size
    require(magic == b'#TBL' and 0 <= count <= 4096 and end <= len(raw), 'Unsupported native table index')
    found = []
    for block, checksum, at, stride, rows in DESCRIPTOR.iter_unpack(raw[TBL_HEADER.size:end]):
        name, sep, padding = block.partition(b'\0')
        require(bool(name) and sep and not any(padding) and checksum == (crc32(name) ^ 0xffffffff), 'Table name or checksum differs')
        section = Table(name.decode('utf-8'), at, stride, rows)
        require(section.end <= len(raw) and (not rows or stride > 0 and end <= at), 'Table section exceeds the native extent')
        found.append(section)
    positive = sorted((row for row in found if row.rows), key=lambda row: row.at)
    require(all(left.end <= right.at for left, right in zip(positive, positive[1:])), 'Populated tables overlap')
    return tuple(found)


def exact(raw, name, stride):
    entries = index(raw)
    require(len(entries) == 1 and entries[0].name == name and entries[0].stride == stride,
            'Native table does not match the qualified schema')
    return entries[0]


def row_string(raw, table, offset):
    target, = unpack_from('<Q', raw, offset)
    require(table.end <= target < len(raw), 'Native string points into the fixed table')
    return cstring(raw, target)


def names(raw):
    table = exact(raw, 'NameTableData', 104)
    groups = defaultdict(set)
    for row in range(table.at, table.end, table.stride):
        identity, = unpack_from('<Q', raw, row)
        require(identity < 2**32, 'Name table actor exceeds the exact integer range')
        name = row_string(raw, table, row + 8)
        if name and identity not in NO_ACTOR:
            groups[identity].add(name)
    unique = {key: next(iter(values)) for key, values in groups.items() if len(values) == 1}
    return unique, {key for key, values in groups.items() if len(values) != 1}


def voice_keys(raw):
    table = exact(raw, 'VoiceTableData', 40)
    result = defaultdict(set)
    for row in range(table.at, table.end, table.stride):
        identity, = unpack_from('<I', raw, row)
        name = row_string(raw, table, row + 8)
        result[identity].add(name)
    return dict(result)


@dataclass(frozen=True)
class ActiveVoice:
    row: int
    native_id: int
    actors: tuple[int, ...]
    subtitle: str


def active_voice(raw):
    table = exact(raw, 'ActiveVoiceTableData', 128)
    entries = []
    for index_, at in enumerate(range(table.at, table.end, table.stride)):
        identity, actors_from, count = unpack_from('<QQI', raw, at)
        require(count <= 64 and table.end <= actors_from <= len(raw) - 2 * count, 'Voice actor list exceeds its bounds')
        actors = unpack_from(f'<{count}H', raw, actors_from)
        subtitle = row_string(raw, table, at + 112)
        entries.append(ActiveVoice(index_, identity, actors, subtitle))
    return tuple(entries)


def replace_active_voice(raw, captions):
    entries = active_voice(raw)
    require(captions.keys() <= {entry.row for entry in entries if entry.subtitle.strip()}, 'Unknown native active voice row')
    table = exact(raw, 'ActiveVoiceTableData', 128)
    edited = bytearray(raw)
    for entry in entries:
        if entry.row not in captions or captions[entry.row] == entry.subtitle:
            continue
        value = captions[entry.row]
        if not isinstance(value, str) or not value.strip() or '\0' in value:
            raise WireError('Invalid native subtitle')
        text = value.encode('utf-8')
        require(len(text) < 64 * 1024 and len(edited) + len(text) + 1 <= LIMIT, 'Native subtitle exceeds its bounded size')
        pack_into('<Q', edited, table.at + entry.row * table.stride + 112, len(edited))
        edited.extend(text + b'\0')
    fresh = active_voice(bytes(edited))
    require([(row.native_id, row.actors, row.subtitle) for row in fresh] ==
            [(row.native_id, row.actors, captions.get(row.row, row.subtitle)) for row in entries], 'Fresh native subtitle differs')
    return bytes(edited)
