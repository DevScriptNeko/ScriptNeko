# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from io import BytesIO
from random import Random
from struct import pack,pack_into
from unittest import TestCase,skipUnless
import sys
from scriptneko.sdk import GameAssetError,NativePackageContext,decode_png_rgba,encode_rgba_png
from plugins.vn_unity_container.coffee2_rgba import Coffee2RgbaImage,Coffee2Physical,Coffee2Layout,UNITY
from plugins.vn_unity_container.somnium2_rgba_image import fields
from plugins.vn_unity_container.native_crunch import CrunchInfo,pack_blocks
from plugins.vn_unity_container.texture_package import VARIANT as PACKAGE
from tests.test_somnium2_rgba_image import fixture
from tests.test_rewrite_unity_serialized import texture,fixture as serialized,text

CONFIG={'variant':Coffee2RgbaImage.variant,'unity_version':UNITY}


def crunch_fixture(tail=b''):
    block=bytes((255,0))+bytes(6)+pack('<HHI',0xf800,0x07e0,0)
    levels=(block*16,block*4,block);crn=pack_blocks(CrunchInfo(16,16,3,29,123,456),levels)
    raw=texture(native_format=29,width=16,height=16,pixels=crn,unity_version=UNITY);layout=Coffee2Layout.describe_texture(raw,UNITY,len(raw));positions=fields(raw[:layout.pixel_offset],layout);raw=bytearray(raw);pack_into('<i',raw,positions.native_format+4,3)
    return bytes(raw)+tail


class Coffee2RgbaTests(TestCase):
    def test_inline_empty_stream_retains_unused_offset_exactly(self):
        tail=pack('<QII',217587892,0,0);raw=texture(native_format=1,width=4,height=4,pixels=bytes(range(16)),unity_version=UNITY)+tail;codec=Coffee2RgbaImage();doc=codec.decode(raw,CONFIG);self.assertEqual(codec.encode(doc,{},CONFIG),raw);frame=doc.frames[0];w,h,p=decode_png_rgba(frame.png);p=bytearray(p);p[3]^=1;changed=codec.encode(doc,{frame.frame_id:encode_rgba_png(w,h,bytes(p))},CONFIG);self.assertTrue(changed.endswith(tail));self.assertEqual(decode_png_rgba(codec.decode(changed,CONFIG).frames[0].png)[2],bytes(p))
        for bad in(pack('<QII',217587892,1,0),pack('<QII',217587892,0,1)):
            with self.assertRaises(GameAssetError):codec.decode(raw[:-16]+bad,CONFIG)

    def test_scoped_standard_bc_mips_and_other_player_gate(self):
        codec=Coffee2RgbaImage()
        for fmt in(10,12,25):
            raw=fixture(fmt,tail=bytes(16));doc=codec.decode(raw,CONFIG);frame=doc.frames[0];pixels=Random(fmt).randbytes(frame.width*frame.height*4)
            changed=codec.encode(doc,{frame.frame_id:encode_rgba_png(frame.width,frame.height,pixels)},CONFIG);after=codec.decode(changed,CONFIG);self.assertEqual(decode_png_rgba(after.frames[0].png)[2],pixels)
            for a,b in zip(doc.frames[1:],after.frames[1:],strict=True):self.assertEqual(decode_png_rgba(a.png),decode_png_rgba(b.png))
            self.assertEqual(codec.encode(doc,{},CONFIG),raw)
        with self.assertRaises(GameAssetError):codec.decode(raw,dict(CONFIG,unity_version='2020.3.30f1'))

    @skipUnless(sys.platform=='win32','Reviewed native Crunch helper currently qualified on Windows')
    def test_crunch_noop_exact_and_edited_rgba_all_mips_userdata_not_reencoded(self):
        raw=crunch_fixture(bytes(16));codec=Coffee2RgbaImage();doc=codec.decode(raw,CONFIG);self.assertEqual(codec.encode(doc,{},CONFIG),raw);frame=doc.frames[0];pixels=Random(29).randbytes(frame.width*frame.height*4)
        updated=codec.encode(doc,{frame.frame_id:encode_rgba_png(frame.width,frame.height,pixels)},CONFIG);after=codec.decode(updated,CONFIG);self.assertEqual(decode_png_rgba(after.frames[0].png)[2],pixels);self.assertEqual(Coffee2Layout.describe_texture(updated,UNITY,len(updated)).native_format,4)
        for a,b in zip(doc.frames[1:],after.frames[1:],strict=True):self.assertEqual(decode_png_rgba(a.png),decode_png_rgba(b.png))
        with self.assertRaises(GameAssetError):codec.encode(replace(doc,state=None),{},CONFIG)

    @skipUnless(sys.platform=='win32','Reviewed native Crunch helper currently qualified on Windows')
    def test_streamed_crunch_native_rgba_rebuild_preserves_original_resource_and_metadata(self):
        raw=crunch_fixture();layout=Coffee2Layout.describe_texture(raw,UNITY,len(raw));prefix=bytearray(raw[:layout.pixel_offset]);pack_into('<i',prefix,layout.pixel_offset-4,0);descriptor=bytes(prefix)+pack('<QI',3,layout.byte_count)+text('pixels.resS');asset,_,start=serialized([(1,28,descriptor),(2,49,b'owned opaque')],version=22,unity_version=UNITY);sources={'owned.assets':BytesIO(asset),'pixels.resS':BytesIO(b'GAP'+raw[layout.pixel_offset:]+b'opaque suffix')};cfg={'variant':PACKAGE,'unity_version':UNITY,'asset_file':'owned.assets','resource_files':['pixels.resS']};context=NativePackageContext('en','pl');writer=Coffee2Physical();index=writer.inspect(sources,cfg,context=context);self.assertEqual(len(index.members),1);carrier=BytesIO();writer.read_member(sources,index,index.members[0].key,carrier,cfg,context=context)
        image=Coffee2RgbaImage();doc=image.decode(carrier.getvalue(),CONFIG);frame=doc.frames[0];w,h,p=decode_png_rgba(frame.png);target=bytes((23,79,137,193))+p[4:];updated=image.encode(doc,{frame.frame_id:encode_rgba_png(w,h,target)},CONFIG)
        outputs={n:BytesIO() for n in sources};writer.rebuild(sources,index,{index.members[0].key:BytesIO(updated)},outputs,cfg,context=context);self.assertTrue(outputs['pixels.resS'].getvalue().startswith(sources['pixels.resS'].getvalue()));fresh=writer.inspect(outputs,cfg,context=context);native=BytesIO();writer.read_member(outputs,fresh,fresh.members[0].key,native,cfg,context=context);self.assertEqual(decode_png_rgba(image.decode(native.getvalue(),CONFIG).frames[0].png)[2],target)
        self.assertEqual(outputs['owned.assets'].getvalue()[start:start+len(asset)-start],asset[start:])

    @skipUnless(sys.platform=='win32','Reviewed native Crunch helper currently qualified on Windows')
    def test_invalid_crunch_header_geometry_and_changed_compressed_payload_refused(self):
        raw=crunch_fixture();codec=Coffee2RgbaImage();bad=bytearray(raw);layout=Coffee2Layout.describe_texture(raw,UNITY,len(raw));position=fields(raw[:layout.pixel_offset],layout);pack_into('<i',bad,position.native_format+4,1)
        with self.assertRaises(GameAssetError):codec.decode(bytes(bad),CONFIG)
        writer=Coffee2Physical();entry=type('Entry',(),{'layout':layout})()
        with self.assertRaises(GameAssetError):writer.validate_payload_replacement(entry,raw,raw+b'changed',layout)
