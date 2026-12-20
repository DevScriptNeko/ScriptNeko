# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from struct import pack
from unittest import TestCase

from plugins.vn_propeller_plain.large_mgr import PropellerLargeMgr, CONFIG, geometry
from plugins.vn_propeller_plain.mgr import records, expand, pack_literals, U16, U32, PAIR
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png


def bmp(width, height, color=(9, 17, 31, 255)):
    pixels = bytes((color[2], color[1], color[0], color[3])) * (width * height)
    size = 54 + len(pixels) + 2
    return (b'BM' + pack('<IHHI', size, 23, 42, 54)
            + pack('<IiiHHIIiiII', 40, width, height, 1, 32, 0, len(pixels), 3780, 3781, 0, 0)
            + pixels + b'zz')


def mgr(*frames):
    chunks = [PAIR.pack(len(raw), len(packed)) + packed for raw in frames for packed in [pack_literals(raw)]]
    start = 2 if len(chunks) == 1 else 2 + 4 * len(chunks)
    header = bytearray(U16.pack(len(chunks)))
    for chunk in chunks if len(chunks) > 1 else ():
        header += U32.pack(start)
        start += len(chunk)
    return bytes(header) + b''.join(chunks)


class PropellerLargeMgrTests(TestCase):
    def test_multitile_edit_keeps_all_other_pixels_metadata_and_compressed_frames(self):
        first, second = bmp(2050, 2050), bmp(3, 2)
        raw = mgr(first, second)
        codec = PropellerLargeMgr()
        document = codec.decode(raw, CONFIG)
        self.assertEqual(len(document.frames), 5)
        self.assertEqual(codec.encode(document, {}, CONFIG), raw)
        target_frame = document.frames[1]
        width, height, rgba = decode_png_rgba(target_frame.png)
        target = bytes((217, 49, 81, 113)) + rgba[4:]
        result = codec.encode(document, {target_frame.frame_id: encode_rgba_png(width, height, target)}, CONFIG)
        old_rows, new_rows = records(raw), records(result)
        self.assertEqual(raw[old_rows[1][0]:old_rows[1][1]], result[new_rows[1][0]:new_rows[1][1]])
        start, end, size = new_rows[0]
        actual = expand(result[start + 8:end], size)
        wanted = bytearray(first)
        _, x, y = target_frame.state
        offset = 54 + ((2050 - 1 - y) * 2050 + x) * 4
        wanted[offset:offset + 4] = bytes((81, 49, 217, 113))
        self.assertEqual(actual, wanted)

    def test_invalid_target_shape_foreign_frame_and_snapshot_rejected(self):
        codec = PropellerLargeMgr()
        document = codec.decode(mgr(bmp(3, 2)), CONFIG)
        for changes in ({'missing': document.frames[0].png},
                        {document.frames[0].frame_id: encode_rgba_png(1, 1, b'\0'*4)}):
            with self.assertRaises(GameAssetError):
                codec.encode(document, changes, CONFIG)
        with self.assertRaises(GameAssetError):
            codec.encode(replace(document, state=((1, 2, 3),)), {}, CONFIG)
        with self.assertRaises(GameAssetError):
            codec.encode(replace(document, frames=(replace(document.frames[0], width=4),)), {}, CONFIG)

    def test_separate_variant_refuses_unqualified_bmp_layout_and_budgets(self):
        codec = PropellerLargeMgr()
        raw = bytearray(bmp(2, 2))
        raw[28:30] = pack('<H', 24)
        with self.assertRaises(GameAssetError):
            codec.decode(mgr(bytes(raw)), CONFIG)
        with self.assertRaises(GameAssetError):
            codec.decode(mgr(bmp(2, 2)), {'variant': 'propeller-mgr-lzf-bmp-v1'})
        raw = bytearray(bmp(2, 2))
        raw[18:26] = pack('<ii', 8192, 8192)
        with self.assertRaises(GameAssetError):
            geometry(bytes(raw))
