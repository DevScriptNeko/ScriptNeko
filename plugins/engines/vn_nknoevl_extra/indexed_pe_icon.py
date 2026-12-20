# SPDX-License-Identifier: GPL-3.0-only
"""Edit fixed-size 8-bit PE icon pixels while retaining the original palette and mask."""

from collections.abc import Mapping
from dataclasses import dataclass
from struct import unpack_from

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


CONFIG = {'variant': 'pe-icon-indexed-8bit-stock-palette-v1'}
PALETTE_START = 40
PIXEL_START = PALETTE_START + 256 * 4


@dataclass(frozen=True)
class Icon:
    width: int
    stride: int
    palette: tuple
    rgba: bytes


def parse(raw):
    if type(raw) is not bytes or len(raw) < PIXEL_START:
        raise GameAssetError('bounds', 'The indexed PE icon is truncated')
    size, width, height, planes, depth, compression = unpack_from('<IiiHHI', raw)
    if (size, height, planes, depth, compression) != (40, width * 2, 1, 8, 0) or not 1 <= width <= 256:
        raise GameAssetError('variant', 'Expected a square, uncompressed 8-bit PE icon')
    colors, = unpack_from('<I', raw, 32)
    if colors not in (0, 256):
        raise GameAssetError('variant', 'Expected a complete 256-entry icon palette')
    stride = (width + 3) & ~3
    mask_stride = ((width + 31) // 32) * 4
    mask = PIXEL_START + stride * width
    if len(raw) != mask + mask_stride * width:
        raise GameAssetError('geometry', 'Indexed PE icon has an unexpected row or mask extent')
    palette = tuple(bytes((raw[i + 2], raw[i + 1], raw[i])) for i in range(PALETTE_START, PIXEL_START, 4))
    pixels = bytearray()
    for y in reversed(range(width)):
        image_row = PIXEL_START + y * stride
        mask_row = mask + y * mask_stride
        for x in range(width):
            pixels.extend(palette[raw[image_row + x]])
            pixels.append(0 if raw[mask_row + x // 8] & (0x80 >> (x % 8)) else 255)
    return Icon(width, stride, palette, bytes(pixels))


class IndexedPEIcon:
    api_version = 1
    codec_id = 'vn_nknoevl_extra:pe-indexed-icon'
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise GameAssetError('config', 'Choose the exact indexed PE icon variant')

    def decode(self, raw, config):
        self.validate_config(config)
        icon = parse(raw)
        frame = ImageFrame('frame', encode_rgba_png(icon.width, icon.width, icon.rgba), icon.width, icon.width)
        return ImageDocument(self.codec_id, raw, (frame,), icon)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id != self.codec_id or not isinstance(replacements, Mapping):
            raise GameAssetError('contract', 'Expected an indexed PE icon snapshot')
        original = self.decode(document.raw, config)
        if document != original or set(replacements) - {'frame'}:
            raise GameAssetError('snapshot', 'The indexed PE icon snapshot changed')
        if 'frame' not in replacements:
            return document.raw
        width, height, pixels = decode_png_rgba(replacements['frame'])
        icon = original.state
        if (width, height) != (icon.width, icon.width):
            raise GameAssetError('geometry', 'The indexed PE icon must retain its geometry')
        if pixels[3::4] != icon.rgba[3::4]:
            raise GameAssetError('alpha', 'The indexed PE icon must retain its native transparency mask')
        output = bytearray(document.raw)
        palette = {}
        for ordinal, rgb in enumerate(icon.palette):
            palette.setdefault(rgb, ordinal)
        for y in range(height):
            row = PIXEL_START + (height - 1 - y) * icon.stride
            for x in range(width):
                start = (y * width + x) * 4
                rgb = pixels[start:start + 3]
                if rgb != icon.rgba[start:start + 3]:
                    if rgb not in palette:
                        raise GameAssetError('palette', 'The requested pixel is outside the original icon palette')
                    output[row + x] = palette[rgb]
        raw = bytes(output)
        if parse(raw).rgba != pixels:
            raise GameAssetError('verify', 'The rebuilt indexed PE icon differs from the requested pixels')
        return raw
