# SPDX-License-Identifier: GPL-3.0-only
"""Bounded BC1 pixel projection and exact native palette selector edits."""
from struct import unpack_from

from scriptneko.game_assets.contracts import GameAssetError


def fail(code, message):
    raise GameAssetError(code, message)


def decode_bc1_rgba(payload, width, height):
    if (type(width) is not int or type(height) is not int or not 1 <= width <= 8192
            or not 1 <= height <= 8192 or width * height > 32 * 1024**2
            or type(payload) is not bytes
            or len(payload) != ((width + 3) // 4) * ((height + 3) // 4) * 8):
        fail('bounds', 'BC1 payload does not match its bounded dimensions')
    from PIL import Image
    try:
        with Image.frombytes('RGBA', (width, height), payload, 'bcn', (1, 'DXT1')) as image:
            return image.tobytes()
    except (OSError, ValueError) as error:
        raise GameAssetError('image', 'BC1 texture cannot be decoded') from error


def encode_bc1_indices(payload, width, height, pixels):
    baseline = decode_bc1_rgba(payload, width, height)
    if type(pixels) is not bytes or len(pixels) != width * height * 4:
        fail('image', 'BC1 replacement requires exact RGBA pixels')
    if pixels == baseline:
        return payload
    blocks = (width + 3) // 4
    output = bytearray(payload)
    for block_y in range(0, height, 4):
        for block_x in range(0, width, 4):
            offset = (block_y // 4 * blocks + block_x // 4) * 8
            edits = {}
            for y in range(min(4, height - block_y)):
                for x in range(min(4, width - block_x)):
                    cursor = ((block_y + y) * width + block_x + x) * 4
                    value = pixels[cursor:cursor + 4]
                    if value != baseline[cursor:cursor + 4]:
                        edits[y * 4 + x] = value
            if not edits:
                continue
            palette = decode_bc1_rgba(payload[offset:offset + 4] + b'\xe4' * 4, 4, 4)
            by_color = {palette[i * 4:i * 4 + 4]: i for i in range(4)}
            selectors, = unpack_from('<I', payload, offset + 4)
            for position, value in edits.items():
                if value not in by_color:
                    fail('representability', 'DXT1 edit requires an exact native block palette color')
                shift = position * 2
                selectors = (selectors & ~(3 << shift)) | (by_color[value] << shift)
            output[offset + 4:offset + 8] = selectors.to_bytes(4, 'little')
    return bytes(output)


