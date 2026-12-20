# SPDX-License-Identifier: GPL-3.0-only
"""Fixed-layout FVP release ANI cursor, based on independently verified RIFF facts.

Microsoft 1994 Multimedia Data Standards Update: https://billposer.org/Linguistics/Computation/riffnew.pdf
This adapter uses inert parsing and preserves the pinned title-specific RIFF extent convention.
"""
from collections.abc import Mapping
from struct import Struct

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


CODEC_ID = 'vn_fvp_plain:ani-cur32-indexed'
CONFIG = {'variant': 'riff-acon-32px-fixed-indexed-cursor-v1'}
RIFF = Struct('<4sI4s')
CHUNK = Struct('<4sI')
INFO = Struct('<9I')
CUR = Struct('<3H4B2H2I')
DIB = Struct('<IiiHHIIiiII')


def fail(code, problem):
    raise GameAssetError(code, problem)


def chunks(raw, start, end):
    while start < end:
        if start + CHUNK.size > end:
            fail('structure', 'ANI chunk header exceeds its parent')
        kind, length = CHUNK.unpack_from(raw, start)
        position = start + CHUNK.size
        stop = position + length
        following = stop + (length & 1)
        if following > end or (length & 1 and raw[stop]):
            fail('structure', 'ANI chunk extent or padding is invalid')
        yield kind, position, stop
        start = following


def native_frames(raw):
    if type(raw) is not bytes or not 68 <= len(raw) <= 64 * 1024:
        fail('limit', 'Expected a bounded cursor container')
    # This edition's RIFF field counts four extra bytes. The physical top-level
    # chunk listing closes exactly at EOF and exports retain the original field.
    if RIFF.unpack_from(raw) != (b'RIFF', len(raw) - 4, b'ACON'):
        fail('structure', 'Expected the exact local ACON length convention')
    rows = tuple(chunks(raw, RIFF.size, len(raw)))
    if tuple(row[0] for row in rows) != (b'anih', b'LIST'):
        fail('variant', 'Only an ANI header with one embedded frame list is qualified')
    (_, head, end), (_, listing, last) = rows
    if end - head != INFO.size or raw[listing:listing + 4] != b'fram':
        fail('variant', 'ANI metadata or frame list is unqualified')
    cb, frames, steps, width, height, bit_depth, planes, delay, flags = INFO.unpack_from(raw, head)
    if ((cb, width, height, bit_depth, planes, flags) != (INFO.size, 0, 0, 0, 0, 1)
            or not 1 <= frames == steps <= 16 or not 1 <= delay <= 60):
        fail('variant', 'Expected a fixed-order palette cursor animation')
    native = []
    for kind, start, stop in chunks(raw, listing + 4, last):
        if kind != b'icon' or stop - start != 2238:
            fail('variant', 'Only a single 32-pixel CUR frame payload is qualified')
        reserved, resource_type, images, cx, cy, colors, zero, hit_x, hit_y, size, offset = CUR.unpack_from(raw, start)
        if ((reserved, resource_type, images, cx, cy, colors, zero, size, offset) != (0, 2, 1, 32, 32, 0, 0, 2216, CUR.size)
                or not 0 <= hit_x < 32 or not 0 <= hit_y < 32):
            fail('variant', 'Unqualified CUR directory or cursor hotspot')
        bitmap = start + offset
        if DIB.unpack_from(raw, bitmap) != (40, 32, 64, 1, 8, 0, 1152, 0, 0, 256, 0):
            fail('variant', 'Expected BI_RGB with the qualified 256-entry palette')
        palette_at = bitmap + DIB.size
        raster = palette_at + 1024
        mask = raster + 1024
        palette = tuple((red, green, blue) for blue, green, red, _ in
                        Struct('<4B').iter_unpack(raw[palette_at:raster]))
        if any(raw[palette_at + 3:raster:4]) or mask + 128 != stop:
            fail('variant', 'CUR palette flags or final mask extent are unqualified')
        transparency = bytearray(1024)
        for ordinal in range(1024):
            row, x = divmod(ordinal, 32)
            bit = (raw[mask + 4 * row + x // 8] >> (7 - x % 8)) & 1
            if bit and palette[raw[raster + ordinal]] != (0, 0, 0):
                fail('nonrepresentable', 'The CUR mask uses a legacy XOR screen effect')
            transparency[ordinal] = bit
        native.append((raster, palette, bytes(transparency), (hit_x, hit_y), delay))
    if len(native) != frames:
        fail('structure', 'ANI metadata and physical frame count disagree')
    return tuple(native)


def row_offset(top_index):
    row, x = divmod(top_index, 32)
    return (31 - row) * 32 + x


class IndexedAni:
    api_version = 1
    version = '1.0.0'
    codec_id = CODEC_ID
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the explicit fixed indexed CUR variant')

    def decode(self, raw, config):
        self.validate_config(config)
        frames = []
        for i, (raster, palette, transparency, _, _) in enumerate(native_frames(raw)):
            rgba = bytearray()
            for pixel in range(1024):
                at = row_offset(pixel)
                rgba.extend((*palette[raw[raster + at]], 0 if transparency[at] else 255))
            view = encode_rgba_png(32, 32, bytes(rgba))
            frames.append(ImageFrame(f'frame-{i:04d}', view, 32, 32))
        return ImageDocument(CODEC_ID, raw, tuple(frames))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            fail('contract', 'Expected an original ANI snapshot and a frame mapping')
        before = self.decode(document.raw, config)
        frames = {frame.frame_id: frame for frame in before.frames}
        if before != document or set(replacements) - frames.keys():
            fail('contract', 'Invalid ANI frame selection or snapshot')
        output = bytearray(before.raw)
        for (raster, palette, transparency, _, _), frame in zip(native_frames(before.raw), before.frames, strict=True):
            if frame.frame_id not in replacements:
                continue
            width, height, rgba = decode_png_rgba(replacements[frame.frame_id])
            if (width, height) != (32, 32):
                fail('nonrepresentable', 'ANI cursor frames must retain 32 by 32 pixels')
            available = {rgb: index for index, rgb in reversed(tuple(enumerate(palette)))}
            for pixel in range(1024):
                color = tuple(rgba[pixel * 4:pixel * 4 + 3])
                at = row_offset(pixel)
                alpha = rgba[pixel * 4 + 3]
                if alpha != (0 if transparency[at] else 255):
                    fail('nonrepresentable', 'ANI frame opacity mask must stay unchanged')
                old_index = before.raw[raster + at]
                if color != palette[old_index]:
                    if transparency[at] or color not in available:
                        fail('nonrepresentable', 'ANI only edits visible pixels to their original palette colors')
                    output[raster + at] = available[color]
        return bytes(output)

