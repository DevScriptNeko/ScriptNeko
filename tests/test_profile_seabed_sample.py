from io import BytesIO
import json
import os
from pathlib import Path
import sys
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'pyproject.toml').is_file() and (p / 'schemas').is_dir())
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
from tests.profile_paths import plugin_path
from jsonschema import Draft202012Validator
from plugin_manifest import validate_manifest
from plugins.vn_unity_container.plugin import setup as unity_setup
from plugins.vn_kirikiri.plugin import setup as kirikiri_setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import inspect_sources, profile_capabilities
from scriptneko.sdk import GameAssetError, NativePackageContext, PluginContext, profile_to_dict

FOLDER = Path(os.environ.get('SCRIPTNEKO_SEABED_PROFILE_DIR', str(plugin_path(ROOT / 'plugins', 'profile_seabed_sample')))).resolve()
DEFAULT_IDENTITY = ('profile_seabed_sample:windows-583090-en-combined-v1', '1.1.0')


class StagedProfileTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((FOLDER / 'plugin.json').read_bytes())
        self.profile, = (profile for profile in read_profile_bundle(FOLDER, self.manifest)
                         if (profile.profile_id, profile.version) == DEFAULT_IDENTITY)

    def test_disabled_canonical_package_and_catalog(self):
        validate_manifest(self.manifest)
        self.assertEqual({p.name for p in FOLDER.iterdir()},
                         {'plugin.json', 'profiles.json', 'profile-catalog.json', 'README.md', 'LICENSE'})
        self.assertFalse(self.manifest['enabled_by_default'])
        self.assertEqual((FOLDER / 'LICENSE').read_bytes(), (ROOT / 'LICENSE').read_bytes())
        rows = json.loads((FOLDER / 'profiles.json').read_bytes())['profiles']
        raw, = (row for row in rows if (row['profile_id'], row['version']) == DEFAULT_IDENTITY)
        self.assertEqual(raw, profile_to_dict(self.profile))
        Draft202012Validator(json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_bytes())).validate(raw)
        catalog = read_profile_catalog({'path': FOLDER, 'manifest': self.manifest})[self.profile.profile_id]
        self.assertEqual({k: catalog[k] for k in HEADER_FIELDS}, {k: getattr(self.profile, k) for k in HEADER_FIELDS})

    def test_exact_provider_and_wrong_source_refusal(self):
        assets, formats = GameAssetRegistry(), FormatRegistry()
        for name, setup in (('vn_unity_container', unity_setup), ('vn_kirikiri', kirikiri_setup)):
            context = PluginContext(name)
            setup(context)
            for codec in context.archive_codecs.values(): assets.register_archive_codec(codec)
            for codec in context.package_codecs.values(): assets.register_package_codec(codec)
            for codec in context.image_codecs.values(): assets.register_image_codec(codec)
            for codec in context.formats.values(): formats.register(codec)
        self.assertEqual(profile_capabilities(self.profile, assets, formats), {'read': True, 'write': True, 'reason': None})
        self.assertEqual(self.profile.source_locales, ('en',))
        self.assertEqual(len(self.profile.sources), 2)
        scenario, graphics = self.profile.sources
        self.assertEqual(len(scenario.rules), 238)
        self.assertEqual(scenario.archive.codec_id, 'vn_unity_container:seabed-complete-scenario-archive')
        self.assertTrue(all(rule.codec.codec_id == 'vn_kirikiri:seabed-en-story-titles' for rule in scenario.rules))
        self.assertEqual(graphics.archive.codec_id, 'vn_unity_container:seabed-reviewed-native-graphics')
        self.assertEqual(len(graphics.rules), 246)
        self.assertEqual(len(graphics.files), 498)
        names = {scenario.name} | {file.name for file in graphics.files}
        self.assertEqual(len(names), 499)
        with self.assertRaises(GameAssetError) as error:
            inspect_sources({name: BytesIO(b'owned wrong source') for name in names}, self.profile, assets,
                            context=NativePackageContext('en', 'pl'))
        self.assertEqual(error.exception.code, 'source_fingerprint')


def test_complete_recipe_resolves_from_isolated_plugin_manager(tmp_path):
    import shutil
    from plugin_manager import PluginManager
    folder = tmp_path / 'plugins'
    folder.mkdir()
    for name in ('vn_unity_container', 'vn_kirikiri', 'profile_seabed_sample'):
        shutil.copytree(plugin_path(ROOT / 'plugins', name), folder / name,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    manager = PluginManager(folder, data_root=tmp_path / 'data', config_getter=lambda: {})
    try:
        assert not manager.discovery_errors
        assets, formats = GameAssetRegistry(), FormatRegistry()
        for name in ('vn_unity_container', 'vn_kirikiri'):
            context = manager.load(name)
            for codec in context.archive_codecs.values(): assets.register_archive_codec(codec)
            for codec in context.package_codecs.values(): assets.register_package_codec(codec)
            for codec in context.image_codecs.values(): assets.register_image_codec(codec)
            for codec in context.formats.values(): formats.register(codec)
        context = manager.load('profile_seabed_sample')
        profile, = (profile for profile in context.game_profiles.values()
                    if (profile.profile_id, profile.version) == DEFAULT_IDENTITY)
        assert profile_capabilities(profile, assets, formats) == {'read': True, 'write': True, 'reason': None}
    finally:
        manager.shutdown()


if __name__ == '__main__':
    unittest.main()
