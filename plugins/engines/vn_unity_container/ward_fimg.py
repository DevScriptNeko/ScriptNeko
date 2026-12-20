# SPDX-License-Identifier: GPL-3.0-only
"""Read and edit exact bitmap extents in the two Ward fimg TextAssets."""
from dataclasses import dataclass
from struct import Struct, unpack_from

from scriptneko.sdk import GameAssetError


NAMES = frozenset(('FontImage_FTT_RodinNTLG_DB', 'FontImage_DotGothic12M'))
HEADER = Struct('<4sHHII')
GLYPH = Struct('<6HI')
MAX_OBJECT = 16 * 1024**2


def fail(message):
    raise GameAssetError('fimg', message)


@dataclass(frozen=True, slots=True)
class Glyph:
    code_unit: int
    draw_x: int
    draw_y: int
    advance_x: int
    width: int
    height: int
    offset: int

    @property
    def size(self):
        return self.width * self.height


@dataclass(frozen=True, slots=True)
class Font:
    native: bytes
    name: str
    image_start: int
    image_size: int
    glyphs: tuple[Glyph, ...]


def decode(raw):
    if type(raw) is not bytes or not 32 <= len(raw) <= MAX_OBJECT:
        fail('Expected bounded immutable native TextAsset bytes')
    name_size, = unpack_from('<I', raw)
    if not 1 <= name_size <= 64:
        fail('Unknown font TextAsset name length')
    field = (name_size + 7) & ~3
    if field + 4 + HEADER.size > len(raw) or any(raw[4 + name_size:field]):
        fail('Invalid font TextAsset alignment')
    try:
        name = raw[4:4 + name_size].decode('ascii')
    except UnicodeDecodeError as error:
        raise GameAssetError('fimg', 'Unknown font TextAsset name encoding') from error
    if name not in NAMES:
        fail('Unknown Ward font TextAsset name')
    payload_size, = unpack_from('<I', raw, field)
    payload = field + 4
    body_end = payload + payload_size
    if (body_end + (-payload_size) % 4 + 4 != len(raw) or any(raw[body_end:])
            or payload_size < HEADER.size):
        fail('Invalid font TextAsset payload bounds or native suffix')
    magic, font_size, count, image_offset, image_size = HEADER.unpack_from(raw, payload)
    if (magic != b'fimg' or font_size != 48 or not 1 <= count <= 8192
            or image_offset != HEADER.size + count * GLYPH.size
            or image_offset + image_size != payload_size):
        fail('Unknown Ward font payload header or glyph table extent')
    table_start = payload + HEADER.size
    image_start = payload + image_offset
    glyphs = tuple(Glyph(*fields) for fields in GLYPH.iter_unpack(raw[table_start:image_start]))
    if (len({glyph.code_unit for glyph in glyphs}) != count
            or any(glyph.width > 256 or glyph.height > 256 for glyph in glyphs)):
        fail('Duplicate glyph code unit or unsupported bitmap geometry')
    cursor = 0
    for start, end in sorted((glyph.offset, glyph.offset + glyph.size) for glyph in glyphs):
        if start != cursor or not start <= end <= image_size:
            fail('Font bitmap ranges are overlapping, discontinuous or out of bounds')
        cursor = end
    if cursor != image_size:
        fail('Font bitmap table does not cover its full pixel data')
    return Font(raw, name, image_start, image_size, glyphs)

