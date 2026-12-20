from unittest import TestCase

from plugins.vn_unity_container.bc7 import decode, encode, two_color_block
from scriptneko.sdk import GameAssetError


class UnityBc7Tests(TestCase):
    def test_independent_mode5_and_mode6_patterns(self):
        mode5 = bytes((0, 0, 0, 255)) * 7 + bytes((255, 255, 255, 0)) * 9
        mode6 = bytes((3, 9, 11, 255)) * 6 + bytes((2, 6, 4, 254)) * 10
        for mode, pixels in ((5, mode5), (6, mode6)):
            with self.subTest(mode=mode):
                block = two_color_block(pixels)
                self.assertEqual(block[0] & ((1 << (mode + 1)) - 1), 1 << mode)
                self.assertEqual(decode(block, 4, 4), pixels)

    def test_exact_edit_keeps_unmodified_block_bytes_and_refuses_unknown_patterns(self):
        dark = bytes((0, 0, 0, 255))
        light = bytes((255, 255, 255, 255))
        original = two_color_block(dark * 16) * 2
        target = (light * 4 + dark * 4) * 4
        edited = encode(original, 8, 4, target, lambda: None)
        self.assertEqual(decode(edited, 8, 4), target)
        self.assertEqual(edited[16:], original[16:])
        self.assertEqual(encode(edited, 8, 4, target, lambda: None), edited)
        unrepresentable = bytes((17, 29, 37, 51, 4, 3, 2, 1, 6, 5, 4, 3)) + target[12:]
        with self.assertRaisesRegex(GameAssetError, 'exact reusable blocks'):
            encode(edited, 8, 4, unrepresentable, lambda: None)
