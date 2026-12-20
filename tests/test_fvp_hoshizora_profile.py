"""Profile metadata and isolated registration; no game files are required."""
from fnmatch import fnmatchcase
from pathlib import Path
import json
import shutil
import tempfile
import unittest

from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from scriptneko.sdk import profile_to_dict
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import profile_capabilities

ROOT = Path(__file__).resolve().parents[1]


class HoshizoraProfileTests(unittest.TestCase):
    def test_pinned_loose_sources_keep_distinct_gallery_names_and_vndb(self):
        folder = plugin_path(ROOT / 'plugins', 'profile_hoshizora_loose_graphics')
        manifest = json.loads((folder / 'plugin.json').read_text(encoding='utf-8'))
        validate_manifest(manifest)
        profile, = read_profile_bundle(folder, manifest)
        Draft202012Validator(json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_text(encoding='utf-8'))).validate(profile_to_dict(profile))
        self.assertEqual((profile.vndb_id, len(profile.sources), manifest['enabled_by_default']), ('v1474', 1668, False))
        self.assertEqual((folder / 'LICENSE').read_bytes(), (ROOT / 'LICENSE').read_bytes())
        stems = set()
        for source in profile.sources:
            self.assertRegex(source.sha256, r'^[a-f0-9]{64}$')
            member = source.name.rsplit('/', 1)[-1] + '.hzc'
            self.assertEqual(dict(source.archive.config), {'member_name': member})
            self.assertEqual(source.archive.codec_id, 'vn_fvp_plain:loose')
            self.assertEqual(len(source.rules), 1)
            rule = source.rules[0]
            self.assertEqual((rule.kind, rule.codec.codec_id), ('image', 'vn_fvp_plain:hzc'))
            self.assertTrue(fnmatchcase(member, rule.pattern))
            stems.add(Path(member).stem[:180])
        self.assertEqual(len(stems), len(profile.sources))
        catalog = read_profile_catalog({'path': folder, 'manifest': manifest})[profile.profile_id]
        self.assertEqual((catalog['vndb_id'], catalog['platform'], catalog['distribution']), ('v1474', 'windows', 'unknown'))
        self.assertIn('no archived images, dialogue', profile.description)

    def test_isolated_plugin_registration_and_capabilities(self):
        with tempfile.TemporaryDirectory(prefix='owned-fvp-packages-') as temp:
            root = Path(temp)
            plugins = root / 'plugins'
            plugins.mkdir()
            for name in ('vn_fvp_plain', 'profile_hoshizora_loose_graphics'):
                shutil.copytree(plugin_path(ROOT / 'plugins', name), plugins / name, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
            manager = PluginManager(plugins, config_getter=lambda: {}, data_root=root / 'data')
            try:
                self.assertFalse(manager.discovery_errors)
                provider = manager.load('vn_fvp_plain')
                bundle = manager.load('profile_hoshizora_loose_graphics')
                self.assertEqual(set(provider.archive_codecs), {'vn_fvp_plain:loose', 'vn_fvp_plain:bin'})
                self.assertIn('vn_fvp_plain:hzc', provider.image_codecs)
                profile = next(iter(bundle.game_profiles.values()))
                assets = GameAssetRegistry()
                for codec in provider.archive_codecs.values(): assets.register_archive_codec(codec)
                for codec in provider.image_codecs.values(): assets.register_image_codec(codec)
                self.assertEqual(profile_capabilities(profile, assets, FormatRegistry()), {'read': True, 'write': True, 'reason': None})
            finally:
                self.assertEqual(manager.shutdown(), [])

    def test_current_native_message_profile_resolves_every_provider(self):
        folder = plugin_path(ROOT / 'plugins', 'profile_hoshizora_localization')
        manifest = json.loads((folder / 'plugin.json').read_text(encoding='utf-8'))
        validate_manifest(manifest)
        profile, = read_profile_bundle(folder, manifest)
        self.assertEqual((manifest['version'], profile.version), ('1.2.0', '1.2.0'))
        self.assertEqual(len(profile.sources), 1675)
        self.assertEqual(profile.sources[0].rules[0].codec.codec_id, 'vn_fvp_plain:hcb-native-message')
        cursors = {source.name: source for source in profile.sources if source.name.endswith('.ani')}
        self.assertEqual(set(cursors), {'cursor1.ani', 'cursor2.ani'})
        for name, source in cursors.items():
            rule, = source.rules
            self.assertEqual((rule.pattern, rule.kind, rule.codec.codec_id),
                             (name, 'image', 'vn_fvp_plain:ani-cur32-indexed'))
        with tempfile.TemporaryDirectory(prefix='owned-fvp-native-profile-') as temp:
            root = Path(temp); plugins = root / 'plugins'; plugins.mkdir()
            for name in ('vn_fvp_plain', 'profile_hoshizora_localization'):
                shutil.copytree(plugin_path(ROOT / 'plugins', name), plugins / name, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
            manager = PluginManager(plugins, config_getter=lambda: {}, data_root=root / 'data')
            try:
                self.assertFalse(manager.discovery_errors)
                provider = manager.load('vn_fvp_plain'); data = manager.load('profile_hoshizora_localization')
                self.assertEqual(set(provider.formats), {'vn_fvp_plain:hcb-paired', 'vn_fvp_plain:hcb-native-message'})
                self.assertEqual(set(provider.image_codecs), {'vn_fvp_plain:hzc', 'vn_fvp_plain:ani-cur32-indexed'})
                assets = GameAssetRegistry(); formats = FormatRegistry()
                for codec in provider.archive_codecs.values(): assets.register_archive_codec(codec)
                for codec in provider.image_codecs.values(): assets.register_image_codec(codec)
                for codec in provider.formats.values(): formats.register(codec)
                current, = data.game_profiles.values()
                self.assertEqual(profile_capabilities(current, assets, formats), {'read': True, 'write': True, 'reason': None})
            finally:
                self.assertEqual(manager.shutdown(), [])


if __name__ == '__main__':
    unittest.main()
