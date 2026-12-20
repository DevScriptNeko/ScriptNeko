# SPDX-License-Identifier: GPL-3.0-only
from scriptneko.sdk import GameAssetError

MAGIC = b'CompressedBG___\0'
CONFIG = {'variant': 'cbg1-gray8-bgr24-bgra32-v1'}
TALL_CONFIG = {'variant': 'cbg1-tall-gray8-bgr24-bgra32-v1'}
TILE_ROWS = 1024
MAX_BYTES = 128 * 1024**2
MAX_PIXELS = 16_000_000
MAX_CACHE_BYTES = 64 * 1024**2


def fail(code, message):
    raise GameAssetError(code, message)


def _represent(table, seed, *, encode):
    result = bytearray()
    for value in table:
        low = 20021 * (seed & 65535)
        high = (20021 * (seed >> 16) + seed * 346 + (low >> 16)) & 65535
        seed = ((high << 16) + (low & 65535) + 1) & 0xffffffff
        result.append((value + (high & 255) if encode else value - (high & 255)) & 255)
    return bytes(result)


def _integer(raw, position):
    value = 0
    for shift in range(0, 35, 7):
        if position >= len(raw):
            fail('truncated', 'CBG1 integer is truncated')
        byte = raw[position]
        position += 1
        value |= (byte & 127) << shift
        if value > 0xffffffff:
            fail('compression', 'CBG1 integer exceeds its unsigned field')
        if not byte & 128:
            return value, position
    fail('compression', 'CBG1 integer exceeds five bytes')
