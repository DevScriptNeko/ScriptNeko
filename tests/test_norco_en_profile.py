"""Checks for a registered, locale-gated NORCO subset profile."""
from io import BytesIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path
from plugin_manifest import validate_manifest
from plugins.vn_unity_container.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import inspect_sources, profile_capabilities
from scriptneko.sdk import GameAssetError, NativePackageContext, PluginContext, profile_to_dict

ROOT = Path(__file__).resolve().parents[1]
FOLDER = plugin_path(ROOT / 'plugins', 'profile_norco_en_locale')


class NorcoEnglishProfileTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((FOLDER / 'plugin.json').read_text(encoding='utf8'))
        self.profile = read_profile_bundle(FOLDER, self.manifest)[0]
        plugin = PluginContext('vn_unity_container')
        setup(plugin)
        self.assets, self.formats = GameAssetRegistry(), FormatRegistry()
        for codec in plugin.archive_codecs.values(): self.assets.register_archive_codec(codec)
        for codec in plugin.package_codecs.values(): self.assets.register_package_codec(codec)
        for codec in plugin.image_codecs.values(): self.assets.register_image_codec(codec)
        for codec in plugin.formats.values(): self.formats.register(codec)

    def test_manifest_and_profile_scope(self):
        validate_manifest(self.manifest)
        schema = json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_text(encoding='utf8'))
        Draft202012Validator(schema).validate(profile_to_dict(self.profile))
        self.assertFalse(self.manifest['enabled_by_default'])
        self.assertEqual(self.manifest['capabilities'], ['game_profiles'])
        self.assertEqual({p.name for p in FOLDER.iterdir()},
                         {'plugin.json', 'profiles.json', 'profile-catalog.json', 'README.md', 'LICENSE'})
        self.assertEqual((FOLDER / 'LICENSE').read_bytes(), (ROOT / 'LICENSE').read_bytes())
        self.assertEqual(self.profile.source_locales, ('en', 'en-US'))
        self.assertEqual(len(self.profile.sources), 132)
        self.assertEqual(sum(len(s.archive.config['text_members']) for s in self.profile.sources), 275)
        self.assertTrue(all(s.archive.codec_id in ('vn_unity_container:norco-native',
                                                  'vn_unity_container:norco-standalone')
                            for s in self.profile.sources))
        self.assertEqual(sum(any(r.kind == 'dialogue' for r in source.rules)
                             for source in self.profile.sources), 109)
        for source in self.profile.sources:
            if hasattr(source, 'files'):
                self.assertIn(source.name, {f.name for f in source.files})
                self.assertTrue(all(f.sha256 and len(f.sha256) == 64 for f in source.files))
            else:
                self.assertEqual(len(source.sha256), 64)
            text_rules = [rule for rule in source.rules if rule.kind == 'dialogue']
            self.assertEqual(bool(text_rules), bool(source.archive.config['text_members']))
            if text_rules:
                self.assertEqual([(r.pattern, r.codec.codec_id) for r in text_rules],
                                 [('dialogue/en-US.yarnbundle', 'vn_unity_container:norco-yarn')])
        self.assertEqual(profile_capabilities(self.profile, self.assets, self.formats),
                         {'read': True, 'write': True, 'reason': None})
        catalog = read_profile_catalog({'path': FOLDER, 'manifest': self.manifest})[self.profile.profile_id]
        self.assertEqual({key: catalog[key] for key in HEADER_FIELDS},
                         {key: getattr(self.profile, key) for key in HEADER_FIELDS})
        self.assertEqual((catalog['platform'], catalog['distribution']), ('windows', 'steam'))

    def test_wrong_locale_rejected_before_container_parsing(self):
        source = next(s for s in self.profile.sources if hasattr(s, 'files') and s.archive.config['text_members'])
        provider = self.assets.get_package_codec(source.archive.codec_id, source.archive.version)
        with patch.object(provider, 'inspect', side_effect=AssertionError('foreign locale reached parser')):
            with self.assertRaises(GameAssetError) as error:
                inspect_sources({f.name: BytesIO(b'owned wrong build') for f in source.files},
                                self.profile, self.assets, context=NativePackageContext('fr', 'pl'),
                                selected_sources=[f.name for f in source.files], import_kinds=['dialogue'])
        self.assertEqual(error.exception.code, 'source_locale')

    def test_foreign_build_rejected_before_container_parsing(self):
        source = next(s for s in self.profile.sources if hasattr(s, 'files') and s.archive.config['text_members'])
        provider = self.assets.get_package_codec(source.archive.codec_id, source.archive.version)
        with patch.object(provider, 'inspect', side_effect=AssertionError('foreign bytes reached parser')):
            with self.assertRaises(GameAssetError) as error:
                inspect_sources({f.name: BytesIO(b'owned wrong build') for f in source.files},
                                self.profile, self.assets, context=NativePackageContext('en', 'pl'),
                                selected_sources=[f.name for f in source.files], import_kinds=['dialogue'])
        self.assertEqual(error.exception.code, 'source_fingerprint')


if __name__ == '__main__': unittest.main()
