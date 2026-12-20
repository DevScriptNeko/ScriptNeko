"""Japanese base admission for the disabled Fatal Twelve profile."""
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock
from tests.profile_paths import plugin_path
from scriptneko.game_assets.contracts import GameAssetError, profile_from_dict
from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.workspace import inspect_sources, validate_profile_context

class FatalTwelveSourceLocale(TestCase):
    def test_base_dialogues_require_japanese_before_source_reads(self):
        folder = plugin_path(Path(__file__).resolve().parents[1] / 'plugins', 'profile_fatal_twelve_graphics')
        manifest = json.loads((folder / 'plugin.json').read_text(encoding='utf8'))
        profile = profile_from_dict(json.loads((folder / 'profiles.json').read_text(encoding='utf8'))['profiles'][0])
        self.assertFalse(manifest['enabled_by_default'])
        self.assertEqual((manifest['version'], manifest['min_sdk']), ('1.5.0', '2.25.1'))
        self.assertEqual(profile.source_locales, ('ja',))
        stream, registry = Mock(), Mock()
        with self.assertRaises(GameAssetError) as error:
            inspect_sources({'game/scenario.rpa': stream}, profile, registry,
                context=NativePackageContext('en', 'pl'), selected_sources=['game/scenario.rpa'], import_kinds=['dialogue'])
        self.assertEqual(error.exception.code, 'source_locale')
        self.assertEqual(stream.method_calls, [])
        self.assertEqual(registry.method_calls, [])
        validate_profile_context(profile, registry, NativePackageContext('ja', 'pl'),
                                 selected_sources=['game/scenario.rpa'], import_kinds=['dialogue'])
        validate_profile_context(profile, registry, NativePackageContext('en', 'pl'),
                                 selected_sources=['game/scenario.rpa'], import_kinds=['image'])

    def test_optional_chinese_profiles_require_the_matching_source_locale(self):
        plugins = Path(__file__).resolve().parents[1] / 'plugins'
        for branch, expected, other in (('simpch', 'zh-Hans', 'zh-Hant'), ('chinese', 'zh-Hant', 'zh-Hans')):
            with self.subTest(branch=branch):
                folder = plugin_path(plugins, f'profile_fatal_twelve_{branch}')
                manifest = json.loads((folder / 'plugin.json').read_bytes())
                profile = profile_from_dict(json.loads((folder / 'profiles.json').read_bytes())['profiles'][0])
                self.assertFalse(manifest['enabled_by_default'])
                self.assertEqual(profile.source_locales, (expected,))
                sources = {name: Mock() for name in ('game/system.rpa', 'game/tl.rpa')}
                registry = Mock()
                with self.assertRaises(GameAssetError) as error:
                    inspect_sources(sources, profile, registry,
                                    context=NativePackageContext(other, 'pl'),
                                    selected_sources=list(sources), import_kinds=['dialogue'])
                self.assertEqual(error.exception.code, 'source_locale')
                self.assertTrue(all(not stream.method_calls for stream in sources.values()))
                self.assertEqual(registry.method_calls, [])
