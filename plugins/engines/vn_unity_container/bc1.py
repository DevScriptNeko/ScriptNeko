# SPDX-License-Identifier: GPL-3.0-only
"""Original exact BC1 selectors; existing Pillow decoder, no texture headers."""
import struct

from scriptneko.sdk import GameAssetError

MAX_PIXELS = 32 * 1024**2


def fail(code, message):
    raise GameAssetError(code, message)


def inputs(raw, width, height):
    if (type(width) is not int or type(height) is not int or not 1 <= width <= 8192
            or not 1 <= height <= 8192 or width * height > MAX_PIXELS):
        fail('geometry', 'BC1 requires bounded positive 2D dimensions')
    columns, rows = (width + 3) // 4, (height + 3) // 4
    if type(raw) is not bytes or len(raw) != columns * rows * 8:
        fail('bounds', 'BC1 requires the exact complete padded block range')
    return columns, rows


def checker(cancellation):
    if cancellation is None:
        return lambda: None
    check = getattr(cancellation, 'check', None)
    if not callable(check):
        fail('contract', 'BC1 cancellation requires a check method')
    return check


def palette(raw, offset):
    first, second = struct.unpack_from('<HH', raw, offset)
    def rgb(word):
        r, g, b = word >> 11, (word >> 5) & 63, word & 31
        return ((r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2))
    a, b = rgb(first), rgb(second)
    colors = [bytes((*a, 255)), bytes((*b, 255))]
    if first > second:
        colors.extend((bytes((*((2 * x + y) // 3 for x, y in zip(a, b, strict=True)), 255)),
                       bytes((*((x + 2 * y) // 3 for x, y in zip(a, b, strict=True)), 255))))
    else:
        colors.extend((bytes((*((x + y) // 2 for x, y in zip(a, b, strict=True)), 255)), bytes(4)))
    return tuple(colors)


def decode_bc1(raw, width, height, *, cancellation=None):
    columns, rows = inputs(raw, width, height)
    check = checker(cancellation)
    check()
    from PIL import Image
    # Each decoded band is already immutable. Join once instead of filling
    # a second mutable surface and copying the entire surface again.
    bands = []
    for by in range(0, rows, 32):
        check()
        top, band_height = by * 4, min(128, height - by * 4)
        begin, count = by * columns * 8, min(32, rows - by) * columns * 8
        try:
            with Image.frombytes('RGBA', (width, band_height), raw[begin:begin + count], 'bcn', (1, 'DXT1')) as image:
                if image.mode != 'RGBA' or image.size != (width, band_height):
                    fail('image', 'BC1 decoder changed the requested native surface')
                rgba = image.tobytes()
        except (OSError, ValueError, TypeError, OverflowError) as error:
            raise GameAssetError('image', 'Explicit BC1 standard block decoding failed') from error
        if len(rgba) != width * band_height * 4:
            fail('image', 'BC1 decoder returned an incomplete native surface')
        bands.append(rgba)
        check()
    check()
    return b''.join(bands)


def encode_bc1(raw, width, height, rgba, *, cancellation=None):
    columns, rows = inputs(raw, width, height)
    if type(rgba) is not bytes or len(rgba) != width * height * 4:
        fail('image', 'BC1 target requires exact immutable RGBA8 bytes')
    check = checker(cancellation)
    baseline = decode_bc1(raw, width, height, cancellation=cancellation)
    if rgba == baseline:
        check()
        return raw
    result = bytearray(raw)
    for by in range(rows):
        for bx in range(columns):
            ordinal = by * columns + bx
            if ordinal % 128 == 0:
                check()
            offset, selectors = ordinal * 8, int.from_bytes(raw[ordinal * 8 + 4:ordinal * 8 + 8], 'little')
            colors = None
            for y in range(min(4, height - by * 4)):
                for x in range(min(4, width - bx * 4)):
                    begin = ((by * 4 + y) * width + bx * 4 + x) * 4
                    pixel = rgba[begin:begin + 4]
                    if pixel == baseline[begin:begin + 4]:
                        continue
                    if colors is None:
                        colors = palette(raw, offset)
                    bit = 2 * (y * 4 + x)
                    old = (selectors >> bit) & 3
                    try:
                        target = old if colors[old] == pixel else colors.index(pixel)
                    except ValueError as error:
                        raise GameAssetError('representability', 'BC1 edit requires an exact original block palette color and alpha') from error
                    selectors = (selectors & ~(3 << bit)) | (target << bit)
            result[offset + 4:offset + 8] = selectors.to_bytes(4, 'little')
    output = bytes(result)
    if decode_bc1(output, width, height, cancellation=cancellation) != rgba:
        fail('representability', 'BC1 native selectors do not reproduce the target exactly')
    check()
    return output
