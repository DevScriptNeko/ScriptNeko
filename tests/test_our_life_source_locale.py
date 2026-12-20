"""English-only dialogue admission in the installed Our Life profile."""
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock

from tests.profile_paths import plugin_path
from scriptneko.game_assets.contracts import GameAssetError, profile_from_dict
from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.workspace import inspect_sources, validate_profile_context


class OurLifeSourceLocale(TestCase):
    def test_dialogues_require_english_before_source_reads(self):
        folder = plugin_path(Path(__file__).resolve().parents[1] / 'plugins', 'profile_our_life_graphics')
        manifest = json.loads((folder / 'plugin.json').read_text(encoding='utf8'))
        profiles = json.loads((folder / 'profiles.json').read_text(encoding='utf8'))['profiles']
        self.assertFalse(manifest['enabled_by_default'])
        self.assertEqual(manifest['game_profiles'], [item['profile_id'] for item in profiles])
        original = next(item for item in profiles
                        if item['profile_id'] == 'profile_our_life_graphics:steam-windows-default-ui-v2')
        self.assertEqual((original['version'], manifest['min_sdk']), ('1.4.0', '2.25.1'))
        self.assertEqual(manifest['version'], max((item['version'] for item in profiles),
                                                 key=lambda v: tuple(map(int, v.split('.')))))
        for item in profiles:
            with self.subTest(profile=item['profile_id']):
                self.check_archive_locale(profile_from_dict(item))

    def check_archive_locale(self, profile):
        self.assertEqual(profile.source_locales, ('en',))
        source, registry = Mock(), Mock()
        with self.assertRaises(GameAssetError) as error:
            inspect_sources({'game/archive.rpa': source}, profile, registry,
                context=NativePackageContext('ja', 'pl'), selected_sources=['game/archive.rpa'], import_kinds=['dialogue'])
        self.assertEqual(error.exception.code, 'source_locale')
        self.assertEqual(source.method_calls, [])
        self.assertEqual(registry.method_calls, [])
        validate_profile_context(profile, registry, NativePackageContext('en', 'pl'),
                                 selected_sources=['game/archive.rpa'], import_kinds=['dialogue'])
        validate_profile_context(profile, registry, NativePackageContext('ja', 'pl'),
                                 selected_sources=['game/archive.rpa'], import_kinds=['image'])
