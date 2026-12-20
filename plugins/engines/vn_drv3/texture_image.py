# SPDX-License-Identifier: GPL-3.0-only
"""SDK image projection for verified, tightly stored Danganronpa V3 mip chains."""
from collections.abc import Mapping
from struct import Struct

from PIL import Image

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png
from scriptneko.sdk import MAX_IMAGE_BYTES

from .texture_tiles import decode_tile, texture_tiles, tile_layout, write_exact_palette_tile


IMAGE = 'vn_drv3:srd-tight-mips'
VARIANT = 'drv3-pc-linear-srd-tight-v1'
COMPACT_VARIANT = 'drv3-pc-linear-srd-2048-tiles-v1'
ATLAS_VARIANT = 'drv3-pc-linear-srd-mip-tail-v1'
HEADER = Struct('<4sHHBB')
MAGIC = b'D3TX'
BLOCK_BYTES = {15: 8, 17: 16, 20: 16, 28: 16}


def levels(fmt, width, height, count):
    offset = HEADER.size
    for _ in range(count):
        if fmt == 1:
            size = width * height * 4
        else:
            size = ((width + 3) // 4) * ((height + 3) // 4) * BLOCK_BYTES[fmt]
        yield width, height, offset, offset + size
        offset += size
        width, height = max(1, width // 2), max(1, height // 2)


def layout(raw, *, compact=False):
    if type(raw) is not bytes or not HEADER.size < len(raw) <= MAX_IMAGE_BYTES:
        raise GameAssetError('bounds', 'Expected a bounded Danganronpa V3 texture projection')
    magic, width, height, fmt, count = HEADER.unpack_from(raw)
    if magic != MAGIC or fmt not in (1, *BLOCK_BYTES):
        raise GameAssetError('variant', 'Unsupported Danganronpa V3 texture format')
    try:
        tiles = texture_tiles(width, height, count, compact=compact)
    except ValueError as error:
        raise GameAssetError('geometry', str(error)) from error
    spans = tuple(levels(fmt, width, height, count))
    if spans[-1][3] != len(raw):
        raise GameAssetError('bounds', 'Danganronpa V3 mip data does not match its declared extent')
    return fmt, spans, tiles


def frame_groups(tiles):
    """Stack small whole mip levels vertically in one editable PNG."""
    regular, tail = [], []
    for tile in tiles:
        if tile.level and tile.x == tile.y == 0 and max(tile.width, tile.height) <= 256:
            tail.append(tile)
        else:
            regular.append((tile.frame_id, (tile,)))
    if tail:
        regular.append(('mip-tail', tuple(tail)))
    return regular


def frame_size(tiles):
    return max(tile.width for tile in tiles), sum(tile.height for tile in tiles)


def frame_pixels(fmt, spans, tiles, raw):
    view = memoryview(raw)
    if len(tiles) == 1:
        tile = tiles[0]
        width, height, offset, end = spans[tile.level]
        return decode_tile(view[offset:end], fmt, width, height, tile)
    with Image.new('RGBA', frame_size(tiles)) as image:
        top = 0
        for tile in tiles:
            width, height, offset, end = spans[tile.level]
            pixels = decode_tile(view[offset:end], fmt, width, height, tile)
            with Image.frombytes('RGBA', (tile.width, tile.height), pixels) as part:
                image.paste(part, (0, top))
            top += tile.height
        return image.tobytes()


class TightMipImage:
    api_version, version, can_write = 1, '1.0.0', True
    codec_id = IMAGE
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or config.keys() != {'variant'}
                or config['variant'] not in (VARIANT, COMPACT_VARIANT, ATLAS_VARIANT)):
            raise GameAssetError('config', 'Select the verified Danganronpa V3 tight mip projection')

    def decode(self, raw, config):
        self.validate_config(config)
        fmt, spans, tiles = layout(raw, compact=config['variant'] != VARIANT)
        frames = []
        groups = frame_groups(tiles) if config['variant'] == ATLAS_VARIANT else (
            (tile.frame_id, (tile,)) for tile in tiles)
        for frame_id, group in groups:
            width, height = frame_size(group)
            png = encode_rgba_png(width, height, frame_pixels(fmt, spans, group, raw))
            frames.append(ImageFrame(frame_id, png, width, height))
        return ImageDocument(self.codec_id, raw, tuple(frames))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id != self.codec_id or not isinstance(replacements, Mapping):
            raise GameAssetError('contract', 'Expected the original Danganronpa V3 texture projection')
        raw = document.raw
        atlas = config['variant'] == ATLAS_VARIANT
        fmt, spans, tiles = layout(raw, compact=config['variant'] != VARIANT)
        known = dict(frame_groups(tiles)) if atlas else {tile.frame_id: (tile,) for tile in tiles}
        if replacements.keys() - known.keys():
            raise GameAssetError('frame', 'Unknown Danganronpa V3 texture tile')
        if not replacements:
            return raw
        changed = {}
        for frame_id, png in replacements.items():
            group = known[frame_id]
            tile_width, tile_height, pixels = decode_png_rgba(png)
            if (tile_width, tile_height) != frame_size(group):
                raise GameAssetError('geometry', 'Keep the native Danganronpa V3 texture tile dimensions')
            top = 0
            for tile in group:
                width, height, offset, end = spans[tile.level]
                if tile.level not in changed:
                    changed[tile.level] = bytearray(memoryview(raw)[offset:end])
                if tile.width == tile_width:
                    part = pixels[top * tile_width * 4:(top + tile.height) * tile_width * 4]
                else:
                    rows = range(top * tile_width * 4, (top + tile.height) * tile_width * 4, tile_width * 4)
                    if any(any(pixels[at + tile.width * 4:at + tile_width * 4]) for at in rows):
                        raise GameAssetError('geometry', 'Keep unused mip atlas pixels transparent')
                    part = b''.join(pixels[at:at + tile.width * 4] for at in rows)
                try:
                    write_exact_palette_tile(changed[tile.level], fmt, width, height, tile, part)
                except ValueError as error:
                    raise GameAssetError('representability', str(error)) from error
                top += tile.height
        result = bytearray(raw)
        for level, replacement in changed.items():
            _, _, offset, end = spans[level]
            result[offset:end] = replacement
        return bytes(result)
