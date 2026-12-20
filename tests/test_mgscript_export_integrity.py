"""Owned direct-host regression for unselected MGScript source data."""
from hashlib import sha256
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from plugins.vn_mgscript_guard.plugin import setup
from plugins.vn_mgscript.interface import MGScriptInterface
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import GameAssetError, NativePackageContext, PluginContext, SingleFileArchiveCodec, profile_from_dict

class MGScriptExportIntegrity(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.raw=(b'// owned fixture\nOutputLine(NULL, "jp", NULL, "en safe", Line_Normal);\n'
                  b'OutputLine(NULL, "jp2", NULL, "en [opaque]", Line_Normal);\n')
        self.config={'variant':'outputline-plain-safe-v1','language':'en'}
        self.name='story.txt'
        self.profile=profile_from_dict({'profile_id':'owned:mgscript','version':'1.0.0',
            'name':'Owned','engine':'Owned','edition':'Owned','sources':[{'name':self.name,
            'sha256':sha256(self.raw).hexdigest(),
            'archive':{'codec_id':'vn_mgscript_guard:loose','version':'1.0.0','config':{'member_name':self.name}},
            'rules':[{'pattern':self.name,'kind':'dialogue',
                      'codec':{'codec_id':'vn_mgscript_guard:source','version':'1.0.0','config':self.config}}]}]})
        context=PluginContext('vn_mgscript_guard');setup(context)
        self.assets,self.formats=GameAssetRegistry(),FormatRegistry()
        for codec in context.archive_codecs.values(): self.assets.register_archive_codec(codec)
        for codec in context.formats.values(): self.formats.register(codec)
        self.adapter=self.formats.get('vn_mgscript_guard:source')
        self.work=create_workspace({self.name:BytesIO(self.raw)},self.profile,self.root/'work',self.assets,self.formats,
                      context=NativePackageContext('en','pl'),import_kinds=['dialogue'],reserve_bytes=0)
        self.item=self.work.manifest['assets'][0]
    def assert_rejected(self,tampered):
        before=self.adapter.parse(self.raw,self.config);after=self.adapter.parse(tampered,self.config)
        self.assertEqual(before.units,after.units)
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root,self.root/'bad',self.assets,self.formats,
                document_replacements={self.item['document_path']:tampered},reserve_bytes=0)
        self.assertFalse((self.root/'bad').exists())
    def test_selected_literal_edit_is_accepted(self):
        doc=self.adapter.parse(self.raw,self.config)
        valid=self.adapter.render(doc,{doc.units[0].key:'Owned target'},self.config)
        out=export_workspace(self.work.root,self.root/'good',self.assets,self.formats,
            document_replacements={self.item['document_path']:valid},reserve_bytes=0)
        self.assertEqual((out.root/self.name).read_bytes(),valid)
    def test_clear_without_permission_is_rejected(self):
        tampered=self.raw.replace(b'"en safe"',b'""')
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root,self.root/'bad-clear',self.assets,self.formats,
                document_replacements={self.item['document_path']:tampered},reserve_bytes=0)
        self.assertFalse((self.root/'bad-clear').exists())
    def test_other_version_does_not_enter_new_writer_check(self):
        from plugins.vn_mgscript_guard.guard import GuardedMGScript
        class OtherVersion(GuardedMGScript): version='0.9.0'
        other=OtherVersion();formats=FormatRegistry();formats.register(other)
        source=self.profile.sources[0];rule=source.rules[0]
        rule=replace(rule,codec=replace(rule.codec,version='0.9.0'))
        profile=replace(self.profile,sources=(replace(source,rules=(rule,)),))
        work=create_workspace({self.name:BytesIO(self.raw)},profile,self.root/'other-work',self.assets,formats,
                 context=NativePackageContext('en','pl'),import_kinds=['dialogue'],reserve_bytes=0)
        doc=other.parse(self.raw,self.config);valid=other.render(doc,{doc.units[0].key:'Owned target'},self.config)
        with patch('scriptneko.game_assets.workspace._render_document',side_effect=AssertionError('other version entered writer check')):
            out=export_workspace(work.root,self.root/'other-out',self.assets,formats,
                 document_replacements={work.manifest['assets'][0]['document_path']:valid},reserve_bytes=0)
        self.assertEqual((out.root/self.name).read_bytes(),valid)
    def test_clear_with_host_permission_is_still_rejected_by_adapter_contract(self):
        doc=self.adapter.parse(self.raw,self.config);tampered=self.raw.replace(b'"en safe"',b'""')
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root,self.root/'bad-permitted-clear',self.assets,self.formats,
                document_replacements={self.item['document_path']:tampered},
                empty_unit_keys={self.item['document_path']:[doc.units[0].key]},reserve_bytes=0)
        self.assertFalse((self.root/'bad-permitted-clear').exists())
    def test_other_language_tampering_is_rejected(self):
        self.assert_rejected(self.raw.replace(b'"jp"',b'"changed"',1))
    def test_opaque_literal_tampering_is_rejected(self):
        self.assert_rejected(self.raw.replace(b'en [opaque]',b'changed [opaque]'))
    def test_unselected_instruction_tampering_is_rejected(self):
        self.assert_rejected(self.raw.replace(b'Line_Normal',b'Line_Changed',1))
    def test_valid_edit_plus_instruction_tampering_is_rejected(self):
        doc=self.adapter.parse(self.raw,self.config)
        valid=self.adapter.render(doc,{doc.units[0].key:'Owned target'},self.config)
        tampered=valid.replace(b'Line_Normal',b'Line_Changed',1)
        self.assertEqual(self.adapter.parse(valid,self.config).units,self.adapter.parse(tampered,self.config).units)
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root,self.root/'bad-mixed',self.assets,self.formats,
                document_replacements={self.item['document_path']:tampered},reserve_bytes=0)
        self.assertFalse((self.root/'bad-mixed').exists())

