# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic TEX 1002 contract tests with no game resources."""
from dataclasses import replace
import unittest

try:
    from lz4 import block
except ImportError:
    block = None

from plugins.vn_zachtronics_text.texture import CONFIG, HEADER, Tex1002
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png


def synthetic(width, height, color, pixels):
    data = block.compress(pixels, store_size=False)
    return HEADER.pack(1002, width, height, color, 2048, 1024, 5, 7, 71, 89, 123, 456, 789, 1011, len(data)) + data


@unittest.skipIf(block is None, 'Optional LZ4 game-assets runtime unavailable')
class Tex1002Tests(unittest.TestCase):
    def setUp(self):
        self.codec = Tex1002()

    def test_multiview_native_edit_preserves_metadata_and_untouched_view(self):
        width, height = 2, 1025
        native = synthetic(width, height, 2, b'\x33\x4f\x81\xaa' * (width * height))
        doc = self.codec.decode(native, CONFIG)
        self.assertEqual(len(doc.frames), 2)
        self.assertEqual(self.codec.encode(doc, {}, CONFIG), native)
        self.assertEqual(self.codec.encode(doc, {f.frame_id: f.png for f in doc.frames}, CONFIG), native)
        frame = doc.frames[-1]
        target = b'\x03\x04\x05\x06' * width
        output = self.codec.encode(doc, {frame.frame_id: encode_rgba_png(width, 1, target)}, CONFIG)
        self.assertEqual(output[:HEADER.size - 4], native[:HEADER.size - 4])
        new = self.codec.decode(output, CONFIG)
        self.assertEqual(new.frames[0], doc.frames[0])
        self.assertEqual(decode_png_rgba(new.frames[-1].png), (width, 1, target))
        with self.assertRaises(GameAssetError):
            self.codec.encode(replace(doc, frames=tuple(reversed(doc.frames))), {}, CONFIG)

    def test_grayscale_preserves_native_channel_and_rejects_color_or_alpha(self):
        native = synthetic(2, 1, 1, b'\x22\x99')
        doc = self.codec.decode(native, CONFIG)
        frame = doc.frames[0]
        self.assertEqual(decode_png_rgba(frame.png)[2], b'\x22\x22\x22\xff\x99\x99\x99\xff')
        target = b'\x99\x99\x99\xff\x22\x22\x22\xff'
        output = self.codec.encode(doc, {frame.frame_id: encode_rgba_png(2, 1, target)}, CONFIG)
        self.assertEqual(block.decompress(output[HEADER.size:], uncompressed_size=2), b'\x99\x22')
        for unrepresentable in (b'\xff\x00\xff\xff' * 2, b'\x11\x11\x11\x55' * 2):
            with self.assertRaises(GameAssetError):
                self.codec.encode(doc, {frame.frame_id: encode_rgba_png(2, 1, unrepresentable)}, CONFIG)

    def test_wrong_signature_length_or_trailing_data_refuse(self):
        native = synthetic(2, 1, 1, b'\x33\x88')
        for invalid in (native[1:], native + b'x', b'\xeb' + native[1:], native[:HEADER.size - 4] + b'\0\0\0\0' + native[HEADER.size:]):
            with self.assertRaises(GameAssetError):
                self.codec.decode(invalid, CONFIG)
