# SPDX-License-Identifier: GPL-3.0-only
"""Exact opaque RGB565 endpoint writing for one stock Ch.5 BC1 texture."""

from hashlib import sha256
from struct import pack

from plugins.vn_unity_container.exact_textures import ExactBc1TextureCodec, describe, fail
from plugins.vn_unity_container.bc1 import checker, decode_bc1, palette


ID = 'vn_rei_managed_ui:black-bc1'
HEADER_SHA256 = '256f2db726a85a615d7eca310db8e379f1afdd4e3f4398db245d767655cf1d1f'
GEOMETRY = (800, 600, 10, 1, 240000)


def rgb565(pixel):
    r, g, b, a = pixel
    word = (r >> 3) << 11 | (g >> 2) << 5 | (b >> 3)
    if a != 255 or palette(pack('<HH', word, word), 0)[0] != pixel:
        fail('representability', 'Edited black texture blocks require exact opaque RGB565 pixels')
    return word


class ExactBlackBC1(ExactBc1TextureCodec):
    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.codec_id = ID

    @staticmethod
    def describe_texture(prefix, version, size):
        layout = describe(prefix, version, size)
        geometry = (layout.width, layout.height, layout.native_format, layout.mip_count, layout.byte_count)
        if (layout.name, geometry, sha256(layout.prefix).hexdigest()) != ('black', GEOMETRY, HEADER_SHA256):
            fail('geometry', 'The reserved Ch.5 black BC1 texture header differs')
        return layout

    def encode_pixels(self, original, width, height, pixels, native_format):
        if (width, height, native_format) != GEOMETRY[:3] or len(pixels) != width * height * 4:
            fail('geometry', 'Preserve the exact Ch.5 black BC1 texture dimensions')
        cancel = checker(self.cancellation)
        before = decode_bc1(original, width, height, cancellation=self.cancellation)
        encoded = bytearray(original)
        stride = width * 4
        block_offset = 0
        for y in range(0, height, 4):
            cancel()
            for x in range(0, stride, 16):
                starts = [(y + row) * stride + x for row in range(4)]
                target = [pixels[start:start + 16] for start in starts]
                if target != [before[start:start + 16] for start in starts]:
                    pixels_in_block = [row[offset:offset + 4] for row in target for offset in range(0, 16, 4)]
                    table = {pixel: rgb565(pixel) for pixel in set(pixels_in_block)}
                    if len(table) > 2:
                        fail('representability', 'Edited black texture blocks support at most two opaque RGB565 colors')
                    first, *rest = sorted(table.values(), reverse=True)
                    second = rest[0] if rest else first
                    selectors = sum((table[pixel] != first) << (2 * index)
                                    for index, pixel in enumerate(pixels_in_block))
                    encoded[block_offset:block_offset + 8] = pack('<HHI', first, second, selectors)
                block_offset += 8
        rebuilt = bytes(encoded)
        if decode_bc1(rebuilt, width, height, cancellation=self.cancellation) != pixels:
            fail('representability', 'The opaque Ch.5 BC1 re-encoding did not preserve the requested pixels')
        return rebuilt
