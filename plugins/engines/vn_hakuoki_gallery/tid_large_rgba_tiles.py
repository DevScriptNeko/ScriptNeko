"""Explicit4096x2048 linear RGBA32 native TID tiled projection.

SPDX-License-Identifier: GPL-3.0-only
This source-backed variant does not change public/default pixel budgets.
"""
from collections.abc import Mapping
from struct import unpack_from

from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame,
                            decode_png_rgba, encode_rgba_png)

ID = 'vn_dwpack_extra:large-tid-linear-rgba'
VARIANT = 'hakuoki-large-tid-linear-rgba32-v1'
WIDTH, HEIGHT, TILE_ROWS = 4096, 2048, 256
GEOMETRIES = {(4096, 2048), (2048, 4096)}


def checked(raw):
    if type(raw) is not bytes or len(raw) != 128+WIDTH*HEIGHT*4 or raw[:4] != b'TID\x90':
        raise GameAssetError('variant', 'Expected qualified large linear RGBA TID')
    width, height, depth = unpack_from('<III', raw, 0x44)
    if (unpack_from('<II', raw, 4) != (len(raw), 128)
            or (width, height) not in GEOMETRIES or depth != 32
            or unpack_from('<I', raw, 0x58)[0] != WIDTH*HEIGHT*4
            or unpack_from('<I', raw, 0x64)[0] != 0):
        raise GameAssetError('variant', 'Large linear RGBA TID layout differs')
    return width, height


class TidLargeRgbaTiles:
    api_version = 1
    version = '0.1.0'
    codec_id = ID
    can_write = True

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise GameAssetError('config', 'Select qualified large linear RGBA TID variant')

    def decode(self, raw, config):
        self.validate_config(config)
        width, height = checked(raw)
        frames = []
        stride = width*4
        for top in range(0, height, TILE_ROWS):
            png = encode_rgba_png(width, TILE_ROWS, raw[128+top*stride:128+(top+TILE_ROWS)*stride])
            frames.append(ImageFrame(f'rows-{top:04d}', png, width, TILE_ROWS))
        return ImageDocument(ID, raw, tuple(frames))

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            raise GameAssetError('contract', 'Expected inspected large RGBA TID and replacements')
        before = self.decode(document.raw, config)
        frames = {f.frame_id: f for f in before.frames}
        if before != document or any(k not in frames or type(v) is not bytes for k, v in replacements.items()):
            raise GameAssetError('snapshot', 'Large RGBA TID projection or tile identity changed')
        changes = {k: v for k, v in replacements.items() if v != frames[k].png}
        if not changes:
            return before.raw
        native_width, native_height = checked(before.raw)
        output = bytearray(before.raw)
        for key, png in changes.items():
            width, height, pixels = decode_png_rgba(png)
            if (width, height) != (native_width, TILE_ROWS):
                raise GameAssetError('bounds', 'Large native RGBA tile geometry changed')
            top = int(key[5:])
            start = 128+top*native_width*4
            output[start:start+len(pixels)] = pixels
        return bytes(output)
