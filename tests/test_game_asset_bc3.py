# SPDX-License-Identifier: GPL-3.0-only
"""Owned standard BC3 vectors, exact selector edits and independent DDS oracle."""
from io import BytesIO
import random
import struct
import unittest

from scriptneko.game_assets.bc3 import decode_bc3_rgba, encode_bc3_palette_indices
from scriptneko.sdk import GameAssetError


def block(a0=255, a1=0, c0=0xF800, c1=0x07E0, alpha=None, colors=None):
    alpha = [0] * 16 if alpha is None else alpha
    colors = [0, 1, 2, 3] * 4 if colors is None else colors
    return (bytes((a0, a1)) + sum(value << (3 * index) for index, value in enumerate(alpha)).to_bytes(6, 'little')
        + struct.pack('<HHI', c0, c1, sum(value << (2 * index) for index, value in enumerate(colors))))


def dds(raw, width, height):
    words = [0] * 31
    words[0:7] = [124, 0x81007, height, width, len(raw), 0, 0]
    words[18:21] = [32, 4, int.from_bytes(b'DXT5', 'little')]
    words[26] = 0x1000
    return b'DDS ' + struct.pack('<31I', *words) + raw


def pillow(raw, width, height):
    from PIL import Image
    with Image.open(BytesIO(dds(raw, width, height))) as image:
        image.load()
        assert image.size == (width, height) and image.mode == 'RGBA'
        return image.tobytes()


