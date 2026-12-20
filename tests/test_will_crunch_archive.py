# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from struct import pack
import sys
from unittest import TestCase, skipUnless

from scriptneko.sdk import GameAssetError, NativePackageContext, decode_png_rgba, encode_rgba_png
from scriptneko.game_assets import GameAssetRegistry
from plugins.vn_unity_container.native_crunch import CrunchInfo,pack_blocks,unpack
from plugins.vn_unity_container.crunch_image import NativeCrunchImage,VARIANT as IMAGE
from plugins.vn_unity_container.will_crunch_archive import WillCrunchArchive,WillCrunchPhysical,VARIANT
from plugins.vn_unity_container.texture import RawTextureCodec,VARIANT as RAW
from test_rewrite_unity_serialized import fixture,text
from test_rewrite_unity_native_bundle import bundle


def header(name,width,height,size,fmt,mips):
    value=text(name)+pack('<iB',4,0)
    value+=bytes(-len(value)%4)
    value+=pack('<5i',width,height,size,fmt,mips)+b'\0'
    value+=bytes(-len(value)%4)
    return value+pack('<ii',1,2)+bytes(32)


@skipUnless(sys.platform=='win32','Qualified native Crunch helper currently targets Windows x64')
class WillCrunchArchiveTests(TestCase):
    def setUp(self):
        selectors=sum((int((x+y)%2==0) << (2*(y*4+x))) for y in range(4) for x in range(4))
        block=bytes((255,0))+bytes(6)+pack('<HHI',65535,0,selectors)
        black=bytes((255,0))+bytes(6)+pack('<HHI',65535,0,0x55555555)
        self.crn=pack_blocks(CrunchInfo(16,16,2,29,71,89),(block*16,black*4))
        crunched=header('owned crunch',16,16,len(self.crn),29,2)+pack('<iII',0,3,len(self.crn))+text('owned.resS')
        raw=header('owned raw',2,2,16,4,1)+pack('<i',16)+bytes((20,40,60,255))*4
        serialized,_,_=fixture([(1,28,crunched),(2,28,raw),(3,1,b'owned opaque')],unity_version='2017.4.5f1')
        self.raw=b'P'*324+bundle([('CAB-owned',serialized),('owned.resS',b'PRE'+self.crn+b'OPAQUE-RESOURCE-TAIL')],method=3,version=6,engine='2017.4.5f1')
        self.source=BytesIO(self.raw);self.codec=WillCrunchArchive();self.config={'variant':VARIANT,'offset':324}
        self.index=self.codec.inspect(self.source,self.config)

    def member(self,sources,index,member):
        output=BytesIO();self.codec.read_member(sources,index,member.key,output,self.config)
        return output.getvalue()

    def test_native_empty_and_equal_noop_retain_all_bytes(self):
        output=BytesIO();self.codec.rebuild(self.source,self.index,{},output,self.config)
        self.assertEqual(output.getvalue(),self.raw)
        crn=next(m for m in self.index.members if m.name.endswith('.crn'))
        output=BytesIO();self.codec.rebuild(self.source,self.index,{crn.key:BytesIO(self.crn)},output,self.config)
        self.assertEqual(output.getvalue(),self.raw)

    def test_mixed_raw_and_variable_crunch_edit_pass_real_write_only_host(self):
        crn=next(m for m in self.index.members if m.name.endswith('.crn'))
        raw=next(m for m in self.index.members if m.name.endswith('.texture2d'))
        image=NativeCrunchImage();config={'variant':IMAGE};doc=image.decode(self.crn,config)
        frame=doc.frames[0];w,h,pixels=decode_png_rgba(frame.png);pixels=bytearray(pixels);pixels[:4]=pixels[4:8]
        target=image.encode(doc,{frame.frame_id:encode_rgba_png(w,h,bytes(pixels))},config)
        raw_image=RawTextureCodec();raw_config={'variant':RAW,'unity_version':'2017.4.5f1'}
        raw_doc=raw_image.decode(self.member(self.source,self.index,raw),raw_config)
        raw_frame=raw_doc.frames[0];rw,rh,rp=decode_png_rgba(raw_frame.png);rp=bytearray(rp);rp[:4]=bytes((80,90,100,255))
        raw_target=raw_image.encode(raw_doc,{raw_frame.frame_id:encode_rgba_png(rw,rh,bytes(rp))},raw_config)
        output=BytesIO();registry=GameAssetRegistry();registry.register_archive_codec(self.codec)
        registry.rebuild(self.codec.codec_id,self.source,self.index,{crn.key:BytesIO(target),raw.key:BytesIO(raw_target)},output,self.config,version='1.0.0')
        native=BytesIO(output.getvalue());fresh=self.codec.inspect(native,self.config)
        after=image.decode(self.member(native,fresh,crn),config)
        self.assertEqual(decode_png_rgba(after.frames[0].png)[2],bytes(pixels))
        self.assertEqual(after.frames[1].png,doc.frames[1].png)
        self.assertEqual(unpack(target)[0],unpack(self.crn)[0])
        self.assertEqual(self.member(native,fresh,raw),raw_target)
        self.assertTrue(output.getvalue().startswith(b'P'*324))
        inner=BytesIO(output.getvalue()[324:]);bundle_codec=self.codec.leaf.bundle
        bundle_index=bundle_codec.inspect(inner,{'variant':bundle_codec.variant})
        resource=next(m for m in bundle_index.members if m.name=='owned.resS')
        resource_output=BytesIO()
        bundle_codec.read_member(inner,bundle_index,resource.key,resource_output,{'variant':bundle_codec.variant})
        self.assertTrue(resource_output.getvalue().startswith(b'PRE'+self.crn+b'OPAQUE-RESOURCE-TAIL'))
        self.assertEqual(fresh.member(crn.key).size,len(target))

    def test_geometry_userdata_and_source_mutation_fail_closed(self):
        crn=next(m for m in self.index.members if m.name.endswith('.crn'))
        block=bytes((255,0))+bytes(6)+pack('<HHI',65535,0,0x55555555)
        wrong=pack_blocks(CrunchInfo(16,16,1,29,1,2),(block*16,))
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(self.source,self.index,{crn.key:BytesIO(wrong)},BytesIO(),self.config)
        self.source.seek(0);self.source.write(b'Q')
        with self.assertRaises(GameAssetError):
            self.codec.read_member(self.source,self.index,crn.key,BytesIO(),self.config)

    def test_sdk_archive_and_package_batches_preserve_requested_mixed_order(self):
        registry=GameAssetRegistry();registry.register_archive_codec(self.codec)
        requested=tuple(m.key for m in reversed(self.index.members))
        delivered=[]
        registry.read_members(self.codec.codec_id,self.source,self.index,requested,
                              lambda member,raw:delivered.append((member.key,len(raw))),
                              self.config,version='1.0.0')
        self.assertEqual([key for key,_ in delivered],list(requested))
        inner=BytesIO(self.raw[324:]);bundle_codec=self.codec.leaf.bundle
        bundle_index=bundle_codec.inspect(inner,{'variant':bundle_codec.variant})
        streams={}
        for member in bundle_index.members:
            output=BytesIO();bundle_codec.read_member(inner,bundle_index,member.key,output,{'variant':bundle_codec.variant})
            streams[member.name]=output
        physical=WillCrunchPhysical();registry.register_package_codec(physical)
        config={'variant':'serialized-raw-textures-ress-inline-v1','unity_version':'2017.4.5f1',
                'asset_file':'CAB-owned','resource_files':['owned.resS']}
        context=NativePackageContext('en','pl')
        index=registry.inspect_package(physical.codec_id,streams,config,context=context,version='1.0.0')
        for keys in (tuple(m.key for m in index.members),tuple(m.key for m in reversed(index.members))):
            delivered=[]
            registry.read_package_members(physical.codec_id,streams,index,keys,
                lambda member,raw:delivered.append((member.key,len(raw))),config,context=context,version='1.0.0')
            self.assertEqual([key for key,_ in delivered],list(keys))
