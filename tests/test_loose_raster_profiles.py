# SPDX-License-Identifier: GPL-3.0-only
"""Inert recipe admission contracts; owned host pixels have a separate test."""
from fnmatch import fnmatchcase
from hashlib import sha256
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from plugins.resource_loose_raster.plugin import setup
from plugins.vn_nscript_nsp.plugin import setup as setup_nsp
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import profile_capabilities
from scriptneko.sdk import GamePackage, PluginContext, profile_to_dict


ROOT = Path(__file__).resolve().parents[1]
# Hash only names and source fingerprints, not any proprietary image contents.
CORPORA = {
    'profile_tokyo_dark_graphics': (1797, 'a6aee1b22b6f3bf7a2e88a866c1cdd990ada5a248aaf42142c165db7f05dca48'),
    'profile_rose_guns_days_s1_graphics': (2610, '8ed6aeee6a5b9e6911f199057aaf5321e7c62cedd198f884d66ce55af3571045'),
}


class LooseRasterProfiles(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('No network')))
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No providers')))

    def test_complete_disabled_five_file_profiles_and_catalog_schema(self):
        schema = Draft202012Validator(json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_text('utf-8')))
        catalog_schema = Draft202012Validator(json.loads((ROOT / 'schemas/game-profile-catalog.schema.json').read_text('utf-8')))
        context = PluginContext('resource_loose_raster')
        setup(context)
        registry, formats = GameAssetRegistry(), FormatRegistry()
        for codec in context.archive_codecs.values():
            registry.register_archive_codec(codec)
        for codec in context.image_codecs.values():
            registry.register_image_codec(codec)
        nsp = PluginContext('vn_nscript_nsp')
        setup_nsp(nsp)
        for codec in nsp.package_codecs.values():
            registry.register_package_codec(codec)
        for adapter in nsp.formats.values():
            formats.register(adapter)
        for package, (count, ledger_hash) in CORPORA.items():
            with self.subTest(package=package):
                folder = plugin_path(ROOT / 'plugins', package)
                self.assertEqual({p.name for p in folder.iterdir()},
                    {'plugin.json', 'profiles.json', 'profile-catalog.json', 'README.md', 'LICENSE'})
                manifest = json.loads((folder / 'plugin.json').read_text('utf-8'))
                validate_manifest(manifest)
                self.assertIs(manifest['enabled_by_default'], False)
                rose = package == 'profile_rose_guns_days_s1_graphics'
                self.assertEqual((manifest['api_version'], manifest['min_sdk']), (2, '2.24.0' if rose else '2.20.0'))
                self.assertEqual(manifest['capabilities'], ['game_profiles'])
                self.assertNotIn('entrypoint', manifest)
                self.assertNotIn('dependencies', manifest)
                self.assertEqual((folder / 'LICENSE').read_bytes(), (ROOT / 'LICENSE').read_bytes())
                profile, = read_profile_bundle(folder, manifest)
                schema.validate(profile_to_dict(profile))
                catalog_schema.validate(json.loads((folder / 'profile-catalog.json').read_text('utf-8')))
                header = read_profile_catalog({'path': folder, 'manifest': manifest})[profile.profile_id]
                self.assertEqual({key: header[key] for key in HEADER_FIELDS},
                                 {key: getattr(profile, key) for key in HEADER_FIELDS})
                self.assertEqual((header['platform'], header['distribution']), ('unknown', 'steam' if rose else 'unknown'))
                self.assertEqual(len(profile.sources), count + int(rose))
                if rose:
                    self.assertEqual(profile.source_locales, ('en',))
                    scripts, = [s for s in profile.sources if isinstance(s, GamePackage)]
                    self.assertEqual(scripts.name, 'RGD/script/compiled/_names.nsp')
                    self.assertEqual(scripts.archive.codec_id, 'vn_nscript_nsp:script-set')
                    self.assertEqual(len(scripts.rules), 7)
                    for rule in scripts.rules:
                        self.assertEqual((rule.kind, rule.codec.codec_id), ('dialogue', 'vn_nscript_nsp:dialogue'))
                        self.assertEqual(rule.codec.config['locale'], 'en')
                rasters = [s for s in profile.sources if not isinstance(s, GamePackage)]
                self.assertEqual(len(rasters), count)
                self.assertLess(count, 4096)
                self.assertEqual([s.name for s in rasters], sorted(s.name for s in rasters))
                ledger = [[s.name, s.sha256] for s in rasters]
                self.assertEqual(sha256(json.dumps(ledger, ensure_ascii=False,
                    separators=(',', ':')).encode('utf-8')).hexdigest(), ledger_hash)
                self.assertEqual(profile_capabilities(profile, registry, formats),
                                 {'read': True, 'write': True, 'reason': None})
                for source in rasters:
                    self.assertRegex(source.sha256, r'^[a-f0-9]{64}$')
                    self.assertEqual((source.archive.codec_id, source.archive.version),
                                     ('resource_loose_raster:single-file', '1.0.0'))
                    self.assertEqual(dict(source.archive.config), {'member_name': source.name})
                    rule, = source.rules
                    literal = ''.join({'[': '[[]', ']': '[]]', '*': '[*]', '?': '[?]'}.get(c, c)
                                      for c in source.name)
                    self.assertEqual((rule.pattern, rule.kind, rule.excludes), (literal, 'image', ()))
                    self.assertTrue(fnmatchcase(source.name, rule.pattern))
                    self.assertFalse(fnmatchcase(source.name + '.unselected', rule.pattern))
                    self.assertEqual((rule.codec.codec_id, rule.codec.version),
                                     ('resource_loose_raster:raster', '1.0.0'))
                    self.assertEqual(dict(rule.codec.config), {'format': 'png'})

    def test_isolated_manager_registers_provider_and_both_data_profiles(self):
        with tempfile.TemporaryDirectory(prefix='scriptneko-owned-loose-profiles-') as temporary:
            root = Path(temporary)
            collection = root / 'plugins'
            collection.mkdir()
            packages = ('resource_loose_raster', *CORPORA)
            for package in packages:
                shutil.copytree(plugin_path(ROOT / 'plugins', package), collection / package,
                                ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
            manager = PluginManager(collection, config_getter=lambda: {}, data_root=root / 'isolated-data')
            try:
                self.assertFalse(manager.discovery_errors)
                self.assertEqual(set(manager.records), set(packages))
                provider = manager.load('resource_loose_raster')
                self.assertEqual(set(provider.archive_codecs), {'resource_loose_raster:single-file'})
                self.assertEqual(set(provider.image_codecs), {'resource_loose_raster:raster'})
                for package in CORPORA:
                    self.assertEqual(len(manager.load(package).game_profiles), 1)
            finally:
                self.assertEqual(manager.shutdown(), [])


if __name__ == '__main__':
    unittest.main()
