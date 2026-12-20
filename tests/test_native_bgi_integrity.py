"""Owned synthetic BGI fixture for the native replacement boundary."""
from hashlib import sha256
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from plugins.vn_bgi.scenario import BgiScenario
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import GameAssetError, NativePackageContext, SingleFileArchiveCodec, profile_from_dict
from tests.test_rewrite_bgi_scenario import fixture, PLAIN
from tests.test_rewrite_bgi_dsc import fixture as dsc_fixture
from plugins.vn_bgi.scenario import CONFIG as DSC_CONFIG


class BgiHostIntegrity(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.raw, _ = fixture()
        self.adapter = BgiScenario()
        self.assets, self.formats = GameAssetRegistry(), FormatRegistry()
        self.assets.register_archive_codec(SingleFileArchiveCodec('owned:loose', version='1.0.0'))
        self.formats.register(self.adapter)
        profile = profile_from_dict({'profile_id': 'owned:bgi', 'version': '1.0.0',
            'name': 'Owned fixture', 'engine': 'Owned', 'edition': 'Owned', 'sources': [{
                'name': 'script.bin', 'sha256': sha256(self.raw).hexdigest(),
                'archive': {'codec_id': 'owned:loose', 'version': '1.0.0',
                            'config': {'member_name': 'script.bin'}},
                'rules': [{'pattern': 'script.bin', 'kind': 'dialogue',
                           'codec': {'codec_id': 'vn_bgi:scenario1', 'version': '1.0.0',
                                     'config': PLAIN}}]}]})
        self.profile = profile
        self.work = create_workspace({'script.bin': BytesIO(self.raw)}, profile, self.root/'work',
            self.assets, self.formats, context=NativePackageContext('en', 'pl'),
            import_kinds=['dialogue'], reserve_bytes=0)
        self.path = self.work.manifest['assets'][0]['document_path']

    def test_valid_text_edit(self):
        document = self.adapter.parse(self.raw, PLAIN)
        replacement = self.adapter.render(document, {document.units[0].key: 'Changed text.'}, PLAIN)
        output = export_workspace(self.work.root, self.root/'good', self.assets, self.formats,
                                  document_replacements={self.path: replacement}, reserve_bytes=0)
        self.assertEqual((output.root/'script.bin').read_bytes(), replacement)

    def test_adapter_rejects_clear_and_host_rejects_unapproved_clear(self):
        document=self.adapter.parse(self.raw,PLAIN);key=document.units[0].key
        with self.assertRaises(ValueError):self.adapter.render(document,{key:''},PLAIN)
        at=self.raw.index(b'Owned first.');tampered=self.raw[:at]+b'\x00'+self.raw[at+1:]
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root,self.root/'bad-clear',self.assets,self.formats,
                document_replacements={self.path:tampered},reserve_bytes=0)
        self.assertFalse((self.root/'bad-clear').exists())

    def test_host_rejects_clear_even_when_caller_marks_it_allowed(self):
        key=self.adapter.parse(self.raw,PLAIN).units[0].key
        at=self.raw.index(b'Owned first.');tampered=self.raw[:at]+b'\x00'+self.raw[at+1:]
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root,self.root/'bad-allowed-clear',self.assets,self.formats,
                document_replacements={self.path:tampered},empty_unit_keys={self.path:[key]},reserve_bytes=0)
        self.assertFalse((self.root/'bad-allowed-clear').exists())

    def dsc_workspace(self):
        raw=dsc_fixture(self.raw,len(self.raw),len(self.raw))
        source=self.profile.sources[0];rule=source.rules[0]
        reference=replace(rule.codec,config=DSC_CONFIG)
        profile=replace(self.profile,sources=(replace(source,sha256=sha256(raw).hexdigest(),rules=(replace(rule,codec=reference),)),))
        work=create_workspace({'script.bin':BytesIO(raw)},profile,self.root/'dsc-work',self.assets,self.formats,
            context=NativePackageContext('en','pl'),import_kinds=['dialogue'],reserve_bytes=0)
        return raw,work,work.manifest['assets'][0]['document_path']

    def test_dsc_valid_edit_is_accepted(self):
        raw,work,path=self.dsc_workspace();doc=self.adapter.parse(raw,DSC_CONFIG)
        valid=self.adapter.render(doc,{doc.units[0].key:'Changed text.'},DSC_CONFIG)
        out=export_workspace(work.root,self.root/'dsc-good',self.assets,self.formats,
            document_replacements={path:valid},reserve_bytes=0)
        self.assertEqual((out.root/'script.bin').read_bytes(),valid)

    def test_dsc_hidden_tamper_is_rejected(self):
        raw,work,path=self.dsc_workspace()
        modified=self.raw.replace(b'Owned debug filename',b'Other debug filename')
        tampered=dsc_fixture(modified,len(modified),len(modified))
        self.assertEqual(self.adapter.parse(raw,DSC_CONFIG).units,self.adapter.parse(tampered,DSC_CONFIG).units)
        with self.assertRaises(GameAssetError):
            export_workspace(work.root,self.root/'dsc-bad',self.assets,self.formats,
                document_replacements={path:tampered},reserve_bytes=0)
        self.assertFalse((self.root/'dsc-bad').exists())

    def test_hidden_debug_string_tamper_is_rejected(self):
        tampered = self.raw.replace(b'Owned debug filename', b'Other debug filename')
        self.assertNotEqual(tampered, self.raw)
        self.assertEqual(self.adapter.parse(tampered, PLAIN).units,
                         self.adapter.parse(self.raw, PLAIN).units)
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root, self.root/'bad', self.assets, self.formats,
                             document_replacements={self.path: tampered}, reserve_bytes=0)
        self.assertFalse((self.root/'bad').exists())

    def test_mixed_text_and_hidden_tamper_is_rejected(self):
        document = self.adapter.parse(self.raw, PLAIN)
        edited = self.adapter.render(document, {document.units[0].key: 'Changed text.'}, PLAIN)
        tampered = edited.replace(b'Owned debug filename', b'Other debug filename')
        self.assertEqual(self.adapter.parse(tampered, PLAIN).units,
                         self.adapter.parse(edited, PLAIN).units)
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root, self.root/'bad-mixed', self.assets, self.formats,
                             document_replacements={self.path: tampered}, reserve_bytes=0)
        self.assertFalse((self.root/'bad-mixed').exists())
