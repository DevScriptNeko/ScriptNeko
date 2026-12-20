"""Synthetic VA-11 text: commands must stay outside user-editable literals."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from plugins.vn_gamemaker.scenario_va11 import Va11Script, VARIANT
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import GameAssetError, NativePackageContext, SingleFileArchiveCodec, profile_from_dict


class Va11HostIntegrity(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.raw = b'[WAIT:1]Hello there.\n'
        self.cfg = {'variant': VARIANT}
        self.adapter = Va11Script()
        self.assets, self.formats = GameAssetRegistry(), FormatRegistry()
        self.assets.register_archive_codec(SingleFileArchiveCodec('owned:loose', version='1.0.0'))
        self.formats.register(self.adapter)
        profile = profile_from_dict({'profile_id': 'owned:va11', 'version': '1.0.0',
            'name': 'Owned fixture', 'engine': 'Owned', 'edition': 'Owned', 'sources': [{
                'name': 'script.txt', 'sha256': sha256(self.raw).hexdigest(),
                'archive': {'codec_id': 'owned:loose', 'version': '1.0.0',
                            'config': {'member_name': 'script.txt'}},
                'rules': [{'pattern': 'script.txt', 'kind': 'dialogue',
                           'codec': {'codec_id': 'vn_gamemaker:va11-txt', 'version': '1.0.0',
                                     'config': self.cfg}}]}]})
        self.work = create_workspace({'script.txt': BytesIO(self.raw)}, profile, self.root/'work',
            self.assets, self.formats, context=NativePackageContext('en', 'pl'),
            import_kinds=['dialogue'], reserve_bytes=0)
        self.path = self.work.manifest['assets'][0]['document_path']

    def test_valid_edit(self):
        document = self.adapter.parse(self.raw, self.cfg)
        replacement = self.adapter.render(document, {document.units[0].key: 'Changed'}, self.cfg)
        output = export_workspace(self.work.root, self.root/'good', self.assets, self.formats,
                                  document_replacements={self.path: replacement}, reserve_bytes=0)
        self.assertEqual((output.root/'script.txt').read_bytes(), replacement)

    def test_explicitly_allowed_clear_preserves_command(self):
        doc=self.adapter.parse(self.raw,self.cfg);key=doc.units[0].key
        edited=self.adapter.render(doc,{key:''},self.cfg)
        out=export_workspace(self.work.root,self.root/'clear',self.assets,self.formats,
            document_replacements={self.path:edited},empty_unit_keys={self.path:[key]},reserve_bytes=0)
        self.assertEqual((out.root/'script.txt').read_bytes(),b'[WAIT:1]\n')

    def test_clear_without_permission_is_rejected(self):
        doc=self.adapter.parse(self.raw,self.cfg);edited=self.adapter.render(doc,{doc.units[0].key:''},self.cfg)
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root,self.root/'bad-clear',self.assets,self.formats,
                document_replacements={self.path:edited},reserve_bytes=0)
        self.assertFalse((self.root/'bad-clear').exists())

    def test_allowed_clear_plus_command_change_is_rejected(self):
        doc=self.adapter.parse(self.raw,self.cfg);key=doc.units[0].key
        good=self.adapter.render(doc,{key:''},self.cfg);tampered=good.replace(b'[WAIT:1]',b'[WAIT:9]')
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root,self.root/'bad-clear-command',self.assets,self.formats,
                document_replacements={self.path:tampered},empty_unit_keys={self.path:[key]},reserve_bytes=0)
        self.assertFalse((self.root/'bad-clear-command').exists())

    def test_command_change_is_rejected(self):
        tampered = self.raw.replace(b'[WAIT:1]', b'[WAIT:9]')
        self.assertEqual(self.adapter.parse(tampered, self.cfg).units,
                         self.adapter.parse(self.raw, self.cfg).units)
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root, self.root/'bad', self.assets, self.formats,
                             document_replacements={self.path: tampered}, reserve_bytes=0)
        self.assertFalse((self.root/'bad').exists())

    def test_valid_text_plus_command_change_is_rejected(self):
        document = self.adapter.parse(self.raw, self.cfg)
        edited = self.adapter.render(document, {document.units[0].key: 'Changed'}, self.cfg)
        tampered = edited.replace(b'[WAIT:1]', b'[WAIT:9]')
        self.assertEqual(self.adapter.parse(tampered, self.cfg).units,
                         self.adapter.parse(edited, self.cfg).units)
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root, self.root/'bad-mixed', self.assets, self.formats,
                             document_replacements={self.path: tampered}, reserve_bytes=0)
        self.assertFalse((self.root/'bad-mixed').exists())
