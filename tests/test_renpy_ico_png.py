"""Owned single-image PNG ICO fixtures."""

import struct
import unittest

from plugins.vn_renpy_container.ico_png import IcoPngCodec, VARIANT
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png

CONFIG = {'variant': VARIANT}


def fixture(w=16,h=16):
    body=encode_rgba_png(w,h,bytes((90,40,15,255))*w*h)
    return struct.pack('<HHHBBBBHHII',0,1,1,w,h,0,0,1,32,len(body),22)+body


class IcoPngTests(unittest.TestCase):
    def test_byte_exact_noop_and_changed_pixels_preserve_directory(self):
        codec=IcoPngCodec()
        raw=fixture()
        doc=codec.decode(raw,CONFIG)
        frame=doc.frames[0]
        self.assertEqual(codec.encode(doc,{},CONFIG),raw)
        self.assertEqual(codec.encode(doc,{frame.frame_id:frame.png},CONFIG),raw)
        pixels=bytes((99,21,15,255))*16*16
        out=codec.encode(doc,{frame.frame_id:encode_rgba_png(16,16,pixels)},CONFIG)
        self.assertEqual(out[:14]+out[18:22],raw[:14]+raw[18:22])
        self.assertEqual(decode_png_rgba(codec.decode(out,CONFIG).frames[0].png)[2],pixels)

    def test_wrong_frame_bounds_bit_depth_and_canvas_refused(self):
        codec=IcoPngCodec()
        original=fixture()
        for changed in (original+b'junk',original[:6]+b'\x11'+original[7:],
                        original[:10]+b'\x02'+original[11:]):
            with self.subTest(),self.assertRaises(GameAssetError):
                codec.decode(changed,CONFIG)
        doc=codec.decode(original,CONFIG)
        with self.assertRaises(GameAssetError):
            codec.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(15,16,bytes(15*16*4))},CONFIG)
