# SPDX-License-Identifier: GPL-3.0-only
"""ScriptNeko image projection for standalone RC8 and clear RCT color planes."""
from collections.abc import Mapping

from PIL import Image
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame
from scriptneko.sdk import decode_png_rgba, encode_rgba_png

from .legacy_pixels import HEADER, RC8, RCT, decode, descriptor, encode_literal


class MajiroImage:
    codec_id = 'vn_majiro_plain:clear-image'
    api_version = 1
    version = '1.0.0'
    can_write = True

    def __init__(self, check=lambda: None):
        self.check = check

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) not in ({'format': 'rc8'}, {'format': 'rct'}):
            raise GameAssetError('config', 'Select RC8 or clear RCT')

    def decode(self, raw, config):
        self.validate_config(config)
        signature, width, height, start = descriptor(raw)
        if signature != (RC8 if config['format'] == 'rc8' else RCT):
            raise GameAssetError('image', 'Majiro image signature differs from its format')
        native = decode(raw, self.check)
        if signature == RC8:
            with Image.frombytes('P', (width, height), native) as image:
                image.putpalette(raw[HEADER.size:start])
                with image.convert('RGBA') as rgba:
                    pixels = rgba.tobytes()
        else:
            with Image.frombytes('RGB', (width, height), native, 'raw', 'BGR') as image:
                with image.convert('RGBA') as rgba:
                    pixels = rgba.tobytes()
        frame = ImageFrame('main', encode_rgba_png(width, height, pixels), width, height)
        return ImageDocument(self.codec_id, raw, (frame,))

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping) or set(replacements) - {'main'}:
            raise GameAssetError('image', 'Use the original Majiro image and its single frame')
        original = self.decode(document.raw, config)
        if original != document:
            raise GameAssetError('snapshot', 'Majiro image snapshot differs')
        if not replacements:
            return original.raw
        width, height, pixels = decode_png_rgba(replacements['main'])
        _, _, current = decode_png_rgba(original.frames[0].png)
        if (width, height) != (original.frames[0].width, original.frames[0].height) or pixels[3::4] != b'\xff' * (width * height):
            raise GameAssetError('image', 'Majiro image dimensions are fixed and its color plane is opaque')
        if pixels == current:
            return original.raw
        native = decode(original.raw, self.check)
        if config['format'] == 'rc8':
            palette = original.raw[HEADER.size:HEADER.size + 768]
            colors = {palette[i:i + 3]: i // 3 for i in range(0, 768, 3)}
            try:
                native = bytes(index if pixels[pos:pos + 3] == current[pos:pos + 3]
                               else colors[pixels[pos:pos + 3]]
                               for pos, index in zip(range(0, len(pixels), 4), native, strict=True))
            except KeyError as error:
                raise GameAssetError('image', 'Replacement uses colors outside the original RC8 palette') from error
        else:
            with Image.frombytes('RGBA', (width, height), pixels) as rgba:
                with rgba.convert('RGB') as rgb:
                    native = rgb.tobytes('raw', 'BGR')
        modified = encode_literal(original.raw, native)
        if self.decode(modified, config).frames[0].png != encode_rgba_png(width, height, pixels):
            raise GameAssetError('image', 'Rebuilt Majiro image pixels differ')
        return modified
