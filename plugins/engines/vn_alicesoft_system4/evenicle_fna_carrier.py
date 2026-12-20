# SPDX-License-Identifier: GPL-3.0-only
"""Read and replace fixed-geometry glyph bitmaps in the Evenicle FNA bank."""
from dataclasses import dataclass
from struct import Struct, pack_into
from zlib import compress, decompressobj


HEADER = Struct('<4sIII')
WORD = Struct('<I')
FACE = Struct('<III')
GLYPH = Struct('<HII')
MAX_FILE = 16 * 1024**2
FACES = (8, 6, 6)


@dataclass(frozen=True)
class Glyph:
    key: tuple
    index_point: int
    width: int
    height: int
    start: int
    extent: int

    @property
    def stride(self):
        return ((self.width + 31) // 32) * 4

    @property
    def capacity(self):
        return self.stride * self.height


def require(condition, message):
    if not condition:
        raise ValueError(message)


def index(raw):
    require(type(raw) is bytes and HEADER.size + 8 <= len(raw) <= MAX_FILE, 'FNA file exceeds bounds')
    tag, reserved, size, index_end = HEADER.unpack_from(raw)
    require((tag, reserved, size) == (b'FNA\0', 0, len(raw)), 'Unsupported FNA header')
    require(HEADER.size + 8 < index_end < size, 'Invalid FNA index extent')
    count, = WORD.unpack_from(raw, HEADER.size)
    require(count == len(FACES), 'Unexpected Evenicle font family count')
    position = HEADER.size + WORD.size
    metrics = {}
    slots = {}
    for font, expected in enumerate(FACES):
        require(position + WORD.size <= index_end, 'Truncated FNA font header')
        faces, = WORD.unpack_from(raw, position)
        position += WORD.size
        require(faces == expected, 'Unexpected Evenicle font face count')
        for face in range(faces):
            require(position + FACE.size <= index_end, 'Truncated FNA face header')
            height, metric, glyph_count = FACE.unpack_from(raw, position)
            position += FACE.size
            require(0 < height <= 512 and glyph_count == 1376, 'Unsupported font height or glyph inventory')
            require(position + glyph_count*GLYPH.size <= index_end, 'Truncated FNA glyph index')
            metrics[font, face] = (height, metric, glyph_count)
            for slot in range(glyph_count):
                width, start, length = GLYPH.unpack_from(raw, position)
                require(0 < width <= 512 and bool(start) == bool(length), 'Invalid FNA bitmap descriptor')
                require(not start or index_end <= start < start+length <= size, 'FNA glyph points outside bitmap data')
                key = (font, face, slot)
                slots[key] = Glyph(key, position, width, height, start, length)
                position += GLYPH.size
    require(position == index_end, 'FNA index contains unclaimed bytes')
    data = sorted((slot.start, slot.start+slot.extent) for slot in slots.values() if slot.start)
    require(bool(data) and data[0][0] == index_end and data[-1][1] == size, 'FNA bitmap bounds disagree')
    require(all(left[1] == right[0] for left,right in zip(data, data[1:])), 'FNA bitmaps overlap or have gaps')
    return index_end, metrics, slots


def bitmap(raw, glyph):
    require(bool(glyph.start), 'FNA slot has no stored bitmap')
    decoder = decompressobj()
    data = decoder.decompress(raw[glyph.start:glyph.start+glyph.extent], glyph.capacity + 1)
    require(len(data) <= glyph.capacity and decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail,
            'FNA glyph does not decode into its bounded bitmap')
    return data.ljust(glyph.capacity, b'\0'), len(data)


def render(raw, replacements):
    end, _, slots = index(raw)
    require(replacements.keys() <= slots.keys(), 'Glyph does not exist in this FNA file')
    edited = {}
    for key, replacement in replacements.items():
        glyph = slots[key]
        require(type(replacement) is bytes and len(replacement) == glyph.capacity,
                'FNA glyph replacement changes the native geometry')
        before, _ = bitmap(raw, glyph)
        visible_bytes, partial = divmod(glyph.width, 8)
        for row in range(0, glyph.capacity, glyph.stride):
            tail = row + visible_bytes
            if partial:
                # Keep the unused low bits of the final partially visible byte.
                require(((replacement[tail] ^ before[tail]) & ((1 << (8 - partial)) - 1)) == 0,
                        'FNA glyph replacement changes the row padding bits')
                tail += 1
            require(replacement[tail:row+glyph.stride] == before[tail:row+glyph.stride],
                    'FNA glyph replacement changes row padding bytes')
        if replacement != before:
            edited[key] = compress(replacement, level=9)
    if not edited:
        return raw
    output = bytearray(raw[:end])
    for glyph in sorted((item for item in slots.values() if item.start), key=lambda item:item.start):
        data = edited.get(glyph.key)
        if data is None:
            data = raw[glyph.start:glyph.start+glyph.extent]
        pack_into('<II', output, glyph.index_point+2, len(output), len(data))
        output.extend(data)
    pack_into('<I', output, 8, len(output))
    require(len(output) <= MAX_FILE, 'Edited FNA file exceeds its maximum size')
    return bytes(output)
