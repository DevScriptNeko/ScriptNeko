# SPDX-License-Identifier: GPL-3.0-only
"""Private Silver Case class-89 projection with separate face and mip images."""

from collections.abc import Mapping

from plugins.vn_unity_container.bc1 import decode_bc1, encode_bc1
from plugins.vn_unity_container.exact_textures import level_size
from plugins.vn_unity_container.freeze import configuration, mapping
from plugins.vn_unity_container.texture import native as pack_pixels, rgba as unpack_pixels
from scriptneko.sdk import (
    GameAssetError, ImageDocument, ImageFrame, decode_bc3_rgba, decode_png_rgba,
    encode_bc3_palette_indices, encode_rgba_png,
)

MARKER = b'ScriptNeko-Silver-Unity54-Cubemap\x00'
VARIANT = 'silver-unity54-class89-face-major-v1'
FORMATS = {1, 3, 5, 10, 12}


def views(config):
    offset = len(MARKER)
    for face in range(6):
        for mip in range(config['mips']):
            side = config['side'] >> mip
            size = level_size(side, side, config['format'])
            yield f'face-{face}-mip-{mip:02d}', offset, size, side
            offset += size


class SilverCubemapImage:
    codec_id = 'vn_silver_case_cubemap:silver-unity54-face-mip'
    api_version = 1
    version = '1.0.0'
    can_write = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    @staticmethod
    def validate_config(config):
        try:
            config = configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Cubemap configuration is invalid') from error
        if (not isinstance(config, Mapping)
                or set(config) != {'variant', 'side', 'mips', 'format'} or config['variant'] != VARIANT
                or type(config['side']) is not int or config['side'] not in {64, 128, 256, 512, 1024}
                or type(config['mips']) is not int or not 1 <= config['mips'] <= config['side'].bit_length()
                or type(config['format']) is not int or config['format'] not in FORMATS):
            raise GameAssetError('config', 'Select a supported Silver Case cubemap format and dimensions')
        return config

    def decode(self, raw, config):
        config = self.validate_config(config)
        frames = tuple(views(config))
        _, end_offset, end_size, _ = frames[-1]
        if type(raw) is not bytes or not raw.startswith(MARKER) or len(raw) != end_offset + end_size:
            raise GameAssetError('geometry', 'Cubemap payload differs from the declared face and mip sizes')
        fmt = config['format']
        result = []
        for name, offset, size, side in frames:
            if self.cancellation is not None:
                self.cancellation.check()
            pixels = raw[offset:offset + size]
            if fmt == 10:
                pixels = decode_bc1(pixels, side, side, cancellation=self.cancellation)
            elif fmt == 12:
                pixels = decode_bc3_rgba(pixels, side, side, cancellation=self.cancellation)
            else:
                pixels = unpack_pixels(pixels, fmt)
            result.append(ImageFrame(name, encode_rgba_png(side, side, pixels), side, side))
        return ImageDocument(self.codec_id, raw, tuple(result))

    def encode(self, document, replacements, config):
        config = self.validate_config(config)
        if type(document) is not ImageDocument or self.decode(document.raw, config) != document:
            raise GameAssetError('snapshot', 'Cubemap edits require the original image views')
        try:
            replacements = mapping(replacements, 66)
        except ValueError as error:
            raise GameAssetError('unknown_frame', 'Cubemap replacements require distinct face and mip keys') from error
        frames = {name: (offset, size, side) for name, offset, size, side in views(config)}
        if set(replacements) - frames.keys():
            raise GameAssetError('unknown_frame', 'Cubemap edit specifies an unknown face or mip')
        output = bytearray(document.raw)
        fmt = config['format']
        for name, png in replacements.items():
            if self.cancellation is not None:
                self.cancellation.check()
            offset, size, side = frames[name]
            width, height, pixels = decode_png_rgba(png)
            if (width, height) != (side, side):
                raise GameAssetError('geometry', 'Cubemap faces must keep their exact dimensions')
            original = document.raw[offset:offset + size]
            if fmt == 10:
                changed = encode_bc1(original, side, side, pixels, cancellation=self.cancellation)
            elif fmt == 12:
                changed = encode_bc3_palette_indices(original, side, side, pixels, cancellation=self.cancellation)
            else:
                changed = pack_pixels(pixels, fmt)
            if len(changed) != size:
                raise GameAssetError('geometry', 'Cubemap edit changes the native byte length')
            output[offset:offset + size] = changed
        return bytes(output)
