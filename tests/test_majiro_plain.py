# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
import unittest

from plugins.vn_majiro_plain.archive import ENTRY, HEADER, MAGIC, MajiroV3
from plugins.vn_majiro_plain.image import MajiroImage
from plugins.vn_majiro_plain.legacy_pixels import HEADER as PIXEL_HEADER, RC8, RCT, decode
from scriptneko.game_assets.raster import encode_rgba_png
from scriptneko.sdk import GameAssetError


class MajiroPlainTest(unittest.TestCase):
    def test_indexed_edit_keeps_palette_and_rejects_new_color(self):
        palette = b'\xff\x00\x00\x00\xff\x00' + b'\0' * 762
        source = PIXEL_HEADER.pack(RC8, 2, 1, 3) + palette + b'\0\0\1'
        codec = MajiroImage()
        config = {'format': 'rc8'}
        document = codec.decode(source, config)
        self.assertEqual(codec.encode(document, {}, config), source)
        png = encode_rgba_png(2, 1, b'\x00\xff\x00\xff' * 2)
        edited = codec.encode(document, {'main': png}, config)
        self.assertEqual(edited[20:788], palette)
        self.assertEqual(decode(edited), b'\1\1')
        unknown = encode_rgba_png(2, 1, b'\x00\x00\xff\xff' * 2)
        with self.assertRaises(GameAssetError):
            codec.encode(document, {'main': unknown}, config)

    def test_rebuild_preserves_opaque_member_and_legacy_recipe(self):
        opaque = b'owned synthetic script'
        raster = PIXEL_HEADER.pack(RCT, 1, 1, 3) + b'\0\0\0'
        names = b'opaque.mjo\0image.rct\0'
        names_at = HEADER.size + ENTRY.size * 2
        body_at = names_at + len(names)
        archive = (
            HEADER.pack(MAGIC, 2, names_at, body_at)
            + ENTRY.pack(11, body_at, len(opaque))
            + ENTRY.pack(12, body_at + len(opaque), len(raster))
            + names + opaque + raster
        )
        codec = MajiroV3()
        source = BytesIO(archive)
        replacement = PIXEL_HEADER.pack(RCT, 1, 1, 3) + b'\x01\x02\x03'
        old_config = {'variant': 'contiguous-png-v1'}
        with self.assertRaises(GameAssetError):
            codec.rebuild(source, codec.inspect(source, old_config), {'1': BytesIO(replacement)}, BytesIO(), old_config)
        config = {'variant': 'contiguous-clear-images-v1'}
        index = codec.inspect(source, config)
        output = BytesIO()
        codec.rebuild(source, index, {'1': BytesIO(replacement)}, output, config)
        fresh = codec.inspect(output, config)
        self.assertEqual(codec.payload(output, fresh.member('0')), opaque)
        self.assertEqual(codec.payload(output, fresh.member('1')), replacement)
        self.assertEqual(source.getvalue(), archive)
