# SPDX-License-Identifier: GPL-3.0-only
"""Edit coverage masks only for 36 visually verified slots in Baldr's system10 FNT."""

from collections.abc import Mapping
from hashlib import sha256
from string import ascii_uppercase, digits
from struct import Struct

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


CODEC = 'vn_nexas_baldr_fnt:system10-mask'
VARIANT = 'baldr-system10-ocr-36-coverage-v1'
LINEAGE = 'e4049aac550850b684280628782009d28dbb61594286a4fc032675cfff2dc2cf'
HEAD = Struct('<4sII')
METRIC = Struct('<4I')
FRAME_LENGTH = 1572370
GLYPHS = digits + ascii_uppercase
FRAME_KEYS = {f'mask-{char}': ord(char) - 32 for char in GLYPHS}


def shape(raw):
    if (type(raw) is not bytes or len(raw) != FRAME_LENGTH
            or HEAD.unpack_from(raw) != (b'FNTv', 1, 9072)):
        raise GameAssetError('variant', 'Expected the exact local Baldr Sky system10 FNTv layout')
    table_end = HEAD.size + 9072 * METRIC.size
    rows = tuple(METRIC.iter_unpack(raw[HEAD.size:table_end]))
    active = [(width, height, offset) for _, width, height, offset in rows if offset]
    if not active or active[0][2] < table_end:
        raise GameAssetError('variant', 'Native font pixels overlap its metric table')
    stop = [offset for _, _, offset in active[1:]] + [len(raw)]
    if not all(0 < w <= 256 and 0 < h <= 256 and offset + 2 * w * h == end
               for (w, h, offset), end in zip(active, stop, strict=True)):
        raise GameAssetError('variant', 'Native glyph extents do not close exactly')
    normalized = bytearray(raw)
    for slot in FRAME_KEYS.values():
        _, width, height, at = rows[slot]
        end = at + 2 * width * height
        count = width * height
        if at < table_end or not count or raw[at:end:2] != b'\xff' * count:
            raise GameAssetError('variant', 'The qualified glyph first plane is not preserved')
        normalized[at + 1:end:2] = bytes(count)
    if sha256(normalized).hexdigest() != LINEAGE:
        raise GameAssetError('edition', 'Protected glyph bytes or native font metrics differ from the qualified scope')
    return rows


class System10Masks:
    api_version = 1
    version = '1.0.0'
    codec_id = CODEC
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise GameAssetError('config', 'Select only the reviewed Baldr Sky system10 mask scope')

    def decode(self, raw, config):
        self.validate_config(config)
        entries = shape(raw)
        frames = []
        for frame_id, slot in FRAME_KEYS.items():
            _, width, height, offset = entries[slot]
            count = width * height
            rgba = bytearray(b'\xff' * (4 * count))
            rgba[3::4] = raw[offset + 1:offset + 2 * count:2]
            frames.append(ImageFrame(frame_id, encode_rgba_png(width, height, bytes(rgba)), width, height))
        return ImageDocument(self.codec_id, raw, tuple(frames))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or document.codec_id != self.codec_id
                or not isinstance(replacements, Mapping) or set(replacements) - FRAME_KEYS.keys()):
            raise GameAssetError('contract', 'Expected the reviewed Baldr Sky stock mask snapshot')
        if self.decode(document.raw, config) != document:
            raise GameAssetError('contract', 'Captured glyph frames differ from native font bytes')
        rows = shape(document.raw)
        rebuilt = bytearray(document.raw)
        for key, png in replacements.items():
            _, width, height, offset = rows[FRAME_KEYS[key]]
            png_width, png_height, rgba = decode_png_rgba(png)
            if (png_width, png_height) != (width, height):
                raise GameAssetError('nonrepresentable', 'Masks must preserve the native glyph geometry')
            white = b'\xff' * (width * height)
            if any(rgba[channel::4] != white for channel in range(3)):
                raise GameAssetError('nonrepresentable', 'Only white coverage masks can preserve the native first plane')
            rebuilt[offset + 1:offset + 2 * width * height:2] = rgba[3::4]
        result = bytes(rebuilt)
        shape(result)
        return result


def setup(context):
    context.register_image_codec(System10Masks())
    from .font_witnesses import FONTS
    from .multi_bank_masks import VerifiedAsciiMasks

    context.register_image_codec(VerifiedAsciiMasks(FONTS))

    from .font_opacity_sheets import FontOpacitySheets
    from .sheet_witnesses import BANKS

    context.register_image_codec(FontOpacitySheets(BANKS))

    from .observed_plane_sheets import ObservedPlaneSheets
    from .observed_plane_witnesses import BANKS as OBSERVED_PLANES

    context.register_image_codec(ObservedPlaneSheets(OBSERVED_PLANES))
