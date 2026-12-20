"""Synthetic regression for raw CSV replacements at the host boundary."""
from hashlib import sha256
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from plugins.vn_unity_container.csv_literals import CSVColumnLiterals
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import GameAssetError, NativePackageContext, SingleFileArchiveCodec, profile_from_dict

class CsvExportIntegrity(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.raw = b'Key,Standard,Hidden\r\na,Hello,secret\r\nb,%(locked),untouched\r\n'
        self.config = {'variant': 'csv-selected-column-utf8-v1',
                       'headers': ['Key', 'Standard', 'Hidden'], 'column': 'Standard', 'key_column': 'Key'}
        self.adapter = CSVColumnLiterals()
        self.assets, self.formats = GameAssetRegistry(), FormatRegistry()
        self.assets.register_archive_codec(SingleFileArchiveCodec('owned:loose', version='1.0.0'))
        self.formats.register(self.adapter)
        self.profile = profile_from_dict({'profile_id': 'owned:csv', 'version': '1.0.0',
            'name': 'CSV fixture', 'engine': 'Owned', 'edition': 'Owned', 'sources': [
                {'name': 'local.csv', 'sha256': sha256(self.raw).hexdigest(),
                 'archive': {'codec_id': 'owned:loose', 'version': '1.0.0', 'config': {'member_name': 'local.csv'}},
                 'rules': [{'pattern': 'local.csv', 'kind': 'dialogue',
                            'codec': {'codec_id': 'vn_unity_container:csv-column', 'version': '1.1.0',
                                      'config': self.config}}]}]})
        self.work = create_workspace({'local.csv': BytesIO(self.raw)}, self.profile, self.root/'work',
            self.assets, self.formats, context=NativePackageContext('en','pl'), import_kinds=['dialogue'], reserve_bytes=0)
        self.record = self.work.manifest['assets'][0]

    def test_normal_selected_column_edit(self):
        doc = self.adapter.parse(self.raw, self.config)
        edited = self.adapter.render(doc, {doc.units[0].key: 'Changed'}, self.config)
        result = export_workspace(self.work.root, self.root/'good', self.assets, self.formats,
                  document_replacements={self.record['document_path']: edited}, reserve_bytes=0)
        self.assertEqual((result.root/'local.csv').read_bytes(), b'Key,Standard,Hidden\r\na,Changed,secret\r\nb,%(locked),untouched\r\n')

    def test_explicitly_allowed_clear(self):
        doc = self.adapter.parse(self.raw, self.config)
        edited = self.adapter.render(doc, {doc.units[0].key: ''}, self.config)
        result = export_workspace(self.work.root, self.root/'clear', self.assets, self.formats,
                  document_replacements={self.record['document_path']: edited},
                  empty_unit_keys={self.record['document_path']: [doc.units[0].key]}, reserve_bytes=0)
        self.assertEqual((result.root/'local.csv').read_bytes(), b'Key,Standard,Hidden\r\na,,secret\r\nb,%(locked),untouched\r\n')

    def test_unapproved_clear_is_rejected(self):
        doc = self.adapter.parse(self.raw, self.config)
        edited = self.adapter.render(doc, {doc.units[0].key: ''}, self.config)
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root, self.root/'bad-clear', self.assets, self.formats,
                document_replacements={self.record['document_path']: edited}, reserve_bytes=0)
        self.assertFalse((self.root/'bad-clear').exists())

    def test_header_tampering_is_rejected(self):
        tampered = self.raw.replace(b'Key,Standard,Hidden', b'Key,Standard,Other')
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root, self.root/'bad-header', self.assets, self.formats,
                document_replacements={self.record['document_path']: tampered}, reserve_bytes=0)
        self.assertFalse((self.root/'bad-header').exists())

    def test_other_csv_version_does_not_enter_the_new_writer_check(self):
        class PreviousCSV(CSVColumnLiterals):
            version = '1.0.0'
        legacy = PreviousCSV()
        registry = FormatRegistry(); registry.register(legacy)
        source = self.profile.sources[0]; rule = source.rules[0]
        old_rule = replace(rule, codec=replace(rule.codec, version='1.0.0'))
        old_profile = replace(self.profile, sources=(replace(source, rules=(old_rule,)),))
        work = create_workspace({'local.csv': BytesIO(self.raw)}, old_profile, self.root/'old-work',
            self.assets, registry, context=NativePackageContext('en','pl'), import_kinds=['dialogue'], reserve_bytes=0)
        doc = legacy.parse(self.raw, self.config)
        valid = legacy.render(doc, {doc.units[0].key: 'Changed'}, self.config)
        with patch('scriptneko.game_assets.workspace._render_document', side_effect=AssertionError('different version entered writer check')):
            result = export_workspace(work.root, self.root/'old-out', self.assets, registry,
                document_replacements={work.manifest['assets'][0]['document_path']: valid}, reserve_bytes=0)
        self.assertEqual((result.root/'local.csv').read_bytes(), valid)

    def test_hidden_column_tampering_is_rejected(self):
        tampered = self.raw.replace(b'Hello,secret', b'Hello,altered')
        self.assertEqual(self.adapter.parse(self.raw, self.config).units,
                         self.adapter.parse(tampered, self.config).units)
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root, self.root/'bad', self.assets, self.formats,
                document_replacements={self.record['document_path']: tampered}, reserve_bytes=0)
        self.assertFalse((self.root/'bad').exists())

    def test_valid_edit_plus_hidden_tampering_is_rejected(self):
        doc = self.adapter.parse(self.raw, self.config)
        valid = self.adapter.render(doc, {doc.units[0].key: 'Changed'}, self.config)
        tampered = valid.replace(b'Changed,secret', b'Changed,altered')
        self.assertEqual(self.adapter.parse(valid, self.config).units,
                         self.adapter.parse(tampered, self.config).units)
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root, self.root/'bad-mixed', self.assets, self.formats,
                document_replacements={self.record['document_path']: tampered}, reserve_bytes=0)
        self.assertFalse((self.root/'bad-mixed').exists())

    def test_key_column_tampering_is_rejected(self):
        tampered = self.raw.replace(b'a,Hello,secret', b'x,Hello,secret')
        self.assertEqual(self.adapter.parse(self.raw, self.config).units,
                         self.adapter.parse(tampered, self.config).units)
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root, self.root/'bad-key', self.assets, self.formats,
                document_replacements={self.record['document_path']: tampered}, reserve_bytes=0)
        self.assertFalse((self.root/'bad-key').exists())

    def test_unselected_opaque_row_tampering_is_rejected(self):
        tampered = self.raw.replace(b'%(locked)', b'%(altered)')
        old = self.adapter.parse(self.raw, self.config)
        new = self.adapter.parse(tampered, self.config)
        self.assertEqual(old.units, new.units)
        self.assertEqual(len(old.diagnostics), 1)
        self.assertEqual(old.diagnostics, new.diagnostics)
        with self.assertRaises(GameAssetError):
            export_workspace(self.work.root, self.root/'bad-opaque', self.assets, self.formats,
                document_replacements={self.record['document_path']: tampered}, reserve_bytes=0)
        self.assertFalse((self.root/'bad-opaque').exists())

if __name__ == '__main__': unittest.main(verbosity=2)
