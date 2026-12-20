"""Explicit native BCn endpoint-recompression variant; legacy codec unchanged.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping

from scriptneko.sdk import GameAssetError, ImageDocument, decode_png_rgba
from plugins.vn_dwpack.tid import (TidTexture, layout, morton_blocks, native,
                                 DXT1, DXT5, PIXELS)
from .bcn_recompress import recompress

ID = 'vn_dwpack_extra:tid-native-recompressed'
VARIANT = 'hakuoki-tid-native-bcn-recompression-v1'


class TidNativeRecompressed(TidTexture):
    codec_id = ID
    version = '0.1.0'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise GameAssetError('config', 'Select the explicit native BCn recompression variant')

    def decode(self, raw, config):
        doc = super().decode(raw, config)
        return ImageDocument(ID, doc.raw, doc.frames)

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            raise GameAssetError('contract', 'Expected native TID document and PNG replacements')
        before = self.decode(document.raw, config)
        if before != document or set(replacements)-{'image'}:
            raise GameAssetError('snapshot', 'Native TID projection or member identity changed')
        png = replacements.get('image', before.frames[0].png)
        if png == before.frames[0].png:
            return before.raw
        width, height, alpha_first, swizzled, compression = layout(before.raw, len(before.raw))
        w, h, pixels = decode_png_rgba(png)
        if (w, h) != (width, height):
            raise GameAssetError('bounds', 'Native TID replacement dimensions changed')
        payload = before.raw[PIXELS:]
        if compression in (DXT1, DXT5):
            block = 8 if compression == DXT1 else 16
            if swizzled:
                payload = morton_blocks(payload, width, height, block)
            payload = recompress(payload, width, height, pixels,
                                 'DXT1' if compression == DXT1 else 'DXT5')
            if swizzled:
                payload = morton_blocks(payload, width, height, block, to_native=True)
        else:
            payload = native(pixels, alpha_first)
        result = before.raw[:PIXELS]+payload
        if len(result) != len(before.raw):
            raise GameAssetError('bounds', 'Native recompression changed the TID extent')
        return result
