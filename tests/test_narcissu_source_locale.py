"""The Narcissu profile labels its selected dialogue as English."""
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

from tests.profile_paths import plugin_path
from scriptneko.game_assets.locale_admission import validate_source_locale
from scriptneko.game_assets.workspace import inspect_sources
from scriptneko.sdk import GameAssetError, NativePackageContext, profile_from_dict


class NarcissuLocaleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = plugin_path(Path(__file__).resolve().parents[1] / 'plugins', 'profile_narcissu_1_2')
        cls.manifest = json.loads((root / 'plugin.json').read_text(encoding='utf8'))
        cls.catalog = json.loads((root / 'profile-catalog.json').read_text(encoding='utf8'))['profiles'][0]
        cls.profile = profile_from_dict(json.loads((root / 'profiles.json').read_text(encoding='utf8'))['profiles'][0])

    def test_wrong_dialogue_locale_rejected_before_any_io(self):
        probe, registry = Mock(), Mock()
        with self.assertRaises(GameAssetError) as caught:
            inspect_sources({'0.utf': probe}, self.profile, registry,
                context=NativePackageContext('ja', 'pl'), selected_sources=['0.utf'], import_kinds=['dialogue'])
        self.assertEqual(caught.exception.code, 'source_locale')
        self.assertFalse(probe.method_calls)
        self.assertFalse(registry.method_calls)

    def test_english_dialogue_and_image_only_are_admitted(self):
        self.assertTrue(validate_source_locale(self.profile, NativePackageContext('en', 'pl'),
            selected_sources=['0.utf'], import_kinds=['dialogue']))
        self.assertTrue(validate_source_locale(self.profile, NativePackageContext('ja', 'pl'),
            selected_sources=['arc.nsa'], import_kinds=['image']))

    def test_catalog_and_sdk_match_profile(self):
        self.assertEqual(self.profile.version, '1.2.0')
        self.assertEqual(self.profile.source_locales, ('en',))
        self.assertEqual(self.catalog['version'], self.profile.version)
        self.assertEqual(self.catalog['name'], self.profile.name)
        self.assertEqual(self.manifest['min_sdk'], '2.25.1')
        cursor = next(source for source in self.profile.sources if source.name == 'cursor0.bmp')
        self.assertEqual(cursor.sha256, 'c63b473924800933a40c3c1aa7d4a7e056bb34764b1821cb5d0ac04404bcc4c3')
        self.assertEqual(cursor.rules[0].kind, 'image')


if __name__ == '__main__':
    unittest.main()
