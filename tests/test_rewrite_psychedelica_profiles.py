# SPDX-License-Identifier: GPL-3.0-only
"""Static exact-profile boundaries and foreign-source refusal, no game I/O."""
from contextlib import ExitStack
from fnmatch import fnmatchcase
from io import BytesIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from tests.profile_paths import plugin_path
from plugin_manifest import validate_manifest
from plugins.vn_filename_texture.plugin import setup
from scriptneko.sdk import PluginContext,NativePackageContext,GameAssetError
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import inspect_sources

ROOT=Path(__file__).resolve().parents[1]
PACKAGES={'profile_psychedelica_black_butterfly_graphics':'865820','profile_psychedelica_ashen_hawk_graphics':'865830'}
def load(package):
    folder=plugin_path(ROOT / 'plugins', package);manifest=json.loads((folder/'plugin.json').read_text());validate_manifest(manifest)
    return folder,manifest,read_profile_bundle(folder,manifest)[0]

class PsychedelicaProfilesTests(unittest.TestCase):
    def test_two_separate_inert_pinned_graphics_packages(self):
        for package,appid in PACKAGES.items():
            with self.subTest(package=package):
                folder,manifest,profile=load(package)
                self.assertFalse(manifest['enabled_by_default']);self.assertEqual(manifest['capabilities'],['game_profiles'])
                self.assertNotIn('entrypoint',manifest);self.assertFalse(list(folder.glob('*.py')))
                self.assertEqual((folder/'LICENSE').read_bytes(),(ROOT/'LICENSE').read_bytes())
                self.assertEqual(profile.profile_id,package+':windows-steam-'+appid+'-graphics-v1')
                catalog=read_profile_catalog({'path':folder,'manifest':manifest});self.assertEqual(set(catalog),{profile.profile_id})
                self.assertEqual(catalog[profile.profile_id]['platform'],'windows');self.assertEqual(catalog[profile.profile_id]['distribution'],'steam')
                self.assertTrue(any(source.archive.codec_id=='vn_filename_texture:pck' for source in profile.sources))
                self.assertTrue(any(source.archive.codec_id=='vn_filename_texture:loose' for source in profile.sources))
                for source in profile.sources:
                    self.assertRegex(source.sha256,r'^[a-f0-9]{64}$');self.assertEqual(source.archive.version,'1.0.0')
                    self.assertNotIn('Exi_',source.name);self.assertNotIn('/CHN/',source.name);self.assertNotIn('/KOR/',source.name)
                    self.assertTrue(source.name.endswith(('.tex','.pck')))
                    self.assertTrue(all(rule.kind in ('image','passthrough') for rule in source.rules))
                    self.assertTrue(any(rule.kind=='image' for rule in source.rules))
                    self.assertTrue(all(rule.codec is None or rule.codec.codec_id=='vn_filename_texture:bgra' for rule in source.rules))

    def test_foreign_source_is_rejected_before_native_indexing(self):
        context=PluginContext('vn_filename_texture');setup(context);registry=GameAssetRegistry()
        for codec in context.archive_codecs.values():registry.register_archive_codec(codec)
        for codec in context.image_codecs.values():registry.register_image_codec(codec)
        with ExitStack() as stack:
            calls=[stack.enter_context(patch.object(type(codec),'inspect',side_effect=AssertionError('Foreign source must not reach native parsing'))) for codec in context.archive_codecs.values()]
            for package in PACKAGES:
                with self.subTest(package=package):
                    profile=load(package)[2]
                    with self.assertRaises(GameAssetError) as raised:
                        inspect_sources({source.name:BytesIO(b'Owned foreign data') for source in profile.sources},profile,registry,context=NativePackageContext('en','pl'),import_kinds=['image'])
                    self.assertEqual(raised.exception.code,'source_fingerprint')
            for call in calls:call.assert_not_called()

    def test_all_twelve_ambiguous_native_ordinals_are_passthrough(self):
        profile=load('profile_psychedelica_ashen_hawk_graphics')[2]
        expected={'Data/Bust.pck':[(794,'BU0080106'),(879,'BU0080005'),(899,'BU0080106'),(1010,'BU0080005')],
                  'Data/Bust1.pck':[(115,'BU1030024'),(239,'BU1030024')],
                  'Data/Bust2.pck':[(56,'BU1050322'),(104,'BU1050322'),(105,'BU1080110'),(164,'BU1100108'),(194,'BU1080110'),(254,'BU1100108')]}
        for name,ordinals in expected.items():
            source=next(source for source in profile.sources if source.name==name)
            self.assertIn('ordinal-collisions',source.archive.config['variant'])
            for ordinal,native in ordinals:
                member=f'__filename_ordinals_000000__/member-{ordinal:06d}/BUST/{native}.tex'
                selected=[rule for rule in source.rules if rule.kind=='image' and fnmatchcase(member,rule.pattern) and not any(fnmatchcase(member,x) for x in rule.excludes)]
                self.assertFalse(selected,member)

if __name__=='__main__':unittest.main()
