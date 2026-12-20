"""Fail closed for an incompatible source before touching the native game."""
import json
from pathlib import Path
import unittest
from unittest.mock import Mock
from tests.profile_paths import plugin_path
from scriptneko.game_assets.contracts import GameAssetError, profile_from_dict
from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.workspace import inspect_sources, validate_profile_context

class CinderellaSourceLocale(unittest.TestCase):
    def test_english_dialogue_gate_and_graphics_only(self):
        folder = plugin_path(Path(__file__).resolve().parents[1] / 'plugins', 'profile_cinderella_localization')
        manifest = json.loads((folder/'plugin.json').read_text(encoding='utf8'))
        profile = profile_from_dict(json.loads((folder/'profiles.json').read_text(encoding='utf8'))['profiles'][0])
        self.assertFalse(manifest['enabled_by_default'])
        self.assertEqual((manifest['version'], manifest['min_sdk']), ('1.10.0', '2.25.1'))
        self.assertEqual((profile.version, profile.source_locales), ('1.6.0', ('en',)))
        rules = {rule.pattern: rule.codec for rule in profile.sources[0].rules if rule.kind == 'dialogue'}
        interface = {name for name, codec in rules.items() if codec.codec_id == 'vn_renpy_container:rpyc-display-text'}
        self.assertEqual(interface, {'after_load.rpyc', 'musicroom.rpyc', 'prince.rpyc', 'script.rpyc',
                                     'tutorial.rpyc', 'achievements.rpyc', 'rci_notif.rpyc', 'gallery.rpyc',
                                     'screens.rpyc', 'credits.rpyc', 'titlepage.rpyc', 'endingsequence.rpyc',
                                     'unlocking_sequence.rpyc', 'fd_prev.rpyc', 'splash.rpyc',
                                     'badendsequence.rpyc', 'options.rpyc'})
        opted_in = {name for name, codec in rules.items() if codec.config.get('legacy_render_literals') is True}
        self.assertEqual(opted_in, {'after_load.rpyc', 'titlepage.rpyc', 'endingsequence.rpyc', 'unlocking_sequence.rpyc',
                                    'fd_prev.rpyc', 'splash.rpyc', 'badendsequence.rpyc', 'options.rpyc'})
        self.assertEqual({name for name, codec in rules.items()
                          if codec.config.get('legacy_save_slot_caption') is True}, {'screens.rpyc'})
        config = rules['script.rpyc'].config
        self.assertEqual(config['names']['pn'], '[player_name]')
        self.assertEqual(config['names']['pnv'], 'Young [player_name]')
        name = profile.sources[0].name
        source, registry = Mock(), Mock()
        with self.assertRaises(GameAssetError) as error:
            inspect_sources({name:source}, profile, registry, context=NativePackageContext('ja','pl'),
                            selected_sources=[name], import_kinds=['dialogue'])
        self.assertEqual(error.exception.code,'source_locale')
        self.assertEqual(source.method_calls,[])
        self.assertEqual(registry.method_calls,[])
        validate_profile_context(profile, registry, NativePackageContext('en','pl'), selected_sources=[name], import_kinds=['dialogue'])
        validate_profile_context(profile, registry, NativePackageContext('ja','pl'), selected_sources=[name], import_kinds=['image'])
