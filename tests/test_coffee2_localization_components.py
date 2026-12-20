"""Owned fixtures for the disabled Coffee 2 localization components."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from io import StringIO
from io import BytesIO
from pathlib import Path
import csv
import json
import shutil
import tempfile
import unittest
from unittest.mock import patch

import plugins.vn_coffee2_localization.dialogue as dialogue_module
from plugins.vn_coffee2_localization.dialogue import CoffeeDialogueCsv, HEADERS, VARIANT
from plugins.vn_coffee2_localization.languages import add_polish
from plugins.vn_coffee2_localization.ui import CoffeeUICsv, HEADERS as UI_HEADERS, VARIANT as UI_VARIANT
from plugins.vn_coffee2_localization.package import CoffeePolishPackage, VARIANT as PACKAGE_VARIANT
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from scriptneko.sdk import FormatError, GameAssetError, NativePackageContext

CONFIG={'variant':VARIANT}
def fixture(source='Hello {name}', target='', second=False):
    buffer=StringIO(newline='')
    writer=csv.writer(buffer,lineterminator='\r\n')
    writer.writerow(HEADERS)
    writer.writerow(['id-1','context',source,*['untouched']*11,target])
    if second: writer.writerow(['id-2','description','A bare\rvalue',*['other']*11,''])
    return b'\xef\xbb\xbf'+buffer.getvalue().replace('"A bare\rvalue"','A bare\rvalue').encode('utf-8')

class CoffeeDialogueComponents(unittest.TestCase):
    def setUp(self): self.codec=CoffeeDialogueCsv()
    def test_reads_source_and_existing_target_and_empty_noop(self):
        raw=fixture(target='Cześć {name}',second=True)
        doc=self.codec.parse(raw,CONFIG)
        self.assertEqual([(u.source,u.target) for u in doc.units], [('Hello {name}','Cześć {name}'),('A bare\rvalue','')])
        self.assertEqual(self.codec.render(doc,{},CONFIG),raw)
    def test_changes_only_polish_and_roundtrips_unicode(self):
        raw=fixture(second=True); doc=self.codec.parse(raw,CONFIG)
        changed=self.codec.render(doc,{doc.units[0].key:'Cześć, {name} 日本'},CONFIG)
        self.assertEqual(self.codec.parse(changed,CONFIG).units[0].target,'Cześć, {name} 日本')
        self.assertEqual(changed.count(b'untouched'),raw.count(b'untouched'))
        self.assertIn(b'id-2,description,A bare\rvalue',changed)
    def test_speaker_comes_only_from_the_native_spoken_key(self):
        raw = fixture(second=True).replace(b'id-1,', b'SAY.Day101.42.Avery,').replace(
            b'id-2,', b'SAY.Day101.43.,')
        doc = self.codec.parse(raw, CONFIG)
        self.assertEqual([u.speaker for u in doc.units], ['Avery', None])
        result = self.codec.render(doc, {doc.units[0].key: 'Cześć {name}'}, CONFIG)
        self.assertEqual([u.speaker for u in self.codec.parse(result, CONFIG).units], ['Avery', None])
    def test_preserves_newline_control_and_quoted_line_normalization(self):
        raw=fixture(source='one\ntwo');doc=self.codec.parse(raw,CONFIG)
        self.assertEqual(doc.units[0].source,'one\r\ntwo')
        changed=self.codec.render(doc,{doc.units[0].key:'raz\r\ndwa'},CONFIG)
        self.assertEqual(self.codec.parse(changed,CONFIG).units[0].target,'raz\r\ndwa')
        with self.assertRaises(FormatError): self.codec.render(doc,{doc.units[0].key:'raz\ndwa'},CONFIG)
    def test_detects_missing_or_added_controls(self):
        doc=self.codec.parse(fixture(),CONFIG)
        for value in ('missing','changed {other}','changed {name} <b>'):
            with self.subTest(value=value),self.assertRaises(FormatError):self.codec.render(doc,{doc.units[0].key:value},CONFIG)
    def test_skip_opaque_percent_without_modifying_it(self):
        raw=fixture(source='%(unknown)');doc=self.codec.parse(raw,CONFIG)
        self.assertEqual(len(doc.units),0);self.assertEqual(len(doc.diagnostics),1)
        self.assertEqual(self.codec.render(doc,{},CONFIG),raw)
    def test_numeric_percent_is_an_exact_opaque_token(self):
        for source,target in (('Chance 100%!','Szansa 100%!'),('Value 25%, next','Wartość 25%, dalej')):
            doc=self.codec.parse(fixture(source=source),CONFIG)
            self.assertEqual(len(doc.units),1);self.assertFalse(doc.diagnostics)
            changed=self.codec.render(doc,{doc.units[0].key:target},CONFIG)
            self.assertEqual(self.codec.parse(changed,CONFIG).units[0].target,target)
            with self.assertRaises(FormatError):self.codec.render(doc,{doc.units[0].key:'different 99%!'},CONFIG)
    def test_refuses_changed_snapshot_unknown_unit_and_bad_config(self):
        doc=self.codec.parse(fixture(),CONFIG)
        for action in (lambda:self.codec.render(replace(doc,units=()),{},CONFIG),
                       lambda:self.codec.render(replace(doc,state=None),{},CONFIG),
                       lambda:self.codec.render(doc,{'missing':'x'},CONFIG),
                       lambda:self.codec.parse(doc.raw,{'variant':'different'})):
            with self.assertRaises(FormatError):action()
    def test_rejects_duplicate_key_and_bad_quotes(self):
        raw=fixture(second=True).replace(b'id-2,',b'id-1,')
        with self.assertRaises(FormatError):self.codec.parse(raw,CONFIG)
        with self.assertRaises(FormatError):self.codec.parse(fixture().replace(b'id-1,context',b'id-1,cont"ext'),CONFIG)
    def test_mapping_is_captured_and_duplicate_keys_refused(self):
        class Hostile(Mapping):
            def __len__(self): return 1
            def __iter__(self): return iter(())
            def __getitem__(self,key): raise KeyError(key)
            def items(self): return iter([('row-000002','a'),('row-000002','b')])
        with self.assertRaises(FormatError):self.codec.render(self.codec.parse(fixture(),CONFIG),Hostile(),CONFIG)

class CoffeeLanguageSettings(unittest.TestCase):
    def pin(self,raw): return sha256(raw).hexdigest()
    def test_appends_without_rewriting_original_bytes(self):
        raw=b'\xef\xbb\xbf{\n "languageDatas": [{"languageKey":"English","imageName":""}]\n}'
        changed=add_polish(raw,expected_sha256=self.pin(raw))
        self.assertTrue(changed.startswith(raw[:raw.index(b']')]))
        self.assertTrue(changed.endswith(raw[raw.index(b']'):]))
        data=json.loads(changed.decode('utf-8-sig'))
        self.assertEqual(data['languageDatas'][-1],{'languageKey':'Polish','imageName':''})
        self.assertEqual(add_polish(changed,expected_sha256=self.pin(changed)),changed)
    def test_empty_list(self):
        raw=b'{"languageDatas":[]}'
        self.assertEqual(json.loads(add_polish(raw,expected_sha256=self.pin(raw)))['languageDatas'][0]['languageKey'],'Polish')
    def test_refuses_unpinned_duplicate_and_unqualified_documents(self):
        docs=(b'{"languageDatas":[],"languageDatas":[]}',
              b'{"languageDatas":[],"extra":1}',
              b'{"languageDatas":[{"languageKey":"English","imageName":[],"extra":1}]}',
              b'{"languageDatas":[{"languageKey":"English","imageName":""},{"languageKey":"english","imageName":""}]}')
        for raw in docs:
            with self.subTest(raw=raw),self.assertRaises(ValueError):add_polish(raw,expected_sha256=self.pin(raw))
        with self.assertRaises(ValueError):add_polish(b'{"languageDatas":[]}',expected_sha256='0'*64)
    def test_brackets_and_escapes_inside_strings(self):
        raw=json.dumps({'languageDatas':[{'languageKey':'En]g[lish','imageName':'x"[y]'}]}).encode()
        result=add_polish(raw,expected_sha256=self.pin(raw))
        self.assertEqual(len(json.loads(result)['languageDatas']),2)

class CoffeeUIComponents(unittest.TestCase):
    def fixture(self):
        buf=StringIO(newline='');writer=csv.writer(buf,lineterminator='\n')
        writer.writerow(UI_HEADERS)
        writer.writerow(['ui-1','Text','context','First\nSecond',*['untouched']*11,''])
        return buf.getvalue().encode('utf-8')
    def test_english_source_polish_target_and_lf_inside_quotes(self):
        codec=CoffeeUICsv();cfg={'variant':UI_VARIANT};raw=self.fixture()
        doc=codec.parse(raw,cfg);self.assertEqual(doc.units[0].source,'First\nSecond')
        self.assertEqual(codec.render(doc,{},cfg),raw)
        updated=codec.render(doc,{doc.units[0].key:'Pierwszy\nDrugi'},cfg)
        self.assertEqual(codec.parse(updated,cfg).units[0].target,'Pierwszy\nDrugi')
        self.assertEqual(updated.count(b'untouched'),raw.count(b'untouched'))
    def test_rejects_crlf_record_endings_and_missing_controls(self):
        codec=CoffeeUICsv();cfg={'variant':UI_VARIANT};raw=self.fixture()
        with self.assertRaises(FormatError):codec.parse(raw.replace(b'Polish\n',b'Polish\r\n',1),cfg)
        doc=codec.parse(raw,cfg)
        with self.assertRaises(FormatError):codec.render(doc,{doc.units[0].key:'Pierwszy Drugi'},cfg)

class CoffeeFailClosedPackage(unittest.TestCase):
    def setUp(self):
        self.dialogue='Locale/story.csv';self.ui='Locale/uiLocalization.csv';self.settings='Locale/localizationSetting.json'
        self.config={'variant':PACKAGE_VARIANT,'dialogues':[self.dialogue],'ui':self.ui,
                     'settings':self.settings,'enable_polish_when_ui_complete':True}
        self.raw={self.dialogue:fixture(), self.ui:CoffeeUIComponents().fixture(),
                  self.settings:b'{"languageDatas":[{"languageKey":"English","imageName":""}]}' }
        self.codec=CoffeePolishPackage();self.context=NativePackageContext('en','pl')
        self.sources={name:BytesIO(raw) for name,raw in self.raw.items()}
        self.index=self.codec.inspect(self.sources,self.config,context=self.context)
    def outputs(self):return {name:BytesIO() for name in self.raw}
    def translation(self):
        c=CoffeeDialogueCsv();doc=c.parse(self.raw[self.dialogue],CONFIG)
        return c.render(doc,{doc.units[0].key:'Cześć {name}'},CONFIG)
    def complete_ui(self):
        c=CoffeeUICsv();cfg={'variant':UI_VARIANT};doc=c.parse(self.raw[self.ui],cfg)
        return c.render(doc,{u.key:'Pierwszy\nDrugi' for u in doc.units},cfg)
    def test_noop_does_not_enable_polish(self):
        outputs=self.outputs();self.codec.rebuild(self.sources,self.index,{},outputs,self.config,context=self.context)
        self.assertEqual({k:v.getvalue() for k,v in outputs.items()},self.raw)
    def test_dialogue_edit_requires_complete_ui_before_any_output(self):
        outputs=self.outputs()
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(self.sources,self.index,{'csv-0000':BytesIO(self.translation())},outputs,self.config,context=self.context)
        self.assertTrue(all(not stream.getvalue() for stream in outputs.values()))
    def test_simultaneous_complete_ui_and_dialogue_enables_polish(self):
        outputs=self.outputs()
        self.codec.rebuild(self.sources,self.index,{'csv-0000':BytesIO(self.translation()),'csv-0001':BytesIO(self.complete_ui())},
                           outputs,self.config,context=self.context)
        self.assertEqual(outputs[self.dialogue].getvalue(),self.translation())
        self.assertEqual(outputs[self.ui].getvalue(),self.complete_ui())
        self.assertEqual(json.loads(outputs[self.settings].getvalue())['languageDatas'][-1]['languageKey'],'Polish')
        self.assertEqual({k:v.getvalue() for k,v in self.sources.items()},self.raw)
    def test_rejects_hidden_column_tampering_and_alias(self):
        edited=self.translation().replace(b'untouched',b'altered',1)
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(self.sources,self.index,{'csv-0000':BytesIO(edited),'csv-0001':BytesIO(self.complete_ui())},
                               self.outputs(),self.config,context=self.context)
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(self.sources,self.index,{},self.sources,self.config,context=self.context)
    def test_detects_source_mutation_and_wrong_locale(self):
        self.sources[self.settings].seek(0);self.sources[self.settings].write(b'!')
        with self.assertRaises(GameAssetError):self.codec.read_member(self.sources,self.index,'csv-0000',BytesIO(),self.config,context=self.context)
        with self.assertRaises(GameAssetError):self.codec.validate_context(self.config,context=NativePackageContext('ja','pl'))
    def test_read_batch(self):
        captured={}
        from contextlib import contextmanager
        @contextmanager
        def output(key):
            stream=BytesIO();yield stream;captured[key]=stream.getvalue()
        self.codec.read_members(self.sources,self.index,('csv-0000','csv-0001'),output,self.config,context=self.context)
        self.assertEqual(captured,{'csv-0000':self.raw[self.dialogue],'csv-0001':self.raw[self.ui]})
    def test_unhashable_batch_key_is_rejected_as_contract_error(self):
        with self.assertRaises(GameAssetError):
            self.codec.read_members(self.sources,self.index,([],),None,self.config,context=self.context)
    def test_unexposed_ui_translation_data_blocks_export(self):
        buf=StringIO(newline='');writer=csv.writer(buf,lineterminator='\n')
        writer.writerow(['ui-2','Text','context','', 'foreign',*['']*10,''])
        self.raw[self.ui]+=buf.getvalue().encode('utf-8')
        self.sources={name:BytesIO(raw) for name,raw in self.raw.items()}
        self.index=self.codec.inspect(self.sources,self.config,context=self.context)
        outputs=self.outputs()
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(self.sources,self.index,{'csv-0000':BytesIO(self.translation()),'csv-0001':BytesIO(self.complete_ui())},
                               outputs,self.config,context=self.context)
        self.assertTrue(all(not stream.getvalue() for stream in outputs.values()))

    def test_unexposed_ui_source_text_blocks_export(self):
        buf=StringIO(newline='');writer=csv.writer(buf,lineterminator='\n')
        writer.writerow(['','Text','context','Invisible source',*['']*11,''])
        self.raw[self.ui]+=buf.getvalue().encode('utf-8')
        self.sources={name:BytesIO(raw) for name,raw in self.raw.items()}
        self.index=self.codec.inspect(self.sources,self.config,context=self.context)
        outputs=self.outputs()
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(self.sources,self.index,{'csv-0000':BytesIO(self.translation()),'csv-0001':BytesIO(self.complete_ui())},
                               outputs,self.config,context=self.context)
        self.assertTrue(all(not stream.getvalue() for stream in outputs.values()))

    def test_synthetic_host_transaction(self):
        from scriptneko.formats import FormatRegistry
        from scriptneko.game_assets import GameAssetRegistry
        from scriptneko.game_assets.workspace import create_workspace,export_workspace
        from scriptneko.sdk import profile_from_dict
        assets,formats=GameAssetRegistry(),FormatRegistry()
        assets.register_package_codec(self.codec);formats.register(CoffeeDialogueCsv());formats.register(CoffeeUICsv())
        def profile(raw):
            return profile_from_dict({'profile_id':'owned:coffee2','version':'0.1.0','name':'Owned',
              'engine':'Owned','edition':'Owned','sources':[{'name':self.settings,
                'package':{'codec_id':self.codec.codec_id,'version':self.codec.version,'config':self.config},
                'files':[{'name':n,'sha256':sha256(v).hexdigest()} for n,v in raw.items()],
                'rules':[{'pattern':self.dialogue,'kind':'dialogue','codec':{'codec_id':CoffeeDialogueCsv.format_id,
                             'version':'0.1.0','config':CONFIG}},
                         {'pattern':self.ui,'kind':'dialogue','codec':{'codec_id':CoffeeUICsv.format_id,
                             'version':'0.1.0','config':{'variant':UI_VARIANT}}}]}]})
        with tempfile.TemporaryDirectory(prefix='owned-coffee2-host-') as tmp:
            root=Path(tmp)
            work=create_workspace({n:BytesIO(v) for n,v in self.raw.items()},profile(self.raw),root/'work',assets,formats,
                    context=self.context,import_kinds=['dialogue'],reserve_bytes=0)
            noop=export_workspace(work.root,root/'noop',assets,formats,reserve_bytes=0)
            self.assertEqual({n:(noop.root/n).read_bytes() for n in self.raw},self.raw)
            records={a['source_name']:a for a in work.manifest['assets']}
            # Both package members share the package source name.
            records={a['member_name']:a for a in work.manifest['assets']}
            result=export_workspace(work.root,root/'edited',assets,formats,reserve_bytes=0,
                document_replacements={records[self.dialogue]['document_path']:self.translation(),
                                       records[self.ui]['document_path']:self.complete_ui()})
            out={n:(result.root/n).read_bytes() for n in self.raw}
            self.assertEqual(json.loads(out[self.settings])['languageDatas'][-1]['languageKey'],'Polish')
            fresh=create_workspace({n:BytesIO(v) for n,v in out.items()},profile(out),root/'fresh',assets,formats,
                    context=self.context,import_kinds=['dialogue'],reserve_bytes=0)
            self.assertEqual(len(fresh.manifest['assets']),2)
            for item in fresh.manifest['assets']:
                codec=CoffeeUICsv() if item['member_name']==self.ui else CoffeeDialogueCsv()
                cfg={'variant':UI_VARIANT} if item['member_name']==self.ui else CONFIG
                doc=codec.parse((fresh.root/item['document_path']).read_bytes(),cfg)
                self.assertTrue(all(unit.target for unit in doc.units))

class CoffeeCellBoundaries(unittest.TestCase):
    def check_boundary(self,adapter,config,raw,total):
        raw=raw.rstrip(b'\r\n');real_cell=dialogue_module.Cell;seen=[]
        def record(*args):seen.append(1);return real_cell(*args)
        with patch.object(dialogue_module,'MAX_CELLS',total),patch.object(dialogue_module,'Cell',side_effect=record):
            adapter.parse(raw,config)
        self.assertEqual(len(seen),total);seen.clear()
        with patch.object(dialogue_module,'MAX_CELLS',total-1),patch.object(dialogue_module,'Cell',side_effect=record):
            with self.assertRaises(FormatError):adapter.parse(raw,config)
        self.assertEqual(len(seen),total-1)
    def test_dialogue_boundary(self):self.check_boundary(CoffeeDialogueCsv(),CONFIG,fixture(),30)
    def test_ui_boundary(self):self.check_boundary(CoffeeUICsv(),{'variant':UI_VARIANT},CoffeeUIComponents().fixture(),32)

class CoffeePluginRegistration(unittest.TestCase):
    def test_disabled_plugin_registers_only_its_format(self):
        root=Path(__file__).resolve().parents[1]
        source=root/'plugins/engines/vn_coffee2_localization'
        manifest=json.loads((source/'plugin.json').read_text(encoding='utf-8'))
        validate_manifest(manifest)
        self.assertFalse(manifest['enabled_by_default'])
        self.assertEqual(manifest['capabilities'],['formats','package_codecs'])
        self.assertEqual((source/'LICENSE').read_bytes(),(root/'LICENSE').read_bytes())
        with tempfile.TemporaryDirectory(prefix='owned-coffee2-component-') as tmp:
            path=Path(tmp); plugins=path/'plugins';plugins.mkdir()
            shutil.copytree(source,plugins/source.name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
            manager=PluginManager(plugins,config_getter=lambda:{},data_root=path/'data')
            try:
                self.assertFalse(manager.discovery_errors)
                provider=manager.load('vn_coffee2_localization')
                self.assertEqual(set(provider.formats),{'vn_coffee2_localization:standard-to-polish',
                                                       'vn_coffee2_localization:ui-english-to-polish',
                                                       'vn_coffee2_localization:coffee-original-standard-to-polish'})
                self.assertEqual(set(provider.package_codecs),{'vn_coffee2_localization:polish-csv-group',
                                                              'vn_coffee2_localization:coffee-original-polish-csv-group'})
                self.assertFalse(provider.game_profiles)
            finally:self.assertEqual(manager.shutdown(),[])

if __name__=='__main__':unittest.main(verbosity=2)
