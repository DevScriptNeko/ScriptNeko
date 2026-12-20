# SPDX-License-Identifier: GPL-3.0-only
"""1280x720 u8 hit-region IDs 0..11, proven from the local Script.dll loader.

The fixed PNG palette is an editor representation. Native bytes remain IDs.
"""
from collections.abc import Mapping
from hashlib import sha256

from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame,
                            decode_png_rgba, encode_rgba_png)

WIDTH = 1280
HEIGHT = 720
LENGTH = WIDTH * HEIGHT
CODEC_ID = 'vn_flowers_msk:region-map'
CONFIG = {'variant': 'flowers-winter-search-region-u8-1280x720-v1'}
PALETTE = (
    (0, 0, 0, 255), (230, 25, 75, 255), (60, 180, 75, 255),
    (255, 225, 25, 255), (0, 130, 200, 255), (245, 130, 48, 255),
    (145, 30, 180, 255), (70, 240, 240, 255), (240, 50, 230, 255),
    (210, 245, 60, 255), (250, 190, 190, 255), (0, 128, 128, 255),
)
PIXEL_TO_ID = {bytes(pixel): index for index, pixel in enumerate(PALETTE)}


def fail(code, message):
    raise GameAssetError(code, message)


def check_config(config):
    if not isinstance(config, Mapping) or dict(config) != CONFIG:
        fail('config', 'Select the exact local FLOWERS winter region-map variant')


def display(raw):
    if type(raw) is not bytes or len(raw) != LENGTH or any(value > 11 for value in raw):
        fail('variant', 'Region map must be 1280x720 u8 with IDs 0..11')
    rgba = bytearray(LENGTH * 4)
    for index, value in enumerate(raw):
        rgba[index * 4:index * 4 + 4] = bytes(PALETTE[value])
    return encode_rgba_png(WIDTH, HEIGHT, bytes(rgba))


class FlowersSearchRegionMap:
    api_version = 1
    codec_id = CODEC_ID
    version = '1.0.0'
    can_write = True
    parallel_decode = False

    def validate_config(self, config):
        check_config(config)

    def decode(self, raw, config):
        check_config(config)
        png = display(raw)
        frame = ImageFrame('region-map', png, WIDTH, HEIGHT,
                           state={'representation': 'source-region-ids-0-11'})
        return ImageDocument(self.codec_id, raw, (frame,), state=sha256(raw).hexdigest())

    def encode(self, document, replacements, config):
        check_config(config)
        if (type(document) is not ImageDocument or document.codec_id != self.codec_id
                or type(document.raw) is not bytes or document.state != sha256(document.raw).hexdigest()
                or len(document.frames) != 1 or not isinstance(replacements, Mapping)):
            fail('snapshot', 'Region-map document differs from its native source')
        original = self.decode(document.raw, config)
        if document != original or document.frames != original.frames:
            fail('snapshot', 'Region-map frame differs from its native source')
        if set(replacements) - {'region-map'}:
            fail('unknown_frame', 'Region-map replacement must target its single frame')
        if not replacements:
            return document.raw
        target = replacements['region-map']
        if type(target) is not bytes:
            fail('image', 'Region-map replacement must be immutable PNG bytes')
        width, height, rgba = decode_png_rgba(target)
        if (width, height) != (WIDTH, HEIGHT):
            fail('image', 'Region-map editor PNG has wrong geometry')
        output = bytearray(LENGTH)
        for index in range(LENGTH):
            pixel = rgba[index * 4:index * 4 + 4]
            value = PIXEL_TO_ID.get(pixel)
            if value is None:
                fail('image', 'Region-map pixels must use one of 12 exact ID colors')
            output[index] = value
        native = bytes(output)
        if display(native) != target:
            # Equivalent PNG metadata is acceptable; compare decoded pixels instead.
            _, _, again = decode_png_rgba(display(native))
            if again != rgba:
                fail('image', 'Region-map native bytes do not reproduce the editor pixels')
        return native
