# SPDX-License-Identifier: GPL-3.0-only
"""Stable, block-aligned view geometry for bounded SDK texture projections."""
from dataclasses import dataclass
from struct import pack

from PIL import Image

from scriptneko.sdk import MAX_DOCUMENT_PIXELS, MAX_IMAGE_FRAMES, MAX_IMAGE_PIXELS


# 1024-square RGBA remains well under the host PNG limit even for noisy pixels.
TILE_SIDE = 1024
COMPACT_TILE_SIDE = 2048
MAX_SIDE = 8192
_STORAGE = {1: (1, 4), 15: (4, 8), 17: (4, 16), 20: (4, 16), 28: (4, 16)}
_BC5_PALETTE_SELECTORS = pack('<Q', sum(index << (index * 3) for index in range(8)))[:6]


@dataclass(frozen=True)
class TextureTile:
    level: int
    x: int
    y: int
    width: int
    height: int

    @property
    def frame_id(self):
        return f'mip-{self.level}-{self.x}-{self.y}'


def texture_tiles(width, height, mip_count, *, compact=False):
    if (type(width) is not int or type(height) is not int or type(mip_count) is not int
            or not 1 <= width <= MAX_SIDE or not 1 <= height <= MAX_SIDE
            or not 1 <= mip_count <= max(width, height).bit_length()):
        raise ValueError('Invalid native texture geometry')
    frames = []
    pixels = 0
    side = COMPACT_TILE_SIDE if compact else TILE_SIDE
    for level in range(mip_count):
        for y in range(0, height, side):
            for x in range(0, width, side):
                tile = TextureTile(level, x, y, min(side, width - x), min(side, height - y))
                frames.append(tile)
                pixels += tile.width * tile.height
        width, height = max(1, width // 2), max(1, height // 2)
    if (len(frames) > MAX_IMAGE_FRAMES or pixels > MAX_DOCUMENT_PIXELS
            or side ** 2 > MAX_IMAGE_PIXELS):
        raise ValueError('Native texture exceeds the SDK image geometry limits')
    return tuple(frames)


def tile_layout(fmt, width, height, tile, native_size):
    """Return native row offsets and byte width for a tile of a tight mip."""
    if fmt not in _STORAGE or not 1 <= width <= MAX_SIDE or not 1 <= height <= MAX_SIDE:
        raise ValueError('Unsupported native texture layout')
    side, block_bytes = _STORAGE[fmt]
    if (type(tile) is not TextureTile or not 0 <= tile.x < width or not 0 <= tile.y < height
            or not 1 <= tile.width <= min(COMPACT_TILE_SIDE, width - tile.x)
            or not 1 <= tile.height <= min(COMPACT_TILE_SIDE, height - tile.y)
            or tile.x % side or tile.y % side
            or (tile.width % side and tile.x + tile.width != width)
            or (tile.height % side and tile.y + tile.height != height)):
        raise ValueError('Tile must cover complete native blocks except at texture edges')
    stride = ((width + side - 1) // side) * block_bytes
    if native_size != stride * ((height + side - 1) // side):
        raise ValueError('Expected an exact tight native mip extent')
    start = tile.y // side * stride + tile.x // side * block_bytes
    rows = (tile.height + side - 1) // side
    row_bytes = ((tile.width + side - 1) // side) * block_bytes
    return range(start, start + rows * stride, stride), row_bytes


def extract_tile(native, fmt, width, height, tile):
    rows, row_bytes = tile_layout(fmt, width, height, tile, len(native))
    view = memoryview(native)
    return b''.join(view[offset:offset + row_bytes] for offset in rows)


def write_tile(native, fmt, width, height, tile, replacement):
    rows, row_bytes = tile_layout(fmt, width, height, tile, len(native))
    if type(native) is not bytearray or type(replacement) is not bytes or len(replacement) != len(rows) * row_bytes:
        raise ValueError('Replacement requires an exact native tile extent')
    for index, offset in enumerate(rows):
        native[offset:offset + row_bytes] = replacement[index * row_bytes:(index + 1) * row_bytes]


def decode_tile(native, fmt, width, height, tile):
    """Decode one independent tile to the editor's RGBA8 representation."""
    from scriptneko.sdk import decode_bc1_rgba
    from scriptneko.sdk import decode_bc3_rgba

    payload = extract_tile(native, fmt, width, height, tile)
    if fmt == 15:
        return decode_bc1_rgba(payload, tile.width, tile.height)
    if fmt == 17:
        return decode_bc3_rgba(payload, tile.width, tile.height)
    size = tile.width, tile.height
    if fmt == 1:
        with Image.frombytes('RGBA', size, payload, 'raw', 'BGRA') as image:
            return image.tobytes()
    if fmt == 28:
        with Image.frombytes('RGBA', size, payload, 'bcn', (7, 'BC7')) as image:
            return image.tobytes()
    with Image.frombytes('RGB', size, payload, 'bcn', (5, 'BC5')) as image:
        with image.convert('RGBA') as rgba:
            return rgba.tobytes()


def _bc5_selectors(payload, width, height, rgba):
    tile = TextureTile(0, 0, 0, width, height)
    baseline = decode_tile(payload, 20, width, height, tile)
    if rgba == baseline:
        return payload
    output = bytearray(payload)
    columns = (width + 3) // 4
    for y in range(0, height, 4):
        for x in range(0, width, 4):
            offset = ((y // 4) * columns + x // 4) * 16
            edits = {}
            for dy in range(min(4, height - y)):
                for dx in range(min(4, width - x)):
                    start = ((y + dy) * width + x + dx) * 4
                    target = rgba[start:start + 4]
                    if target != baseline[start:start + 4]:
                        if target[2:] != baseline[start + 2:start + 4]:
                            raise ValueError('BC5 supports changes to channels R and G only')
                        edits[dy * 4 + dx] = target
            if not edits:
                continue
            palette = decode_tile(payload[offset:offset + 2] + _BC5_PALETTE_SELECTORS
                                  + payload[offset + 8:offset + 10] + _BC5_PALETTE_SELECTORS,
                                  20, 4, 4, TextureTile(0, 0, 0, 4, 4))
            for channel in (0, 1):
                start = offset + channel * 8 + 2
                native_indexes = int.from_bytes(payload[start:start + 6], 'little')
                indexes = {palette[index * 4 + channel]: index for index in reversed(range(8))}
                for pixel, target in edits.items():
                    prior = (native_indexes >> (pixel * 3)) & 7
                    if target[channel] == palette[prior * 4 + channel]:
                        continue
                    if target[channel] not in indexes:
                        raise ValueError('BC5 edit requires an exact native channel palette value')
                    shift = pixel * 3
                    native_indexes = (native_indexes & ~(7 << shift)) | (indexes[target[channel]] << shift)
                output[start:start + 6] = native_indexes.to_bytes(6, 'little')
    result = bytes(output)
    if decode_tile(result, 20, width, height, tile) != rgba:
        raise ValueError('BC5 edit did not reproduce the target pixels')
    return result


def write_exact_palette_tile(native, fmt, width, height, tile, rgba):
    """Apply exact edits without re-encoding unaffected native blocks."""
    from plugins.vn_unity_container.bc7 import encode as encode_bc7
    from scriptneko.sdk import encode_bc1_indices
    from scriptneko.sdk import encode_bc3_palette_indices

    if fmt not in _STORAGE:
        raise ValueError('Exact tile recoloring is not available for this native format')
    if type(rgba) is not bytes or len(rgba) != tile.width * tile.height * 4:
        raise ValueError('Expected exact RGBA bytes for the tile size')
    payload = extract_tile(native, fmt, width, height, tile)
    if fmt == 1:
        with Image.frombytes('RGBA', (tile.width, tile.height), rgba) as image:
            replacement = image.tobytes('raw', 'BGRA')
    elif fmt == 15:
        replacement = encode_bc1_indices(payload, tile.width, tile.height, rgba)
    elif fmt == 17:
        replacement = encode_bc3_palette_indices(payload, tile.width, tile.height, rgba)
    elif fmt == 20:
        replacement = _bc5_selectors(payload, tile.width, tile.height, rgba)
    else:
        replacement = encode_bc7(payload, tile.width, tile.height, rgba, lambda: None)
    write_tile(native, fmt, width, height, tile, replacement)
