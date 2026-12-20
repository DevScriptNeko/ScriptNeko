# SPDX-License-Identifier: GPL-3.0-only
"""Optional RGB grid for exact original Death Mark indexed EXGr images."""

from .death_mark1_animation_package import DeathMarkAnimationZip
from .death_mark1_exgr_zip import DeathMarkAllGraphicsZip
from .death_mark1_indexed_bmp import PIXELS, layout
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


ZIP_ID = 'vn_death_mark_exgr:palette-rgb-zip'
YPAC_ID = 'vn_death_mark_exgr:palette-rgb-ypac'
IMAGE_ID = 'vn_death_mark_exgr:palette-rgb'
ZIP_VARIANT = 'death-mark-exgr-palette-rgb-deflate-v1'
YPAC_VARIANT = 'death-mark-ypac-v2-palette-rgb-v1'
IMAGE_CONFIG = {'variant': 'death-mark-bmp-rgbquad-preserve-fourth-v1'}
VERSION = '1.0.0'
FIRST = 54
SIDE = 16
GRID_ID = 'palette-rgb'


def palette(raw):
    native = layout(raw)
    return native, raw[FIRST:PIXELS]


def validate_palette_replacement(key, original, changed):
    if 'bitmap-' not in key:
        raise GameAssetError('variant', 'This optional profile edits only indexed BMP color tables', key)
    _, colors = palette(original)
    if (len(changed) != len(original) or changed[:FIRST] != original[:FIRST]
            or changed[PIXELS:] != original[PIXELS:] or changed[FIRST+3:PIXELS:4] != colors[3::4]):
        raise GameAssetError('metadata', 'EXGr palette edits must preserve the native bitmap layout, indices and fourth color bytes', key)


class DeathMarkPaletteZip(DeathMarkAllGraphicsZip):
    codec_id = ZIP_ID
    variant = ZIP_VARIANT
    validate_replacement = staticmethod(validate_palette_replacement)


class DeathMarkPaletteYpac(DeathMarkAnimationZip):
    codec_id = YPAC_ID
    variant = YPAC_VARIANT
    validate_replacement = staticmethod(validate_palette_replacement)


class DeathMarkPaletteRGB:
    api_version = 1
    version = VERSION
    can_write = True
    codec_id = IMAGE_ID

    @staticmethod
    def validate_config(config):
        if dict(config) != IMAGE_CONFIG:
            raise GameAssetError('config', 'Select exact Death Mark indexed BMP palette RGB')

    def decode(self, raw, config):
        self.validate_config(config)
        native, table = palette(raw)
        rgba = bytearray(b'\xff'*(SIDE*SIDE*4))
        rgba[0::4], rgba[1::4], rgba[2::4] = table[2::4],table[1::4],table[0::4]
        frame = ImageFrame(GRID_ID, encode_rgba_png(SIDE,SIDE,bytes(rgba)), SIDE, SIDE)
        return ImageDocument(self.codec_id, raw, (frame,), native)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        before = self.decode(document.raw, config)
        if document != before or document.state != before.state:
            raise GameAssetError('snapshot', 'EXGr palette snapshot does not match the original BMP')
        if not replacements:
            return before.raw
        if set(replacements) != {GRID_ID}:
            raise GameAssetError('key', 'Only the native 16 by 16 RGB palette grid is editable')
        width, height, rgba = decode_png_rgba(replacements[GRID_ID])
        if (width,height) != (SIDE,SIDE) or rgba[3::4] != b'\xff'*(SIDE*SIDE):
            raise GameAssetError('palette', 'Keep the palette grid 16 by 16 pixels and fully opaque')
        result = bytearray(before.raw)
        result[FIRST:PIXELS:4], result[FIRST+1:PIXELS:4], result[FIRST+2:PIXELS:4] = rgba[2::4],rgba[1::4],rgba[0::4]
        changed = bytes(result)
        validate_palette_replacement('bitmap-palette-rgb',before.raw,changed)
        return changed
