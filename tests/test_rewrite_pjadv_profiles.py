# SPDX-License-Identifier: GPL-3.0-only
"""Public data-profile boundaries; synthetic inputs only, no game resources."""
from io import BytesIO
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from tests.profile_paths import plugin_path
from plugin_manifest import validate_manifest
from plugins.vn_pjadv.archive import PAC2ArchiveCodec, CONFIG, COLLISION_CONFIG
from plugins.vn_pjadv.epa import EPAImageCodec
from scriptneko.sdk import GameAssetError, NativePackageContext, RasterImageCodec
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import inspect_sources


ROOT=Path(__file__).resolve().parents[1]
PACKAGES={
    'profile_taisho_alice_ep1_graphics':'1056570',
    'profile_taisho_alice_ep2_graphics':'1336060',
    'profile_taisho_alice_ep3_graphics':'1515890',
    'profile_taisho_alice_epilogue_graphics':'1596540',
}


def load(package):
    root=plugin_path(ROOT / 'plugins', package)
    manifest=json.loads((root/'plugin.json').read_text(encoding='utf-8'))
    validate_manifest(manifest)
    return root,manifest,read_profile_bundle(root,manifest)


class PJADVProfilesTests(unittest.TestCase):
    def test_four_inert_separate_current_packages_and_exact_source_contracts(self):
        for package,appid in PACKAGES.items():
            with self.subTest(package=package):
                root,manifest,profiles=load(package)
                self.assertFalse(manifest['enabled_by_default'])
                self.assertEqual(manifest['capabilities'],['game_profiles'])
                self.assertNotIn('entrypoint',manifest)
                self.assertFalse(list(root.rglob('*.py')))
                self.assertEqual((root/'LICENSE').read_bytes(),(ROOT/'LICENSE').read_bytes())
                self.assertEqual(len(profiles),1)
                profile=profiles[0]
                self.assertEqual(profile.profile_id,package+':windows-steam-'+appid+'-graphics-v1')
                self.assertEqual({source.name for source in profile.sources},{'graphic.dat','archivesyse.dat'})
                catalog=read_profile_catalog({'path':root,'manifest':manifest})
                self.assertEqual(set(catalog),{profile.profile_id})
                self.assertEqual(catalog[profile.profile_id]['platform'],'windows')
                self.assertEqual(catalog[profile.profile_id]['distribution'],'steam')
                for source in profile.sources:
                    self.assertRegex(source.sha256,re.compile(r'^[0-9a-f]{64}$'))
                    self.assertEqual(source.archive.codec_id,'vn_pjadv:pac2')
                    self.assertEqual(source.archive.version,'1.0.0')
                    expected=COLLISION_CONFIG if (appid,source.name)==('1336060','graphic.dat') else CONFIG
                    self.assertEqual(dict(source.archive.config),expected)
                    self.assertEqual(source.rules[-1].kind,'passthrough')
                    self.assertEqual(source.rules[-1].pattern,'*')
                    self.assertTrue(any(rule.kind=='image' for rule in source.rules))
                    self.assertEqual({rule.kind for rule in source.rules},{'image','passthrough'})
                    self.assertTrue(all(rule.codec is None or rule.codec.codec_id in ('vn_pjadv:epa','vn_pjadv:raster') for rule in source.rules))

    def test_wrong_source_fails_before_any_native_index_read(self):
        registry=GameAssetRegistry()
        codec=PAC2ArchiveCodec()
        registry.register_archive_codec(codec)
        registry.register_image_codec(EPAImageCodec())
        registry.register_image_codec(RasterImageCodec('vn_pjadv:raster',version='1.0.0'))
        for package in PACKAGES:
            with self.subTest(package=package):
                profile=load(package)[2][0]
                with patch.object(codec,'inspect',side_effect=AssertionError('Native codec must not read foreign source')) as inspect:
                    with self.assertRaises(GameAssetError) as raised:
                        inspect_sources({source.name:BytesIO(b'Owned foreign source') for source in profile.sources},profile,registry,
                                        context=NativePackageContext('en','pl'),import_kinds=['image'])
                    self.assertEqual(raised.exception.code,'source_fingerprint')
                    inspect.assert_not_called()

    def test_episode2_duplicate_slots_are_explicit_passthrough(self):
        from fnmatch import fnmatchcase
        source=next(source for source in load('profile_taisho_alice_ep2_graphics')[2][0].sources if source.name=='graphic.dat')
        image_rules=[rule for rule in source.rules if rule.kind=='image']
        duplicates=[(1113,'bdk_yami1.EPA'),(1513,'bdk_yami1.EPA'),(1114,'bdk_yami2.EPA'),
                    (1516,'bdk_yami2.EPA'),(1115,'bdk_yami3.EPA'),(1519,'bdk_yami3.EPA')]
        for ordinal,name in duplicates:
            projected=f'__pac2_member_{ordinal:06d}/{name}'
            self.assertFalse(any(fnmatchcase(projected,rule.pattern) and not any(fnmatchcase(projected,exclude) for exclude in rule.excludes) for rule in image_rules))


if __name__=='__main__':unittest.main()
