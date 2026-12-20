# SPDX-License-Identifier: GPL-3.0-only
"""Bounded FCV glyph records for the witnessed Falcom Windows font variant."""

from bisect import bisect_left
from dataclasses import astuple, dataclass
from struct import Struct, pack_into, unpack_from


HEADER = 40
ROW = Struct('<II8H')
PLANES = (0x100, 0x200)


@dataclass(frozen=True)
class Glyph:
    codepoint: int
    style: int
    x: int
    y: int
    width: int
    height: int
    plane: int
    spacing: int
    vertical: int
    advance: int


def inspect(raw, width, height):
    if len(raw) < HEADER or raw[:8] != b'FCV\0\x02\0\x20\0' or raw[32:36] != b'FLTI':
        raise ValueError('Expected the witnessed FCV header and glyph index')
    count = unpack_from('<I', raw, 8)[0]
    length = unpack_from('<I', raw, 36)[0]
    if not 0 < count <= 65536 or length != count * ROW.size or len(raw) != HEADER + length:
        raise ValueError('FCV glyph counts disagree with its physical extent')
    glyphs = tuple(Glyph(*values) for values in ROW.iter_unpack(raw[HEADER:]))
    previous = 0
    for glyph in glyphs:
        if (not previous < glyph.codepoint <= 0x10ffff or 0xd800 <= glyph.codepoint <= 0xdfff
                or glyph.style not in (0, 1, 2, 4) or glyph.plane not in PLANES
                or not 0 < glyph.width <= width - glyph.x or not 0 < glyph.height <= height - glyph.y):
            raise ValueError('FCV glyph identity or atlas rectangle is invalid')
        previous = glyph.codepoint
    return glyphs


def intersects(one, other):
    return (one.x < other.x + other.width and other.x < one.x + one.width
            and one.y < other.y + other.height and other.y < one.y + one.height and one.plane == other.plane)


def insert(raw, width, height, new):
    existing = inspect(raw, width, height)
    identities = [row.codepoint for row in existing]
    position = bisect_left(identities, new.codepoint)
    if position < len(identities) and identities[position] == new.codepoint:
        raise ValueError('FCV already describes that codepoint')
    if any(intersects(glyph, new) for glyph in existing):
        raise ValueError('FCV glyph overlaps an occupied rectangle in its atlas plane')
    at = HEADER + position * ROW.size
    result = bytearray(raw[:at] + ROW.pack(*astuple(new)) + raw[at:])
    pack_into('<I', result, 8, len(existing) + 1)
    pack_into('<I', result, 36, len(result) - HEADER)
    verified = inspect(bytes(result), width, height)
    if verified != existing[:position] + (new,) + existing[position:]:
        raise ValueError('The updated FCV glyph index differs from its declared edits')
    return bytes(result)
