"""Qualified4096-wide native BCn TID as256-row recompressible views.

SPDX-License-Identifier: GPL-3.0-only
Large geometry is scoped here; the existing public raster limits are unchanged.
"""
from collections.abc import Mapping
from struct import unpack_from

from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame,
    decode_bc1_rgba, decode_bc3_rgba, decode_png_rgba, encode_rgba_png)
from plugins.vn_dwpack.tid import DXT1, DXT5, morton_blocks
from .bcn_recompress import recompress

ID = 'vn_dwpack_extra:large-tid-native-recompressed'
VARIANT = 'hakuoki-large-tid-native-bcn-recompression-v1'
TILE_ROWS = 256


def geometry(raw):
    if type(raw) is not bytes or len(raw) < 128 or raw[:4] not in (b'TID\x80', b'TID\x90', b'TID\x94'):
        raise GameAssetError('variant', 'Expected the qualified large native TID')
    total, begin = unpack_from('<II', raw, 4)
    width, height, depth = unpack_from('<III', raw, 0x44)
    payload = unpack_from('<I', raw, 0x58)[0]
    compression = unpack_from('<I', raw, 0x64)[0]
    block = 8 if compression == DXT1 else 16 if compression == DXT5 else 0
    if (width != 4096 or height not in (2048, 4096) or depth != 0 or not block
            or (raw[3] == 0x80 and compression != DXT1)
            or total != len(raw) or begin != 128 or payload != width*height//16*block
            or len(raw) != 128+payload):
        raise GameAssetError('variant', 'Large native TID geometry or extent differs')
    return width, height, compression, block, raw[3] == 0x94


class TidNativeTiles:
    api_version = 1
    version = '0.1.0'
    codec_id = ID
    can_write = True

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise GameAssetError('config', 'Select the qualified large native TID variant')

    def decode(self, raw, config):
        self.validate_config(config)
        width, height, compression, block, swizzled = geometry(raw)
        linear = morton_blocks(raw[128:], width, height, block) if swizzled else raw[128:]
        stride = width//4*block
        decoder = decode_bc1_rgba if compression == DXT1 else decode_bc3_rgba
        frames = []
        for top in range(0, height, TILE_ROWS):
            body = linear[top//4*stride:(top+TILE_ROWS)//4*stride]
            png = encode_rgba_png(width, TILE_ROWS, decoder(body, width, TILE_ROWS))
            frames.append(ImageFrame(f'rows-{top:04d}', png, width, TILE_ROWS))
        return ImageDocument(ID, raw, tuple(frames))

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            raise GameAssetError('contract', 'Expected the inspected tiled TID and replacements')
        before = self.decode(document.raw, config)
        if before != document:
            raise GameAssetError('snapshot', 'Tiled native TID projection changed')
        frames = {f.frame_id: f for f in before.frames}
        if any(k not in frames or type(v) is not bytes for k, v in replacements.items()):
            raise GameAssetError('contract', 'Unknown or invalid native tile PNG')
        changes = {k: v for k, v in replacements.items() if v != frames[k].png}
        if not changes:
            return before.raw
        width, height, compression, block, swizzled = geometry(before.raw)
        linear = bytearray(morton_blocks(before.raw[128:], width, height, block)
                           if swizzled else before.raw[128:])
        stride = width//4*block
        for key, png in changes.items():
            w, h, pixels = decode_png_rgba(png)
            if (w, h) != (width, TILE_ROWS):
                raise GameAssetError('bounds', 'Native tile geometry changed')
            top = int(key[5:])
            start, end = top//4*stride, (top+TILE_ROWS)//4*stride
            linear[start:end] = recompress(bytes(linear[start:end]), width, TILE_ROWS, pixels,
                                           'DXT1' if compression == DXT1 else 'DXT5')
        payload = morton_blocks(bytes(linear), width, height, block, to_native=True) if swizzled else bytes(linear)
        result = before.raw[:128]+payload
        if len(result) != len(before.raw):
            raise GameAssetError('bounds', 'Native tiled recompression changed the source extent')
        return result
