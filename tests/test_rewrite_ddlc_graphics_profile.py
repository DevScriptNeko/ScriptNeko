"""Inert DDLC recipe with owned synthetic PNG/JPEG/RPA fixtures only."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zlib

from PIL import Image
from jsonschema import Draft202012Validator

from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from plugins.vn_renpy_container.data_vm import encode_index
from plugins.vn_renpy_container.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace, export_workspace, inspect_sources, profile_capabilities
from scriptneko.sdk import GameAssetError, NativePackageContext, PluginContext, encode_rgba_png, profile_from_dict, profile_to_dict
from tools.game_profile_catalogs import run

ROOT = Path(__file__).resolve().parents[1]
FOLDER = plugin_path(ROOT / 'plugins', 'profile_ddlc_graphics')
IDENTITY = 'profile_ddlc_graphics:rpa3-py2-build-2691100'


def owned_archive(files):
    body, entries = bytearray(), []
    for name, payload in files:
        entries.append((name, 34 + len(body), len(payload)))
        body += payload
    index_at = 34 + len(body)
    header = f'RPA-3.0 {index_at:016x} 00000000\n'.encode('ascii')
    return header + body + zlib.compress(encode_index(entries, 0, protocol=2))


class DdlcGraphicsProfileTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((FOLDER / 'plugin.json').read_text(encoding='utf-8'))
        self.bundle = json.loads((FOLDER / 'profiles.json').read_text(encoding='utf-8'))
        self.profile = profile_from_dict(self.bundle['profiles'][0])
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('No network')))
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No requests')))

    def providers(self):
        context = PluginContext('vn_renpy_container')
        setup(context)
        assets = GameAssetRegistry()
        for codec in context.archive_codecs.values():
            assets.register_archive_codec(codec)
        for codec in context.image_codecs.values():
            assets.register_image_codec(codec)
        return assets, FormatRegistry()

    def test_inert_canonical_schema_bundle(self):
        validate_manifest(self.manifest)
        self.assertEqual(self.manifest['capabilities'], ['game_profiles'])
        self.assertEqual(self.manifest['min_sdk'], '2.20.0')
        self.assertFalse(self.manifest['enabled_by_default'])
        self.assertNotIn('entrypoint', self.manifest)
        self.assertFalse(list(FOLDER.glob('*.py')))
        self.assertEqual(self.manifest['game_profiles'], [IDENTITY])
        self.assertEqual(profile_to_dict(self.profile), self.bundle['profiles'][0])
        self.assertEqual(read_profile_bundle(FOLDER, self.manifest), (self.profile,))
        schema = json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_text(encoding='utf-8'))
        Draft202012Validator(schema).validate(self.bundle['profiles'][0])
        self.assertIsNone(self.profile.vndb_id)

    def test_only_fingerprinted_images_archive_and_explicit_case_sensitive_rules(self):
        self.assertEqual(len(self.profile.sources), 1)
        source = self.profile.sources[0]
        self.assertEqual(source.name, 'game/images.rpa')
        self.assertEqual(source.sha256, '6c3dccd4f35723ca1679b95710d4d09cec3d22439e24264bc6ff60d90640d393')
        self.assertEqual((source.archive.codec_id, source.archive.version), ('vn_renpy_container:rpa3-py2', '1.0.0'))
        self.assertEqual(dict(source.archive.config), {'variant': 'rpa-3.0-python2-single-segment-v1'})
        self.assertEqual([(r.pattern, r.kind) for r in source.rules], [('*.png', 'image'), ('*.jpg', 'image'), ('*.JPG', 'image'), ('*', 'passthrough')])
        for rule, expected in zip(source.rules[:3], ('png', 'jpeg', 'jpeg')):
            self.assertEqual((rule.codec.codec_id, rule.codec.version), ('vn_renpy_container:raster', '1.0.0'))
            self.assertEqual(dict(rule.codec.config), {'format': expected})
        self.assertIsNone(source.rules[-1].codec)
        for text in ('455', '442', '13', 'JPEG', 'representable', 'RPYC', 'runtime'):
            self.assertIn(text, self.profile.description)

    def test_catalog_parity_and_no_code_activation(self):
        header = read_profile_catalog({'path': FOLDER, 'manifest': self.manifest})[IDENTITY]
        self.assertEqual({key: header[key] for key in HEADER_FIELDS}, {key: getattr(self.profile, key) for key in HEADER_FIELDS})
        self.assertEqual((header['platform'], header['distribution']), ('windows', 'unknown'))
        self.assertNotIn('vndb_id', header)
        self.assertEqual(run(ROOT / 'plugins', only=['profile_ddlc_graphics']), {'plugins': 1, 'profiles': 1, 'errors': []})
        with tempfile.TemporaryDirectory() as temporary, patch('importlib.util.spec_from_file_location', side_effect=AssertionError('No code imports')):
            manager = PluginManager(ROOT / 'plugins', data_root=Path(temporary), config_getter=lambda: {})
            self.addCleanup(manager.shutdown)
            self.assertFalse(manager.enabled('profile_ddlc_graphics'))
            context = manager.load('profile_ddlc_graphics')
            self.assertEqual(profile_to_dict(context.game_profiles[IDENTITY]), profile_to_dict(self.profile))
            self.assertFalse(context.formats or context.archive_codecs or context.image_codecs)
            self.assertIsNone(context.host)
            self.assertIsNone(context.data_dir)
            self.assertFalse(manager.enabled('profile_ddlc_graphics'))

    def test_owned_png_jpeg_uppercase_and_opaque_survive_full_host_export(self):
        black = encode_rgba_png(2, 2, b'\0\0\0\xff' * 4)
        jpeg = BytesIO()
        Image.new('RGB', (2, 2), 'black').save(jpeg, 'JPEG')
        files = [('owned.png', black), ('owned.jpg', jpeg.getvalue()), ('owned-upper.JPG', jpeg.getvalue()), ('owned.bin', b'opaque')]
        raw = owned_archive(files)
        source = replace(self.profile.sources[0], name='owned.rpa', sha256=sha256(raw).hexdigest())
        profile = replace(self.profile, sources=(source,))
        registry, formats = self.providers()
        self.assertEqual(profile_capabilities(profile, registry, formats), {'read': True, 'write': True, 'reason': None})
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workspace = create_workspace({'owned.rpa': BytesIO(raw)}, profile, root / 'workspace', registry, formats,
                                         context=NativePackageContext('en', 'pl'), import_kinds=['image'], reserve_bytes=0)
            self.assertEqual(len(workspace.manifest['assets']), 3)
            self.assertTrue(all(item['kind'] == 'image' for item in workspace.manifest['assets']))
            noop = export_workspace(workspace.root, root / 'noop', registry, formats, reserve_bytes=0)
            self.assertEqual((noop.root / 'owned.rpa').read_bytes(), raw)
            selected = workspace.manifest['assets'][0]['frames'][0]
            target = encode_rgba_png(2, 2, b'\xff\0\0\xff' + b'\0\0\0\xff' * 3)
            edited = export_workspace(workspace.root, root / 'edited', registry, formats,
                                     image_replacements={selected['image_path']: target}, reserve_bytes=0)
            codec = registry.get_archive_codec(source.archive.codec_id, source.archive.version)
            with (edited.root / 'owned.rpa').open('rb') as stream:
                index = codec.inspect(stream, source.archive.config)
                self.assertEqual([m.name for m in index.members], [name for name, _ in files])
                for ordinal, member in enumerate(index.members):
                    sink = BytesIO()
                    codec.read_member(stream, index, member.key, sink, source.archive.config)
                    self.assertEqual(sink.getvalue(), target if ordinal == 0 else files[ordinal][1])

    def test_source_fingerprint_refuses_foreign_data_before_archive_inspection(self):
        registry, _formats = self.providers()
        source = self.profile.sources[0]
        codec = registry.get_archive_codec(source.archive.codec_id, source.archive.version)
        with patch.object(codec, 'inspect', side_effect=AssertionError('Foreign data reached reader')):
            with self.assertRaises(GameAssetError) as caught:
                inspect_sources({source.name: BytesIO(owned_archive([('owned.png', b'foreign')]))}, self.profile, registry,
                                context=NativePackageContext('en', 'pl'), import_kinds=['image'])
        self.assertEqual(caught.exception.code, 'source_fingerprint')


if __name__ == '__main__':
    unittest.main()
