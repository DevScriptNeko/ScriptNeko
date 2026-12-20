"""Asset-free recipe resolution and an owned synthetic native host pipeline."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image
from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import (
    NativePackageContext, decode_png_rgba, encode_rgba_png, profile_from_dict, profile_to_dict,
)
from scriptneko.sdk.testing import exercise
from test_rewrite_renpy_container import fixture

ROOT = Path(__file__).resolve().parents[1]
FOLDER = plugin_path(ROOT / 'plugins', 'profile_katawa_shoujo_graphics')


class KatawaGraphicsProfileTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((FOLDER / 'plugin.json').read_text(encoding='utf-8'))
        self.raw = (FOLDER / 'profiles.json').read_bytes()
        self.bundle = json.loads(self.raw)
        self.profile = profile_from_dict(self.bundle['profiles'][0])

    def test_canonical_data_only_two_source_package(self):
        validate_manifest(self.manifest)
        self.assertEqual(self.manifest['capabilities'], ['game_profiles'])
        self.assertEqual(self.manifest['min_sdk'], '2.20.0')
        self.assertNotIn('entrypoint', self.manifest)
        self.assertFalse(list(FOLDER.glob('*.py')))
        self.assertLessEqual(len(self.raw), 16 * 1024**2)
        self.assertEqual(self.bundle['schema_version'], 1)
        self.assertEqual(len(self.bundle['profiles']), 1)
        self.assertEqual(profile_to_dict(self.profile), self.bundle['profiles'][0])
        self.assertIsNone(self.profile.vndb_id)
        self.assertEqual(self.manifest['game_profiles'], [self.profile.profile_id])
        self.assertEqual([source.name for source in self.profile.sources], ['game/data.rpa', 'game/lang-pl.rpa'])
        self.assertEqual({source.name: source.sha256 for source in self.profile.sources}, {
            'game/data.rpa': '3f4f9c13f5f77552af4b332fe3908d7d950b19a6673cf24448b48e5b2da91b73',
            'game/lang-pl.rpa': '71c83261814c9763f4bb82832d41b928a7446d224684a15a06aae664fd5fb042',
        })
        for source in self.profile.sources:
            self.assertRegex(source.sha256, r'^[0-9a-f]{64}$')
        self.assertIn('1646', self.profile.description)
        self.assertIn('RPYC', self.profile.description)

    def test_explicit_python2_and_standard_image_bindings_only(self):
        for source in self.profile.sources:
            self.assertEqual((source.archive.codec_id, source.archive.version), ('vn_renpy_container:rpa3-py2', '1.0.0'))
            self.assertEqual(dict(source.archive.config), {'variant': 'rpa-3.0-python2-single-segment-v1'})
            self.assertEqual([(rule.pattern, rule.kind) for rule in source.rules], [('*.png', 'image'), ('*.jpg', 'image')])
            for rule, selected in zip(source.rules, ('png', 'jpeg')):
                self.assertEqual((rule.codec.codec_id, rule.codec.version), ('vn_renpy_container:raster', '1.0.0'))
                self.assertEqual(dict(rule.codec.config), {'format': selected})

    def test_catalog_and_current_host_plugin_pins_resolve(self):
        header = read_profile_catalog({'path': FOLDER, 'manifest': self.manifest})[self.profile.profile_id]
        self.assertEqual(header['platform'], 'windows')
        self.assertEqual(header['distribution'], 'unknown')
        self.assertEqual(header['name'], self.profile.name)
        with tempfile.TemporaryDirectory() as temporary:
            manager = PluginManager(ROOT / 'plugins', data_root=Path(temporary))
            self.addCleanup(manager.shutdown)
            engine = manager.load('vn_renpy_container')
            context = manager.load('profile_katawa_shoujo_graphics')
            self.assertEqual(profile_to_dict(context.game_profiles[self.profile.profile_id]), profile_to_dict(self.profile))
            for source in self.profile.sources:
                archive = engine.archive_codecs[source.archive.codec_id]
                self.assertEqual(archive.version, source.archive.version)
                archive.validate_config(source.archive.config)
                for rule in source.rules:
                    image = engine.image_codecs[rule.codec.codec_id]
                    self.assertEqual(image.version, rule.codec.version)
                    image.validate_config(rule.codec.config)
            self.assertFalse(context.archive_codecs)
            self.assertFalse(context.image_codecs)
            self.assertFalse(context.formats)

    def test_owned_sdk_harness_and_synthetic_profile_native_pipeline(self):
        png = encode_rgba_png(2, 1, b'\x10\x20\x30\xff\x40\x50\x60\x80')
        pixels = b'\x77\x22\x33\xff\x40\x50\x60\x80'
        target = encode_rgba_png(2, 1, pixels)
        jpeg = BytesIO()
        with Image.new('RGB', (8, 8), 'white') as image:
            image.save(jpeg, format='JPEG')
        native = fixture([('images/owned.png', png), ('images/owned.jpg', jpeg.getvalue()), ('owned.rpyc', b'Owned opaque bytes')])
        value = profile_to_dict(self.profile)
        value['profile_id'] = 'profile_katawa_shoujo_graphics:owned-fixture'
        value['sources'] = [value['sources'][0]]
        value['sources'][0]['sha256'] = sha256(native).hexdigest()
        profile = profile_from_dict(value)
        source_spec = profile.sources[0]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manager = PluginManager(ROOT / 'plugins', data_root=root / 'plugin-data',
                config_getter=lambda: {'PLUGINS': {'vn_renpy_container': {'enabled': True}}})
            self.addCleanup(manager.shutdown)
            engine = manager.load('vn_renpy_container')
            image_codec = engine.image_codecs['vn_renpy_container:raster']
            document = image_codec.decode(png, {'format': 'png'})
            self.assertEqual(exercise(engine, images=[(image_codec.codec_id, png, {'format': 'png'},
                {document.frames[0].frame_id: target})])[0], image_codec.encode(document, {document.frames[0].frame_id: target}, {'format': 'png'}))
            registry, formats = GameAssetRegistry(), FormatRegistry()
            manager.register_game_assets(registry, plugin_id='vn_renpy_container')
            workspace = create_workspace({source_spec.name: BytesIO(native)}, profile, root / 'workspace', registry, formats,
                context=NativePackageContext('en', 'pl'), import_kinds=['image'])
            self.assertEqual(len(workspace.manifest['assets']), 2)
            self.assertTrue(workspace.manifest['native_export_supported'])
            noop = export_workspace(workspace.root, root / 'noop', registry, formats)
            self.assertEqual((noop.root / source_spec.name).read_bytes(), native)
            asset = next(item for item in workspace.manifest['assets'] if item['member_name'] == 'images/owned.png')
            edited = export_workspace(workspace.root, root / 'edited', registry, formats,
                image_replacements={asset['frames'][0]['image_path']: target})
            self.assertEqual(edited.manifest['sources'][0]['changed_members'], 1)
            with (edited.root / source_spec.name).open('rb') as source:
                index = registry.inspect(source_spec.archive.codec_id, source, source_spec.archive.config)
                for member, expected in zip(index.members, (None, jpeg.getvalue(), b'Owned opaque bytes')):
                    output = BytesIO()
                    registry.read_member(source_spec.archive.codec_id, source, index, member.key, output, source_spec.archive.config)
                    if expected is None:
                        self.assertEqual(decode_png_rgba(output.getvalue()), (2, 1, pixels))
                    else:
                        self.assertEqual(output.getvalue(), expected)


if __name__ == '__main__':
    unittest.main()
