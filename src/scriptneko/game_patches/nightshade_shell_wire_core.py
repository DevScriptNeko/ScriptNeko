# SPDX-License-Identifier: GPL-3.0-only
"""Nightshade shell extent checks for a stock-relative Windows patch."""

from hashlib import sha256
from struct import unpack_from

from scriptneko.sdk import GameAssetError


STOCK_PIN = 'ef6636a3651c1c7e907595e6ac84851ae3fc1eefd508f26bac6020e50b33441c'
STOCK_SIZE = 1200640
# Each tuple gives the fixed native pixel and mask starts, width, and depth.
EXTENTS = (
    (918556, 918684, 32, 1), (918856, 921928, 32, 24),
    (922096, 922864, 16, 24), (922968, 924696, 24, 24),
    (924832, 927904, 32, 24), (928072, 940360, 64, 24),
    (940912, 990064, 128, 24), (992152, 1188760, 256, 24),
)


def shell_pixels(stock, candidate):
    if (type(stock) is not bytes or type(candidate) is not bytes or len(stock) != STOCK_SIZE
            or len(candidate) != STOCK_SIZE or sha256(stock).hexdigest() != STOCK_PIN):
        raise GameAssetError('source_fingerprint', 'Select the exact unsigned Nightshade executable')
    result = bytearray(stock)
    for image_start, mask_start, width, depth in EXTENTS:
        image_stride = (width * depth + 31) // 32 * 4
        mask_stride = (width + 31) // 32 * 4
        for y in range(width):
            image_row = image_start + y * image_stride
            mask_row = mask_start + y * mask_stride
            if depth == 1:
                for x in range(mask_stride):
                    visible = 255 ^ stock[mask_row + x]
                    at = image_row + x
                    result[at] = stock[at] ^ ((stock[at] ^ candidate[at]) & visible)
                continue
            for x in range(width):
                index, bit = divmod(x, 8)
                if not stock[mask_row + index] & (0x80 >> bit):
                    at = image_row + x * 3
                    result[at:at + 3] = candidate[at:at + 3]
    return bytes(result)


def validated_shell_export(stock, export, checksum_field, checksum):
    if stock == export:
        return stock
    resolved = shell_pixels(stock, export)
    expected_checksum, = unpack_from('<I', export, checksum_field)
    if (expected_checksum != checksum(export) or resolved[:checksum_field] != export[:checksum_field]
            or resolved[checksum_field + 4:] != export[checksum_field + 4:]):
        raise GameAssetError('invalid', 'The Nightshade export changed more than the admitted shell pixels')
    return resolved
