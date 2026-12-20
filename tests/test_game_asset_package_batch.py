"""Owned fixtures for optional package-batch contract and host integration."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
import tempfile,unittest
from plugins.vn_kirikiri.kunado_package import KunadoEnglishPackage,CID,VARIANT
from plugins.vn_kirikiri.kunado_dictionary import StaticDictionary,VARIANT as TEXT
from plugins.vn_kirikiri.archive import XP3ArchiveCodec,CHAIN_VARIANT
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.plugins import PluginPackageCodec
from scriptneko.game_assets.workspace import create_workspace,export_workspace
from scriptneko.sdk import (CodecRef,GameAssetError,GameAssetRule,GamePackage,GameProfile,NativeFile,
                            NativePackageContext,PluginContext,RasterImageCodec,encode_rgba_png)
from tests.test_rewrite_xp3 import fixture
from tests.test_kunado_tjs import fixture as text_fixture

CFG={'variant':VARIANT,'archive_file':'data.xp3','marker_file':'marker.bin'}
MARKER=b'owned marker';PNG=encode_rgba_png(2,2,b'\x10\x20\x30\xff'*4)
RAW=fixture([('lang/lang_en/owned.tjs',[(1,text_fixture())]),('owned.png',[(0,PNG)]),('opaque.bin',[(0,b'opaque')])])

class PackageBatchTests(unittest.TestCase):
    def setup_package(self,legacy=False):
        class Legacy(KunadoEnglishPackage):batch_read_api_version=None
        codec=Legacy() if legacy else KunadoEnglishPackage();reg=GameAssetRegistry();reg.register_package_codec(codec)
        sources={'data.xp3':BytesIO(RAW),'marker.bin':BytesIO(MARKER)};ctx=NativePackageContext('en','pl')
        index=reg.inspect_package(CID,sources,CFG,context=ctx,version='1.0.0')
        return codec,reg,sources,ctx,index

    def test_batch_and_legacy_equivalence(self):
        for legacy in (False,True):
            codec,reg,sources,ctx,index=self.setup_package(legacy);seen=[]
            reg.read_package_members(CID,sources,index,tuple(m.key for m in index.members),
                lambda member,raw:seen.append((member.name,raw)),CFG,context=ctx,version='1.0.0')
            self.assertEqual(seen,[('lang/lang_en/owned.tjs',text_fixture()),('owned.png',PNG),('opaque.bin',b'opaque')])

    def test_host_workspace_uses_batch_and_roundtrips(self):
        codec,reg,sources,ctx,index=self.setup_package();formats=FormatRegistry();formats.register(StaticDictionary())
        reg.register_image_codec(RasterImageCodec('vn_kirikiri:png'))
        group=GamePackage('data.xp3',CodecRef(CID,'1.0.0',CFG),
            (NativeFile('data.xp3',sha256(RAW).hexdigest()),NativeFile('marker.bin',sha256(MARKER).hexdigest())),
            (GameAssetRule('lang/lang_en/*.tjs','dialogue',CodecRef('vn_kirikiri:kunado-dictionary','1.0.0',{'variant':TEXT})),
             GameAssetRule('*.png','image',CodecRef('vn_kirikiri:png','1.0.0',{'format':'png'}))))
        profile=GameProfile('owned:batch','1.0.0','Owned','Owned','Edition',(group,))
        with tempfile.TemporaryDirectory(prefix='owned-pkg-batch-') as tmp,patch.object(codec,'read_members',wraps=codec.read_members) as batch:
            root=Path(tmp);work=create_workspace(sources,profile,root/'project',reg,formats,context=ctx,reserve_bytes=0)
            self.assertGreater(batch.call_count,0)
            same=export_workspace(work.root,root/'same',reg,formats,reserve_bytes=0)
            self.assertEqual((same.root/'data.xp3').read_bytes(),RAW)
            self.assertEqual((same.root/'marker.bin').read_bytes(),MARKER)
            docs=[a for a in work.manifest['assets'] if a['kind']=='dialogue'];images=[a for a in work.manifest['assets'] if a['kind']=='image']
            d=StaticDictionary();parsed=d.parse(text_fixture(),{'variant':TEXT});changed=d.render(parsed,{parsed.units[0].key:'Owned changed'}, {'variant':TEXT})
            png=encode_rgba_png(2,2,b'\x11\x20\x30\xff'+b'\x10\x20\x30\xff'*3)
            batch.reset_mock()
            with patch.object(codec,'read_member',wraps=codec.read_member) as single:
                out=export_workspace(work.root,root/'edited',reg,formats,
                    document_replacements={docs[0]['document_path']:changed},
                    image_replacements={images[0]['frames'][0]['image_path']:png},reserve_bytes=0)
                self.assertEqual(single.call_count,0)
            wanted={docs[0]['member_key'],images[0]['member_key']}
            self.assertTrue(any(len(call.args[2])==2 and set(call.args[2])==wanted
                                for call in batch.call_args_list))
            self.assertNotEqual((out.root/'data.xp3').read_bytes(),RAW)
            self.assertEqual((out.root/'marker.bin').read_bytes(),MARKER)
            fresh={'data.xp3':BytesIO((out.root/'data.xp3').read_bytes()),'marker.bin':BytesIO(MARKER)}
            rebuilt=reg.inspect_package(CID,fresh,CFG,context=ctx,version='1.0.0');bodies={}
            reg.read_package_members(CID,fresh,rebuilt,tuple(m.key for m in rebuilt.members),
                lambda member,raw:bodies.__setitem__(member.name,raw),CFG,context=ctx,version='1.0.0')
            self.assertEqual(bodies['lang/lang_en/owned.tjs'],changed)
            self.assertEqual(bodies['opaque.bin'],b'opaque')
            from scriptneko.sdk import decode_png_rgba
            self.assertEqual(decode_png_rgba(bodies['owned.png']),decode_png_rgba(png))

            # A provider failure after provisional consumers must not publish
            # private replacement spools or a destination directory.
            original=codec.read_members
            def bad_result(*args,**kwargs):
                original(*args,**kwargs)
                return False
            with patch.object(codec,'read_members',side_effect=bad_result),self.assertRaises(GameAssetError):
                export_workspace(work.root,root/'rejected',reg,formats,
                    document_replacements={docs[0]['document_path']:changed},reserve_bytes=0)
            self.assertFalse((root/'rejected').exists())
            self.assertFalse(any(p.name.startswith(('.game-export-','.game-replacements-')) for p in root.iterdir()))

    def test_marker_context_index_and_source_mapping_mutations_fail(self):
        for attack in ('marker','context','index','mapping'):
            codec,reg,sources,ctx,index=self.setup_package();keys=(index.members[0].key,)
            def consume(member,raw):
                if attack=='marker':sources['marker.bin'].seek(0);sources['marker.bin'].write(b'!')
                elif attack=='context':object.__setattr__(ctx,'target_locale','fr')
                elif attack=='index':object.__setattr__(index.members[-1].state,'original',999)
                else:sources['marker.bin']=BytesIO(MARKER)
            with self.subTest(attack=attack),self.assertRaises(GameAssetError):
                reg.read_package_members(CID,sources,index,keys,consume,CFG,context=ctx,version='1.0.0')

    def test_export_keeps_single_member_fallback_for_legacy_packages(self):
        codec,reg,sources,ctx,index=self.setup_package(legacy=True)
        formats=FormatRegistry();formats.register(StaticDictionary());reg.register_image_codec(RasterImageCodec('vn_kirikiri:png'))
        group=GamePackage('data.xp3',CodecRef(CID,'1.0.0',CFG),
            (NativeFile('data.xp3',sha256(RAW).hexdigest()),NativeFile('marker.bin',sha256(MARKER).hexdigest())),
            (GameAssetRule('lang/lang_en/*.tjs','dialogue',CodecRef('vn_kirikiri:kunado-dictionary','1.0.0',{'variant':TEXT})),
             GameAssetRule('*.png','image',CodecRef('vn_kirikiri:png','1.0.0',{'format':'png'}))))
        profile=GameProfile('owned:legacy-export','1.0.0','Owned','Owned','Edition',(group,))
        with tempfile.TemporaryDirectory(prefix='owned-legacy-export-') as tmp:
            root=Path(tmp);work=create_workspace(sources,profile,root/'work',reg,formats,context=ctx,reserve_bytes=0)
            doc=next(a for a in work.manifest['assets'] if a['kind']=='dialogue')
            image=next(a for a in work.manifest['assets'] if a['kind']=='image')
            adapter=StaticDictionary();parsed=adapter.parse(text_fixture(),{'variant':TEXT})
            text=adapter.render(parsed,{parsed.units[0].key:'Legacy export'},{'variant':TEXT})
            png=encode_rgba_png(2,2,b'\x7f\x20\x30\xff'+b'\x10\x20\x30\xff'*3)
            with patch.object(codec,'read_member',wraps=codec.read_member) as single:
                out=export_workspace(work.root,root/'out',reg,formats,
                    document_replacements={doc['document_path']:text},
                    image_replacements={image['frames'][0]['image_path']:png},reserve_bytes=0)
                self.assertEqual([call.args[2] for call in single.call_args_list[:2]],
                                 [doc['member_key'],image['member_key']])
            self.assertEqual((out.root/'marker.bin').read_bytes(),MARKER)
            self.assertNotEqual((out.root/'data.xp3').read_bytes(),RAW)

    def test_invalid_keys_and_reentrant_calls_fail_without_publication(self):
        codec,reg,sources,ctx,index=self.setup_package();calls=[];key=index.members[0].key
        for keys in (('missing',),(key,key)):
            with self.assertRaises(GameAssetError):reg.read_package_members(CID,sources,index,keys,lambda *a:calls.append(a),CFG,context=ctx,version='1.0.0')
        self.assertEqual(calls,[])
        def consume(member,raw):reg.read_package_members(CID,sources,index,(key,),lambda *a:None,CFG,context=ctx,version='1.0.0')
        with self.assertRaises(GameAssetError):reg.read_package_members(CID,sources,index,(key,),consume,CFG,context=ctx,version='1.0.0')

    def test_lazy_plugin_bridge(self):
        for legacy in (False,True):
            codec,_,sources,ctx,index=self.setup_package(legacy);context=PluginContext('vn_kirikiri');context.register_package_codec(codec)
            class Manager:
                @contextmanager
                def operation(self,plugin_id,*,invocation):
                    if plugin_id!='vn_kirikiri':raise AssertionError('unexpected plugin')
                    yield context
            reg=GameAssetRegistry();reg.register_package_codec(PluginPackageCodec(Manager(),'vn_kirikiri',CID))
            index=reg.inspect_package(CID,sources,CFG,context=ctx,version='1.0.0');seen=[]
            reg.read_package_members(CID,sources,index,(index.members[0].key,),lambda m,b:seen.append(b),CFG,context=ctx,version='1.0.0')
            self.assertEqual(seen,[text_fixture()])

    def test_empty_batch_validates_sources_and_archive_reentry_fails(self):
        codec,reg,sources,ctx,index=self.setup_package();aliased=BytesIO(RAW)
        with self.assertRaises(GameAssetError):
            reg.read_package_members(CID,{'data.xp3':aliased,'marker.bin':aliased},index,(),lambda *a:None,CFG,context=ctx,version='1.0.0')
        archive=XP3ArchiveCodec();reg.register_archive_codec(archive)
        ac={'variant':CHAIN_VARIANT};native=reg.inspect(archive.codec_id,sources['data.xp3'],ac,version=archive.version)
        def consume(member,raw):
            reg.read_members(archive.codec_id,sources['data.xp3'],native,(native.members[0].key,),lambda *a:None,ac,version=archive.version)
        with self.assertRaises(GameAssetError):
            reg.read_package_members(CID,sources,index,(index.members[0].key,),consume,CFG,context=ctx,version='1.0.0')

    def test_bad_optional_provider_contracts_are_rejected_at_registration(self):
        class BadFlag(KunadoEnglishPackage):batch_read_api_version=True
        class BadSignature(KunadoEnglishPackage):
            def read_members(self,sources,index):pass
        class AsyncProvider(KunadoEnglishPackage):
            async def read_members(self,sources,index,keys,open_output,config,*,context):pass
        for bad in (BadFlag(),BadSignature(),AsyncProvider()):
            with self.subTest(codec=type(bad).__name__),self.assertRaises(GameAssetError):GameAssetRegistry().register_package_codec(bad)

    def test_context_validator_cannot_rewrite_caller_configuration(self):
        _,_,sources,ctx,index=self.setup_package()
        class BadContext(KunadoEnglishPackage):
            def validate_context(self,config,*,context):
                super().validate_context(config,context=context)
                config['variant']='tampered'
        reg=GameAssetRegistry();reg.register_package_codec(BadContext());seen=[]
        with self.assertRaises(GameAssetError):
            reg.read_package_members(CID,sources,index,(index.members[0].key,),lambda *a:seen.append(a),CFG,context=ctx,version='1.0.0')
        self.assertEqual(seen,[])

    def test_legacy_validator_and_reader_cannot_mutate_config(self):
        for attack in ('validator','reader'):
            _,_,sources,ctx,index=self.setup_package()
            class BadLegacy(KunadoEnglishPackage):
                batch_read_api_version=None
                def __init__(self):super().__init__();self.calls=0
                def validate_context(self,config,*,context):
                    super().validate_context(config,context=context);self.calls+=1
                    if attack=='validator' and self.calls==2:config['variant']='tampered'
                def read_member(self,sources,index,key,output,config,*,context):
                    super().read_member(sources,index,key,output,config,context=context)
                    if attack=='reader':config['variant']='tampered'
            reg=GameAssetRegistry();reg.register_package_codec(BadLegacy());seen=[]
            with self.subTest(attack=attack),self.assertRaises(GameAssetError):
                reg.read_package_members(CID,sources,index,(index.members[0].key,),lambda *a:seen.append(a),CFG,context=ctx,version='1.0.0')
            self.assertEqual(seen,[])

    def test_provider_must_obey_output_order_length_and_synchronous_return(self):
        class WrongOrder(KunadoEnglishPackage):
            def read_members(self,sources,index,keys,open_output,config,*,context):
                with open_output(keys[-1]):pass
        class ShortOutput(KunadoEnglishPackage):
            def read_members(self,sources,index,keys,open_output,config,*,context):
                with open_output(keys[0]) as out:out.write(b'x')
        class ExtraReturn(KunadoEnglishPackage):
            def read_members(self,sources,index,keys,open_output,config,*,context):return 1
        for cls in (WrongOrder,ShortOutput,ExtraReturn):
            codec=cls();reg=GameAssetRegistry();reg.register_package_codec(codec)
            sources={'data.xp3':BytesIO(RAW),'marker.bin':BytesIO(MARKER)};ctx=NativePackageContext('en','pl')
            index=reg.inspect_package(CID,sources,CFG,context=ctx,version='1.0.0');seen=[]
            with self.subTest(codec=cls.__name__),self.assertRaises(GameAssetError):
                reg.read_package_members(CID,sources,index,tuple(m.key for m in index.members[:2]),
                    lambda *a:seen.append(a),CFG,context=ctx,version='1.0.0')
            self.assertEqual(seen,[])

    def test_many_members_validate_full_native_index_only_at_boundaries(self):
        files=[('lang/lang_en/owned.tjs',[(0,text_fixture())])]
        files += [(f'owned/{i:04}.bin',[(0,b'owned')]) for i in range(500)]
        raw=fixture(files);codec=KunadoEnglishPackage();reg=GameAssetRegistry();reg.register_package_codec(codec)
        sources={'data.xp3':BytesIO(raw),'marker.bin':BytesIO(MARKER)};ctx=NativePackageContext('en','pl')
        index=reg.inspect_package(CID,sources,CFG,context=ctx,version='1.0.0');count=[]
        with patch.object(codec.native,'_checked',wraps=codec.native._checked) as checked:
            reg.read_package_members(CID,sources,index,tuple(m.key for m in index.members),
                lambda m,b:count.append(1),CFG,context=ctx,version='1.0.0')
            self.assertLessEqual(checked.call_count,4)
        self.assertEqual(len(count),len(files))

if __name__=='__main__':unittest.main()
