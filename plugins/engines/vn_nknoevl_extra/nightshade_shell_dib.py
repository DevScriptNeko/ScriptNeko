# SPDX-License-Identifier: GPL-3.0-only
"""Preserve the fixed geometry and masks of Nightshade's Windows shell images."""

from collections.abc import Mapping
from dataclasses import dataclass
from struct import unpack_from

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


VARIANT = 'nightshade-windows-dib-fixed-size-v1'
CONFIGS = {('icon', 24), ('cursor', 24), ('cursor', 1)}


@dataclass(frozen=True, slots=True)
class Layout:
    width: int
    depth: int
    pixels: int
    pixels_stride: int
    mask: int
    mask_stride: int
    palette: tuple


def stride(width, depth):
    return (width * depth + 31) // 32 * 4


def geometry(data, kind, depth):
    if type(data) is not bytes or len(data) < 40:
        raise GameAssetError('geometry', 'Expected a fixed-size Windows image resource')
    offset = 4 if kind == 'cursor' else 0
    if len(data) < offset + 40:
        raise GameAssetError('geometry', 'The Windows image header is truncated')
    header, width, twice_height, planes, bits, compression = unpack_from('<IiiHHI', data, offset)
    if ((header, planes, bits, compression) != (40, 1, depth, 0) or twice_height != 2 * width
            or width not in (16, 24, 32, 64, 128, 256) or kind == 'cursor' and width != 32):
        raise GameAssetError('geometry', 'The Nightshade image depth or geometry differs')
    if offset and any(coordinate >= width for coordinate in unpack_from('<HH', data)):
        raise GameAssetError('geometry', 'The cursor hotspot falls outside the image')
    palette = tuple(tuple(data[i:i + 3][::-1]) for i in (offset + 40, offset + 44)) if depth == 1 else ()
    pixels = offset + 40 + (8 if palette else 0)
    pixel_stride, mask_stride = stride(width, depth), stride(width, 1)
    mask = pixels + width * pixel_stride
    if len(data) != mask + width * mask_stride or palette and len(set(palette)) != 2:
        raise GameAssetError('geometry', 'The original bitmap palette, pixel region or AND mask differs')
    return Layout(width, depth, pixels, pixel_stride, mask, mask_stride, palette)


def addresses(layout):
    for y in range(layout.width):
        storage_y = layout.width - 1 - y
        pixel_row = layout.pixels + storage_y * layout.pixels_stride
        mask_row = layout.mask + storage_y * layout.mask_stride
        for x in range(layout.width):
            index, bit = divmod(x, 8)
            pixel = pixel_row + (x * 3 if layout.depth == 24 else index)
            yield (y * layout.width + x) * 4, pixel, mask_row + index, 0x80 >> bit


def rgba_pixels(raw, layout):
    image = bytearray(layout.width ** 2 * 4)
    for out, pixel, mask, bit in addresses(layout):
        rgb = raw[pixel:pixel + 3][::-1] if layout.depth == 24 else layout.palette[bool(raw[pixel] & bit)]
        image[out:out + 4] = (*rgb, 0 if raw[mask] & bit else 255)
    return bytes(image)


class NightshadeShellDIB:
    api_version = 1
    version = '1.0.0'
    codec_id = 'vn_nknoevl_extra:nightshade-shell-dib'
    can_write = True

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'kind', 'bit_depth'}
                or config['variant'] != VARIANT or type(config['kind']) is not str
                or type(config['bit_depth']) is not int or (config['kind'], config['bit_depth']) not in CONFIGS):
            raise GameAssetError('config', 'Select a supported Nightshade icon or cursor layout')

    def decode(self, raw, config):
        self.validate_config(config)
        layout = geometry(raw, config['kind'], config['bit_depth'])
        png = encode_rgba_png(layout.width, layout.width, rgba_pixels(raw, layout))
        return ImageDocument(self.codec_id, raw, (ImageFrame('frame', png, layout.width, layout.width),), layout)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or not isinstance(replacements, Mapping)
                or replacements.keys() - {'frame'}):
            raise GameAssetError('contract', 'Expected the original image and one replacement frame')
        original = self.decode(document.raw, config)
        if original != document:
            raise GameAssetError('snapshot', 'The Nightshade image snapshot differs')
        if 'frame' not in replacements or replacements['frame'] == original.frames[0].png:
            return original.raw
        layout = original.state
        width, height, edited = decode_png_rgba(replacements['frame'])
        if (width, height) != (layout.width, layout.width):
            raise GameAssetError('geometry', 'Preserve the original bitmap dimensions')
        before = rgba_pixels(original.raw, layout)
        result = bytearray(original.raw)
        for start, pixel, mask, bit in addresses(layout):
            rgb = edited[start:start + 3]
            if edited[start + 3] != before[start + 3]:
                raise GameAssetError('alpha', 'Preserve the original AND mask')
            if original.raw[mask] & bit:
                if rgb != before[start:start + 3]:
                    raise GameAssetError('alpha', 'Preserve masked pixels and inverted cursor regions')
            elif layout.depth == 24:
                result[pixel:pixel + 3] = rgb[::-1]
            elif tuple(rgb) == layout.palette[0]:
                result[pixel] &= 0xFF ^ bit
            elif tuple(rgb) == layout.palette[1]:
                result[pixel] |= bit
            else:
                raise GameAssetError('palette', 'The monochrome cursor needs its original two colors')
        return bytes(result)
