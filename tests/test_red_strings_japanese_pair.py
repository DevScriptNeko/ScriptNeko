"""Generated-only Japanese package tests; no installed game or network."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from plugins.vn_gamemaker_red_strings.japanese_pair import JapanesePair,EnglishPair,CID,VARIANT,NAMES,EN_CID,EN_VARIANT,EN_NAMES
from plugins.vn_gamemaker_red_strings.table import LocalizedTable,VARIANT as TEXT
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace,export_workspace,inspect_sources,profile_capabilities,validate_profile_context
from scriptneko.sdk import CodecRef,GameAssetError,GameAssetRule,GamePackage,GameProfile,NativeFile,NativePackageContext

ROOT=Path(__file__).resolve().parents[1]

class PublishedProfiles(unittest.TestCase):
    def test_profiles_are_distinct_explicit_and_enforce_source_locale(self):
        import json
        manager=PluginManager(ROOT/'plugins');self.addCleanup(manager.shutdown)
        assets=GameAssetRegistry();formats=FormatRegistry()
        for name in ('vn_gamemaker_red_strings','vn_gamemaker_txtr'):
            ctx=manager.load(name)
            for c in ctx.archive_codecs.values():assets.register_archive_codec(c)
            for c in ctx.package_codecs.values():assets.register_package_codec(c)
            for c in ctx.image_codecs.values():assets.register_image_codec(c)
            for c in ctx.formats.values():formats.register(c)
        profiles=[]
        for package,locale,slot in (('profile_red_strings_local','en','EN'),('profile_red_strings_japanese','ja','JA')):
            folder=plugin_path(ROOT / 'plugins', package);manifest=json.loads((folder/'plugin.json').read_text(encoding='utf8'))
            validate_manifest(manifest);self.assertFalse(manifest['enabled_by_default'])
            profile,=read_profile_bundle(folder,manifest);profiles.append(profile)
            self.assertIn(slot+' source',profile.name);self.assertIn(slot+' game slot',profile.name)
            self.assertIn('manual choice',profile.description)
            self.assertEqual(profile_capabilities(profile,assets,formats),{'read':True,'write':True,'reason':None})
            validate_profile_context(profile,assets,NativePackageContext(locale,'pl'))
            with self.assertRaises(GameAssetError):
                validate_profile_context(profile,assets,NativePackageContext('ja' if locale=='en' else 'en','pl'))
        self.assertNotEqual(profiles[0].profile_id,profiles[1].profile_id)
        self.assertEqual(profiles[0].sources[-1].sha256,profiles[1].sources[-1].sha256)

class JapanesePairTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('socket.create_connection',side_effect=AssertionError('network forbidden')))
        self.c=JapanesePair();self.cfg={'variant':VARIANT};self.ctx=NativePackageContext('ja','pl')
        self.raw={NAMES[0]:'%story.one%\tこんにちは $hero\r\n'.encode(),NAMES[1]:'%ui.one%\t開始\n'.encode()}
    def streams(self):return {k:BytesIO(v) for k,v in self.raw.items()}
    def outputs(self):return {k:BytesIO() for k in NAMES}

    def test_language_enforced_before_read_and_no_implicit_default(self):
        class NeverRead:
            def seek(self,*args):raise AssertionError('native data read before language check')
        with self.assertRaises(GameAssetError) as caught:
            self.c.inspect({name:NeverRead() for name in NAMES},self.cfg,context=NativePackageContext('en','pl'))
        self.assertEqual(caught.exception.code,'context')
        with self.assertRaises(GameAssetError):self.c.validate_context(self.cfg,context=None)
        with self.assertRaises(GameAssetError):self.c.inspect({NAMES[0]:BytesIO(self.raw[NAMES[0]])},self.cfg,context=self.ctx)
        streams=self.streams();index=self.c.inspect(streams,self.cfg,context=self.ctx)
        with self.assertRaises(GameAssetError):
            self.c.rebuild(streams,index,{},self.outputs(),self.cfg,context=NativePackageContext('ja','en'))

    def test_exact_noop_safe_edit_and_rejects_opaque_changes(self):
        streams=self.streams();index=self.c.inspect(streams,self.cfg,context=self.ctx);out=self.outputs()
        self.c.rebuild(streams,index,{},out,self.cfg,context=self.ctx)
        self.assertEqual({k:v.getvalue() for k,v in out.items()},self.raw)
        adapter=LocalizedTable();cfg={'variant':TEXT};doc=adapter.parse(self.raw[NAMES[0]],cfg)
        changed=adapter.render(doc,{'story.one':'Witaj $hero'},cfg);out=self.outputs()
        self.c.rebuild(streams,index,{'main':BytesIO(changed)},out,self.cfg,context=self.ctx)
        self.assertEqual(out[NAMES[0]].getvalue(),changed);self.assertEqual(out[NAMES[1]].getvalue(),self.raw[NAMES[1]])
        for bad in (changed.replace(b'$hero',b'$villain'),changed.replace(b'\t',b'  \t'),changed.replace(b'\r\n',b'\n')):
            with self.subTest(bad=bad),self.assertRaises(GameAssetError):
                self.c.rebuild(streams,index,{'main':BytesIO(bad)},self.outputs(),self.cfg,context=self.ctx)

    def test_changed_source_forged_index_aliases_and_callback_mutation_are_rejected(self):
        streams=self.streams();index=self.c.inspect(streams,self.cfg,context=self.ctx)
        with self.assertRaises(GameAssetError):self.c.rebuild(streams,replace(index,codec_id='foreign'),{},self.outputs(),self.cfg,context=self.ctx)
        with self.assertRaises(GameAssetError):self.c.rebuild(streams,index,{},streams,self.cfg,context=self.ctx)
        first=BytesIO();occupied=BytesIO(b'occupied')
        with self.assertRaises(GameAssetError):
            self.c.rebuild(streams,index,{}, {NAMES[0]:first,NAMES[1]:occupied},self.cfg,context=self.ctx)
        self.assertEqual(first.getvalue(),b'')
        class MutatingOutput(BytesIO):
            def write(_,raw):
                streams[NAMES[1]].seek(0);streams[NAMES[1]].write(b'!')
                return super().write(raw)
        with self.assertRaises(GameAssetError):
            self.c.read_member(streams,index,'main',MutatingOutput(),self.cfg,context=self.ctx)
        with self.assertRaises(GameAssetError):self.c.read_member(streams,index,'main',BytesIO(),self.cfg,context=self.ctx)

    def test_context_and_config_are_rechecked_after_output_callbacks(self):
        streams=self.streams();index=self.c.inspect(streams,self.cfg,context=self.ctx)
        class MutatingOutput(BytesIO):
            def write(_,raw):
                self.cfg['variant']='foreign'
                return super().write(raw)
        with self.assertRaises(GameAssetError):self.c.read_member(streams,index,'main',MutatingOutput(),self.cfg,context=self.ctx)
        self.cfg['variant']=VARIANT
        class MutatingContext(BytesIO):
            def write(_,raw):
                object.__setattr__(self.ctx,'source_locale','en')
                return super().write(raw)
        with self.assertRaises(GameAssetError):self.c.read_member(streams,index,'main',MutatingContext(),self.cfg,context=self.ctx)

    def test_oversized_reads_and_boolean_output_writes_are_rejected(self):
        class OversizedRead(BytesIO):
            def read(self,count=-1):return super().read(count+1 if count>=0 else count)
        long=b'%owned%\t'+b'x'*70000
        with self.assertRaises(GameAssetError):
            self.c.inspect({NAMES[0]:OversizedRead(long),NAMES[1]:BytesIO(self.raw[NAMES[1]])},self.cfg,context=self.ctx)
        class BoolWrite(BytesIO):
            def write(self,raw):super().write(raw);return True
        streams=self.streams();index=self.c.inspect(streams,self.cfg,context=self.ctx)
        with self.assertRaises(GameAssetError):self.c.read_member(streams,index,'main',BoolWrite(),self.cfg,context=self.ctx)

    def test_host_import_export_keeps_language_files_distinct_and_binds_locale(self):
        registry=GameAssetRegistry();registry.register_package_codec(self.c);formats=FormatRegistry();formats.register(LocalizedTable())
        package=GamePackage(NAMES[0],CodecRef(CID,'1.0.0',self.cfg),
            tuple(NativeFile(name,sha256(self.raw[name]).hexdigest()) for name in NAMES),
            tuple(GameAssetRule(name,'dialogue',CodecRef('vn_gamemaker_red_strings:percent-table','1.0.0',{'variant':TEXT})) for name in NAMES))
        profile=GameProfile('owned:jp','1.0.0','Japanese pair','Owned engine','Owned edition',(package,))
        with tempfile.TemporaryDirectory(prefix='owned-jp-') as temp:
            root=Path(temp)
            with self.assertRaises(GameAssetError) as caught:
                inspect_sources(self.streams(),profile,registry,context=NativePackageContext('en','pl'))
            self.assertEqual(caught.exception.code,'context')
            w=create_workspace(self.streams(),profile,root/'project',registry,formats,context=self.ctx,reserve_bytes=0)
            self.assertEqual(len(w.manifest['assets']),2)
            same=export_workspace(w.root,root/'same',registry,formats,reserve_bytes=0)
            for name in NAMES:self.assertEqual((same.root/name).read_bytes(),self.raw[name])
            main=next(a for a in w.manifest['assets'] if a['member_key']=='main')
            doc=LocalizedTable().parse(self.raw[NAMES[0]],{'variant':TEXT})
            changed=LocalizedTable().render(doc,{'story.one':'Witaj $hero'},{'variant':TEXT})
            result=export_workspace(w.root,root/'edit',registry,formats,document_replacements={main['document_path']:changed},reserve_bytes=0)
            self.assertEqual((result.root/NAMES[0]).read_bytes(),changed)
            self.assertEqual((result.root/NAMES[1]).read_bytes(),self.raw[NAMES[1]])

class EnglishPairTests(unittest.TestCase):
    def test_en_pair_enforces_source_slot_and_simultaneous_host_edits(self):
        raw={EN_NAMES[0]:b'%story.one%\tHello $hero\r\n',EN_NAMES[1]:b'%ui.one%\tStart\n'}
        streams=lambda:{name:BytesIO(data) for name,data in raw.items()}
        codec=EnglishPair();cfg={'variant':EN_VARIANT};registry=GameAssetRegistry();registry.register_package_codec(codec)
        formats=FormatRegistry();adapter=LocalizedTable();formats.register(adapter)
        package=GamePackage(EN_NAMES[0],CodecRef(EN_CID,'1.0.0',cfg),
            tuple(NativeFile(name,sha256(raw[name]).hexdigest()) for name in EN_NAMES),
            tuple(GameAssetRule(name,'dialogue',CodecRef(adapter.format_id,'1.0.0',{'variant':TEXT})) for name in EN_NAMES))
        profile=GameProfile('owned:en','1.0.0','English pair','Owned','Edition',(package,))
        context=NativePackageContext('en','pl')
        with tempfile.TemporaryDirectory(prefix='owned-en-') as temp:
            root=Path(temp)
            with self.assertRaises(GameAssetError) as wrong:
                inspect_sources(streams(),profile,registry,context=NativePackageContext('ja','pl'))
            self.assertEqual(wrong.exception.code,'context')
            w=create_workspace(streams(),profile,root/'work',registry,formats,context=context,reserve_bytes=0)
            same=export_workspace(w.root,root/'same',registry,formats,reserve_bytes=0)
            for name in EN_NAMES:self.assertEqual((same.root/name).read_bytes(),raw[name])
            changes={}
            for item in w.manifest['assets']:
                name=item['member_name'];doc=adapter.parse(raw[name],{'variant':TEXT})
                replacement='Witaj $hero' if name==EN_NAMES[0] else 'Rozpocznij'
                changes[item['document_path']]=adapter.render(doc,{doc.units[0].key:replacement},{'variant':TEXT})
            edited=export_workspace(w.root,root/'edited',registry,formats,document_replacements=changes,reserve_bytes=0)
            for item in w.manifest['assets']:
                self.assertEqual((edited.root/item['member_name']).read_bytes(),changes[item['document_path']])
        enindex=codec.inspect(streams(),cfg,context=context)
        with self.assertRaises(GameAssetError):
            JapanesePair().read_member({NAMES[0]:BytesIO(raw[EN_NAMES[0]]),NAMES[1]:BytesIO(raw[EN_NAMES[1]])},
                enindex,'main',BytesIO(),{'variant':VARIANT},context=NativePackageContext('ja','pl'))

if __name__=='__main__':unittest.main()
