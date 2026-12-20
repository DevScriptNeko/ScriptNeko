"""The CLANNAD graphics recipe is bounded data with explicit subset codecs."""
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
FOLDER = plugin_path(ROOT / 'plugins', 'profile_clannad_graphics')


class ClannadGraphicsProfileTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((FOLDER / 'plugin.json').read_text(encoding='utf-8'))
        self.bundle_raw = (FOLDER / 'profiles.json').read_bytes()
        self.value = json.loads(self.bundle_raw)

    def test_data_only_package_and_budgets(self):
        validate_manifest(self.manifest)
        self.assertEqual(self.manifest['capabilities'], ['game_profiles'])
        self.assertEqual(self.manifest['min_sdk'], '2.20.0')
        self.assertNotIn('entrypoint', self.manifest)
        self.assertFalse(list(FOLDER.glob('*.py')))
        self.assertEqual(self.value['schema_version'], 1)
        self.assertEqual(len(self.value['profiles']), 2)
        self.assertLessEqual(len(self.bundle_raw), 16 * 1024**2)
        profiles = [profile_from_dict(p) for p in self.value['profiles']]
        self.assertEqual(self.manifest['game_profiles'], [p.profile_id for p in profiles])
        for profile, raw, expected in zip(profiles, self.value['profiles'], (3248, 3573), strict=True):
            self.assertEqual(profile_to_dict(profile), raw)
            self.assertEqual(len(profile.sources), expected)
            self.assertLessEqual(len(profile.sources), 4096)
            self.assertEqual(profile.vndb_id, 'v4')
        previous, current = ({s.name: s.sha256 for s in p.sources} for p in profiles)
        self.assertTrue(previous.items() < current.items())
        self.assertEqual(sum(s.rules[0].codec.codec_id == 'vn_reallive:g00-extended'
                             for s in profiles[1].sources), 325)

    def test_each_source_is_exactly_one_verified_g00_variant(self):
        profile = profile_from_dict(self.value['profiles'][0])
        variants = set()
        for source in profile.sources:
            self.assertTrue(source.name.startswith('g00/'))
            self.assertEqual(source.name.count('/'), 1)
            self.assertTrue(source.name.casefold().endswith('.g00'))
            self.assertRegex(source.sha256, r'^[0-9a-f]{64}$')
            self.assertEqual((source.archive.codec_id, source.archive.version), ('vn_reallive:single-file', '1.0.0'))
            member = source.name.split('/')[-1]
            self.assertEqual(dict(source.archive.config), {'member_name': member})
            self.assertEqual(len(source.rules), 1)
            rule = source.rules[0]
            self.assertEqual((rule.pattern, rule.kind), (member, 'image'))
            self.assertEqual((rule.codec.codec_id, rule.codec.version), ('vn_reallive:g00', '1.0.1'))
            self.assertEqual(set(rule.codec.config), {'variant'})
            variants.add(rule.codec.config['variant'])
        self.assertEqual(variants, {'g00-type0-v1', 'g00-type2-single-region-v1'})

    def test_catalog_is_descriptive_and_codec_references_resolve(self):
        record = {'path': FOLDER, 'manifest': self.manifest}
        catalog = read_profile_catalog(record)
        profile = profile_from_dict(self.value['profiles'][0])
        header = catalog[profile.profile_id]
        self.assertEqual(header['name'], profile.name)
        self.assertEqual(header['platform'], 'windows')
        self.assertEqual(header['distribution'], 'unknown')
        with tempfile.TemporaryDirectory() as temporary:
            manager = PluginManager(ROOT / 'plugins', data_root=Path(temporary))
            self.addCleanup(manager.shutdown)
            engine = manager.load('vn_reallive')
            context = manager.load('profile_clannad_graphics')
            registered = context.game_profiles[profile.profile_id]
            self.assertEqual(profile_to_dict(registered), profile_to_dict(profile))
            self.assertIn('vn_reallive:single-file', engine.archive_codecs)
            self.assertIn('vn_reallive:g00', engine.image_codecs)
            self.assertFalse(context.formats)
            self.assertFalse(context.archive_codecs)
            self.assertFalse(context.image_codecs)


if __name__ == '__main__':
    unittest.main()
