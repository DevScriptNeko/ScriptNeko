# SPDX-License-Identifier: GPL-3.0-only
from struct import pack,pack_into
from functools import reduce
from operator import xor
from unittest import TestCase
from plugins.vn_bgi.cbg1 import MAGIC,_represent,_varint
from plugins.vn_bgi.cbg2 import native
from scriptneko.sdk import GameAssetError


def fixture(alpha=True):
    header=bytearray(48);header[:16]=MAGIC;pack_into('<HHI',header,16,8,8,32);pack_into('<I',header,40,132);header[46:48]=b'\x02\0'
    metadata=bytes([1])*128+pack('<I',180);header[44]=sum(metadata)&255;header[45]=reduce(xor,metadata,0)
    weights=bytes([1,1])+bytes(14)+bytes([1,1])+bytes(174)
    row=bytes([0])+_varint(192)+bytes([0,0,0])
    offsets=pack('<II',len(weights)+8,len(weights)+8+len(row))
    if alpha:
        pixels=bytes(range(64));stream=pack('<I',1)+b''.join(bytes([0])+pixels[i:i+8] for i in range(0,64,8))
    else:stream=bytes(4)
    return bytes(header)+_represent(metadata,0,encode=True)+weights+offsets+row+stream


class Cbg2DecodeTests(TestCase):
    def test_synthetic_dc_uniform_color_and_lossless_alpha(self):
        for alpha in (False,True):
            w,h,p=native(fixture(alpha));self.assertEqual((w,h),(8,8));self.assertEqual(p[0::4],bytes([128])*64);self.assertEqual(p[1::4],p[0::4]);self.assertEqual(p[2::4],p[0::4]);self.assertEqual(p[3::4],bytes(range(64)) if alpha else bytes([255])*64)

    def test_bounds_metadata_checksum_quantization_and_row_offsets(self):
        original=fixture()
        for at,value in ((16,0),(46,1),(44,original[44]^1),(372,0)):
            bad=bytearray(original);bad[at]=value
            with self.subTest(at=at),self.assertRaises(GameAssetError):native(bytes(bad))
        bad=bytearray(original);table=bytes([2])+bytes([1])*127+pack('<I',180);bad[48:180]=_represent(table,0,encode=True);bad[44]=sum(table)&255;bad[45]=reduce(xor,table,0)
        with self.assertRaises(GameAssetError):native(bytes(bad))

    def test_alpha_reference_outside_history_is_rejected(self):
        raw=fixture(False);bad=raw[:-4]+pack('<I',1)+bytes([1])+pack('<H',63)
        with self.assertRaises(GameAssetError):native(bad)

    def test_cooperative_cancellation(self):
        calls=[]
        def check():
            calls.append(True)
            if len(calls)>1:raise RuntimeError('owned cancellation')
        with self.assertRaisesRegex(RuntimeError,'owned cancellation'):native(fixture(),check)
