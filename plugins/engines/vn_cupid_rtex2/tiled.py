# SPDX-License-Identifier: GPL-3.0-only
"""Two independent row-major RGBA tiles for an exact 4096-square RTEX tag 2."""
import struct
from collections.abc import Mapping
from hashlib import sha256
from scriptneko.sdk import ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png
from .common import check, pack, rz, OWNER

WIDTH = 4096
HEIGHT = 2048
TILE_BYTES = WIDTH * HEIGHT * 4
TILES = ('upper', 'lower')


def pixels(raw):
    check(type(raw) is bytes and 40 <= len(raw) <= 64 * 1024**2 and raw[:4] == b'RTEX')
    header = struct.unpack_from('<4H4I', raw, 8)
    check(header == (WIDTH, WIDTH, WIDTH, WIDTH, 32, len(raw) - 32, 2, WIDTH * 4))
    check(int.from_bytes(raw[34:38],'big') == TILE_BYTES * 2)
    result = rz(raw[32:])
    check(len(result) == TILE_BYTES * 2)
    return result


class TiledTexture:
    codec_id = OWNER + ':rtex2-4096'
    api_version = 1
    version = '1.0.0'
    can_write = True

    def validate_config(self, c):
        check(isinstance(c, Mapping) and not c)

    def decode(self, raw, c):
        self.validate_config(c)
        rgba = pixels(raw)
        frames = tuple(
            ImageFrame(name, encode_rgba_png(WIDTH, HEIGHT, rgba[i*TILE_BYTES:(i+1)*TILE_BYTES]), WIDTH, HEIGHT)
            for i, name in enumerate(TILES)
        )
        return ImageDocument(self.codec_id, raw, frames, sha256(raw).digest())

    def encode(self, doc, replacements, c):
        check(type(doc) is ImageDocument and isinstance(replacements, Mapping)
              and set(replacements) <= set(TILES))
        original = self.decode(doc.raw, c)
        check(original == doc and original.state == doc.state)
        if not replacements:
            return doc.raw
        revised = bytearray(pixels(doc.raw))
        changed = False
        for i, frame in enumerate(original.frames):
            if frame.frame_id not in replacements:
                continue
            png = replacements[frame.frame_id]
            check(type(png) is bytes)
            width, height, rgba = decode_png_rgba(png)
            check((width, height) == (WIDTH, HEIGHT) and len(rgba) == TILE_BYTES)
            start = i * TILE_BYTES
            if revised[start:start + TILE_BYTES] != rgba:
                revised[start:start + TILE_BYTES] = rgba
                changed = True
        if not changed:
            return doc.raw
        compressed = pack(revised)
        check(len(compressed) + 32 <= 64 * 1024**2)
        return doc.raw[:20] + struct.pack('<I', len(compressed)) + doc.raw[24:32] + compressed
