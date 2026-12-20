"""Recipe tests inspect only bounded metadata, never installed scripts."""
from pathlib import Path
import json
import shutil
from unittest import TestCase
import tempfile
from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.sdk import profile_from_dict, profile_to_dict

PLUGINS = Path(__file__).resolve().parents[1] / 'plugins'
FOLDER = plugin_path(PLUGINS, 'profile_va11_en')


class Va11ProfileTests(TestCase):
    def test_inert_recipe_has_exact_sources_and_no_game_payload_or_code(self):
        manifest = json.loads((FOLDER / 'plugin.json').read_text(encoding='utf-8'))
        validate_manifest(manifest)
        self.assertEqual(manifest['capabilities'], ['game_profiles'])
        self.assertEqual(manifest['min_sdk'], '2.20.0')
        self.assertFalse(manifest['enabled_by_default'])
        self.assertFalse(list(FOLDER.glob('*.py')))
        self.assertNotIn('entrypoint', manifest)
        value = json.loads((FOLDER / 'profiles.json').read_text(encoding='utf-8'))
        profile = profile_from_dict(value['profiles'][0])
        self.assertEqual(profile_to_dict(profile), value['profiles'][0])
        self.assertEqual(profile.vndb_id, 'v18872')
        self.assertEqual(len(profile.sources), 24)
        for source in profile.sources:
            self.assertRegex(source.name, r'^scripts/eng/[A-Za-z0-9_]+\.txt$')
            self.assertRegex(source.sha256, r'^[0-9a-f]{64}$')
            basename = source.name.rsplit('/', 1)[1]
            self.assertEqual((source.archive.codec_id, source.archive.version), ('vn_gamemaker:loose', '1.0.0'))
            self.assertEqual(dict(source.archive.config), {'member_name': basename})
            self.assertEqual(len(source.rules), 1)
            rule = source.rules[0]
            self.assertEqual((rule.kind, rule.pattern), ('dialogue', basename))
            self.assertEqual((rule.codec.codec_id, rule.codec.version), ('vn_gamemaker:va11-txt', '1.0.0'))
            self.assertEqual(dict(rule.codec.config), {'variant': 'va11-bracket-utf8-v1'})
        catalog = read_profile_catalog({'path': FOLDER, 'manifest': manifest})
        row = catalog[profile.profile_id]
        self.assertEqual((row['platform'], row['distribution'], row['vndb_id']), ('windows', 'unknown', 'v18872'))

    def test_actual_host_resolves_inert_profile_transport_and_format(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundled = Path(temporary) / 'bundled'
            for source in (plugin_path(PLUGINS, 'vn_gamemaker'), FOLDER):
                shutil.copytree(source, bundled / source.relative_to(PLUGINS),
                                ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
            manager = PluginManager(bundled, data_root=Path(temporary) / 'data/plugin_data')
            self.assertEqual(manager.discovery_errors, [])
            self.addCleanup(manager.shutdown)
            engine = manager.load('vn_gamemaker')
            inert = manager.load('profile_va11_en')
            self.assertFalse(inert.formats)
            self.assertFalse(inert.archive_codecs)
            self.assertEqual(set(engine.formats), {'vn_gamemaker:va11-txt'})
            self.assertEqual(set(engine.archive_codecs), {'vn_gamemaker:loose', 'vn_gamemaker:va11-native-png-pages'})
            self.assertEqual(set(engine.image_codecs), {'vn_gamemaker:va11-native-png'})
            self.assertEqual(set(inert.game_profiles), {
                'profile_va11_en:loose-build-2446240',
                'profile_va11_en:windows-steam-447530-en-atlases-and-update-scripts',
            })
            for profile in inert.game_profiles.values():
                for source in profile.sources:
                    archive = engine.archive_codecs[source.archive.codec_id]
                    self.assertEqual(archive.version, source.archive.version)
                    archive.validate_config(source.archive.config)
                    for rule in source.rules:
                        codecs = engine.image_codecs if rule.kind == 'image' else engine.formats
                        codec = codecs[rule.codec.codec_id]
                        self.assertEqual(codec.version, rule.codec.version)
                        codec.validate_config(rule.codec.config)
