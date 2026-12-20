# SPDX-License-Identifier: GPL-3.0-only
"""Purely synthetic checks for the Exocolonist Unity image projection."""
from io import BytesIO
from struct import pack
from types import SimpleNamespace
import unittest

from plugins.vn_unity_container import bc7, exocolonist as ex
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png


def envelope(kind, body, levels=1):
    return ex.envelope(SimpleNamespace(width=4, height=4, byte_count=len(body),
                                       native_format=kind, mip_count=levels)) + body


def settings(codec):
    return {'variant': codec.variant, 'unity_version': ex.UNITY}


class ExocolonistTextures(unittest.TestCase):
    def test_native_round_trips(self):
        black = bytes([0, 0, 0, 255])
        white = bytes([255]) * 4
        palette = pack('<HHI', 65535, 0, 0)
        for codec, kind, pixels, color in (
                (ex.Raw(), 1, bytes(16), white),
                (ex.Raw(), 3, bytes(48), white),
                (ex.Raw(), 4, bytes(64), white),
                (ex.Raw(), 5, bytes(64), white),
                (ex.BC1(), 10, palette, black),
                (ex.BC3(), 12, bytes([255]) + bytes(7) + palette, black),
                (ex.BC7(), 25, bc7.two_color_block(black * 16), white)):
            with self.subTest(format=kind):
                raw = envelope(kind, pixels)
                cfg = settings(codec)
                source = codec.decode(raw, cfg)
                self.assertEqual(raw, codec.encode(source, {}, cfg))
                frame, = source.frames
                expected = encode_rgba_png(4, 4, color * 16)
                self.assertNotEqual(frame.png, expected)
                data = codec.encode(source, {frame.frame_id: expected}, cfg)
                self.assertEqual(len(raw), len(data))
                self.assertEqual(raw[:92], data[:92])
                self.assertEqual(codec.decode(data, cfg).frames[0].png, expected)

    def test_other_mipmap_and_orientation(self):
        codec = ex.Raw()
        cfg = settings(codec)
        raw = envelope(4, bytes(range(80)), levels=2)
        source = codec.decode(raw, cfg)
        primary, small = source.frames
        self.assertEqual(decode_png_rgba(primary.png)[2][:4], bytes(range(48, 52)))
        edit = encode_rgba_png(2, 2, bytes(16))
        changed = codec.encode(source, {small.frame_id: edit}, cfg)
        self.assertEqual(raw[:-16], changed[:-16])
        self.assertEqual(codec.decode(changed, cfg).frames[1].png, edit)

    def test_rejects_unrepresentable_edits(self):
        codec = ex.BC1()
        cfg = settings(codec)
        doc = codec.decode(envelope(10, pack('<HHI', 65535, 0, 0)), cfg)
        red = encode_rgba_png(4, 4, bytes([255, 0, 0, 255]) * 16)
        with self.assertRaises(GameAssetError):
            codec.encode(doc, {doc.frames[0].frame_id: red}, cfg)

    def test_only_admit_confirmed_texture_shapes(self):
        empty = bytes(12) + pack('<6I', 0, 0, 0, 0, 4, 1) + bytes(72)
        self.assertIsNone(ex.describe(empty, len(empty), False))
        with self.assertRaises(GameAssetError):
            ex.describe(empty[:-1] + b'\1', len(empty), False)
        cube = (bytes(12) + pack('<6I', 2048, 2048, 2 * ex.MiB, 0, 10, 1)
                + bytes(8) + pack('<II', 6, 2) + bytes(48)
                + pack('<II', 12 * ex.MiB, 25) + b'sharedassets3.assets.resS'
                + bytes(3) + pack('<I', 6) + bytes(72))
        self.assertEqual(ex.describe(cube, len(cube), True).byte_count, 2 * ex.MiB)
        for bad in (cube[:-1], cube.replace(b'sharedassets3', b'sharedassets4'),
                    cube[:44] + pack('<I', 5) + cube[48:]):
            with self.assertRaises(GameAssetError):
                ex.describe(bad, len(bad), True)

    def test_wrong_version_and_missing_catalogue(self):
        codec = ex.Raw()
        with self.assertRaises(GameAssetError):
            codec.decode(envelope(4, bytes(64)), dict(settings(codec), unity_version='2021.2.15f2'))
        with self.assertRaises(GameAssetError):
            ex.Package().catalogue({ex.PLAYER: BytesIO(b'')})
        with self.assertRaises(GameAssetError):
            ex.Package.validate_config(dict(ex.CFG, unexpected=True))


if __name__ == '__main__':
    unittest.main()
