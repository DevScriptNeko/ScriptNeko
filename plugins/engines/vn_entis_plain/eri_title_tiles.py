# SPDX-License-Identifier: GPL-3.0-only
"""Expose the witnessed 5760×3240 opaque title still as four bounded PNG tiles."""
from collections.abc import Mapping

from scriptneko.sdk import ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from .eri_gamma import decoded_pixels, encoded_pixels, envelope, fail

CODEC = 'vn_entis_plain:eri-title-tiles'
CONFIG = {'variant': 'study-steady-title-5760x3240'}
WIDTH, HEIGHT = 5760, 3240
TILE_W, TILE_H = WIDTH // 2, HEIGHT // 2
TILE_KEYS = tuple(f'tile-{row}-{col}' for row in range(2) for col in range(2))


def layout(raw):
    item = envelope(raw, pixel_limit=WIDTH * HEIGHT)
    if (item.width, item.height, item.channels, item.block, item.top_down) != (WIDTH, HEIGHT, 3, 8, False):
        fail('variant', 'Expected the exact opaque Study Steady title geometry')
    return item


def tile_rows(number):
    row, col = divmod(number, 2)
    for y in range(row * TILE_H, (row + 1) * TILE_H):
        start = (y * WIDTH + col * TILE_W) * 4
        yield slice(start, start + TILE_W * 4)


class EriTitleTiles:
    api_version = 1
    codec_id = CODEC
    version = '1.0.0'
    can_write = True
    parallel_decode = False

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the Study Steady tiled title variant')

    def decode(self, raw, config):
        self.validate_config(config)
        info = layout(raw)
        rgba = decoded_pixels(raw, info)
        frames = tuple(ImageFrame(key, encode_rgba_png(TILE_W, TILE_H, b''.join(rgba[row] for row in tile_rows(number))),
                                  TILE_W, TILE_H) for number, key in enumerate(TILE_KEYS))
        return ImageDocument(self.codec_id, raw, frames, info)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping) or set(replacements) - set(TILE_KEYS):
            fail('snapshot', 'Expected an ERI tile snapshot and valid tile replacements')
        baseline = self.decode(document.raw, config)
        if document != baseline or document.state != baseline.state:
            fail('snapshot', 'ERI title snapshot changed')
        changed = {}
        for number, frame in enumerate(baseline.frames):
            if frame.frame_id not in replacements:
                continue
            width, height, pixels = decode_png_rgba(replacements[frame.frame_id])
            if (width, height) != (TILE_W, TILE_H):
                fail('geometry', 'ERI tiles must keep their native dimensions')
            if pixels != decode_png_rgba(frame.png)[2]:
                changed[number] = pixels
        if not changed:
            return baseline.raw
        rgba = bytearray(decoded_pixels(baseline.raw, baseline.state))
        stride = TILE_W * 4
        for number, pixels in changed.items():
            for line, target in enumerate(tile_rows(number)):
                rgba[target] = pixels[line * stride:(line + 1) * stride]
        return encoded_pixels(baseline.raw, baseline.state, bytes(rgba), pixel_limit=WIDTH * HEIGHT)
