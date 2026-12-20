# SPDX-License-Identifier: GPL-3.0-only
"""Handwritten NVSG / TLG6 fixtures. No game installation needed."""
from unittest import TestCase
from struct import pack
import numpy as np
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png
from plugins.vn_iro_tlg import tlg
from plugins.vn_iro_tlg.plugin import LayerCodec, CONFIG


def flat(link=False,frames=1):
    # A 2x1 strip per frame, one or two frames. Each zero run has an
    # initial zero followed by LSB gamma(2) or gamma(4).
    head = pack('<4sII4sHHHH8xI8x', b'hzc1',8*frames,32,b'NVSG',256,1 if frames==1 else 2,2,1,0 if frames==1 else frames)
    bits=4 if frames==1 else 6
    return (head+(b'dbase_1\0' if link else b'')+tlg.HEADER+pack('<4I',2,frames,bits,2)+b'\0\0'
            +(pack('<I',bits)+bytes([4 if frames==1 else 8]))*4)


class TestTLG6(TestCase):
    def test_literal_colour_and_delta(self):
        codec=LayerCodec()
        doc=codec.decode(flat(True),CONFIG)
        self.assertEqual(decode_png_rgba(doc.frames[0].png),(2,1,b'\0'*8))
        change=b'\x26\x02\x81\xff'+bytes(4)
        edited=codec.encode(doc,{'frame-0000':encode_rgba_png(2,1,change)},CONFIG)
        self.assertEqual(edited[:52],flat(True)[:52])
        self.assertEqual(decode_png_rgba(codec.decode(edited,CONFIG).frames[0].png)[2],change)
        with self.assertRaises(GameAssetError):
            codec.encode(doc,{'frame-0000':encode_rgba_png(2,1,b'\1'*8)},CONFIG)

    def test_two_frames(self):
        codec=LayerCodec()
        doc=codec.decode(flat(False,2),CONFIG)
        self.assertEqual(len(doc.frames),2)
        self.assertEqual(codec.encode(doc,{},CONFIG),doc.raw)
        pixels=bytes(range(8))
        after=codec.decode(codec.encode(doc,{'frame-0001':encode_rgba_png(2,1,pixels)},CONFIG),CONFIG)
        self.assertEqual(after.frames[0],doc.frames[0])
        self.assertEqual(decode_png_rgba(after.frames[1].png)[2],pixels)

    def test_unknown_and_truncated_streams(self):
        raw=flat()
        for bad in (raw[:-1],raw+b'\0',raw[:75]+b'\x00\x20'+raw[77:],
                    raw[:63]+pack('<I',0xffffffff)+raw[67:],raw[:-5]+b'\0'*5,raw[:44]+b'd../\0'+raw[44:]):
            with self.assertRaises(GameAssetError):
                LayerCodec().decode(bad,CONFIG)

    def test_rice_full_byte_range(self):
        values=np.concatenate((np.array([128,0,254,1,0]*8,np.uint8),np.arange(256,dtype=np.uint8)))
        n,data=tlg.pack_plane(values)
        target=np.zeros_like(values)
        self.assertTrue(tlg.unpack_plane(np.pad(data,(0,4)),n,target))
        np.testing.assert_array_equal(target,values)

    def test_all_predictors_and_last_partial_block(self):
        # Reconstruct a deterministic 253x13 image with every selector.
        random=np.random.default_rng(42)
        image=random.integers(0,256,(13,253,4),dtype=np.uint8)
        out=np.zeros_like(image)
        modes=np.arange(32,dtype=np.uint8)
        for y in (0,8):
            planes=np.empty((4,253*min(8,13-y)),dtype=np.uint8)
            tlg.transform(image,y,modes,planes,True)
            tlg.transform(out,y,modes,planes,False)
        np.testing.assert_array_equal(out,image)
