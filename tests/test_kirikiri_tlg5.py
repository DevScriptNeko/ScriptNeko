import unittest

from plugins.vn_kirikiri.tlg5 import ALPHA, Native, Tlg5Rgba, VARIANT, encode
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png


class Tlg5RgbaTest(unittest.TestCase):
    def test_straight_alpha_native_roundtrip_and_unknown_metadata_refusal(self):
        pixels = bytes((25, 50, 70, 128, 100, 200, 50, 255, 22, 11, 0, 0, 201, 55, 100, 190))
        expected = Native(2, 2, 1, True, pixels)
        raw = encode(expected, pixels)
        self.assertTrue(raw.endswith(ALPHA))
        codec = Tlg5Rgba()
        cfg = {'variant': VARIANT}
        doc = codec.decode(raw, cfg)
        frame, = doc.frames
        self.assertEqual(decode_png_rgba(frame.png), (2, 2, pixels))
        self.assertEqual(codec.encode(doc, {}, cfg), raw)
        self.assertEqual(codec.encode(doc, {frame.frame_id: frame.png}, cfg), raw)
        changed = b'\x00' + pixels[1:]
        replacement = encode_rgba_png(2, 2, changed)
        fresh = codec.decode(codec.encode(doc, {frame.frame_id: replacement}, cfg), cfg)
        self.assertEqual(decode_png_rgba(fresh.frames[0].png), (2, 2, changed))
        with self.assertRaises(GameAssetError):
            codec.decode(raw[:-1] + b';', cfg)
