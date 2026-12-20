"""Native linear 32-bit TID textures from the qualified Hakuoki archive slots.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from struct import unpack_from

from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame,
                            decode_bc1_rgba, encode_bc1_indices,
                            decode_bc3_rgba, encode_bc3_palette_indices,
                            decode_png_rgba, encode_rgba_png)

ID = 'vn_dwpack:tid-raster'
VARIANT = 'hakuoki-tid-raster-v1'
RGBA = {0x80, 0x90}
ARGB = {0x82, 0x92, 0x93}
MORTON = {0x84, 0x94}
MAX_PIXELS = 8_300_000
PIXELS = 0x80
DXT1 = int.from_bytes(b'DXT1', 'little')
DXT5 = int.from_bytes(b'DXT5', 'little')


def fail(code, message):
    raise GameAssetError(code, message)


def layout(header, actual_size):
    if (type(header) is not bytes or len(header) < PIXELS
            or header[:3] != b'TID' or header[3] not in RGBA | ARGB | MORTON):
        fail('variant', 'Expected a known qualified TID texture')
    order = '>' if header[3] & 1 else '<'
    total, begin = unpack_from(order + 'II', header, 4)
    width, height, depth = unpack_from(order + 'III', header, 0x44)
    payload, = unpack_from(order + 'I', header, 0x58)
    compression, = unpack_from(order + 'I', header, 0x64)
    columns, rows = (width + 3) // 4, (height + 3) // 4
    blocks = columns * rows
    swizzled = header[3] in MORTON
    sizes = {0: width * height * 4, DXT1: blocks * 8, DXT5: blocks * 16}
    if (not 1 <= width <= 8192 or not 1 <= height <= 8192 or width * height > MAX_PIXELS
            or (not compression and depth != 32)
            or (compression and (depth or header[3] not in RGBA | MORTON))
            or (swizzled and (not compression or columns & (columns - 1) or rows & (rows - 1)))
            or begin != PIXELS or payload != sizes.get(compression)
            or total != actual_size or PIXELS + payload != actual_size):
        fail('variant', 'Unsupported TID texture dimensions, packing or compression')
    return width, height, header[3] in ARGB, swizzled, compression


def morton_blocks(payload, width, height, block_size, *, to_native=False):
    import numpy as np

    columns, rows = (width + 3) // 4, (height + 3) // 4
    x = np.arange(columns, dtype=np.int32)
    y = np.arange(rows, dtype=np.int32)
    interleaved_x, interleaved_y = np.zeros_like(x), np.zeros_like(y)
    bit = 0
    for position in range(max(columns, rows).bit_length() - 1):
        if columns >> position > 1:
            interleaved_x |= ((x >> position) & 1) << bit
            bit += 1
        if rows >> position > 1:
            interleaved_y |= ((y >> position) & 1) << bit
            bit += 1
    permutation = (interleaved_x[None, :] | interleaved_y[:, None]).reshape(-1)
    blocks = np.frombuffer(payload, dtype=f'V{block_size}')
    if not to_native:
        return blocks[permutation].tobytes()
    output = np.empty_like(blocks)
    output[permutation] = blocks
    return output.tobytes()


def rgba(raw, alpha_first):
    if not alpha_first:
        return raw
    output = bytearray(len(raw))
    output[0::4] = raw[1::4]
    output[1::4] = raw[2::4]
    output[2::4] = raw[3::4]
    output[3::4] = raw[0::4]
    return bytes(output)


def native(pixels, alpha_first):
    if not alpha_first:
        return pixels
    output = bytearray(len(pixels))
    output[0::4] = pixels[3::4]
    output[1::4] = pixels[0::4]
    output[2::4] = pixels[1::4]
    output[3::4] = pixels[2::4]
    return bytes(output)


class TidTexture:
    api_version = 1
    version = '1.0.0'
    codec_id = ID
    can_write = True
    parallel_decode = True

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit qualified TID variant')

    def decode(self, raw, config):
        self.validate_config(config)
        width, height, alpha_first, swizzled, compression = layout(raw, len(raw))
        payload = raw[PIXELS:]
        if swizzled:
            payload = morton_blocks(payload, width, height, 8 if compression == DXT1 else 16)
        if compression == DXT1:
            pixels = decode_bc1_rgba(payload, width, height)
        elif compression == DXT5:
            pixels = decode_bc3_rgba(payload, width, height)
        else:
            pixels = rgba(payload, alpha_first)
        png = encode_rgba_png(width, height, pixels)
        return ImageDocument(ID, raw, (ImageFrame('image', png, width, height),))

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            fail('contract', 'Expected an inspected TID texture and replacement mapping')
        before = self.decode(document.raw, config)
        if before != document or set(replacements) - {'image'}:
            fail('snapshot', 'TID texture differs from its original projection')
        png = replacements.get('image', before.frames[0].png)
        if png == before.frames[0].png:
            return before.raw
        width, height, alpha_first, swizzled, compression = layout(before.raw, len(before.raw))
        w, h, pixels = decode_png_rgba(png)
        if (w, h) != (width, height):
            fail('bounds', 'TID replacement must retain native dimensions')
        payload = before.raw[PIXELS:]
        block_size = 8 if compression == DXT1 else 16
        if swizzled:
            payload = morton_blocks(payload, width, height, block_size)
        if compression == DXT1:
            payload = encode_bc1_indices(payload, width, height, pixels)
        elif compression == DXT5:
            payload = encode_bc3_palette_indices(payload, width, height, pixels)
        else:
            payload = native(pixels, alpha_first)
        if swizzled:
            payload = morton_blocks(payload, width, height, block_size, to_native=True)
        return before.raw[:PIXELS] + payload
