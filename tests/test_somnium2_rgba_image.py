# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from struct import pack,pack_into,unpack_from
from random import Random
from unittest import TestCase
from scriptneko.sdk import GameAssetError,decode_png_rgba,encode_rgba_png
from plugins.vn_unity_container.somnium2_rgba_image import Somnium2LosslessRgbaImage,VARIANT,fields
from plugins.vn_unity_container.somnium2_complete import Somnium2CompleteLayout,Somnium2AllBc1
from plugins.vn_unity_container.somnium2_assets import UNITY
from plugins.vn_unity_container.exact_textures import level_size
from plugins.vn_unity_container.bc7 import two_color_block
from tests.test_rewrite_unity_serialized import texture

CFG={'variant':VARIANT,'unity_version':UNITY}


def fixture(fmt,mips=3,tail=b''):
    blocks={10:pack('<HHI',0xf800,0x07e0,0),12:bytes([255,0])+bytes(6)+pack('<HHI',0xf800,0x07e0,0),25:two_color_block(bytes((0,0,0,255))*16)}
    payload=b''.join(blocks[fmt]*(level_size(max(1,16>>m),max(1,16>>m),fmt)//len(blocks[fmt])) for m in range(mips))
    first=payload[:level_size(16,16,fmt)]
    raw=texture(native_format=fmt,width=16,height=16,pixels=first,unity_version=UNITY)
    layout=Somnium2CompleteLayout.describe_texture(raw,UNITY,len(raw));pos=fields(raw[:layout.pixel_offset],layout);prefix=bytearray(raw[:layout.pixel_offset])
    pack_into('<i',prefix,pos.complete,len(payload));pack_into('<i',prefix,pos.native_format+4,mips);pack_into('<i',prefix,pos.inline_count,len(payload))
    return bytes(prefix)+payload+tail


class SomniumRgbaImageTests(TestCase):
    def test_all_three_bc_families_promote_arbitrary_pixels_with_all_mips_exact(self):
        codec=Somnium2LosslessRgbaImage()
        for fmt in (10,12,25):
            for tail in (b'',bytes(16)):
                raw=fixture(fmt,tail=tail);doc=codec.decode(raw,CFG);self.assertEqual(len(doc.frames),3)
                self.assertEqual(codec.encode(doc,{},CFG),raw);self.assertEqual(codec.encode(doc,{f.frame_id:f.png for f in doc.frames},CFG),raw)
                frame=doc.frames[0];desired=Random(fmt).randbytes(frame.width*frame.height*4)
                updated=codec.encode(doc,{frame.frame_id:encode_rgba_png(frame.width,frame.height,desired)},CFG)
                after=codec.decode(updated,CFG);self.assertEqual([f.frame_id for f in after.frames],[f.frame_id for f in doc.frames]);self.assertEqual(decode_png_rgba(after.frames[0].png)[2],desired)
                for before,now in zip(doc.frames[1:],after.frames[1:],strict=True):self.assertEqual(decode_png_rgba(before.png),decode_png_rgba(now.png))
                source_layout=Somnium2CompleteLayout.describe_texture(raw,UNITY,len(raw));result_layout=Somnium2CompleteLayout.describe_texture(updated,UNITY,len(updated));self.assertEqual(result_layout.native_format,4);self.assertEqual(result_layout.mip_count,3)
                p=fields(raw[:source_layout.pixel_offset],source_layout);allowed={i for n in (p.complete,p.native_format,p.inline_count) for i in range(n,n+4)}
                self.assertTrue(all(raw[i]==updated[i] for i in range(source_layout.pixel_offset) if i not in allowed));self.assertEqual(updated[result_layout.pixel_offset+result_layout.byte_count:],tail)

    def test_legacy_bc_palette_contract_does_not_widen(self):
        raw=fixture(10);legacy=Somnium2AllBc1();cfg={'variant':legacy.variant,'unity_version':UNITY};doc=legacy.decode(raw,cfg);frame=doc.frames[0]
        with self.assertRaises(GameAssetError):legacy.encode(doc,{frame.frame_id:encode_rgba_png(frame.width,frame.height,Random(5).randbytes(frame.width*frame.height*4))},cfg)

    def test_alpha8_mask_constraints_are_preserved(self):
        raw=texture(native_format=1,width=4,height=4,pixels=bytes(range(16)),unity_version=UNITY);codec=Somnium2LosslessRgbaImage();doc=codec.decode(raw,CFG);frame=doc.frames[0]
        with self.assertRaises(GameAssetError):codec.encode(doc,{frame.frame_id:encode_rgba_png(4,4,bytes((1,2,3,255))*16)},CFG)
        w,h,p=decode_png_rgba(frame.png);p=bytearray(p);p[3]^=1;updated=codec.encode(doc,{frame.frame_id:encode_rgba_png(w,h,bytes(p))},CFG)
        self.assertEqual(Somnium2CompleteLayout.describe_texture(updated,UNITY,len(updated)).native_format,1)

    def test_unknown_views_geometry_other_unity_and_forged_state_are_rejected(self):
        codec=Somnium2LosslessRgbaImage();raw=fixture(12);doc=codec.decode(raw,CFG)
        with self.assertRaises(GameAssetError):codec.decode(raw,dict(CFG,unity_version='2022.3.17f1'))
        with self.assertRaises(GameAssetError):codec.encode(doc,{'unknown':doc.frames[0].png},CFG)
        with self.assertRaises(GameAssetError):codec.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(1,1,bytes(4))},CFG)
        with self.assertRaises(GameAssetError):codec.encode(replace(doc,state=None),{},CFG)

    def test_callback_cannot_mutate_original_or_derived_carrier(self):
        codec=Somnium2LosslessRgbaImage();doc=codec.decode(fixture(25),CFG)
        class Evil(dict):
            def items(self):object.__setattr__(doc.state.inner,'raw',b'changed');return super().items()
        with self.assertRaises(GameAssetError):codec.encode(doc,Evil(),CFG)
