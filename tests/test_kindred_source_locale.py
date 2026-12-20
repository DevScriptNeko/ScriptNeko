"""Kindred's English source is required before dialogue source I/O."""
import json
from pathlib import Path
import unittest
from unittest.mock import Mock
from tests.profile_paths import plugin_path
from scriptneko.game_assets.contracts import GameAssetError,profile_from_dict
from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.workspace import inspect_sources,validate_profile_context

class KindredSourceLocaleTests(unittest.TestCase):
    def test_english_dialogue_and_image_only_scope(self):
        folder=plugin_path(Path(__file__).resolve().parents[1] / 'plugins', 'profile_kindred_spirits_graphics')
        manifest=json.loads((folder/'plugin.json').read_text(encoding='utf8'))
        profiles = [profile_from_dict(row) for row in json.loads((folder/'profiles.json').read_bytes())['profiles']]
        self.assertEqual((manifest['version'], manifest['min_sdk'], manifest['enabled_by_default']),
                         ('1.7.0', '2.25.1', False))
        self.assertEqual(manifest['game_profiles'], [profile.profile_id for profile in profiles])
        self.assertEqual([profile.version for profile in profiles], ['1.3.0', '1.4.0', '1.5.0', '1.6.0', '1.7.0'])
        for profile in profiles:
            with self.subTest(profile=profile.profile_id):
                self.assertEqual(profile.source_locales, ('en',))
                sources = [s.name for s in profile.sources if any(r.kind == 'dialogue' for r in s.rules)]
                self.assertEqual(sources, ['game/scenario.rpa'])
                stream, registry = Mock(), Mock()
                with self.assertRaises(GameAssetError) as error:
                    inspect_sources({sources[0]: stream}, profile, registry, context=NativePackageContext('ja', 'pl'),
                                    selected_sources=sources, import_kinds=['dialogue'])
                self.assertEqual(error.exception.code, 'source_locale')
                self.assertEqual(stream.method_calls, [])
                self.assertEqual(registry.method_calls, [])
                validate_profile_context(profile, registry, NativePackageContext('en', 'pl'),
                                         selected_sources=sources, import_kinds=['dialogue'])
                for source in ('game/scenario.rpa', 'game/icon.png', 'game/images.rpa'):
                    validate_profile_context(profile, registry, NativePackageContext('ja', 'pl'),
                                             selected_sources=[source], import_kinds=['image'])
