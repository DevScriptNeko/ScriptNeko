"""Synthetic regression for unselected Tyrano script data at the host boundary."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from plugins.vn_tyrano_electron.scenario import TyranoScenario, VARIANT
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import GameAssetError, NativePackageContext, SingleFileArchiveCodec, profile_from_dict


class TyranoExportIntegrity(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.raw = b'@jump storage="safe.ks"\nHello[l]\n'
        self.cfg = {'variant': VARIANT, 'language': 'unfiltered'}
        self.adapter = TyranoScenario()
        self.assets, self.formats = GameAssetRegistry(), FormatRegistry()
        self.assets.register_archive_codec(SingleFileArchiveCodec('owned:loose', version='1.0.0'))
        self.formats.register(self.adapter)
        profile = profile_from_dict({'profile_id': 'owned:tyrano', 'version': '1.0.0',
            'name': 'Tyrano fixture', 'engine': 'Owned', 'edition': 'Owned', 'sources': [
                {'name': 'script.ks', 'sha256': sha256(self.raw).hexdigest(),
                 'archive': {'codec_id': 'owned:loose', 'version': '1.0.0',
                             'config': {'member_name': 'script.ks'}},
                 'rules': [{'pattern': 'script.ks', 'kind': 'dialogue',
                            'codec': {'codec_id': 'vn_tyrano_electron:ks', 'version': '1.0.0',
                                      'config': self.cfg}}]}]})
        self.work = create_workspace({'script.ks': BytesIO(self.raw)}, profile, self.root/'work',
            self.assets, self.formats, context=NativePackageContext('en', 'pl'),
            import_kinds=['dialogue'], reserve_bytes=0)
        self.path = self.work.manifest['assets'][0]['document_path']

    def test_valid_text_edit_preserves_command(self):
        doc = self.adapter.parse(self.raw, self.cfg)
        self.assertEqual(len(doc.units), 1)
        edited = self.adapter.render(doc, {doc.units[0].key: 'Changed'}, self.cfg)
        result = export_workspace(self.work.root, self.root/'good', self.assets, self.formats,
                                  document_replacements={self.path: edited}, reserve_bytes=0)
        self.assertEqual((result.root/'script.ks').read_bytes(),
                         b'@jump storage="safe.ks"\nChanged[l]\n')

    def test_explicitly_allowed_clear_preserves_command(self):
        doc=self.adapter.parse(self.raw,self.cfg);key=doc.units[0].key
        edited=self.adapter.render(doc,{key:''},self.cfg)
        out=export_workspace(self.work.root,self.root/'clear',self.assets,self.formats,
            document_replacements={self.path:edited},empty_unit_keys={self.path:[key]},reserve_bytes=0)
        self.assertEqual((out.root/'script.ks').read_bytes(),b'@jump storage="safe.ks"\n[l]\n')

    def test_clear_without_permission_is_rejected(self):
        doc=self.adapter.parse(self.raw,self.cfg)
        edited=self.adapter.render(doc,{doc.units[0].key:''},self.cfg)
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root,self.root/'bad-clear',self.assets,self.formats,
                document_replacements={self.path:edited},reserve_bytes=0)
        self.assertFalse((self.root/'bad-clear').exists())

    def test_unselected_command_change_is_rejected(self):
        tampered = self.raw.replace(b'safe.ks', b'evil.ks')
        self.assertEqual(self.adapter.parse(self.raw, self.cfg).units,
                         self.adapter.parse(tampered, self.cfg).units)
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root, self.root/'bad', self.assets, self.formats,
                             document_replacements={self.path: tampered}, reserve_bytes=0)
        self.assertFalse((self.root/'bad').exists())

    def test_valid_text_edit_plus_command_change_is_rejected(self):
        doc=self.adapter.parse(self.raw,self.cfg)
        good=self.adapter.render(doc,{doc.units[0].key:'Changed'},self.cfg)
        tampered=good.replace(b'safe.ks',b'evil.ks')
        self.assertEqual(self.adapter.parse(good,self.cfg).units,self.adapter.parse(tampered,self.cfg).units)
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root,self.root/'bad-mixed',self.assets,self.formats,
                document_replacements={self.path:tampered},reserve_bytes=0)
        self.assertFalse((self.root/'bad-mixed').exists())

    def test_allowed_clear_plus_command_change_is_rejected(self):
        doc=self.adapter.parse(self.raw,self.cfg);key=doc.units[0].key
        good=self.adapter.render(doc,{key:''},self.cfg)
        tampered=good.replace(b'safe.ks',b'evil.ks')
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root,self.root/'bad-clear-command',self.assets,self.formats,
                document_replacements={self.path:tampered},empty_unit_keys={self.path:[key]},reserve_bytes=0)
        self.assertFalse((self.root/'bad-clear-command').exists())


if __name__ == '__main__':
    unittest.main()