class MGScriptInterfaceIntegrity(unittest.TestCase):
    def test_workspace_protects_other_language_and_script_reference(self):
        raw = b'[{"Id":1,"Title":"English","TitleJp":"Japanese","Script":"original"}]'
        adapter = MGScriptInterface()
        config = {'table': 'tips', 'language': 'en'}
        archive = SingleFileArchiveCodec('vn_mgscript:loose', version='1.0.0')
        assets, formats = GameAssetRegistry(), FormatRegistry()
        assets.register_archive_codec(archive)
        formats.register(adapter)
        profile = profile_from_dict({'profile_id': 'owned:tips', 'version': '1.0.0',
            'name': 'Owned', 'engine': 'MGScript', 'edition': 'Owned', 'sources': [{
                'name': 'tips.txt', 'sha256': sha256(raw).hexdigest(),
                'archive': {'codec_id': archive.codec_id, 'version': archive.version,
                            'config': {'member_name': 'tips.txt'}},
                'rules': [{'pattern': 'tips.txt', 'kind': 'dialogue',
                           'codec': {'codec_id': adapter.format_id, 'version': adapter.version, 'config': config}}],
            }]})
        document = adapter.parse(raw, config)
        updated = adapter.render(document, {'1/Title': 'English edited'}, config)
        self.assertEqual(adapter.render(document, {}, config), raw)
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            work = create_workspace({'tips.txt': BytesIO(raw)}, profile, root/'work', assets, formats,
                                    context=NativePackageContext('en', 'pl'), reserve_bytes=0)
            path = work.manifest['assets'][0]['document_path']
            for value in (updated.replace(b'Japanese', b'Foreign'), updated.replace(b'original', b'changed')):
                with self.subTest(value=value), self.assertRaises(GameAssetError) as error:
                    export_workspace(work.root, root/'invalid', assets, formats,
                                     document_replacements={path: value}, reserve_bytes=0)
                self.assertEqual(error.exception.code, 'document_integrity')
            exported = export_workspace(work.root, root/'valid', assets, formats,
                                        document_replacements={path: updated}, reserve_bytes=0)
            self.assertEqual((exported.root/'tips.txt').read_bytes(), updated)


if __name__=='__main__':unittest.main(verbosity=2)
