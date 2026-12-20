"""Public CRX edition metadata resolves exact codec wire versions; no game data."""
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
PROFILES = {'profile_nightshade_graphics': (972, 'v17287'),
            'profile_dal_segno_graphics': (891, 'v17742')}


class CRXProfileTests(unittest.TestCase):
    def test_data_only_profiles_and_catalogs_match_exact_source_groups(self):
        all_names = set()
        for identity, (count, vndb) in PROFILES.items():
            with self.subTest(profile=identity):
                directory = plugin_path(ROOT / 'plugins', identity)
                self.assertEqual({p.name for p in directory.iterdir()},
                    {'LICENSE', 'plugin.json', 'profile-catalog.json', 'profiles.json', 'README.md'})
                manifest = json.loads((directory / 'plugin.json').read_bytes())
                validate_manifest(manifest)
                self.assertFalse(manifest['enabled_by_default'])
                self.assertEqual(manifest['capabilities'], ['game_profiles'])
                self.assertNotIn('entrypoint', manifest)
                definition = json.loads((directory / 'profiles.json').read_bytes())['profiles'][0]
                profile = profile_from_dict(definition)
                self.assertEqual(profile_to_dict(profile), definition)
                self.assertEqual(len(profile.sources), count)
                self.assertEqual(profile.vndb_id, vndb)
                catalog = read_profile_catalog({'path': directory, 'manifest': manifest})[profile.profile_id]
                self.assertEqual((catalog['platform'], catalog['distribution']), ('unknown', 'unknown'))
                self.assertEqual(catalog['vndb_id'], vndb)
                names = [source.name for source in profile.sources]
                self.assertEqual(len(set(names)), count)
                # Separate game roots may have identical relative filenames.
                all_names.update((identity, name) for name in names)
                for source in profile.sources:
                    self.assertRegex(source.sha256, r'^[0-9a-f]{64}$')
                    self.assertEqual(len(source.rules), 1)
                    self.assertEqual(source.rules[0].kind, 'image')
                    self.assertEqual(source.archive.version, '1.0.0')
                    self.assertEqual(source.rules[0].codec.version, '1.1.0')
        self.assertEqual(len(all_names), 1863)

    def test_installed_provider_resolves_wire_versions_without_network(self):
        with tempfile.TemporaryDirectory(prefix='owned-crx-profile-') as temporary, \
                patch('requests.sessions.Session.request', side_effect=AssertionError('No network in profile validation')):
            manager = PluginManager(ROOT / 'plugins', data_root=Path(temporary))
            self.addCleanup(manager.shutdown)
            provider = manager.load('vn_circus_crx')
            package = json.loads((ROOT / 'plugins/engines/vn_circus_crx/plugin.json').read_bytes())
            self.assertEqual(package['version'], '1.9.0')
            for identity in PROFILES:
                self.assertFalse(manager.enabled(identity))
                context = manager.load(identity)
                self.assertFalse(context.formats or context.archive_codecs or context.image_codecs)
                for profile in context.game_profiles.values():
                    for source in profile.sources:
                        archive = provider.archive_codecs[source.archive.codec_id]
                        self.assertEqual(archive.version, source.archive.version)
                        archive.validate_config(source.archive.config)
                        for rule in source.rules:
                            image = provider.image_codecs[rule.codec.codec_id]
                            self.assertEqual(image.version, rule.codec.version)
                            image.validate_config(rule.codec.config)


if __name__ == '__main__':
    unittest.main()
