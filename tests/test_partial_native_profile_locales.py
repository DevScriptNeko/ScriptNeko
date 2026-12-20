"""Registered partial profiles reject wrong source locales before I/O."""
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

from tests.profile_paths import plugin_path
from plugins.vn_kirikiri.kunado_package import KunadoEnglishPackage
from plugins.vn_unity_container.iffound_stream_package import IfFoundStreamPackage
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.contracts import GameAssetError, profile_from_dict
from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.workspace import inspect_sources, validate_profile_context
from scriptneko.game_assets.profile_bundle import validate_profile_sdk

ROOT = Path(__file__).resolve().parents[1] / 'plugins'


class PartialProfileLocaleTests(unittest.TestCase):
    def cases(self):
        for name, codec in (('profile_if_found_en', IfFoundStreamPackage()), ('profile_kunado_en', KunadoEnglishPackage())):
            directory = plugin_path(ROOT, name)
            manifest = json.loads((directory / 'plugin.json').read_text(encoding='utf8'))
            data = json.loads((directory / 'profiles.json').read_text(encoding='utf8'))
            profile = profile_from_dict(data['profiles'][0])
            registry = GameAssetRegistry(); registry.register_package_codec(codec)
            yield name, manifest, profile, registry

    def test_locale_declarations_sdk_and_scope_before_io(self):
        for name, manifest, profile, registry in self.cases():
            with self.subTest(profile=name):
                self.assertFalse(manifest['enabled_by_default'])
                self.assertEqual(manifest['min_sdk'], '2.24.0')
                self.assertEqual(profile.source_locales, ('en',))
                if name == 'profile_if_found_en':
                    self.assertTrue(any(rule.kind == 'image' for source in profile.sources for rule in source.rules))
                validate_profile_sdk([profile], manifest['min_sdk'])
                for kinds in (['dialogue'], ['image'], ['dialogue', 'image']):
                    validate_profile_context(profile, registry, NativePackageContext('en','pl'), import_kinds=kinds)
                    streams={f.name:Mock(name=f.name) for source in profile.sources for f in source.files}
                    with self.assertRaises(GameAssetError):
                        inspect_sources(streams,profile,registry,context=NativePackageContext('ja','pl'),import_kinds=kinds)
                    for stream in streams.values(): self.assertEqual(stream.method_calls, [])


if __name__ == '__main__': unittest.main()
