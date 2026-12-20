"""Exact BC7 edits by original block reuse or representable two-color blocks.

Format facts: https://learn.microsoft.com/en-us/windows/uwp/graphics-concepts/bc7-format
Decoding uses the existing Pillow BCn decoder. No game assets are bundled.
SPDX-License-Identifier: GPL-3.0-only
"""

from PIL import Image

from scriptneko.sdk import GameAssetError

MAX_DONOR_PATTERNS = 16384


def decode(raw, width, height):
    if len(raw) != ((width + 3) // 4) * ((height + 3) // 4) * 16:
        raise GameAssetError(
            "geometry", "BC7 payload differs from its complete block extent"
        )
    try:
        return Image.frombytes(
            "RGBA", (width, height), raw, "bcn", (7, "BC7")
        ).tobytes()
    except (OSError, ValueError) as error:
        raise GameAssetError("image", "Cannot decode native BC7 blocks") from error


def bits(fields):
    value, offset = 0, 0
    for number, width in fields:
        value |= number << offset
        offset += width
    if offset != 128:
        raise ValueError("BC7 block requires exactly 128 bits")
    return value.to_bytes(16, "little")


def endpoints(block):
    colors = tuple(block[i : i + 4] for i in range(0, 64, 4))
    first = colors[0]
    last = next((value for value in colors if value != first), first)
    if any(value not in (first, last) for value in colors):
        return None
    return first, last, tuple(int(value != first) for value in colors)


def two_color_block(block):
    pair = endpoints(block)
    if pair is None:
        return None
    first, last, indexes = pair
    if all(
        all((channel & 1) == (color[0] & 1) for channel in color)
        for color in (first, last)
    ):
        fields = [(1 << 6, 7)]
        fields.extend(
            (color[channel] >> 1, 7) for channel in range(4) for color in (first, last)
        )
        fields.extend(((first[0] & 1, 1), (last[0] & 1, 1), (0, 3)))
        fields.extend((15 * index, 4) for index in indexes[1:])
        return bits(fields)
    if all(
        (channel & 1) == channel >> 7
        for color in (first, last)
        for channel in color[:3]
    ):
        fields = [(1 << 5, 6), (0, 2)]
        fields.extend(
            (color[channel] >> 1, 7) for channel in range(3) for color in (first, last)
        )
        fields.extend(((first[3], 8), (last[3], 8)))
        for _ in range(2):
            fields.append((0, 1))
            fields.extend((3 * index, 2) for index in indexes[1:])
        return bits(fields)
    return None


def block_pixels(pixels, width, height, x, y):
    rows = []
    for row in range(y, min(y + 4, height)):
        offset = (row * width + x) * 4
        data = pixels[offset : offset + min(4, width - x) * 4]
        rows.append(data + data[-4:] * (4 - len(data) // 4))
    rows.extend(rows[-1:] * (4 - len(rows)))
    return b"".join(rows)


def encode(original, width, height, target, check):
    if len(target) != width * height * 4:
        raise GameAssetError(
            "geometry", "BC7 edit differs from its native mip dimensions"
        )
    baseline = decode(original, width, height)
    if baseline == target:
        return original
    result = bytearray(original)
    pending = {}
    for y in range(0, height, 4):
        check()
        for x in range(0, width, 4):
            current = block_pixels(baseline, width, height, x, y)
            wanted = block_pixels(target, width, height, x, y)
            if current == wanted:
                continue
            offset = ((y // 4) * ((width + 3) // 4) + x // 4) * 16
            encoded = two_color_block(wanted)
            if encoded is None:
                pending.setdefault(wanted, []).append(offset)
                if len(pending) > MAX_DONOR_PATTERNS:
                    raise GameAssetError(
                        "limit", "BC7 edit exceeds the exact block pattern budget"
                    )
            else:
                result[offset : offset + 16] = encoded
    if pending:
        for y in range(0, height - 3, 4):
            check()
            for x in range(0, width - 3, 4):
                targets = pending.pop(block_pixels(baseline, width, height, x, y), ())
                source = ((y // 4) * ((width + 3) // 4) + x // 4) * 16
                for destination in targets:
                    result[destination : destination + 16] = original[
                        source : source + 16
                    ]
            if not pending:
                break
    if pending or decode(bytes(result), width, height) != target:
        raise GameAssetError(
            "palette",
            "BC7 edit requires exact reusable blocks or supported two-color blocks",
        )
    return bytes(result)
