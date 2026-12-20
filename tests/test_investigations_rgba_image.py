# SPDX-License-Identifier: GPL-3.0-only
"""Owned Unity2022 named-field/mip fixtures, no installed-game resources."""
from dataclasses import replace
from random import Random
from struct import pack,pack_into
from unittest import TestCase
from scriptneko.sdk import GameAssetError,decode_png_rgba,encode_rgba_png
from plugins.vn_unity_container.investigations_rgba_image import (
    InvestigationsLosslessImage,InvestigationsTextureLayout,InvestigationsRawImage,
    VARIANT,UNITY,fields)
from plugins.vn_unity_container.exact_textures import level_size
from plugins.vn_unity_container.bc7 import two_color_block
from tests.test_rewrite_unity_serialized import texture

CONFIG={'variant':VARIANT,'unity_version':UNITY}


def fixture(fmt,mips=3,tail=b''):
    blocks={10:pack('<HHI',0xf800,0x07e0,0),12:bytes([255,0])+bytes(6)+pack('<HHI',0xf800,0x07e0,0),
            25:two_color_block(bytes((0,0,0,255))*16)}
    payload=b''.join(blocks[fmt]*(level_size(max(1,16>>level),max(1,16>>level),fmt)//len(blocks[fmt])) for level in range(mips))
    raw=texture(native_format=fmt,width=16,height=16,pixels=payload[:level_size(16,16,fmt)],unity_version=UNITY)
    layout=InvestigationsTextureLayout.describe_texture(raw,UNITY,len(raw));positions=fields(raw[:layout.pixel_offset],layout)
    prefix=bytearray(raw[:layout.pixel_offset]);pack_into('<i',prefix,positions.complete,len(payload))
    pack_into('<i',prefix,positions.native_format+4,mips);pack_into('<i',prefix,positions.inline_count,len(payload))
    return bytes(prefix)+payload+tail


class InvestigationsRgbaImages(TestCase):
    def test_every_bc_family_all_mips_and_native_empty_stream_tails(self):
        codec=InvestigationsLosslessImage()
        for fmt in (10,12,25):
            for tail in (b'',bytes(16),bytes(19)):
                raw=fixture(fmt,tail=tail);doc=codec.decode(raw,CONFIG)
                self.assertEqual(len(doc.frames),3);self.assertEqual(codec.encode(doc,{},CONFIG),raw)
                self.assertEqual(codec.encode(doc,{f.frame_id:f.png for f in doc.frames},CONFIG),raw)
                frame=doc.frames[0];pixels=Random(fmt).randbytes(frame.width*frame.height*4)
                result=codec.encode(doc,{frame.frame_id:encode_rgba_png(frame.width,frame.height,pixels)},CONFIG)
                fresh=codec.decode(result,CONFIG);self.assertEqual(decode_png_rgba(fresh.frames[0].png)[2],pixels)
                for before,after in zip(doc.frames[1:],fresh.frames[1:],strict=True):self.assertEqual(decode_png_rgba(before.png),decode_png_rgba(after.png))
                layout=InvestigationsTextureLayout.describe_texture(result,UNITY,len(result));self.assertEqual(layout.native_format,4)
                self.assertEqual(result[layout.pixel_offset+layout.byte_count:],tail)
                old=InvestigationsTextureLayout.describe_texture(raw,UNITY,len(raw));positions=fields(raw[:old.pixel_offset],old)
                allowed={i for pos in (positions.complete,positions.native_format,positions.inline_count) for i in range(pos,pos+4)}
                self.assertTrue(all(raw[i]==result[i] for i in range(old.pixel_offset) if i not in allowed))

    def test_raw_masks_and_geometry_keep_native_representability(self):
        codec=InvestigationsLosslessImage();raw=texture(native_format=1,width=4,height=4,pixels=bytes(range(16)),unity_version=UNITY)+bytes(16)
        doc=codec.decode(raw,CONFIG);frame=doc.frames[0]
        with self.assertRaises(GameAssetError):codec.encode(doc,{frame.frame_id:encode_rgba_png(4,4,bytes((1,2,3,255))*16)},CONFIG)
        w,h,pixels=decode_png_rgba(frame.png);pixels=bytearray(pixels);pixels[3]^=1
        result=codec.encode(doc,{frame.frame_id:encode_rgba_png(w,h,bytes(pixels))},CONFIG)
        self.assertEqual(InvestigationsTextureLayout.describe_texture(result,UNITY,len(result)).native_format,1)

    def test_wrong_player_nonempty_group_streamed_carrier_and_unknown_tail_refused(self):
        codec=InvestigationsLosslessImage();raw=fixture(25)
        with self.assertRaises(GameAssetError):codec.decode(raw,dict(CONFIG,unity_version='2020.3.30f1'))
        with self.assertRaises(GameAssetError):codec.decode(texture(unity_version=UNITY,group='Unqualified'),CONFIG)
        with self.assertRaises(GameAssetError):codec.decode(texture(unity_version=UNITY,streamed=True),CONFIG)
        with self.assertRaises(GameAssetError):codec.decode(raw+b'\0'*15,CONFIG)
        with self.assertRaises(GameAssetError):codec.decode(raw+b'\0'*15+b'!',CONFIG)

    def test_snapshot_geometry_and_callback_mutations_refused(self):
        codec=InvestigationsLosslessImage();doc=codec.decode(fixture(12),CONFIG);frame=doc.frames[0]
        with self.assertRaises(GameAssetError):codec.encode(replace(doc,state=None),{},CONFIG)
        with self.assertRaises(GameAssetError):codec.encode(doc,{'unknown':frame.png},CONFIG)
        with self.assertRaises(GameAssetError):codec.encode(doc,{frame.frame_id:encode_rgba_png(1,1,bytes(4))},CONFIG)
        class Evil(dict):
            def items(self):object.__setattr__(doc.state.inner,'raw',b'changed');return super().items()
        with self.assertRaises(GameAssetError):codec.encode(doc,Evil(),CONFIG)
