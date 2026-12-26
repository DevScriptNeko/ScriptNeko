# SPDX-License-Identifier: GPL-3.0-only
"""Retain every non-IDAT byte for the reviewed RGB8 and RGBA8 canvases."""
from struct import pack
import zlib

from scriptneko.sdk import GameAssetError, decode_png_rgba, parse_png_chunks


def _png_check(ok):
    if not ok:
        raise GameAssetError('variant', 'Expected the reviewed PNG geometry and metadata')


def preserve_png(original, replacement):
    """Use only after checking the original member pin. Accept a lossless PNG."""
    width, height, color, chunks, trailer = parse_png_chunks(original)
    _png_check(0 < width <= 800 and 0 < height <= 600 and color in (2, 6) and not trailer)
    header = chunks[0][1]
    _png_check(header[8:12] == bytes((8, color, 0, 0)) and header[12] in (0, 1))
    _png_check(all(k in (b'IHDR', b'IDAT', b'IEND', b'gAMA', b'tEXt', b'sRGB', b'bKGD',
                        b'pHYs', b'tIME', b'iCCP', b'iTXt', b'cHRM') for k, _, _ in chunks))
    before = decode_png_rgba(original)
    after = decode_png_rgba(replacement)
    _png_check(after[:2] == before[:2] == (width, height))
    if after == before:
        return original
    pixels = after[2]
    _png_check(color == 6 or pixels[3::4] == b'\xff' * (width * height))
    passes = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
              (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2)) if header[12] else ((0, 0, 1, 1),)
    channels = 3 if color == 2 else 4
    rows = bytearray()
    for x, y, dx, dy in passes:
        if x >= width:
            continue
        count = len(range(x, width, dx))
        for line in range(y, height, dy):
            start = (line * width + x) * 4
            stop = (line + 1) * width * 4
            row = bytearray(count * channels)
            for channel in range(channels):
                row[channel::channels] = pixels[start + channel:stop:4 * dx]
            rows.append(0)
            rows.extend(row)
    data = zlib.compress(rows)
    block = pack('>I', len(data)) + b'IDAT' + data + pack('>I', zlib.crc32(b'IDAT' + data))
    parts = [original[:8]]
    for kind, _, native in chunks:
        if kind == b'IDAT':
            if block:
                parts.append(block)
                block = b''
        else:
            parts.append(native)
    output = b''.join(parts)
    _png_check(not block and decode_png_rgba(output) == after)
    return output
