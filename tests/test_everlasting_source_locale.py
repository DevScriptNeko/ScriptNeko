"""The actual Everlasting profile must not admit Russian text as English."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock
import json
from tests.profile_paths import plugin_path
from scriptneko.game_assets.contracts import GameAssetError,profile_from_dict
from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.workspace import inspect_sources,validate_profile_context

class EverlastingSourceLocale(TestCase):
 def test_profile_requires_russian_before_reading_dialogue(self):
  folder=plugin_path(Path(__file__).resolve().parents[1] / 'plugins', 'profile_everlasting_summer_graphics')
  manifest=json.loads((folder/'plugin.json').read_text(encoding='utf8'));profile=profile_from_dict(json.loads((folder/'profiles.json').read_text(encoding='utf8'))['profiles'][0])
  self.assertFalse(manifest['enabled_by_default']);self.assertEqual(manifest['min_sdk'],'2.25.1');self.assertEqual(profile.source_locales,('ru',));self.assertEqual(profile.version,'1.2.0')
  name='game/scenario/day1.rpyc';registry=Mock();source=Mock()
  with self.assertRaises(GameAssetError) as caught:
   inspect_sources({name:source},profile,registry,context=NativePackageContext('en','pl'),selected_sources=[name],import_kinds=['dialogue'])
  self.assertEqual(caught.exception.code,'source_locale');self.assertEqual(source.method_calls,[]);self.assertEqual(registry.method_calls,[])
  validate_profile_context(profile,registry,NativePackageContext('ru','pl'),selected_sources=[name],import_kinds=['dialogue'])
  validate_profile_context(profile,registry,NativePackageContext('en','pl'),selected_sources=['game/archive.rpa'],import_kinds=['image'])
