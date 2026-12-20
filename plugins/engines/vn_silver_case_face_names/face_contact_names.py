# SPDX-License-Identifier: GPL-3.0-only
"""Detached payload reader for the stock Silver Case FaceManager components."""

from dataclasses import dataclass
from struct import pack, unpack_from
from unicodedata import category

from plugins.vn_unity_container.v15_wire import Reader, Refusal, need

PATHS = frozenset((13643, 13644, 13645, 13646, 13647, 13648, 13649,
                   14158, 14940, 15125, 15126, 15449, 17252, 17337))
MONO_SCRIPT = 1613


@dataclass(frozen=True)
class Face:
    tag: str
    name_ja: str
    name_en: str
    sprite: tuple[int, int]
    native_render_settings: bytes
    en_begin: int
    en_end: int


def native_string(reader):
    size = reader.count(1024)
    value = reader.take(size).decode('utf-8', 'strict')
    need(not any(reader.align()), 'unaligned_face_label')
    return value


def parse(raw):
    if type(raw) is not bytes or not 36 <= len(raw) <= 64 * 1024:
        raise Refusal('face_component_bytes')
    reader = Reader(raw, base=0)
    need(reader.number('i') == 0 and reader.number('q') > 0, 'face_owner')
    need(reader.take(4) == b'\x01\0\0\0', 'face_component_enabled')
    need(reader.number('i') == 1 and reader.number('q') == MONO_SCRIPT, 'face_script')
    need(native_string(reader) == '', 'face_component_name')
    records = []
    for _ in range(reader.count(32)):
        tag = native_string(reader)
        need(bool(tag) and tag.isascii() and all(32 < ord(c) < 127 for c in tag), 'face_tag')
        sprite = (reader.number('i'), reader.number('q'))
        name_ja = native_string(reader)
        en_begin = reader.pos
        name_en = native_string(reader)
        en_end = reader.pos
        settings = reader.take(36)
        auto, _, lock, _, _, _, _, window, mode = unpack_from('<iii4fii', settings)
        need(auto in (0, 1) and lock in (0, 1) and 0 <= window <= 3 and 0 <= mode <= 4, 'face_render_settings')
        records.append(Face(tag, name_ja, name_en, sprite, settings, en_begin, en_end))
    need(records and len({face.tag for face in records}) == len(records), 'face_unique_tags')
    need(native_string(reader) == '' and reader.pos == len(raw), 'face_old_tag')
    return tuple(records)


def native_label(value):
    if type(value) is not str or not value.strip() or any(category(char).startswith('C') for char in value):
        raise Refusal('face_label_visible_text')
    payload = value.encode('utf-8')
    need(len(payload) <= 1024, 'face_label_size')
    return pack('<I', len(payload)) + payload + b'\0' * (-len(payload) % 4)


def rebuild(objects, edits, external_titles=()):
    """Change linked source spellings together, preserving title equality and actor keys."""
    need(frozenset(objects) == PATHS, 'face_component_roster')
    parsed = {path: parse(raw) for path, raw in objects.items()}
    titles = {face.name_en for rows in parsed.values() for face in rows if face.name_en}
    need(set(edits) <= titles, 'face_label_unknown')
    destinations = {source: edits.get(source, source) for source in titles}
    need(len(set(destinations.values())) == len(titles), 'face_label_collision')
    outsiders = frozenset(external_titles)
    need(not any(before != after and (before in outsiders or after in outsiders)
                 for before, after in destinations.items()), 'face_external_label_alias')

    result = {}
    for path, raw in objects.items():
        pieces, offset = [], 0
        for row in parsed[path]:
            if row.name_en not in edits or edits[row.name_en] == row.name_en:
                continue
            pieces.extend((raw[offset:row.en_begin], native_label(edits[row.name_en])))
            offset = row.en_end
        result[path] = b''.join((*pieces, raw[offset:]))
    return result