class BC3Tests(unittest.TestCase):
    def _assert_same(self, actual, expected):
        if actual != expected:
            position = next((index for index, pair in enumerate(zip(actual, expected)) if pair[0] != pair[1]), None)
            self.fail(f'Owned pixel oracle differs: lengths {len(actual)}/{len(expected)}, first byte {position}, '
                f'values {actual[position] if position is not None else None}/{expected[position] if position is not None else None}')

    def test_fixed_color_indices(self):
        expected = [bytes((*color, 255)) for color in ((255, 0, 0), (0, 255, 0), (170, 85, 0), (85, 170, 0))]
        self.assertEqual(decode_bc3_rgba(block(), 4, 4), b''.join(expected * 4))

    def test_reversed_endpoints_still_four_opaque_rgb_colors(self):
        raw = block(c0=0, c1=65535)
        pixels = decode_bc3_rgba(raw, 4, 4)
        self.assertEqual(pixels[:16], bytes((0, 0, 0, 255, 255, 255, 255, 255, 85, 85, 85, 255, 170, 170, 170, 255)))
        self.assertEqual(pixels, pillow(raw, 4, 4))

    def test_alpha_ascending_includes_explicit_zero_and_255(self):
        raw = block(10, 210, alpha=list(range(8)) * 2)
        self.assertEqual(list(decode_bc3_rgba(raw, 4, 4)[3::4]), [10, 210, 50, 90, 130, 170, 0, 255] * 2)

    def test_alpha_descending_six_interpolated_values(self):
        raw = block(230, 10, alpha=list(range(8)) * 2)
        self.assertEqual(list(decode_bc3_rgba(raw, 4, 4)[3::4]), [230, 10, 198, 167, 135, 104, 72, 41] * 2)

    def test_rgb_under_zero_alpha_is_retained(self):
        raw = block(0, 0, alpha=[6] * 16, colors=[0] * 16)
        self.assertEqual(decode_bc3_rgba(raw, 4, 4), bytes((255, 0, 0, 0)) * 16)
        self.assertEqual(decode_bc3_rgba(raw, 4, 4), pillow(raw, 4, 4))

    def test_odd_dimensions_and_block_raster_order(self):
        raw = b''.join(block(c0=value, c1=value, colors=[0] * 16) for value in (0xF800, 0x07E0, 0x001F, 0xFFFF))
        pixels = decode_bc3_rgba(raw, 5, 7)
        self.assertEqual(pixels, pillow(raw, 5, 7))
        self.assertEqual(pixels[:4], b'\xff\0\0\xff')
        self.assertEqual(pixels[16:20], b'\0\xff\0\xff')
        self.assertEqual(pixels[80:84], b'\0\0\xff\xff')

    def test_one_dimensional_and_small_levels(self):
        for width, height in ((1, 1), (1, 7), (7, 1), (2, 2), (13, 9)):
            with self.subTest(width=width, height=height):
                raw = block(alpha=list(range(8)) * 2) * (((width + 3) // 4) * ((height + 3) // 4))
                pixels = decode_bc3_rgba(raw, width, height)
                self.assertEqual(pixels, pillow(raw, width, height))
                self.assertIs(encode_bc3_palette_indices(raw, width, height, pixels), raw)

    def test_semantic_equal_returns_original_identity(self):
        raw = block(7, 7, c0=0, c1=0, alpha=[4] * 16, colors=[3] * 16)
        pixels = decode_bc3_rgba(raw, 4, 4)
        self.assertIs(encode_bc3_palette_indices(raw, 4, 4, pixels), raw)

    def test_color_selector_edit_preserves_endpoints_unselected_and_padding(self):
        raw = block(colors=[0] + [3] * 15, alpha=[7] * 16)
        rgba = bytearray(decode_bc3_rgba(raw, 1, 1))
        rgba[:3] = b'\0\xff\0'
        changed = encode_bc3_palette_indices(raw, 1, 1, bytes(rgba))
        self.assertEqual(changed[:12], raw[:12])
        self.assertEqual(int.from_bytes(changed[12:], 'little') ^ int.from_bytes(raw[12:], 'little'), 1)
        self.assertEqual(decode_bc3_rgba(changed, 1, 1), bytes(rgba))

    def test_alpha_selector_edit_is_exact(self):
        raw = block(10, 210, alpha=[0] * 16)
        rgba = bytearray(decode_bc3_rgba(raw, 4, 4))
        rgba[3] = 210
        changed = encode_bc3_palette_indices(raw, 4, 4, bytes(rgba))
        self.assertEqual(changed[:2] + changed[8:], raw[:2] + raw[8:])
        self.assertEqual(int.from_bytes(changed[2:8], 'little') ^ int.from_bytes(raw[2:8], 'little'), 1)
        self.assertEqual(pillow(changed, 4, 4), bytes(rgba))

    def test_unrepresentable_rgb_refuses_without_mutating_original(self):
        raw = block()
        rgba = bytearray(decode_bc3_rgba(raw, 4, 4))
        rgba[0:3] = b'\x01\x02\x03'
        with self.assertRaises(GameAssetError) as raised:
            encode_bc3_palette_indices(raw, 4, 4, bytes(rgba))
        self.assertEqual(raised.exception.code, 'representability')
        self.assertEqual(raw, block())

    def test_unrepresentable_alpha_refuses(self):
        raw = block(10, 210)
        rgba = bytearray(decode_bc3_rgba(raw, 4, 4))
        rgba[3] = 57
        with self.assertRaises(GameAssetError) as raised:
            encode_bc3_palette_indices(raw, 4, 4, bytes(rgba))
        self.assertEqual(raised.exception.code, 'representability')

    def test_types_extents_dimensions_and_allocation_limits(self):
        for raw, width, height in ((b'', 4, 4), (block() + b'X', 4, 4), (block()[:-1], 4, 4),
                (bytearray(block()), 4, 4), (memoryview(block()), 4, 4), (block(), True, 4),
                (block(), 4.0, 4), (block(), 0, 4), (block(), 4, -1), (b'', 8192, 8192)):
            with self.subTest(width=width, height=height, raw_type=type(raw).__name__):
                with self.assertRaises(GameAssetError):
                    decode_bc3_rgba(raw, width, height)

    def test_target_types_and_size_refuse(self):
        raw = block()
        for rgba in (b'', b'X' * 63, bytearray(b'X' * 64), memoryview(b'X' * 64)):
            with self.subTest(kind=type(rgba).__name__):
                with self.assertRaises(GameAssetError):
                    encode_bc3_palette_indices(raw, 4, 4, rgba)

    def test_cancellation_before_and_during_bounded_batches(self):
        class Cancel:
            def __init__(self, stop):
                self.calls, self.stop = 0, stop
            def check(self):
                self.calls += 1
                if self.calls >= self.stop:
                    raise GameAssetError('cancelled', 'Owned cancellation')
        for stop in (1, 3):
            token = Cancel(stop)
            with self.assertRaises(GameAssetError) as raised:
                decode_bc3_rgba(block() * 256, 64, 64, cancellation=token)
            self.assertEqual(raised.exception.code, 'cancelled')
            self.assertEqual(token.calls, stop)
        with self.assertRaises(GameAssetError):
            decode_bc3_rgba(block(), 4, 4, cancellation=object())

    def test_callbacks_cannot_redirect_immutable_inputs(self):
        raw = block()
        target = bytearray(decode_bc3_rgba(raw, 4, 4))
        target[:3] = b'\0\xff\0'
        requested = bytes(target)
        external = {'raw': raw, 'rgba': requested, 'width': 4}
        class Callback:
            def check(self):
                external.update(raw=b'BAD', rgba=b'BAD', width=1000000)
        changed = encode_bc3_palette_indices(external['raw'], external['width'], 4, external['rgba'], cancellation=Callback())
        self.assertEqual(decode_bc3_rgba(changed, 4, 4), requested)

    def test_random_native_blocks_match_independent_pillow_decoder(self):
        randomizer = random.Random(0xBC3)
        raw = randomizer.randbytes(16 * 1024)
        self._assert_same(decode_bc3_rgba(raw, 128, 128), pillow(raw, 128, 128))

    def test_exhaustive_alpha_endpoint_pairs_all_selectors_match_pillow(self):
        selectors = list(range(8)) * 2
        raw = b''.join(block(a0, a1, alpha=selectors) for a0 in range(256) for a1 in range(256))
        self._assert_same(decode_bc3_rgba(raw, 1024, 1024), pillow(raw, 1024, 1024))

    def test_exhaustive_rgb565_endpoints_and_interpolation_match_pillow(self):
        raw = b''.join(block(c0=value, c1=65535-value) for value in range(65536))
        self._assert_same(decode_bc3_rgba(raw, 1024, 1024), pillow(raw, 1024, 1024))

    def test_random_representable_selectors_and_edge_padding(self):
        rng = random.Random(0x53454C)
        width, height = 17, 13
        raw = rng.randbytes(((width + 3) // 4) * ((height + 3) // 4) * 16)
        desired_native = bytearray(raw)
        for offset in range(0, len(raw), 16):
            desired_native[offset + 2:offset + 8] = rng.randbytes(6)
            desired_native[offset + 12:offset + 16] = rng.randbytes(4)
        target = pillow(bytes(desired_native), width, height)
        result = encode_bc3_palette_indices(raw, width, height, target)
        self.assertEqual(pillow(result, width, height), target)
        columns = (width + 3) // 4
        for ordinal, offset in enumerate(range(0, len(raw), 16)):
            self.assertEqual(result[offset:offset+2] + result[offset+8:offset+12], raw[offset:offset+2] + raw[offset+8:offset+12])
            bx, by = ordinal % columns, ordinal // columns
            a0, a1 = int.from_bytes(raw[offset+2:offset+8], 'little'), int.from_bytes(result[offset+2:offset+8], 'little')
            c0, c1 = int.from_bytes(raw[offset+12:offset+16], 'little'), int.from_bytes(result[offset+12:offset+16], 'little')
            for pixel in range(16):
                if bx * 4 + pixel % 4 >= width or by * 4 + pixel // 4 >= height:
                    self.assertEqual((a0 >> (3*pixel)) & 7, (a1 >> (3*pixel)) & 7)
                    self.assertEqual((c0 >> (2*pixel)) & 3, (c1 >> (2*pixel)) & 3)


if __name__ == '__main__':
    unittest.main()
