"""SekimeiyaTips's English source is required before dialogue source I/O."""
import json
from pathlib import Path
import unittest
from unittest.mock import Mock
from plugins.vn_renpy_container.sekimeiya_names import SekimeiyaNamedStory
from tests.profile_paths import plugin_path
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import inspect_sources, validate_profile_context


class SekimeiyaTipsSourceLocaleTests(unittest.TestCase):
    def test_english_dialogue_and_image_only_scope(self):
        folder = plugin_path(Path(__file__).resolve().parents[1] / 'plugins', 'profile_sekimeiya_tips')
        manifest = json.loads((folder / 'plugin.json').read_text(encoding='utf8'))
        profiles = read_profile_bundle(folder, manifest)
        self.assertEqual((manifest['version'], manifest['min_sdk'], manifest['enabled_by_default']),
                         ('1.12.0', '2.25.1', False))
        original, = (p for p in profiles if p.profile_id == 'profile_sekimeiya_tips:windows-steam-1432500-exact-v1')
        self.assertEqual((original.version, len(original.sources)), ('1.5.0', 5))
        story = SekimeiyaNamedStory()
        self.assertEqual(story.parent.format_id, 'vn_renpy_container:rpyc-large-isolated')
        for profile in profiles:
            with self.subTest(profile=profile.profile_id):
                self.assertEqual(profile.source_locales, ('en',))
                (source, rule), = ((s.name, r) for s in profile.sources for r in s.rules if r.pattern == 'script.rpyc')
                self.assertEqual(rule.codec.codec_id, story.format_id)
                self.assertEqual(rule.codec.config['variant'], 'rpyc-7.4.4.1439-large-isolated-menu-selfref-v2')
                story.validate_config(rule.codec.config)
                self.check_scope(profile, source)

    def check_scope(self, profile, source):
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
