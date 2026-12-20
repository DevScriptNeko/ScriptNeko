"""Root Letter Unity 5.3 streamed Texture2D native views.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import dataclass
from struct import Struct

from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame, decode_png_rgba,
                             encode_rgba_png, decode_bc1_rgba, decode_bc3_rgba,
                             encode_bc1_indices, encode_bc3_palette_indices)

from .serialized import Reader
from .texture import native, rgba, string

ID = 'vn_unity_container:root-letter-texture'
VARIANT = 'root-letter-texture2d-stream-v1'
NATIVE_PATH = 'resources.assets.resS'
PROJECT = Struct('<8s4I')
MARKER = b'SN-RLTEX'
MAX_NATIVE = 64 * 1024 * 1024
TILE = 2048
FORMATS = {3: 3, 4: 4, 5: 4, 7: 2, 10: 8, 12: 16}


def fail(code, message):
    raise GameAssetError(code, message)


def level_size(width, height, mode):
    if mode in (10, 12):
        return ((width + 3) // 4) * ((height + 3) // 4) * FORMATS[mode]
    return width * height * FORMATS[mode]


def levels(width, height, mode, mip_count):
    if (not 1 <= width <= 8192 or not 1 <= height <= 8192 or width * height > 16_000_000
            or mode not in FORMATS or not 1 <= mip_count <= max(width, height).bit_length()):
        fail('variant', 'Root Letter native texture dimensions, mode or mip count are unsupported')
    at = 0
    for i in range(mip_count):
        w, h = max(1, width >> i), max(1, height >> i)
        length = level_size(w, h, mode)
        yield at, length, w, h
        at += length


@dataclass(frozen=True, slots=True)
class Streamed:
    name: str
    offset: int
    length: int
    header: bytes
    inline: bool = False


def streamed(raw, stream_size, expected_path=NATIVE_PATH, *, allow_inline=False):
    r = Reader(raw, 0)
    name = string(r)
    w, h, total, mode, mips = (r.number('I') for _ in range(5))
    r.boolean()
    r.boolean()
    r.align()
    images, dimensions = r.number('I'), r.number('I')
    r.take(24)
    inline = r.number('I')
    if inline:
        pixel_start = r.pos
        end = pixel_start + inline
        if (not allow_inline or images != 1 or dimensions != 2 or total != inline
                or end > len(raw) or len(raw) - end not in (-end % 4, -end % 4 + 12) or any(raw[end:])
                or sum(length for _, length, _, _ in levels(w, h, mode, mips)) != inline):
            fail('variant', 'Unity v15 Texture2D has an unknown inline payload')
        return Streamed(name, pixel_start, inline, PROJECT.pack(MARKER, w, h, mode, mips), True)
    offset, length = r.number('I'), r.number('I')
    path = string(r)
    if images == offset == length == inline == 0 and not path and r.pos == len(raw):
        return None
    if (inline or images != 1 or dimensions != 2 or path != expected_path or r.pos != len(raw)
            or not 1 <= length <= MAX_NATIVE or offset + length > stream_size or total != length):
        fail('variant', 'Root Letter Texture2D has an unknown native stream descriptor')
    if sum(length for _, length, _, _ in levels(w, h, mode, mips)) != length:
        fail('bounds', 'Root Letter Texture2D stream size differs from its native mip levels')
    return Streamed(name, offset, length, PROJECT.pack(MARKER, w, h, mode, mips))


def projection(raw):
    if type(raw) is not bytes or not PROJECT.size < len(raw) <= MAX_NATIVE + PROJECT.size:
        fail('bounds', 'Root Letter texture projection exceeds its native byte budget')
    marker, w, h, mode, mips = PROJECT.unpack_from(raw)
    if marker != MARKER:
        fail('variant', 'Root Letter texture requires its native stream projection')
    layout = tuple(levels(w, h, mode, mips))
    if sum(length for _, length, _, _ in layout) != len(raw) - PROJECT.size:
        fail('bounds', 'Root Letter texture projection differs from its native mip extents')
    return mode, layout


def pixels(raw, mode, width, height):
    if mode == 10:
        return decode_bc1_rgba(raw, width, height)
    if mode == 12:
        return decode_bc3_rgba(raw, width, height)
    if mode == 7:
        return rgb565(raw)
    return rgba(raw, mode)


def rebuilt(original, rgba_bytes, mode, width, height):
    if mode == 10:
        return encode_bc1_indices(original, width, height, rgba_bytes)
    if mode == 12:
        return encode_bc3_palette_indices(original, width, height, rgba_bytes)
    if mode == 7:
        return encode_565(rgba_bytes)
    return native(rgba_bytes, mode)


RGB565 = Struct('<H')


def rgb565(raw):
    out = bytearray(len(raw) * 2)
    for i, (pixel,) in enumerate(RGB565.iter_unpack(raw)):
        r, g, b = (pixel >> 11) & 31, (pixel >> 5) & 63, pixel & 31
        out[4*i:4*i + 4] = bytes(((r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2), 255))
    return bytes(out)


def encode_565(rgba_bytes):
    out = bytearray(len(rgba_bytes) // 2)
    for i in range(0, len(rgba_bytes), 4):
        r, g, b, a = rgba_bytes[i:i + 4]
        r5, g6, b5 = r >> 3, g >> 2, b >> 3
        if (a != 255 or r != ((r5 << 3) | (r5 >> 2)) or g != ((g6 << 2) | (g6 >> 4))
                or b != ((b5 << 3) | (b5 >> 2))):
            fail('representability', 'RGB565 edits must preserve its exact native channel resolution')
        RGB565.pack_into(out, i // 2, (r5 << 11) | (g6 << 5) | b5)
    return bytes(out)


class RootLetterTexture:
    api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit Root Letter streamed native Texture2D variant')

    def decode(self, raw, config):
        self.validate_config(config)
        mode, layout = projection(raw)
        frames, views = [], []
        for level, (start, length, w, h) in enumerate(layout):
            start += PROJECT.size
            data = pixels(raw[start:start + length], mode, w, h)
            for y in range(0, h, TILE):
                for x in range(0, w, TILE):
                    width, height = min(TILE, w - x), min(TILE, h - y)
                    view = b''.join(data[((h - 1 - y - row) * w + x) * 4:
                                         ((h - 1 - y - row) * w + x + width) * 4] for row in range(height))
                    key = f'mip-{level:02d}-x{x:04d}-y{y:04d}'
                    frames.append(ImageFrame(key, encode_rgba_png(width, height, view), width, height))
                    views.append((level, x, y))
        return ImageDocument(self.codec_id, raw, tuple(frames), tuple(views))

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            fail('contract', 'Expected an inspected Root Letter texture and frame mapping')
        original = self.decode(document.raw, config)
        if original != document or original.state != document.state:
            fail('snapshot', 'Root Letter texture differs from the native projection')
        known = {frame.frame_id: (frame, view) for frame, view in zip(original.frames, original.state, strict=True)}
        if set(replacements) - known.keys():
            fail('unknown_frame', 'Root Letter replacement refers to an absent native view')
        mode, layout = projection(original.raw)
        edits = {}
        for key, replacement in replacements.items():
            frame, (level, x, y) = known[key]
            width, height, data = decode_png_rgba(replacement)
            if (width, height) != (frame.width, frame.height):
                fail('geometry', 'Root Letter edits must preserve native mip/tile dimensions')
            if data == decode_png_rgba(frame.png)[2]:
                continue
            start, length, w, h = layout[level]
            start += PROJECT.size
            if level not in edits:
                edits[level] = bytearray(pixels(original.raw[start:start + length], mode, w, h))
            for row in range(height):
                at = ((h - 1 - y - row) * w + x) * 4
                edits[level][at:at + width * 4] = data[row * width * 4:(row + 1) * width * 4]
        if not edits:
            return original.raw
        output = bytearray(original.raw)
        for level, data in edits.items():
            start, length, w, h = layout[level]
            start += PROJECT.size
            output[start:start + length] = rebuilt(original.raw[start:start + length], bytes(data), mode, w, h)
        return bytes(output)
