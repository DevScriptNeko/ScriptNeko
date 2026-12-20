# SPDX-License-Identifier: GPL-3.0-only
"""Exact 4096x4096 BU133 BGRA TEX as four editor tiles below frame limits."""
from collections.abc import Mapping
from hashlib import sha256
from struct import unpack_from, pack
import zlib

from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame,
                            decode_png_rgba, encode_rgba_png)

CODEC_ID = 'vn_psychedelica_ashen_tex:large-tiled'
CONFIG = {'variant': 'ashen-bu133-zlib-bgra4096-tiled-v1'}
SIZE, TILE = 4096, 2048
PIXELS = SIZE * SIZE * 4
MAGIC = b'Texture' + b' ' * 13
PARTS = b'Parts' + b' ' * 15
ANIME = b'Anime' + b' ' * 15


def fail(code, message):
    raise GameAssetError(code, message)


def parse(raw):
    if type(raw) is not bytes or not 100 <= len(raw) <= 32 * 1024 * 1024:
        fail('limit', 'BU133 native source exceeds bounded variant')
    if raw[:4] != b'ZLIB':
        fail('variant', 'BU133 requires native ZLIB wrapper')
    expected, stored = unpack_from('<II', raw, 4)
    if expected != 67_109_008 or stored != len(raw) - 12:
        fail('variant', 'BU133 wrapper sizes differ from five installed members')
    decoder = zlib.decompressobj()
    body = decoder.decompress(raw[12:], expected + 1)
    if (len(body) != expected or not decoder.eof or decoder.unused_data
            or decoder.unconsumed_tail):
        fail('compression', 'BU133 ZLIB stream differs from exact native extent')
    if body[:20] != MAGIC or unpack_from('<IIIIHH', body, 20) != (
            40 + PIXELS, 0x4000, 0x08100000, PIXELS, SIZE, SIZE):
        fail('variant', 'BU133 requires exact BGRA4096 LE20 header')
    parts = 40 + PIXELS
    if body[parts:parts + 20] != PARTS:
        fail('variant', 'BU133 Parts section absent')
    part_size, count = unpack_from('<II', body, parts + 20)
    if count > 4096 or part_size != 28 + 32 * count:
        fail('bounds', 'BU133 Parts record geometry differs')
    anime = (parts + part_size + 7) // 8 * 8
    if (any(body[parts + part_size:anime]) or body[anime:anime + 20] != ANIME
            or unpack_from('<II', body, anime + 20) != (28, 0)):
        fail('variant', 'BU133 Anime section differs from empty witnessed form')
    if any(body[anime + 28:]) or len(body) - (anime + 28) > 15:
        fail('trailing', 'BU133 trailing native fields differ')
    return body, parts


def tile_rgba(body, tile_y, tile_x):
    rgba = bytearray(TILE * TILE * 4)
    for y in range(TILE):
        start = 40 + ((tile_y * TILE + y) * SIZE + tile_x * TILE) * 4
        row = body[start:start + TILE * 4]
        target = y * TILE * 4
        rgba[target:target + TILE * 4:4] = row[2::4]
        rgba[target + 1:target + TILE * 4:4] = row[1::4]
        rgba[target + 2:target + TILE * 4:4] = row[0::4]
        rgba[target + 3:target + TILE * 4:4] = row[3::4]
    return bytes(rgba)


class AshenLargeTiledTexture:
    api_version = 1
    codec_id = CODEC_ID
    version = '1.0.0'
    can_write = True
    parallel_decode = False

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select exact Ashen BU133 tiled variant')

    def decode(self, raw, config):
        self.validate_config(config)
        body, _ = parse(raw)
        frames = []
        for ty in range(2):
            for tx in range(2):
                name = f'tile-{ty}-{tx}'
                frames.append(ImageFrame(name, encode_rgba_png(TILE, TILE, tile_rgba(body, ty, tx)), TILE, TILE))
        return ImageDocument(self.codec_id, raw, tuple(frames), state=sha256(raw).hexdigest())

    def encode(self, document, replacements, config):
        self.validate_config(config)
        allowed = {f'tile-{y}-{x}' for y in range(2) for x in range(2)}
        if (type(document) is not ImageDocument or document.codec_id != self.codec_id
                or type(document.raw) is not bytes or len(document.frames) != 4
                or not isinstance(replacements, Mapping) or set(replacements) - allowed):
            fail('snapshot', 'BU133 document differs from native source contract')
        original = self.decode(document.raw, config)
        if document != original or document.frames != original.frames:
            fail('snapshot', 'BU133 editor view was changed outside replacements')
        if not replacements:
            return document.raw
        original_body, parts = parse(document.raw)
        body = bytearray(original_body)
        for key, target in replacements.items():
            if type(target) is not bytes:
                fail('image', 'Tile replacement must be immutable PNG bytes')
            w, h, rgba = decode_png_rgba(target)
            if (w, h) != (TILE, TILE):
                fail('dimensions', 'Each BU133 tile is exactly 2048x2048')
            _, y_text, x_text = key.split('-')
            ty, tx = int(y_text), int(x_text)
            for y in range(TILE):
                source = y * TILE * 4
                row = rgba[source:source + TILE * 4]
                start = 40 + ((ty * TILE + y) * SIZE + tx * TILE) * 4
                body[start:start + TILE * 4:4] = row[2::4]
                body[start + 1:start + TILE * 4:4] = row[1::4]
                body[start + 2:start + TILE * 4:4] = row[0::4]
                body[start + 3:start + TILE * 4:4] = row[3::4]
        packed = zlib.compress(body, 9)
        output = b'ZLIB' + pack('<II', len(body), len(packed)) + packed
        fresh, new_parts = parse(output)
        if (new_parts != parts or fresh[:40] != original_body[:40]
                or fresh[parts:] != original_body[parts:]):
            fail('contract', 'BU133 header or Parts/Anime changed')
        for key, target in replacements.items():
            _, ty, tx = key.split('-')
            _, _, rgba = decode_png_rgba(target)
            if tile_rgba(fresh, int(ty), int(tx)) != rgba:
                fail('contract', 'BU133 fresh native tile differs from replacement')
        return output
