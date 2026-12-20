"""GPL-3.0-only. Current recipe/provider closure; no game I/O or game execution."""
from pathlib import Path
import json
import unittest
from io import BytesIO
from unittest.mock import patch
from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path
from plugin_manifest import validate_manifest
from plugins.vn_unity_container.plugin import setup
from plugins.vn_coffee2_localization.plugin import setup as coffee_setup
from plugins.vn_unity_wee_xml.plugin import setup as wee_setup
from plugins.vn_wee_backlog.plugin import setup as backlog_setup
from scriptneko.sdk import PluginContext, GamePackage, GameAssetError, NativePackageContext, profile_to_dict
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import profile_capabilities, inspect_sources, validate_profile_context

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ('profile_wee1_hd_graphics', 'profile_wee2_hd_graphics', 'profile_wee3_hd_graphics',
            'profile_the_letter_graphics', 'profile_will_graphics', 'profile_coffee_talk_localization',
            'profile_bustafellows_graphics', 'profile_somnium2_graphics')


def providers():
    assets, formats = GameAssetRegistry(), FormatRegistry()
    for name, function in (('vn_unity_container', setup), ('vn_coffee2_localization', coffee_setup),
                           ('vn_unity_wee_xml', wee_setup), ('vn_wee_backlog', backlog_setup)):
        context = PluginContext(name)
        function(context)
        for codec in context.archive_codecs.values(): assets.register_archive_codec(codec)
        for codec in context.package_codecs.values(): assets.register_package_codec(codec)
        for codec in context.image_codecs.values(): assets.register_image_codec(codec)
        for adapter in context.formats.values(): formats.register(adapter)
    return assets, formats


def current(package):
    folder = plugin_path(ROOT / 'plugins', package)
    manifest = json.loads((folder / 'plugin.json').read_text('utf8'))
    return folder, manifest, read_profile_bundle(folder, manifest)


