# SPDX-License-Identifier: GPL-3.0-only
"""Lossless CBG2 alpha-only writes with the original color stream preserved.

Format reference: GARbro ImageCBG.cs at 9d13e023a2116fb04f5295ddd9c8b0d5568508b5.
This writer uses independently implemented literals and distance-one repeats.
"""

from struct import pack, unpack_from

from .cbg1 import MAGIC, MAX_BYTES, MAX_PIXELS, _integer, fail


V2 = b'\x02\0'


def alpha_start(raw):
    if type(raw) is not bytes or not 180 <= len(raw) <= MAX_BYTES or raw[:16] != MAGIC or raw[46:48] != V2:
        fail('variant', 'The exact CBG2 alpha transport requires native V2 input')
    width, height, bpp = unpack_from('<HHI', raw, 16)
    if not (0 < width <= 8192 and 0 < height <= 8192 and width * height <= MAX_PIXELS
            and width % 8 == height % 8 == 0 and bpp == 32 and unpack_from('<I', raw, 40)[0] == 132):
        fail('variant', 'The exact CBG2 alpha transport requires qualified aligned BGRA32 geometry')
    offset = 180
    for _ in range(16 + 176):
        _, offset = _integer(raw, offset)
    rows = height // 8
    after_table = offset + 4 * (rows + 1)
    if after_table > len(raw) - 4:
        fail('truncated', 'Missing CBG2 row table or alpha marker')
    indices = tuple(n + 180 for n in unpack_from(f'<{rows + 1}I', raw, offset))
    if indices[0] != after_table or any(a >= b for a, b in zip(indices, indices[1:])) or indices[-1] > len(raw) - 4:
        fail('address', 'CBG2 alpha stream does not follow its bounded color rows')
    return indices[-1]


def write_alpha(pixels, check):
    if pixels.count(255) == len(pixels):
        return bytes(4)
    output = bytearray(b'\x01\0\0\0')
    current = 0
    next_check = 0
    while current < len(pixels):
        if current >= next_check:
            check()
            next_check = current + 65536
        flag = len(output)
        output.append(0)
        for bit in range(8):
            if current == len(pixels):
                break
            stop = min(current + 130, len(pixels))
            count = 0
            if current and pixels[current] == pixels[current - 1]:
                value = pixels[current]
                while current + count < stop and pixels[current + count] == value:
                    count += 1
            if count >= 3:
                output[flag] |= 1 << bit
                output.extend(pack('<H', ((count - 3) << 9) | 63))
                current += count
            else:
                output.append(pixels[current])
                current += 1
    return bytes(output)


def try_same_format(original, width, height, baseline, edited, check):
    if original[46:48] != V2 or any(baseline[channel::4] != edited[channel::4] for channel in range(3)):
        return None
    from .cbg2 import native

    tail = alpha_start(original)
    result = original[:tail] + write_alpha(edited[3::4], check)
    if native(result, check) != (width, height, edited):
        fail('image', 'The native CBG2 alpha edit failed exact RGBA readback')
    return result


def verify_same_format(original, replacement, check):
    if original == replacement:
        return
    from .cbg2 import native

    tail = alpha_start(original)
    if replacement[:tail] != original[:tail]:
        fail('image', 'CBG2 color data and row layout must stay byte-identical')
    width, height, actual = native(replacement, check)
    if replacement[tail:] != write_alpha(actual[3::4], check):
        fail('image', 'Use the canonical stock-color CBG2 transparency transport')
    if unpack_from('<HH', original, 16) != (width, height):
        fail('image', 'CBG2 transparency may not change geometry')
