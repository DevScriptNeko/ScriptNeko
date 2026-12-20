# SPDX-License-Identifier: GPL-3.0-only
"""Bounded standard BC3 level decode and exact existing-palette index edits.

Original implementation from pinned format facts. No DDS/engine parsing, gamma
conversion, premultiplication, lossy encoder, I/O or cache. Uses existing Pillow BCN.
RGB565 uses bit replication and interpolated byte components use integer floor.
"""
import struct

from scriptneko.game_assets.contracts import GameAssetError

_MAX_PIXELS = 32 * 1024**2
_EXPAND5 = tuple((value << 3) | (value >> 2) for value in range(32))
_EXPAND6 = tuple((value << 2) | (value >> 4) for value in range(64))


def _fail(code, message):
    raise GameAssetError(code, message)


def _inputs(raw, width, height):
    if (type(width) is not int or type(height) is not int
            or not 1 <= width <= 8192 or not 1 <= height <= 8192
            or width * height > _MAX_PIXELS):
        _fail('geometry', 'BC3 requires bounded positive 2D level dimensions')
    columns, rows = (width + 3) // 4, (height + 3) // 4
    if type(raw) is not bytes or len(raw) != columns * rows * 16:
        _fail('bounds', 'BC3 requires the exact complete padded block range')
    return columns, rows


def _checker(cancellation):
    if cancellation is None:
        return lambda: None
    check = getattr(cancellation, 'check', None)
    if not callable(check):
        _fail('contract', 'BC3 cancellation requires a check method')
    return check


def _palettes(raw, offset):
    a, b = raw[offset], raw[offset + 1]
    if a > b:
        alpha = (a, b, *((a * (7 - step) + b * step) // 7 for step in range(1, 7)))
    else:
        alpha = (a, b, *((a * (5 - step) + b * step) // 5 for step in range(1, 5)), 0, 255)
    first, second = struct.unpack_from('<HH', raw, offset + 8)
    color0 = (_EXPAND5[first >> 11], _EXPAND6[(first >> 5) & 63], _EXPAND5[first & 31])
    color1 = (_EXPAND5[second >> 11], _EXPAND6[(second >> 5) & 63], _EXPAND5[second & 31])
    # BC3 always uses four opaque RGB entries, even when endpoint0<=endpoint1.
    colors = (bytes(color0), bytes(color1),
        bytes((2 * a + b) // 3 for a, b in zip(color0, color1, strict=True)),
        bytes((a + 2 * b) // 3 for a, b in zip(color0, color1, strict=True)))
    return colors, alpha


def decode_bc3_rgba(raw, width, height, *, cancellation=None):
    """Decode only exact standard BC3 blocks through explicit bounded BCN bands.

    Existing Pillow pixel decoder, fixedRGBA/(3,DXT5), no file/header detection.
    RGB under alpha zero and native row order are retained. Cancellation brackets
    each <=128row band. Exact immutable shape/length checks precede decoder calls.
    """
    columns, rows = _inputs(raw, width, height)
    check = _checker(cancellation)
    check()
    from PIL import Image
    # Each decoded band is already immutable. Join once instead of filling
    # a second mutable surface and copying the entire surface again.
    bands = []
    for block_y in range(0, rows, 32):
        check()
        top = block_y * 4
        band_height = min(128, height - top)
        count = min(32, rows - block_y) * columns * 16
        begin = block_y * columns * 16
        try:
            with Image.frombytes('RGBA', (width, band_height), raw[begin:begin + count], 'bcn', (3, 'DXT5')) as image:
                if image.mode != 'RGBA' or image.size != (width, band_height):
                    _fail('image', 'BC3 explicit block decoder changed the requested surface')
                rgba = image.tobytes()
        except (OSError, ValueError, TypeError, OverflowError) as error:
            raise GameAssetError('image', 'BC3 explicit standard block decoding failed') from error
        if len(rgba) != width * band_height * 4:
            _fail('image', 'BC3 explicit block decoder returned an incomplete surface')
        bands.append(rgba)
        check()
    check()
    return b''.join(bands)

def encode_bc3_palette_indices(raw, width, height, rgba, *, cancellation=None):
    """Change only selectors when original BC3 palettes represent RGBA exactly.

    Endpoints and selectors for unmodified/edge-padding pixels are preserved.
    Unsupported colors or alpha values raise representability, never quantize.
    Empty-equivalent requests return the original byte object. Fresh full decode
    verifies every visible requested byte before a changed result is returned.
    """
    columns, rows = _inputs(raw, width, height)
    if type(rgba) is not bytes or len(rgba) != width * height * 4:
        _fail('image', 'BC3 target requires exact bounded immutable RGBA8 bytes')
    check = _checker(cancellation)
    baseline = decode_bc3_rgba(raw, width, height, cancellation=cancellation)
    if baseline == rgba:
        check()
        return raw
    output = bytearray(raw)
    stride = width * 4
    for by in range(rows):
        for bx in range(columns):
            ordinal = by * columns + bx
            if ordinal % 128 == 0:
                check()
            bw, bh = min(4, width - bx * 4), min(4, height - by * 4)
            spans = [((by * 4 + row) * stride + bx * 16, bw * 4) for row in range(bh)]
            if all(baseline[begin:begin + count] == rgba[begin:begin + count] for begin, count in spans):
                continue
            offset = ordinal * 16
            colors, alpha = _palettes(raw, offset)
            alpha_bits = int.from_bytes(raw[offset + 2:offset + 8], 'little')
            color_bits = int.from_bytes(raw[offset + 12:offset + 16], 'little')
            for row in range(bh):
                for column in range(bw):
                    pixel = row * 4 + column
                    begin = (by * 4 + row) * stride + (bx * 4 + column) * 4
                    target = rgba[begin:begin + 4]
                    if target == baseline[begin:begin + 4]:
                        continue
                    old_color, old_alpha = (color_bits >> (2 * pixel)) & 3, (alpha_bits >> (3 * pixel)) & 7
                    try:
                        color_index = old_color if colors[old_color] == target[:3] else colors.index(target[:3])
                        alpha_index = old_alpha if alpha[old_alpha] == target[3] else alpha.index(target[3])
                    except ValueError as error:
                        raise GameAssetError('representability', 'BC3 exact palette-index edits require colors and alpha from the original block palettes') from error
                    color_bits = (color_bits & ~(3 << (2 * pixel))) | (color_index << (2 * pixel))
                    alpha_bits = (alpha_bits & ~(7 << (3 * pixel))) | (alpha_index << (3 * pixel))
            output[offset + 2:offset + 8] = alpha_bits.to_bytes(6, 'little')
            output[offset + 12:offset + 16] = color_bits.to_bytes(4, 'little')
    result = bytes(output)
    if decode_bc3_rgba(result, width, height, cancellation=cancellation) != rgba:
        _fail('representability', 'BC3 edited selectors do not exactly reproduce requested RGBA')
    check()
    return result
