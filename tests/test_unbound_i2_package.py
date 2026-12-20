"""Synthetic staged I2 format and package regression; no original assets."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import unittest

from tests.test_rewrite_unity_serialized import fixture, texture
from tests.test_unbound_i2_policy import fixture as i2_fixture
from plugins.vn_unity_container.unbound_i2_format import UnboundI2, VARIANT as TEXT_VARIANT
from plugins.vn_unity_container.unbound_i2_package import UnboundI2Package, ID, VARIANT, ASSET, RESOURCE, LOCA_KEY
from plugins.vn_unity_container.texture import RawTextureCodec, VARIANT as IMAGE_VARIANT
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import CodecRef, GameAssetError, GameAssetRule, GamePackage, GameProfile, NativeFile, NativePackageContext, decode_png_rgba, encode_rgba_png

CTX=NativePackageContext('en','pl'); OPTIONS={'variant':VARIANT}


class StageTests(unittest.TestCase):
    def setup_fixture(self):
        pixels=bytes(range(16))
        image=texture(streamed=True, resource=RESOURCE, unity_version='2020.3.31f1', pixels=pixels)
        asset,_,_=fixture([(1681,114,i2_fixture()), (1682,28,image), (1683,1,b'owned opaque')],
                          version=22,unity_version='2020.3.31f1')
        sidecar=b'GAP'+pixels+b'owned tail'
        return asset,sidecar

    def test_protected_foreign_slot_and_markup_are_rejected(self):
        asset,sidecar=self.setup_fixture(); codec=UnboundI2Package()
        sources={ASSET:BytesIO(asset),RESOURCE:BytesIO(sidecar)}
        index=codec.inspect(sources,OPTIONS,context=CTX)
        text=BytesIO();codec.read_member(sources,index,LOCA_KEY,text,OPTIONS,context=CTX)
        raw=text.getvalue()
        for tampered in (raw.replace(b'Witaj',b'Other'), raw.replace(b'[wait] ignored',b'[evil] hidden')):
            self.assertNotEqual(tampered,raw)
            with self.assertRaises(GameAssetError):
                codec.rebuild(sources,index,{LOCA_KEY:BytesIO(tampered)},
                    {ASSET:BytesIO(),RESOURCE:BytesIO()},OPTIONS,context=CTX)

    def test_mutated_format_snapshot_is_rejected(self):
        from dataclasses import replace
        from scriptneko.sdk import FormatError
        codec=UnboundI2();cfg={'variant':TEXT_VARIANT};doc=codec.parse(i2_fixture(),cfg)
        with self.assertRaises(FormatError):codec.render(replace(doc,units=()),{},cfg)
        with self.assertRaises(FormatError):codec.render(doc,{doc.units[0].key:'[control]'},cfg)

    def test_synthetic_package_and_host(self):
        asset,sidecar=self.setup_fixture(); registry=GameAssetRegistry(); formats=FormatRegistry()
        registry.register_package_codec(UnboundI2Package()); registry.register_image_codec(RawTextureCodec())
        formats.register(UnboundI2())
        package=GamePackage(ASSET,CodecRef(ID,'1.0.0',OPTIONS),
            (NativeFile(ASSET,sha256(asset).hexdigest()),NativeFile(RESOURCE,sha256(sidecar).hexdigest())),
            (GameAssetRule('dialogue/*.loca','dialogue',CodecRef('vn_unity_container:unbound-i2-en','1.0.0',{'variant':TEXT_VARIANT})),
             GameAssetRule('class-28/*.texture2d','image',CodecRef('vn_unity_container:texture2d-raw','1.0.0',
                {'variant':IMAGE_VARIANT,'unity_version':'2020.3.31f1'}))))
        profile=GameProfile('owned:unbound','1.0.0','Owned','Unity','Owned',(package,),source_locales=('en',))
        with tempfile.TemporaryDirectory(prefix='owned-unbound-') as folder:
            root=Path(folder)
            work=create_workspace({ASSET:BytesIO(asset),RESOURCE:BytesIO(sidecar)},profile,root/'work',registry,formats,context=CTX,reserve_bytes=0)
            same=export_workspace(work.root,root/'same',registry,formats,reserve_bytes=0)
            self.assertEqual((same.root/ASSET).read_bytes(),asset);self.assertEqual((same.root/RESOURCE).read_bytes(),sidecar)
            doc=next(x for x in work.manifest['assets'] if x['kind']=='dialogue')
            image=next(x for x in work.manifest['assets'] if x['kind']=='image')
            i2=UnboundI2(); cfg={'variant':TEXT_VARIANT}
            parsed=i2.parse((work.root/doc['document_path']).read_bytes(),cfg)
            self.assertEqual(len(parsed.units),2)
            text=i2.render(parsed,{parsed.units[0].key:'Synthetic change'},cfg)
            frame=image['frames'][0];w,h,pixels=decode_png_rgba((work.root/frame['image_path']).read_bytes())
            changed=bytearray(pixels);changed[0]^=1
            out=export_workspace(work.root,root/'edited',registry,formats,
                document_replacements={doc['document_path']:text},
                image_replacements={frame['image_path']:encode_rgba_png(w,h,bytes(changed))},reserve_bytes=0)
            self.assertTrue((out.root/RESOURCE).read_bytes().startswith(sidecar));self.assertGreater(len((out.root/RESOURCE).read_bytes()),len(sidecar))
            self.assertNotEqual((out.root/ASSET).read_bytes(),asset)
            with self.assertRaises(GameAssetError):
                create_workspace({ASSET:BytesIO(asset),RESOURCE:BytesIO(sidecar)},profile,root/'bad',registry,formats,
                                 context=NativePackageContext('ja','pl'),reserve_bytes=0)


if __name__=='__main__': unittest.main()
