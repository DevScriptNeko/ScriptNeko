"""Asset-free recipe validation and resolution through the actual plugin host."""
from collections import Counter
from fnmatch import fnmatchcase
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
FOLDER = plugin_path(ROOT / 'plugins', 'profile_raging_loop_graphics')


class RagingLoopGraphicsProfileTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((FOLDER / 'plugin.json').read_text(encoding='utf-8'))
        self.raw = (FOLDER / 'profiles.json').read_bytes()
        self.bundle = json.loads(self.raw)
        self.profile = profile_from_dict(self.bundle['profiles'][0])

    def test_bounded_canonical_data_only_package(self):
        validate_manifest(self.manifest)
        self.assertEqual(self.manifest['capabilities'], ['game_profiles'])
        self.assertEqual(self.manifest['min_sdk'], '2.20.0')
        self.assertNotIn('entrypoint', self.manifest)
        self.assertFalse(list(FOLDER.glob('*.py')))
        self.assertEqual(self.bundle['schema_version'], 1)
        self.assertEqual(len(self.bundle['profiles']), 1)
        self.assertLessEqual(len(self.raw), 16 * 1024**2)
        self.assertEqual(len(self.profile.sources), 1650)
        self.assertLessEqual(len(self.profile.sources), 4096)
        self.assertEqual(profile_to_dict(self.profile), self.bundle['profiles'][0])
        self.assertEqual(self.profile.vndb_id, 'v21289')
        self.assertEqual(self.manifest['game_profiles'], [self.profile.profile_id])

    def test_exact_loose_names_fingerprints_and_explicit_raster_types(self):
        formats = Counter()
        for source in self.profile.sources:
            self.assertTrue(source.name.startswith('ragingloop_Data/StreamingAssets/'))
            self.assertRegex(source.sha256, r'^[0-9a-f]{64}$')
            self.assertFalse(any(char in source.name for char in '*?['))
            self.assertEqual((source.archive.codec_id, source.archive.version), ('vn_unity_container:loose', '1.0.0'))
            self.assertEqual(dict(source.archive.config), {'member_name': source.name})
            self.assertEqual(len(source.rules), 1)
            rule = source.rules[0]
            self.assertEqual((rule.pattern, rule.kind), (source.name, 'image'))
            self.assertTrue(fnmatchcase(source.name, rule.pattern))
            self.assertEqual((rule.codec.codec_id, rule.codec.version), ('vn_unity_container:raster', '1.0.0'))
            selected = 'png' if source.name.endswith('.png') else 'jpeg'
            self.assertTrue(source.name.endswith(('.png', '.jpg')))
            self.assertEqual(dict(rule.codec.config), {'format': selected})
            formats[selected] += 1
        self.assertEqual(formats, {'png': 1378, 'jpeg': 272})

    def test_catalog_and_host_registration_resolve_only_data_profile(self):
        header = read_profile_catalog({'path': FOLDER, 'manifest': self.manifest})[self.profile.profile_id]
        self.assertEqual(header['name'], self.profile.name)
        self.assertEqual(header['platform'], 'windows')
        self.assertEqual(header['distribution'], 'unknown')
        self.assertEqual(header['vndb_id'], self.profile.vndb_id)
        with tempfile.TemporaryDirectory() as temporary:
            manager = PluginManager(ROOT / 'plugins', data_root=Path(temporary))
            self.addCleanup(manager.shutdown)
            engine = manager.load('vn_unity_container')
            context = manager.load('profile_raging_loop_graphics')
            registered = context.game_profiles[self.profile.profile_id]
            self.assertEqual(profile_to_dict(registered), profile_to_dict(self.profile))
            for source in self.profile.sources:
                archive = engine.archive_codecs[source.archive.codec_id]
                self.assertEqual(archive.version, source.archive.version)
                archive.validate_config(source.archive.config)
                image = engine.image_codecs[source.rules[0].codec.codec_id]
                self.assertEqual(image.version, source.rules[0].codec.version)
                image.validate_config(source.rules[0].codec.config)
            self.assertFalse(context.formats)
            self.assertFalse(context.archive_codecs)
            self.assertFalse(context.image_codecs)


if __name__ == '__main__':
    unittest.main()
