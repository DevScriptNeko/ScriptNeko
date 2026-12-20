"""Owned synthetic XP3 package tests; no game resources or executable code."""
from dataclasses import replace
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile,unittest
from unittest.mock import patch
from PIL import Image,PngImagePlugin
from plugins.vn_kirikiri.archive import XP3ArchiveCodec,CHAIN_VARIANT
from plugins.vn_kirikiri.kunado_dictionary import StaticDictionary,VARIANT as TEXT
from plugins.vn_kirikiri.kunado_package import KunadoEnglishPackage,CID,VARIANT
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace,export_workspace
from scriptneko.sdk import (CodecRef,GameAssetError,GameAssetRule,GamePackage,GameProfile,NativeFile,
                            NativePackageContext,RasterImageCodec,encode_rgba_png)
from tests.test_rewrite_xp3 import fixture as xp3_fixture
from tests.test_kunado_tjs import fixture as dictionary_fixture

CFG={'variant':VARIANT,'archive_file':'data.xp3','marker_file':'plugin/owned.dll'}
MARKER=b'owned synthetic edition marker'
PNG=encode_rgba_png(2,2,b'\x10\x20\x30\xff'*4)

class KunadoPackageTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('socket.create_connection',side_effect=AssertionError('network forbidden')))
        self.raw=xp3_fixture([('lang/lang_en/owned.tjs',[(1,dictionary_fixture())]),
                             ('graphics/owned.png',[(0,PNG)]),
                             ('lang/lang_zhcn/owned.tjs',[(0,dictionary_fixture())]),
                             ('private/opaque.bin',[(0,b'owned opaque bytes')])],zipped_index=True)
        self.source=BytesIO(self.raw);self.codec=KunadoEnglishPackage();self.ctx=NativePackageContext('en','pl')
        self.streams={'data.xp3':self.source,'plugin/owned.dll':BytesIO(MARKER)};self.index=self.codec.inspect(self.streams,CFG,context=self.ctx)
        self.text=next(m for m in self.index.members if m.name.endswith('/lang_en/owned.tjs'))
        self.image=next(m for m in self.index.members if m.name.endswith('.png'))
        self.other=next(m for m in self.index.members if m.name.endswith('opaque.bin'))
        self.foreign=next(m for m in self.index.members if '/lang_zhcn/' in m.name)
    def output(self):return {'data.xp3':BytesIO(),'plugin/owned.dll':BytesIO()}
    def candidate(self):
        parser=StaticDictionary();doc=parser.parse(dictionary_fixture(),{'variant':TEXT})
        return parser.render(doc,{doc.units[0].key:'Owned changed text'}, {'variant':TEXT})
    def edited_image(self):
        r=RasterImageCodec('vn_kirikiri:png');doc=r.decode(PNG,{'format':'png'})
        new=encode_rgba_png(2,2,b'\x11\x20\x30\xff'+b'\x10\x20\x30\xff'*3)
        return r.encode(doc,{doc.frames[0].frame_id:new},{'format':'png'})
    def test_context_scope_alias_and_noop(self):
        class Bomb(BytesIO):
            def read(self,*a):raise AssertionError('wrong locale must fail before reading')
        with self.assertRaises(GameAssetError):self.codec.inspect({'data.xp3':Bomb(self.raw),'plugin/owned.dll':Bomb(MARKER)},CFG,context=NativePackageContext('ja','pl'))
        for member in (self.other,self.foreign):
            self.codec.read_member(self.streams,self.index,member.key,BytesIO(),CFG,context=self.ctx)
        with self.assertRaises(GameAssetError):self.codec.rebuild(self.streams,self.index,{},self.streams,CFG,context=self.ctx)
        out=self.output();self.codec.rebuild(self.streams,self.index,{},out,CFG,context=self.ctx)
        self.assertEqual(out['data.xp3'].getvalue(),self.raw)
        self.assertEqual(out['plugin/owned.dll'].getvalue(),MARKER)

    def test_simultaneous_canonical_edits_and_reinspection(self):
        text,image=self.candidate(),self.edited_image();out=self.output()
        self.codec.rebuild(self.streams,self.index,{self.text.key:BytesIO(text),self.image.key:BytesIO(image)},out,CFG,context=self.ctx)
        updated=BytesIO(out['data.xp3'].getvalue());sources={'data.xp3':updated,'plugin/owned.dll':BytesIO(MARKER)}
        index=self.codec.inspect(sources,CFG,context=self.ctx)
        for key,wanted in ((self.text.key,text),(self.image.key,image)):
            target=BytesIO();self.codec.read_member(sources,index,key,target,CFG,context=self.ctx)
            self.assertEqual(target.getvalue(),wanted)
        self.assertEqual(self.source.getvalue(),self.raw)

    def test_hidden_dictionary_edits_and_foreign_members_rejected(self):
        for bad in (dictionary_fixture().replace(b'owned_scene',b'evil_scene'),
                    dictionary_fixture().replace(b'Unreadable\\ncontrol',b'Altered\\ncontrol'),
                    dictionary_fixture().replace(b'"first"',b'"other"'),
                    dictionary_fixture()+b'evil();'):
            out=self.output()
            with self.subTest(bad=bad),self.assertRaises(GameAssetError):
                self.codec.rebuild(self.streams,self.index,{self.text.key:BytesIO(bad)},out,CFG,context=self.ctx)
            self.assertEqual(out['data.xp3'].getvalue(),b'')
        with self.assertRaises(GameAssetError):self.codec.rebuild(self.streams,self.index,{self.foreign.key:BytesIO(dictionary_fixture())},self.output(),CFG,context=self.ctx)

    def test_image_metadata_changes_without_pixels_rejected(self):
        sink=BytesIO();info=PngImagePlugin.PngInfo();info.add_text('owned','hidden edit')
        with Image.new('RGBA',(2,2),(16,32,48,255)) as image:image.save(sink,format='PNG',pnginfo=info)
        with self.assertRaises(GameAssetError):self.codec.rebuild(self.streams,self.index,{self.image.key:BytesIO(sink.getvalue())},self.output(),CFG,context=self.ctx)

    def test_context_and_replacement_mutations_during_output_are_refused(self):
        for mutate_context in (False,True):
            incoming=BytesIO(self.candidate());ctx=NativePackageContext('en','pl')
            class AttackOutput(BytesIO):
                def write(_,data):
                    if mutate_context:object.__setattr__(ctx,'target_locale','fr')
                    else:incoming.seek(0);incoming.write(b'!')
                    return super().write(data)
            index=self.codec.inspect(self.streams,CFG,context=ctx)
            with self.assertRaises(GameAssetError):self.codec.rebuild(self.streams,index,{self.text.key:incoming}, {'data.xp3':AttackOutput(),'plugin/owned.dll':BytesIO()},CFG,context=ctx)

    def test_public_snapshot_mutation_is_rejected(self):
        object.__setattr__(self.index.members[-1].state,'original',999)
        with self.assertRaises(GameAssetError):self.codec.read_member(self.streams,self.index,self.text.key,BytesIO(),CFG,context=self.ctx)

    def test_marker_and_caller_mappings_cannot_change_during_rebuild(self):
        for attack in ('marker','source_mapping','config','replacement_mapping','output_mapping'):
            with self.subTest(attack=attack):
                cfg=dict(CFG);sources={'data.xp3':BytesIO(self.raw),'plugin/owned.dll':BytesIO(MARKER)}
                index=self.codec.inspect(sources,cfg,context=self.ctx);incoming=BytesIO(self.candidate());changes={self.text.key:incoming}
                outputs={'data.xp3':None,'plugin/owned.dll':BytesIO()}
                class AttackOutput(BytesIO):
                    def write(_,data):
                        if attack=='marker':sources['plugin/owned.dll'].seek(0);sources['plugin/owned.dll'].write(b'!')
                        elif attack=='source_mapping':sources['plugin/owned.dll']=BytesIO(MARKER)
                        elif attack=='config':cfg['variant']='changed'
                        elif attack=='replacement_mapping':changes[self.text.key]=BytesIO(self.candidate())
                        elif attack=='output_mapping':outputs['plugin/owned.dll']=BytesIO()
                        return super().write(data)
                outputs['data.xp3']=AttackOutput()
                with self.assertRaises(GameAssetError):self.codec.rebuild(sources,index,changes,outputs,cfg,context=self.ctx)

    def test_provisional_batch_checks_all_members_and_marker(self):
        keys=(self.text.key,self.image.key);received=[]
        @contextmanager
        def outputs(key):
            sink=BytesIO();yield sink;received.append((key,sink.getvalue()))
        self.codec.read_members(self.streams,self.index,keys,outputs,CFG,context=self.ctx)
        self.assertEqual(received,[(self.text.key,dictionary_fixture()),(self.image.key,PNG)])
        @contextmanager
        def tampered(key):
            sink=BytesIO();yield sink
            self.streams['plugin/owned.dll'].seek(0);self.streams['plugin/owned.dll'].write(b'!')
        with self.assertRaises(GameAssetError):self.codec.read_members(self.streams,self.index,keys,tampered,CFG,context=self.ctx)

    def test_real_host_roundtrip_for_owned_data(self):
        group=GamePackage('data.xp3',CodecRef(CID,'1.0.0',CFG),
            (NativeFile('data.xp3',sha256(self.raw).hexdigest()),NativeFile('plugin/owned.dll',sha256(MARKER).hexdigest())),
            (GameAssetRule('lang/lang_en/*.tjs','dialogue',CodecRef('vn_kirikiri:kunado-dictionary','1.0.0',{'variant':TEXT})),
             GameAssetRule('*.png','image',CodecRef('vn_kirikiri:png','1.0.0',{'format':'png'}))))
        profile=GameProfile('owned:kunado','1.0.0','Owned','Owned','Edition',(group,))
        assets=GameAssetRegistry();assets.register_package_codec(self.codec);assets.register_image_codec(RasterImageCodec('vn_kirikiri:png'))
        formats=FormatRegistry();formats.register(StaticDictionary())
        with tempfile.TemporaryDirectory(prefix='owned-kunado-') as tmp:
            root=Path(tmp)
            project=create_workspace({'data.xp3':BytesIO(self.raw),'plugin/owned.dll':BytesIO(MARKER)},profile,root/'project',assets,formats,context=self.ctx,reserve_bytes=0)
            docs=[a for a in project.manifest['assets'] if a['kind']=='dialogue'];images=[a for a in project.manifest['assets'] if a['kind']=='image']
            self.assertEqual((len(docs),len(images)),(1,1))
            same=export_workspace(project.root,root/'same',assets,formats,reserve_bytes=0)
            self.assertEqual((same.root/'data.xp3').read_bytes(),self.raw)
            self.assertEqual((same.root/'plugin/owned.dll').read_bytes(),MARKER)
            edit=encode_rgba_png(2,2,b'\x11\x20\x30\xff'+b'\x10\x20\x30\xff'*3)
            out=export_workspace(project.root,root/'edited',assets,formats,
                document_replacements={docs[0]['document_path']:self.candidate()},
                image_replacements={images[0]['frames'][0]['image_path']:edit},reserve_bytes=0)
            updated=(out.root/'data.xp3').read_bytes();self.assertNotEqual(updated,self.raw)
            sources={'data.xp3':BytesIO(updated),'plugin/owned.dll':BytesIO(MARKER)}
            index=self.codec.inspect(sources,CFG,context=self.ctx)
            for member,wanted in ((self.text,self.candidate()),(self.image,self.edited_image())):
                sink=BytesIO();self.codec.read_member(sources,index,member.key,sink,CFG,context=self.ctx)
                self.assertEqual(sink.getvalue(),wanted)

if __name__=='__main__':unittest.main()
