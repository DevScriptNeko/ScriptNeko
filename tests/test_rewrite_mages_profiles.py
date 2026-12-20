"""Inert PNG recipes must resolve against the actual registered public SDK."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.sdk import profile_from_dict, profile_to_dict

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = {'profile_steins_gate0_graphics': (3, 'v17102', 'png-build-12814074'), 'profile_ever17_graphics': (6, None, 'png-build-18121027')}


class MagesGraphicsProfilesTests(unittest.TestCase):
    def test_inert_exact_source_packages_and_consistent_catalogs(self):
        for identity, (count, vndb_id, suffix) in PACKAGES.items():
            with self.subTest(package=identity):
                folder = plugin_path(ROOT / 'plugins', identity)
                manifest = json.loads((folder / 'plugin.json').read_text(encoding='utf-8'))
                validate_manifest(manifest)
                self.assertEqual(manifest['capabilities'], ['game_profiles'])
                self.assertFalse(manifest['enabled_by_default'])
                self.assertNotIn('entrypoint', manifest)
                self.assertFalse(list(folder.glob('*.py')))
                bundle = json.loads((folder / 'profiles.json').read_text(encoding='utf-8'))
                self.assertEqual(bundle['schema_version'], 1)
                entries = {row['profile_id']: row for row in bundle['profiles']}
                self.assertEqual(len(entries), len(bundle['profiles']))
                self.assertCountEqual(entries, manifest['game_profiles'])
                catalog = read_profile_catalog({'path': folder, 'manifest': manifest})
                self.assertEqual(set(catalog), set(entries))
                for row in entries.values():
                    self.assertEqual(profile_to_dict(profile_from_dict(row)), row)
                profile = profile_from_dict(entries[identity + ':' + suffix])
                self.assertEqual(len(profile.sources), count)
                self.assertEqual(profile.vndb_id, vndb_id)
                header = catalog[profile.profile_id]
                self.assertEqual((header['platform'], header['distribution']), ('windows', 'unknown'))
                self.assertEqual(header.get('vndb_id'), vndb_id)
                for source in profile.sources:
                    self.assertRegex(source.sha256, r'^[0-9a-f]{64}$')
                    self.assertTrue(source.name.endswith('.mpk'))
                    self.assertFalse(any(c in source.name for c in '*?['))
                    self.assertEqual((source.archive.codec_id, source.archive.version), ('vn_mages_container:mpk', '1.0.0'))
                    self.assertEqual(dict(source.archive.config), {'variant': 'mpk-2.0-raw-aligned2048-v1'})
                    self.assertEqual(len(source.rules), 1)
                    rule = source.rules[0]
                    self.assertEqual((rule.pattern, rule.kind), ('*.png', 'image'))
                    self.assertEqual((rule.codec.codec_id, rule.codec.version), ('vn_mages_container:png', '1.0.0'))
                    self.assertEqual(dict(rule.codec.config), {'format': 'png'})

    def test_actual_host_resolves_both_profiles_without_network(self):
        with tempfile.TemporaryDirectory() as temporary, \
                patch('requests.sessions.Session.request', side_effect=AssertionError('No network')):
            manager = PluginManager(ROOT / 'plugins', data_root=Path(temporary))
            self.addCleanup(manager.shutdown)
            engine = manager.load('vn_mages_container')
            ever = manager.load('resource_ever17_local')
            for identity in PACKAGES:
                self.assertFalse(manager.enabled(identity))
                context = manager.load(identity)
                self.assertFalse(context.formats or context.archive_codecs or context.image_codecs)
                for profile in context.game_profiles.values():
                    for source in profile.sources:
                        archive = engine.archive_codecs[source.archive.codec_id]
                        self.assertEqual(archive.version, source.archive.version)
                        archive.validate_config(source.archive.config)
                        for rule in source.rules:
                            provider = ever if rule.codec.codec_id.startswith('resource_ever17_local:') else engine
                            registry = provider.formats if rule.kind == 'dialogue' else provider.image_codecs
                            adapter = registry[rule.codec.codec_id]
                            self.assertEqual(adapter.version, rule.codec.version)
                            adapter.validate_config(rule.codec.config)


if __name__ == '__main__':
    unittest.main()
