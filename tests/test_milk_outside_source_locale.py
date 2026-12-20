"""MilkOutside's English source is required before dialogue source I/O."""
import json
from pathlib import Path
import unittest
from unittest.mock import Mock
from tests.profile_paths import plugin_path
from scriptneko.game_assets.contracts import GameAssetError,profile_from_dict
from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.workspace import inspect_sources,validate_profile_context

class MilkOutsideSourceLocaleTests(unittest.TestCase):
    def test_english_dialogue_and_image_only_scope(self):
        folder=plugin_path(Path(__file__).resolve().parents[1] / 'plugins', 'profile_milk_outside_a_bag_localization')
        manifest=json.loads((folder/'plugin.json').read_text(encoding='utf8'))
        profiles=json.loads((folder/'profiles.json').read_text(encoding='utf8'))['profiles']
        profile=profile_from_dict(next(row for row in profiles if row['profile_id'].endswith('-en-v2')))
        self.assertEqual((manifest['version'],manifest['min_sdk'],manifest['enabled_by_default'],profile.source_locales),('2.0.0','2.25.1',False,('en',)))
        source=next(s.name for s in profile.sources if any(r.kind=='dialogue' for r in s.rules))
        stream,registry=Mock(),Mock()
        with self.assertRaises(GameAssetError) as error:
            inspect_sources({source:stream},profile,registry,context=NativePackageContext('ja','pl'),selected_sources=[source],import_kinds=['dialogue'])
        self.assertEqual(error.exception.code,'source_locale');self.assertEqual(stream.method_calls,[]);self.assertEqual(registry.method_calls,[])
        validate_profile_context(profile,registry,NativePackageContext('en','pl'),selected_sources=[source],import_kinds=['dialogue'])
        validate_profile_context(profile,registry,NativePackageContext('ja','pl'),selected_sources=[source],import_kinds=['image'])
        rules={r.pattern:r for r in profile.sources[0].rules}
        self.assertEqual(rules['images/transmask2.webp'].codec.config['format'],'webp')
        self.assertEqual(rules['gui/icon.ico'].codec.config['variant'],'ico-dib32-alpha-zero-mask-xor-size-v2')
        self.assertEqual(rules['gui/mm.aseprite'].codec.config['variant'],'aseprite-rgba-one-frame-normal-layers-v1')