class UnityProfileTests(unittest.TestCase):
    def test_all_published_recipes_are_inert_canonical_and_resolve_exact_provider_versions(self):
        assets, formats = providers()
        schema = Draft202012Validator(json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_text('utf8')))
        identities = set()
        for package in PACKAGES:
            with self.subTest(package=package):
                folder, manifest, profiles = current(package)
                validate_manifest(manifest)
                self.assertEqual({p.name for p in folder.iterdir()}, {'plugin.json', 'profiles.json', 'profile-catalog.json', 'README.md', 'LICENSE'})
                self.assertEqual((folder / 'LICENSE').read_bytes(), (ROOT / 'LICENSE').read_bytes())
                self.assertEqual(manifest['capabilities'], ['game_profiles'])
                self.assertGreaterEqual(tuple(map(int, manifest['min_sdk'].split('.'))), (2, 20, 0))
                self.assertIs(manifest['enabled_by_default'], False)
                self.assertNotIn('entrypoint', manifest)
                self.assertNotIn('dependencies', manifest)
                self.assertEqual(set(manifest['game_profiles']), {p.profile_id for p in profiles})
                catalog = read_profile_catalog({'path': folder, 'manifest': manifest})
                raw_profiles = json.loads((folder / 'profiles.json').read_text('utf8'))['profiles']
                for raw in raw_profiles:
                    for source in raw['sources']:
                        for rule in source['rules']:
                            if rule['kind'] == 'passthrough':
                                rule.setdefault('codec', None)
                for profile in profiles:
                    self.assertNotIn(profile.profile_id, identities)
                    identities.add(profile.profile_id)
                    value = profile_to_dict(profile)
                    self.assertIn(value, raw_profiles)
                    schema.validate(value)
                    header = catalog[profile.profile_id]
                    self.assertEqual({k: header[k] for k in HEADER_FIELDS}, {k: getattr(profile, k) for k in HEADER_FIELDS})
                    self.assertEqual(header['platform'], 'windows')
                    self.assertIn(header['distribution'], ('steam', 'unknown'))
                    self.assertEqual(header.get('vndb_id'), profile.vndb_id)
                    self.assertEqual(profile_capabilities(profile, assets, formats), {'read': True, 'write': True, 'reason': None})
                    self.assertTrue(any(r.kind == 'image' for s in profile.sources for r in s.rules))
                    names = [f.name for s in profile.sources for f in (s.files if type(s) is GamePackage else (s,))]
                    self.assertEqual(len(names), len(set(names)))
                    for source in profile.sources:
                        for native in source.files if type(source) is GamePackage else (source,):
                            self.assertRegex(native.sha256, r'^[a-f0-9]{64}$')
                        for rule in source.rules:
                            if rule.kind == 'passthrough':
                                self.assertTrue(package.startswith('profile_wee'))
                                self.assertIn('/StreamingAssets/', source.name)
                                self.assertIn(rule.pattern, (source.name, 'prepared/movie'))
                                self.assertIsNone(rule.codec)
                                continue
                            self.assertIn(rule.kind, ('dialogue', 'image'))
                            self.assertRegex(rule.codec.version, r'^\d+\.\d+\.\d+$')

    def test_foreign_selected_source_is_rejected_before_any_native_codec_runs(self):
        assets, _ = providers()
        for package in PACKAGES:
            _, _, profiles = current(package)
            for profile in profiles:
                with self.subTest(profile=profile.profile_id):
                    source = profile.sources[0]
                    names = [f.name for f in source.files] if type(source) is GamePackage else [source.name]
                    codec = assets.get_package_codec(source.archive.codec_id, source.archive.version) if type(source) is GamePackage else assets.get_archive_codec(source.archive.codec_id, source.archive.version)
                    with patch.object(codec, 'inspect', side_effect=AssertionError('Foreign edition reached native parser')):
                        with self.assertRaises(GameAssetError) as caught:
                            inspect_sources({n: BytesIO(b'owned foreign edition') for n in names}, profile, assets,
                                            context=NativePackageContext('en', 'pl'), selected_sources=names)
                    self.assertEqual(caught.exception.code, 'source_fingerprint')

    def test_retained_legacy_raw_subset_does_not_silently_add_unqualified_bundles(self):
        for package in ('profile_the_letter_graphics', 'profile_somnium2_graphics', 'profile_wee3_hd_graphics'):
            _, _, profiles = current(package)
            profile = profiles[0]
            self.assertTrue(all('/StreamingAssets/' not in s.name for s in profile.sources))
            if package == 'profile_wee3_hd_graphics':
                self.assertTrue(all(s.name.startswith('WEE3 HD/') for s in profile.sources))

    def test_coffee_qualified_csv_package_has_explicit_polish_gate_and_native_headers(self):
        assets, formats = providers()
        _, _, profiles = current('profile_coffee_talk_localization')
        selected = [p for p in profiles if any(r.kind == 'dialogue' for s in p.sources for r in s.rules)]
        self.assertEqual(len(selected), 1)
        profile = selected[0]
        source = next(s for s in profile.sources if any(r.kind == 'dialogue' for r in s.rules))
        self.assertEqual(source.archive.codec_id, 'vn_coffee2_localization:coffee-original-polish-csv-group')
        self.assertIs(source.archive.config['enable_polish_when_ui_complete'], True)
        self.assertEqual({Path(f.name).name for f in source.files}, {'inGameLocalization.csv', 'uiLocalization.csv', 'localizationSetting.json'})
        self.assertEqual({r.codec.codec_id for r in source.rules}, {'vn_coffee2_localization:coffee-original-standard-to-polish', 'vn_coffee2_localization:ui-english-to-polish'})
        validate_profile_context(profile, assets, NativePackageContext('en', 'pl'))
        with self.assertRaises(GameAssetError):
            validate_profile_context(profile, assets, NativePackageContext('en', 'ja'))


if __name__ == '__main__':
    unittest.main()
