# SPDX-License-Identifier: GPL-3.0-only
"""Bounded editable palette-free BGRA font atlases for the CHN/KOR releases."""
from collections.abc import Mapping
from hashlib import sha256
from struct import Struct

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png
from .texture import TextureImageCodec


HEADER = Struct("<IIIHH")
CONFIG = {"variant": "psychedelica-native-cjk-font-atlas-v1"}
HEIGHTS = frozenset((616, 1792, 1960, 2240, 2296, 2408))
MAX_NATIVE_BYTES = HEADER.size + 4096 * max(HEIGHTS) * 4
LZ77_TAG = b"LZ77"


def swap_rb(pixels):
    swapped = bytearray(pixels)
    swapped[0::4] = pixels[2::4]
    swapped[2::4] = pixels[0::4]
    return bytes(swapped)


def dimensions(raw):
    if type(raw) is not bytes or not HEADER.size < len(raw) <= MAX_NATIVE_BYTES:
        raise GameAssetError("limit", "CJK atlas exceeds its exact native byte bound")
    pixel_format, flags, size, width, height = HEADER.unpack_from(raw)
    if (pixel_format, flags) != (0x4000, 0x08100000) or width != 4096 or height not in HEIGHTS:
        raise GameAssetError("variant", "Expected an exact installed CJK atlas geometry")
    if HEADER.size + size != len(raw):
        raise GameAssetError("bounds", "CJK atlas header disagrees with its native payload")
    return pixel_format, flags, width, height


class CjkFontAtlas:
    api_version = 1
    codec_id = "vn_psychedelica_locale_font:cjk-atlas"
    version = "1.0.0"
    can_write = True
    parallel_decode = False

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise GameAssetError("config", "Select the exact CJK font atlas variant")

    @staticmethod
    def read(raw):
        _, _, width, height = dimensions(raw)
        body = raw[HEADER.size:]
        expected = width * height * 4
        if body.startswith(LZ77_TAG):
            body = TextureImageCodec().lz77(body, expected)
        if len(body) != expected:
            raise GameAssetError("dimensions", "CJK atlas BGRA length disagrees with its geometry")
        return width, height, swap_rb(body)

    def decode(self, raw, config):
        self.validate_config(config)
        width, height, rgba = self.read(raw)
        frame = ImageFrame("sheet", encode_rgba_png(width, height, rgba), width, height)
        return ImageDocument(self.codec_id, raw, (frame,), state=sha256(raw).hexdigest())

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or document.codec_id != self.codec_id
                or not isinstance(replacements, Mapping) or set(replacements) - {"sheet"}
                or len(document.frames) != 1
                or document.state != sha256(document.raw).hexdigest()):
            raise GameAssetError("snapshot", "CJK font edit requires the original native sheet")
        original = self.read(document.raw)
        frame = document.frames[0]
        if frame.frame_id != "sheet" or decode_png_rgba(frame.png) != original:
            raise GameAssetError("snapshot", "CJK font sheet pixels differ from the native snapshot")
        if not replacements:
            return document.raw
        width, height, pixels = decode_png_rgba(replacements["sheet"])
        pixel_format, flags, original_width, original_height = dimensions(document.raw)
        if (width, height) != (original_width, original_height):
            raise GameAssetError("dimensions", "CJK font edits must preserve atlas size")
        if (width, height, pixels) == original:
            return document.raw
        body = swap_rb(pixels)
        if body.startswith(LZ77_TAG):
            raise GameAssetError("variant", "CJK atlas leading pixels collide with the native LZ77 signature")
        result = HEADER.pack(pixel_format, flags, len(body), width, height) + body
        if self.read(result) != (width, height, pixels):
            raise GameAssetError("verify", "Fresh CJK font pixels disagree with the replacement")
        return result
