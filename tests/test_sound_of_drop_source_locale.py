"""Sound of Drop English branch rejects an incorrect source before I/O."""
import json
from pathlib import Path
import unittest
from unittest.mock import Mock
from tests.profile_paths import plugin_path
from scriptneko.game_assets.contracts import GameAssetError,profile_from_dict
from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.workspace import inspect_sources,validate_profile_context

class SoundOfDropLocaleTests(unittest.TestCase):
    def test_english_dialogue_source_and_images_only(self):
        folder=plugin_path(Path(__file__).resolve().parents[1] / 'plugins', 'profile_sound_of_drop_localization')
        manifest=json.loads((folder/'plugin.json').read_text(encoding='utf8'))
        entries = json.loads((folder/'profiles.json').read_text(encoding='utf8'))['profiles']
        self.assertEqual((manifest['version'], manifest['min_sdk'], manifest['enabled_by_default']),
                         ('1.3.0', '2.25.1', False))
        self.assertEqual([entry['version'] for entry in entries], ['1.2.0', '1.3.0'])
        self.assertEqual(manifest['game_profiles'], [entry['profile_id'] for entry in entries])
        for entry in entries:
            with self.subTest(version=entry['version']):
                profile = profile_from_dict(entry)
                self.assertEqual(profile.source_locales, ('en',))
                source = next(source.name for source in profile.sources
                              if any(rule.kind == 'dialogue' for rule in source.rules))
                stream, registry = Mock(), Mock()
                with self.assertRaises(GameAssetError) as error:
                    inspect_sources({source: stream}, profile, registry, context=NativePackageContext('ja', 'pl'),
                                    selected_sources=[source], import_kinds=['dialogue'])
                self.assertEqual(error.exception.code, 'source_locale')
                self.assertEqual(stream.method_calls, [])
                self.assertEqual(registry.method_calls, [])
                validate_profile_context(profile, registry, NativePackageContext('en', 'pl'),
                                         selected_sources=[source], import_kinds=['dialogue'])
                validate_profile_context(profile, registry, NativePackageContext('ja', 'pl'),
                                         selected_sources=[source], import_kinds=['image'])
