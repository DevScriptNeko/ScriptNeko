"""Owned synthetic SCRIPT fixture; verify native replacement integrity at the host."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import struct
import unittest

from plugins.vn_luca.script import LucaScript, VARIANT
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import GameAssetError, NativePackageContext, SingleFileArchiveCodec, profile_from_dict


def _native_string(value, encoding):
    encoded = value.encode(encoding)
    count = len(encoded) // 2 if encoding == 'utf-16-le' else -len(encoded) & 65535
    return struct.pack('<H', count) + encoded + (b'\0\0' if encoding == 'utf-16-le' else b'\0')


def _fixture(text='Hello'):
    payload = (b'\x23\x01' + _native_string('Owned', 'utf-16-le')
               + _native_string(text, 'utf-8') + _native_string('Owned', 'utf-16-le')
               + b'\x7e')
    length = 4 + len(payload)
    return struct.pack('<HBB', length, 36, 0) + payload + (b'\0' if length & 1 else b'')


class LucaHostIntegrity(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.raw = _fixture()
        self.cfg = {'variant': VARIANT, 'language': 'en'}
        self.adapter = LucaScript()
        self.assets, self.formats = GameAssetRegistry(), FormatRegistry()
        self.assets.register_archive_codec(SingleFileArchiveCodec('owned:loose', version='1.0.0'))
        self.formats.register(self.adapter)
        profile = profile_from_dict({'profile_id': 'owned:luca', 'version': '1.0.0',
            'name': 'Owned fixture', 'engine': 'Owned', 'edition': 'Owned', 'sources': [{
                'name': 'script.bin', 'sha256': sha256(self.raw).hexdigest(),
                'archive': {'codec_id': 'owned:loose', 'version': '1.0.0',
                            'config': {'member_name': 'script.bin'}},
                'rules': [{'pattern': 'script.bin', 'kind': 'dialogue',
                           'codec': {'codec_id': 'vn_luca:script', 'version': '1.0.0',
                                     'config': self.cfg}}]}]})
        self.work = create_workspace({'script.bin': BytesIO(self.raw)}, profile, self.root/'work',
            self.assets, self.formats, context=NativePackageContext('en', 'pl'),
            import_kinds=['dialogue'], reserve_bytes=0)
        self.path = self.work.manifest['assets'][0]['document_path']

    def test_valid_edit_keeps_other_native_bytes(self):
        document = self.adapter.parse(self.raw, self.cfg)
        replacement = self.adapter.render(document, {document.units[0].key: 'World'}, self.cfg)
        output = export_workspace(self.work.root, self.root/'good', self.assets, self.formats,
                                  document_replacements={self.path: replacement}, reserve_bytes=0)
        self.assertEqual((output.root/'script.bin').read_bytes(), replacement)

    def test_adapter_rejects_clear_and_host_rejects_unapproved_clear(self):
        document=self.adapter.parse(self.raw,self.cfg);key=document.units[0].key
        with self.assertRaises(ValueError):self.adapter.render(document,{key:''},self.cfg)
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root,self.root/'bad-clear',self.assets,self.formats,
                document_replacements={self.path:_fixture('')},reserve_bytes=0)
        self.assertFalse((self.root/'bad-clear').exists())

    def test_host_rejects_clear_even_when_caller_marks_it_allowed(self):
        key=self.adapter.parse(self.raw,self.cfg).units[0].key
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root,self.root/'bad-allowed-clear',self.assets,self.formats,
                document_replacements={self.path:_fixture('')},empty_unit_keys={self.path:[key]},reserve_bytes=0)
        self.assertFalse((self.root/'bad-allowed-clear').exists())

    def test_unselected_record_tail_is_rejected(self):
        tampered = self.raw.replace(b'\x7e', b'\x7f')
        self.assertEqual(self.adapter.parse(tampered, self.cfg).units,
                         self.adapter.parse(self.raw, self.cfg).units)
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root, self.root/'bad', self.assets, self.formats,
                             document_replacements={self.path: tampered}, reserve_bytes=0)
        self.assertFalse((self.root/'bad').exists())

    def test_valid_edit_plus_unselected_record_change_is_rejected(self):
        document = self.adapter.parse(self.raw, self.cfg)
        edited = self.adapter.render(document, {document.units[0].key: 'World'}, self.cfg)
        tampered = edited.replace(b'\x7e', b'\x7f')
        self.assertEqual(self.adapter.parse(tampered, self.cfg).units,
                         self.adapter.parse(edited, self.cfg).units)
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root, self.root/'bad-mixed', self.assets, self.formats,
                             document_replacements={self.path: tampered}, reserve_bytes=0)
        self.assertFalse((self.root/'bad-mixed').exists())
