"""Synthetic 2019.3 stream-preserving If Found package tests."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.iffound_fixtures import loca_fixture,member_bytes
from tests.test_rewrite_unity_serialized import fixture,texture
from plugins.vn_unity_container import iffound_stream_native
from plugins.vn_unity_container.iffound_stream_package import IfFoundStreamPackage,ASSET,RESOURCE,ID,VARIANT,LOCA_KEY
from plugins.vn_unity_container.iffound_loca_format import IfFoundLoca,VARIANT as LOCA
from plugins.vn_unity_container.texture import RawTextureCodec,VARIANT as IMAGE,describe
from plugins.vn_unity_container.serialized import SerializedArchiveCodec,VARIANT as SERIALIZED
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace,export_workspace
from scriptneko.sdk import (CodecRef,GameAssetError,GameAssetRule,GamePackage,GameProfile,NativeFile,
                            NativePackageContext,decode_png_rgba,encode_rgba_png)

CTX=NativePackageContext('en','pl');CFG={'variant':VARIANT};VERSION='2019.3.13f1'


class IfFoundStreamTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(iffound_stream_native.OPAQUE_OBJECTS,{},clear=True))

    def owned(self,opaque=None):
        pixels=bytes(range(32));parts=[(695,114,loca_fixture('en')),(696,114,loca_fixture('pl'))]
        for identity,offset,segment in ((697,3,pixels[:16]),(698,19,pixels[16:])):
            parts.append((identity,28,texture(streamed=True,resource=RESOURCE,offset=offset,unity_version=VERSION,pixels=segment)))
        if opaque is not None:parts.append((699,28,opaque))
        asset,_,_=fixture(parts,version=21,unity_version=VERSION)
        return asset,b'GAP'+pixels+b'owned tail'

    def test_host_text_and_two_images_preserve_streaming(self):
        asset,resource=self.owned();codec=IfFoundStreamPackage();assets=GameAssetRegistry();formats=FormatRegistry()
        assets.register_package_codec(codec);assets.register_image_codec(RawTextureCodec());formats.register(IfFoundLoca())
        package=GamePackage(ASSET,CodecRef(ID,'1.0.0',CFG),
            (NativeFile(ASSET,sha256(asset).hexdigest()),NativeFile(RESOURCE,sha256(resource).hexdigest())),
            (GameAssetRule('dialogue/*.loca','dialogue',CodecRef('vn_unity_container:iffound-loca-en','1.0.0',{'variant':LOCA})),
             GameAssetRule('class-28/*.texture2d','image',CodecRef('vn_unity_container:texture2d-raw','1.0.0',{'variant':IMAGE,'unity_version':VERSION}))))
        profile=GameProfile('owned:iffound-stream','1.0.0','Owned','Unity','Owned',(package,),source_locales=('en',))
        with tempfile.TemporaryDirectory(prefix='iffound-stream-') as folder:
            root=Path(folder);work=create_workspace({ASSET:BytesIO(asset),RESOURCE:BytesIO(resource)},profile,root/'work',assets,formats,context=CTX,reserve_bytes=0)
            same=export_workspace(work.root,root/'same',assets,formats,reserve_bytes=0)
            self.assertEqual((same.root/ASSET).read_bytes(),asset);self.assertEqual((same.root/RESOURCE).read_bytes(),resource)
            doc=next(a for a in work.manifest['assets'] if a['kind']=='dialogue')
            parsed=formats.parse('vn_unity_container:iffound-loca-en',(work.root/doc['document_path']).read_bytes(),{'variant':LOCA})
            edited_text=formats.render(parsed,{parsed.units[0].key:'Owned edit'},{'variant':LOCA})
            replacements={}
            for item in (a for a in work.manifest['assets'] if a['kind']=='image'):
                frame=item['frames'][0];w,h,pixels=decode_png_rgba((work.root/frame['image_path']).read_bytes())
                changed=bytearray(pixels);changed[0]^=1;replacements[frame['image_path']]=encode_rgba_png(w,h,bytes(changed))
            self.assertEqual(len(replacements),2)
            out=export_workspace(work.root,root/'out',assets,formats,document_replacements={doc['document_path']:edited_text},image_replacements=replacements,reserve_bytes=0)
            new_resource=(out.root/RESOURCE).read_bytes();self.assertTrue(new_resource.startswith(resource));self.assertGreater(len(new_resource),len(resource))
            new_asset=(out.root/ASSET).read_bytes();self.assertEqual(member_bytes(new_asset,695),edited_text);self.assertEqual(member_bytes(new_asset,696),member_bytes(asset,696))
            native=SerializedArchiveCodec();ncfg={'variant':SERIALIZED,'unity_version':VERSION}
            old=native.inspect(BytesIO(asset),ncfg);new=native.inspect(BytesIO(new_asset),ncfg);ranges=[]
            for before,after in zip(old.members[2:4],new.members[2:4],strict=True):
                a=BytesIO();b=BytesIO();native.read_member(BytesIO(asset),old,before.key,a,ncfg);native.read_member(BytesIO(new_asset),new,after.key,b,ncfg)
                left=describe(a.getvalue(),VERSION,before.size);right=describe(b.getvalue(),VERSION,after.size)
                pos=left.pixel_offset;self.assertEqual(left.stream_path,right.stream_path);self.assertTrue(right.stream_path)
                self.assertEqual(a.getvalue()[:pos],b.getvalue()[:pos]);self.assertEqual(a.getvalue()[pos+4:],b.getvalue()[pos+4:])
                self.assertGreaterEqual(right.stream_offset,len(resource));ranges.append((right.stream_offset,right.stream_offset+right.byte_count))
            ranges.sort();self.assertLessEqual(ranges[0][1],ranges[1][0])

    def test_opaque_fingerprint_and_collision_gate(self):
        opaque=b'owned opaque descriptor';asset,resource=self.owned(opaque)
        with patch.dict(iffound_stream_native.OPAQUE_OBJECTS,{699:(len(opaque),sha256(opaque).hexdigest(),(3,16))},clear=True):
            with self.assertRaises(GameAssetError) as error:
                IfFoundStreamPackage().inspect({ASSET:BytesIO(asset),RESOURCE:BytesIO(resource)},CFG,context=CTX)
            self.assertEqual(error.exception.code,'overlap')
        with patch.dict(iffound_stream_native.OPAQUE_OBJECTS,{699:(len(opaque),'0'*64,None)},clear=True):
            with self.assertRaises(GameAssetError):
                IfFoundStreamPackage().inspect({ASSET:BytesIO(asset),RESOURCE:BytesIO(resource)},CFG,context=CTX)

    def test_wrong_locale_before_io(self):
        class Bomb(BytesIO):
            def read(self,*args):raise AssertionError('no read allowed')
        with self.assertRaises(GameAssetError):
            IfFoundStreamPackage().inspect({ASSET:Bomb(b'x'),RESOURCE:Bomb(b'y')},CFG,context=NativePackageContext('ja','pl'))


if __name__=='__main__':unittest.main()
