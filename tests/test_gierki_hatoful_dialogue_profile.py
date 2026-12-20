# SPDX-License-Identifier: GPL-3.0-only
"""Disabled metadata and synthetic mismatches only; never open game assets."""
from io import BytesIO
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path
from plugin_manifest import validate_manifest
from plugins.resource_loose_raster.plugin import setup as setup_raster
from plugins.vn_unity_container.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import inspect_sources, profile_capabilities
from scriptneko.sdk import GameAssetError, NativePackageContext, PluginContext, profile_to_dict

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = 'profile_hatoful_boyfriend_dialogues'
SOURCE_SHA = 'ffc55121c34a17f2fa3f78c4f29eb89a1621968d2b77bce105781f6a7f42a1d6'
LEGACY_ID = f'{PACKAGE}:windows-steam-310080-v15-marked-v1'
TABLE_ID = f'{PACKAGE}:windows-steam-native-language-v2'
LAUNCHER_ID = f'{PACKAGE}:windows-steam-native-language-launcher-v3'
MENU_ID = f'{PACKAGE}:windows-steam-native-title-menu-labels'


def current():
    folder = plugin_path(ROOT / 'plugins', PACKAGE)
    manifest = json.loads((folder / 'plugin.json').read_bytes())
    profiles = {item.profile_id: item for item in read_profile_bundle(folder, manifest)}
    return folder, manifest, profiles


def providers():
    assets, formats = GameAssetRegistry(), FormatRegistry()
    for name, register in (('vn_unity_container', setup), ('resource_loose_raster', setup_raster)):
        context = PluginContext(name)
        register(context)
        for codec in context.archive_codecs.values(): assets.register_archive_codec(codec)
        for codec in context.package_codecs.values(): assets.register_package_codec(codec)
        for codec in context.image_codecs.values(): assets.register_image_codec(codec)
        for adapter in context.formats.values(): formats.register(adapter)
    return assets, formats


class HatofulProfile(unittest.TestCase):
    def test_canonical_disabled_gpl_metadata_and_matching_windows_steam_catalog(self):
        folder, manifest, profiles = current(); validate_manifest(manifest)
        self.assertEqual({path.name for path in folder.iterdir()}, {'plugin.json', 'profiles.json', 'profile-catalog.json', 'README.md', 'LICENSE'})
        self.assertEqual((folder / 'LICENSE').read_bytes(), (ROOT / 'LICENSE').read_bytes())
        self.assertEqual((manifest['api_version'], manifest['min_sdk']), (2, '2.25.0'))
        self.assertEqual(manifest['capabilities'], ['game_profiles']); self.assertIs(manifest['enabled_by_default'], False)
        self.assertNotIn('entrypoint', manifest); self.assertNotIn('dependencies', manifest)
        validator = Draft202012Validator(json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_bytes()))
        catalog = read_profile_catalog({'path': folder, 'manifest': manifest})
        for raw in json.loads((folder / 'profiles.json').read_bytes())['profiles']:
            profile = profiles[raw['profile_id']]
            self.assertEqual(raw, profile_to_dict(profile))
            validator.validate(raw)
            header = catalog[profile.profile_id]
            self.assertEqual({key: header[key] for key in HEADER_FIELDS}, {key: getattr(profile, key) for key in HEADER_FIELDS})
            self.assertEqual((header['platform'], header['distribution']), ('windows', 'steam'))
            if profile.profile_id == MENU_ID:
                # The standalone menu-only edition has no VNDB association.
                self.assertEqual((profile.version, profile.source_locales), ('2.3.0', ('en', 'ja')))
                self.assertEqual([source.name for source in profile.sources], ['hatoful_Data/level1'])
                self.assertIsNone(profile.vndb_id)
            else:
                self.assertEqual(profile.vndb_id, 'v7836')

    def test_legacy_and_runtime_recipes_resolve_through_public_setup(self):
        _folder, _manifest, profiles = current(); assets, formats = providers()
        self.assertEqual(profiles[LEGACY_ID].source_locales, ('en',))
        profile = profiles[TABLE_ID]
        self.assertEqual(profile.source_locales, ('en', 'ja', 'it', 'de', 'fr', 'es', 'ru'))
        for identity in (LEGACY_ID, TABLE_ID, LAUNCHER_ID):
            self.assertEqual(profile_capabilities(profiles[identity], assets, formats), {'read': True, 'write': True, 'reason': None})
        source = profile.sources[0]
        self.assertEqual((source.files[0].name, source.files[0].sha256), ('hatoful_Data/resources.assets', SOURCE_SHA))
        table, = (item for item in profile.sources if item.name.endswith('/LocalisationUnicode.txt'))
        self.assertEqual(len(table.files), 2)
        self.assertTrue(table.files[1].name.endswith('/Assembly-CSharp.dll'))
        self.assertEqual([rule.kind for rule in table.rules], ['dialogue'])
        launcher_profile = profiles[LAUNCHER_ID]
        self.assertEqual(launcher_profile.source_locales, profile.source_locales)
        self.assertEqual(launcher_profile.sources[:-1], profile.sources)
        launcher = launcher_profile.sources[-1]
        self.assertEqual(launcher.name, 'hatoful_Data/ScreenSelector.bmp')
        self.assertEqual(dict(launcher.rules[0].codec.config), {'format': 'bmp'})

    def test_synthetic_wrong_edition_refuses_before_native_decode_or_workspace_creation(self):
        _folder, _manifest, profiles = current(); assets, formats = providers()
        profile = profiles[TABLE_ID]
        inputs = {source.name: BytesIO(b'Owned wrong edition') for package in profile.sources for source in package.files}
        with self.assertRaises(GameAssetError) as raised:
            inspect_sources(inputs, profile, assets,
                context=NativePackageContext('en', 'pl'))
        self.assertEqual(raised.exception.code, 'source_fingerprint')


if __name__ == '__main__': unittest.main()
