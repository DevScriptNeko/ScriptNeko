# SPDX-License-Identifier: GPL-3.0-only
"""QNT2 with bounded RGB tile residuals and an alpha scanline stream."""
from dataclasses import dataclass
import struct
import zlib

from scriptneko.sdk import GameAssetError

from .zlib_stream import expand

MAX_PIXELS = 16_000_000
LIMIT = 64 * 1024**2


@dataclass(frozen=True)
class Canvas:
    width: int
    height: int
    rgba: bytes
    colors: bytes
    alpha: bytes


def dimensions(raw):
    if type(raw) is not bytes or not 68 < len(raw) <= LIMIT or raw[:8] != b'QNT\0\x02\0\0\0':
        raise GameAssetError('variant', 'Expected a bounded QNT version 2 image')
    header, _, _, width, height, depth, _, color, alpha = struct.unpack_from('<9I', raw, 8)
    if (header != 68 or depth != 24 or not color or not alpha or header + color + alpha != len(raw)
            or not 1 <= width <= 8192 or not 1 <= height <= 8192 or width * height > MAX_PIXELS):
        raise GameAssetError('layout', 'QNT2 geometry or RGB/alpha stream bounds are invalid')
    return width, height, color, alpha


def restore(residual, width, height):
    stride = width * 4
    row = residual
    for i in range(4, stride):
        row[i] = (row[i - 4] - row[i]) & 255
    for start in range(stride, stride * height, stride):
        for i in range(start, start + 4):
            row[i] = (row[i - stride] - row[i]) & 255
        for i in range(start + 4, start + stride):
            row[i] = (((row[i - 4] + row[i - stride]) >> 1) - row[i]) & 255
    return bytes(row)


def predict(rgba, width, height):
    stride = width * 4
    filtered = bytearray(rgba[:4])
    filtered.extend((rgba[i - 4] - rgba[i]) & 255 for i in range(4, stride))
    for start in range(stride, stride * height, stride):
        filtered.extend((rgba[i - stride] - rgba[i]) & 255 for i in range(start, start + 4))
        filtered.extend((((rgba[i - stride] + rgba[i - 4]) >> 1) - rgba[i]) & 255
                        for i in range(start + 4, start + stride))
    return filtered


def alpha_stream(raw, stride, height):
    allowed = {stride * height, stride * ((height + 1) & ~1)}
    stream = zlib.decompressobj()
    try:
        decoded = stream.decompress(raw, max(allowed) + 1)
    except zlib.error as error:
        raise GameAssetError('compression', 'Invalid QNT2 alpha stream') from error
    if len(decoded) not in allowed or not stream.eof or stream.unused_data or stream.unconsumed_tail:
        raise GameAssetError('compression', 'Unexpected QNT2 alpha padding or length')
    return decoded


def decode(raw):
    width, height, color_size, alpha_size = dimensions(raw)
    pitch, padded_height = (width + 1) & ~1, (height + 1) & ~1
    plane_size = pitch * padded_height
    colors = expand(raw[68:68 + color_size], plane_size * 3, LIMIT)
    alpha = alpha_stream(raw[-alpha_size:], pitch, height)
    residual = bytearray(width * height * 4)
    even, odd = (width + 1) // 2, width // 2
    stride = width * 4
    for channel in range(3):
        offset = (2 - channel) * plane_size
        for row in range(height):
            top = row // 2 * pitch * 2 + offset + row % 2
            stop = row * stride + stride
            base = row * stride + channel
            residual[base:stop:8] = colors[top:top + even * 4:4]
            residual[base + 4:stop:8] = colors[top + 2:top + 2 + odd * 4:4]
    for row in range(height):
        base = row * stride
        residual[base + 3:base + stride:4] = alpha[row * pitch:row * pitch + width]
    return Canvas(width, height, restore(residual, width, height), colors, alpha)


def rebuild(raw, image, rgba):
    if rgba == image.rgba:
        return raw
    width, height = image.width, image.height
    if type(rgba) is not bytes or len(rgba) != len(image.rgba):
        raise GameAssetError('dimensions', 'QNT2 replacement must preserve original geometry')
    pitch, padded_height = (width + 1) & ~1, (height + 1) & ~1
    plane_size = pitch * padded_height
    stride = width * 4
    residual = predict(rgba, width, height)
    colors, alpha = bytearray(image.colors), bytearray(image.alpha)
    even, odd = (width + 1) // 2, width // 2
    for channel in range(3):
        offset = (2 - channel) * plane_size
        for row in range(height):
            top = row // 2 * pitch * 2 + offset + row % 2
            stop = row * stride + stride
            base = row * stride + channel
            colors[top:top + even * 4:4] = residual[base:stop:8]
            colors[top + 2:top + 2 + odd * 4:4] = residual[base + 4:stop:8]
    for row in range(height):
        base = row * stride
        alpha[row * pitch:row * pitch + width] = residual[base + 3:base + stride:4]
    color_wire = zlib.compress(colors, 6)
    alpha_wire = zlib.compress(alpha, 6)
    result = raw[:36] + struct.pack('<II', len(color_wire), len(alpha_wire)) + raw[44:68] + color_wire + alpha_wire
    if decode(result).rgba != rgba:
        raise GameAssetError('integrity', 'Rebuilt QNT2 pixels differ from requested pixels')
    return result
