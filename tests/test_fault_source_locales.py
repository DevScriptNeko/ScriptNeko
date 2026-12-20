"""Japanese base locale admission for the disabled fault profiles."""
import json
from pathlib import Path
import unittest
from unittest.mock import Mock
from tests.profile_paths import plugin_path
from scriptneko.game_assets.contracts import GameAssetError, profile_from_dict
from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.workspace import inspect_sources, validate_profile_context

class FaultSourceLocales(unittest.TestCase):
    def test_legacy_variants_keep_their_narrower_rules(self):
        root = Path(__file__).resolve().parents[1] / 'plugins'
        for family, current in (('one', 'milestone_one'), ('two', 'milestone_two')):
            with self.subTest(family=family):
                def profile(name):
                    return json.loads((plugin_path(root, name) / 'profiles.json').read_text(encoding='utf8'))['profiles'][0]
                broad = profile('profile_fault_' + current + '_graphics')
                sources = {source['name']:source for source in broad['sources']}
                for suffix in ('combined','dialogue'):
                    legacy = profile('profile_fault_' + family + '_' + suffix)
                    self.assertNotIn('source_locales', legacy)
                    for source in legacy['sources']:
                        candidate = sources[source['name']]
                        self.assertEqual({k:v for k,v in source.items() if k != 'rules'},
                                         {k:v for k,v in candidate.items() if k != 'rules'})
                        for rule in source['rules']:
                            self.assertIn(rule, candidate['rules'])
                if family == 'two':
                    self.assertNotIn('game/archive2.rpa', [source['name'] for source in profile('profile_fault_two_combined')['sources']])

    def test_japanese_dialogues_are_required_before_source_io(self):
        root = Path(__file__).resolve().parents[1] / 'plugins'
        for name in ('profile_fault_milestone_one_graphics', 'profile_fault_milestone_two_graphics'):
            with self.subTest(profile=name):
                folder = plugin_path(root, name)
                manifest = json.loads((folder / 'plugin.json').read_text(encoding='utf8'))
                profiles = json.loads((folder / 'profiles.json').read_text(encoding='utf8'))['profiles']
                original, = [p for p in profiles if p['profile_id'] == name + ':steam-windows-exact-v1']
                profile = profile_from_dict(original)
                self.assertFalse(manifest['enabled_by_default'])
                release = '1.6.0' if name == 'profile_fault_milestone_one_graphics' else '1.11.0'
                self.assertEqual((manifest['version'], manifest['min_sdk']), (release, '2.25.1'))
                self.assertEqual((profile.version, profile.source_locales), ('1.3.0', ('ja',)))
                name = next(source.name for source in profile.sources if any(rule.kind == 'dialogue' for rule in source.rules))
                stream, registry = Mock(), Mock()
                with self.assertRaises(GameAssetError) as error:
                    inspect_sources({name: stream}, profile, registry, context=NativePackageContext('en', 'pl'),
                                    selected_sources=[name], import_kinds=['dialogue'])
                self.assertEqual(error.exception.code, 'source_locale')
                self.assertEqual(stream.method_calls, [])
                self.assertEqual(registry.method_calls, [])
                validate_profile_context(profile, registry, NativePackageContext('ja', 'pl'), selected_sources=[name], import_kinds=['dialogue'])
                validate_profile_context(profile, registry, NativePackageContext('en', 'pl'), selected_sources=[name], import_kinds=['image'])
