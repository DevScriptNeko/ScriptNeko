"""The DR1 recipe is direct WAD→fixed-byte LIN, not a nested/full-game claim."""
import json
from pathlib import Path
import tempfile
import unittest

from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.sdk import profile_from_dict, profile_to_dict

ROOT = Path(__file__).resolve().parents[1]
FOLDER = plugin_path(ROOT / 'plugins', 'profile_danganronpa1_scripts')


class Dr1FixedScriptsProfileTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((FOLDER / 'plugin.json').read_text(encoding='utf-8'))
        self.raw = (FOLDER / 'profiles.json').read_bytes()
        self.bundle = json.loads(self.raw)
        self.profile = profile_from_dict(self.bundle['profiles'][0])

    def test_data_only_canonical_fingerprinted_single_source(self):
        validate_manifest(self.manifest)
        self.assertEqual(self.manifest['capabilities'], ['game_profiles'])
        self.assertEqual(self.manifest['min_sdk'], '2.20.0')
        self.assertNotIn('entrypoint', self.manifest)
        self.assertFalse(list(FOLDER.glob('*.py')))
        self.assertEqual(self.bundle['schema_version'], 1)
        self.assertEqual(len(self.bundle['profiles']), 1)
        self.assertLessEqual(len(self.raw), 16 * 1024**2)
        self.assertEqual(profile_to_dict(self.profile), self.bundle['profiles'][0])
        self.assertIsNone(self.profile.vndb_id)
        self.assertEqual(self.manifest['game_profiles'], [self.profile.profile_id])
        self.assertEqual(len(self.profile.sources), 1)
        source = self.profile.sources[0]
        self.assertEqual(source.name, 'dr1_data_us.wad')
        self.assertEqual(source.sha256, '429780c114004bbc57a4eb4d7eb7cd94364aec56bc85ec231bf0acb869780e76')
        self.assertEqual((source.archive.codec_id, source.archive.version), ('vn_agar:wad', '1.0.0'))
        self.assertEqual(dict(source.archive.config), {'variant': 'agar-1.1-relative-v1', 'name_encoding': 'utf-8'})

    def test_only_direct_lin_terminal_fixed_text_is_selected(self):
        source = self.profile.sources[0]
        self.assertEqual(len(source.rules), 1)
        rule = source.rules[0]
        self.assertEqual((rule.pattern, rule.kind), ('Dr1/data/us/script/*.lin', 'dialogue'))
        self.assertEqual((rule.codec.codec_id, rule.codec.version), ('vn_agar:lin2-fixed-text', '1.1.0'))
        self.assertEqual(dict(rule.codec.config), {'variant': 'lin2-utf16-terminal-fixed-bytes-v1'})
        self.assertIn('unclassified', self.profile.description)
        self.assertIn('exact UTF16 byte length', self.profile.description)

    def test_catalog_and_actual_plugin_pins_resolve(self):
        header = read_profile_catalog({'path': FOLDER, 'manifest': self.manifest})[self.profile.profile_id]
        self.assertEqual(header['name'], self.profile.name)
        self.assertEqual(header['platform'], 'windows')
        self.assertEqual(header['distribution'], 'unknown')
        with tempfile.TemporaryDirectory() as temporary:
            manager = PluginManager(ROOT / 'plugins', data_root=Path(temporary))
            self.addCleanup(manager.shutdown)
            engine = manager.load('vn_agar')
            context = manager.load('profile_danganronpa1_scripts')
            self.assertEqual(profile_to_dict(context.game_profiles[self.profile.profile_id]), profile_to_dict(self.profile))
            source = self.profile.sources[0]
            archive = engine.archive_codecs[source.archive.codec_id]
            self.assertEqual(archive.version, source.archive.version)
            archive.validate_config(source.archive.config)
            rule = source.rules[0]
            adapter = engine.formats[rule.codec.codec_id]
            self.assertEqual(adapter.version, rule.codec.version)
            adapter.validate_config(rule.codec.config)
            self.assertFalse(context.formats)
            self.assertFalse(context.archive_codecs)
            self.assertFalse(context.image_codecs)


if __name__ == '__main__':
    unittest.main()
