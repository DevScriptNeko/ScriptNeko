# SPDX-License-Identifier: GPL-3.0-only
"""Independent block encoding fallback for local edits to plain DDS textures."""

from io import BytesIO

from PIL import Image

from .dds_surfaces import BC1, BC4, BC7


BC7_WEIGHTS = (0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64)
BC7_SHORT_WEIGHTS = (0, 21, 43, 64)


def serialize_mode(fields):
    offset, block = 0, 0
    for number, width in fields:
        if not 0 <= number < 1 << width:
            raise ValueError('A BC7 mode field exceeds its width')
        block |= number << offset
        offset += width
    if offset != 128:
        raise ValueError('A BC7 block must contain 128 bits')
    return block.to_bytes(16, 'little')


def squared(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b))


def choose_palette(colors, first, last, weights):
    palette = [tuple(((64 - weight) * a + weight * b + 32) >> 6 for a, b in zip(first, last))
               for weight in weights]
    indices, errors = [], []
    for color in colors:
        error, index = min((squared(color, item), i) for i, item in enumerate(palette))
        indices.append(index)
        errors.append(error)
    return indices, sum(errors)


def extremes(colors):
    low = min(colors, key=sum)
    far = max(colors, key=lambda c: squared(c, low))
    return max(colors, key=lambda c: squared(c, far)), far


def parity_endpoint(color):
    return min((tuple(min(255 if bit else 254, (v & 254) | bit) for v in color)
                for bit in (0, 1)), key=lambda candidate: squared(candidate, color))


def mode_six(colors):
    first, last = map(parity_endpoint, extremes(colors))
    indexes, loss = choose_palette(colors, first, last, BC7_WEIGHTS)
    if indexes[0] >= 8:
        first, last = last, first
        indexes = [15 - i for i in indexes]
    fields = [(1 << 6, 7)]
    fields.extend((color[c] >> 1, 7) for c in range(4) for color in (first, last))
    fields.extend(((first[0] & 1, 1), (last[0] & 1, 1), (indexes[0], 3)))
    fields.extend((i, 4) for i in indexes[1:])
    return serialize_mode(fields), loss


def mode_five(colors):
    rgb = [color[:3] for color in colors]
    alpha = [(color[3],) for color in colors]
    first, last = (tuple((v & 254) | (v >> 7) for v in color) for color in extremes(rgb))
    alpha_first, alpha_last = min(alpha), max(alpha)
    indices, rgb_loss = choose_palette(rgb, first, last, BC7_SHORT_WEIGHTS)
    alpha_indices, alpha_loss = choose_palette(alpha, alpha_first, alpha_last, BC7_SHORT_WEIGHTS)
    if indices[0] >= 2:
        first, last = last, first
        indices = [3 - i for i in indices]
    if alpha_indices[0] >= 2:
        alpha_first, alpha_last = alpha_last, alpha_first
        alpha_indices = [3 - i for i in alpha_indices]
    fields = [(1 << 5, 6), (0, 2)]
    fields.extend((color[c] >> 1, 7) for c in range(3) for color in (first, last))
    fields.extend(((alpha_first[0], 8), (alpha_last[0], 8)))
    for stream in (indices, alpha_indices):
        fields.append((stream[0], 1))
        fields.extend((i, 2) for i in stream[1:])
    return serialize_mode(fields), rgb_loss + alpha_loss


def encode_bc7(raw):
    colors = [tuple(raw[i:i + 4]) for i in range(0, 64, 4)]
    return min((mode_six(colors), mode_five(colors)), key=lambda item: item[1])[0]


def bc4_palette(first, last):
    if first > last:
        return [first, last] + [((7 - i) * first + i * last) // 7 for i in range(1, 7)]
    return [first, last] + [((5 - i) * first + i * last) // 5 for i in range(1, 5)] + [0, 255]


def encode_bc4(raw):
    colors = [tuple(raw[i:i + 4]) for i in range(0, 64, 4)]
    if any(r != g or r != b or a != 255 for r, g, b, a in colors):
        raise ValueError('A BC4 texture requires opaque grayscale pixels')
    values = [color[0] for color in colors]
    low, high = min(values), max(values)
    candidates = [(high, low)]
    interior = [v for v in values if 0 < v < 255]
    if interior:
        candidates.append((min(interior), max(interior)))
    best = None
    for first, last in candidates:
        palette = bc4_palette(first, last)
        matches = [min(((value - p) ** 2, i) for i, p in enumerate(palette)) for value in values]
        candidate = (sum(error for error, _ in matches), bytes((first, last)) +
                     sum(i << (3 * ordinal) for ordinal, (_, i) in enumerate(matches)).to_bytes(6, 'little'))
        if best is None or candidate < best:
            best = candidate
    return best[1]


def encode_bc1(raw):
    if any(alpha not in (0, 255) for alpha in raw[3::4]):
        raise ValueError('BC1 accepts opaque and fully transparent pixels only')
    with Image.frombytes('RGBA', (4, 4), raw) as image, BytesIO() as output:
        image.save(output, format='DDS', pixel_format='DXT1')
        result = output.getvalue()[128:]
    if len(result) != 8:
        raise ValueError('BC1 encoder returned an incomplete block')
    return result


ENCODERS = {BC1: encode_bc1, BC4: encode_bc4, BC7: encode_bc7}
