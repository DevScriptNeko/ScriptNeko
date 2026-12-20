# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from random import Random
from struct import pack,pack_into
from unittest import TestCase
from scriptneko.sdk import decode_png_rgba,encode_rgba_png
from plugins.vn_unity_container.rgba_promotion_bundle import RgbaTextureBundle
from plugins.vn_unity_container.somnium2_rgba_image import Somnium2LosslessRgbaImage,VARIANT
from plugins.vn_unity_container.somnium2_complete import Somnium2CompleteLayout
from plugins.vn_unity_container.somnium2_assets import UNITY
from tests.test_rewrite_unity_serialized import fixture as serialized,text
from tests.test_rewrite_unityfs import fixture as bundle
from tests.test_somnium2_rgba_image import fixture


class RgbaBundleTests(TestCase):
    def test_two_cab_groups_share_one_append_resource_without_losing_either_edit(self):
        resource=bytearray(b'opaque prefix');files=[]
        for identity,fmt in enumerate((10,25),1):
            inline=fixture(fmt);layout=Somnium2CompleteLayout.describe_texture(inline,UNITY,len(inline));prefix=bytearray(inline[:layout.pixel_offset]);pack_into('<i',prefix,layout.pixel_offset-4,0)
            native=bytes(prefix)+pack('<QI',len(resource),layout.byte_count)+text('shared.resS');resource.extend(inline[layout.pixel_offset:]);resource.extend(b'opaque gap')
            cab,_,_=serialized([(identity,28,native)],version=22,unity_version=UNITY);files.append((f'CAB-{identity}',cab))
        files.append(('shared.resS',bytes(resource)));raw=bundle(files,format_version=7,engine=UNITY,metadata_method=3,block_method=3,node_flags={0:4,1:4,2:0},chunk_size=4096)
        codec=RgbaTextureBundle();cfg={'variant':codec.variant};source=BytesIO(raw);index=codec.inspect(source,cfg);self.assertEqual(len(index.members),2);image=Somnium2LosslessRgbaImage();image_cfg={'variant':VARIANT,'unity_version':UNITY};changes={};expected={}
        for i,member in enumerate(index.members):
            body=BytesIO();codec.read_member(source,index,member.key,body,cfg);doc=image.decode(body.getvalue(),image_cfg);frame=doc.frames[0];pixels=Random(i).randbytes(frame.width*frame.height*4);expected[member.key]=pixels;changes[member.key]=BytesIO(image.encode(doc,{frame.frame_id:encode_rgba_png(frame.width,frame.height,pixels)},image_cfg))
        output=BytesIO();codec.rebuild(source,index,changes,output,cfg);fresh=codec.inspect(output,cfg);self.assertEqual([(m.key,m.name) for m in fresh.members],[(m.key,m.name) for m in index.members])
        visited=[]
        class Sink(BytesIO):
            def __init__(self,key):super().__init__();self.key=key
            def __exit__(self,*args):
                visited.append(self.key);self_test.assertEqual(decode_png_rgba(image.decode(self.getvalue(),image_cfg).frames[0].png)[2],expected[self.key]);return super().__exit__(*args)
        self_test=self;keys=tuple(m.key for m in reversed(fresh.members));codec.read_members(output,fresh,keys,Sink,cfg);self.assertEqual(visited,list(keys));self.assertEqual(source.getvalue(),raw)

    def test_noop_is_byte_exact_and_identity_preserves_native_format(self):
        cab,_,_=serialized([(1,28,fixture(12,tail=bytes(16)))],version=22,unity_version=UNITY);raw=bundle([('CAB-owned',cab)],format_version=7,engine=UNITY,metadata_method=3,block_method=3)
        codec=RgbaTextureBundle();cfg={'variant':codec.variant};source=BytesIO(raw);index=codec.inspect(source,cfg);self.assertEqual(len(index.members),1);output=BytesIO();codec.rebuild(source,index,{},output,cfg);self.assertEqual(output.getvalue(),raw)
