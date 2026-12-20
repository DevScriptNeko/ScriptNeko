"""Inert catalog safety and parity; no games, user configuration or API keys."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scriptneko.plugin_layout import iter_plugin_manifests
from plugin_manager import PluginManager
from scriptneko.game_assets import catalog
from scriptneko.game_assets.catalog import (MAX_PROFILE_CATALOG_BYTES,
                                           ProfileCatalogError, read_profile_catalog)
from tools.game_profile_catalogs import run


ROOT = Path(__file__).resolve().parents[1]
HEADER = dict(profile_id='fixture:game', version='1.0.0', name='Fixture',
              engine='Engine', edition='Edition')


class ProfileCatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.record = {'path': self.root, 'manifest': {
            'game_profiles': ['fixture:game'], 'game_profile_catalog': 'catalog.json'}}
        self.value = {'schema_version': 1, 'profiles': [copy.deepcopy(HEADER)]}
        self.write(self.value)

    def write(self, value):
        (self.root / 'catalog.json').write_text(json.dumps(value), encoding='utf-8')

    def test_schema_cache_rechecks_current_bytes_and_manifest_and_returns_fresh_headers(self):
        path = self.root / 'catalog.json'
        before = path.stat()
        with patch.object(catalog, '_validated', OrderedDict()) as cache:
            read_profile_catalog(self.record)['fixture:game']['name'] = 'Mutation'
            self.assertEqual(read_profile_catalog(self.record), {'fixture:game': HEADER})
            self.record['manifest']['game_profiles'] = ['fixture:other']
            with self.assertRaises(ProfileCatalogError):
                read_profile_catalog(self.record)
            self.assertEqual(read_profile_catalog(self.record, require_manifest=False), {'fixture:game': HEADER})
            self.record['manifest']['game_profiles'] = ['fixture:game']
            self.value['profiles'][0]['name'] = ' ' * len(HEADER['name'])
            self.write(self.value)
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            self.assertEqual(path.stat().st_size, before.st_size)
            with self.assertRaises(ProfileCatalogError):
                read_profile_catalog(self.record)
            self.assertEqual(len(cache), 1)

    def test_schema_cache_isolated_from_replaced_or_modified_validators(self):
        with patch.object(catalog, '_validated', OrderedDict()) as cache:
            read_profile_catalog(self.record)
            with patch.object(catalog, '_VALIDATOR', catalog.Draft202012Validator(False)), \
                    self.assertRaises(ProfileCatalogError):
                read_profile_catalog(self.record)
            with patch.dict(catalog._VALIDATOR.schema['properties']['profiles'], maxItems=0), \
                    self.assertRaises(ProfileCatalogError):
                read_profile_catalog(self.record)
            self.write(self.value | {'unexpected': True})
            with patch.object(catalog.Draft202012Validator, 'is_valid', return_value=True):
                read_profile_catalog(self.record)
            with self.assertRaises(ProfileCatalogError):
                read_profile_catalog(self.record)
            self.assertEqual(len(cache), 1)

    def test_schema_cache_concurrent_reads_and_lru_limit(self):
        with patch.object(catalog, '_validated', OrderedDict()) as cache, patch.object(catalog, '_CACHE_ENTRIES', 2):
            with ThreadPoolExecutor(max_workers=4) as pool:
                copies = list(pool.map(read_profile_catalog, [self.record] * 12))
            self.assertEqual(copies, [{'fixture:game': HEADER}] * 12)
            self.assertEqual(len({id(row['fixture:game']) for row in copies}), len(copies))
            self.assertEqual(len(cache), 1)
            first = next(iter(cache))
            self.assertEqual(len(first), 32)
            for name in ('Second', HEADER['name'], 'Third'):
                self.write(self.value | {'profiles': [HEADER | {'name': name}]})
                read_profile_catalog(self.record)
            self.assertEqual(len(cache), 2)
            self.assertEqual(next(iter(cache)), first)

    def test_read_does_not_execute_or_read_user_settings_and_returns_fresh_metadata(self):
        plugin = self.root / 'fixture'
        plugin.mkdir()
        (plugin / 'plugin.json').write_text(json.dumps(dict(
            id='fixture', name='Fixture', version='1.0.0', api_version=2,
            min_sdk='2.19.0', capabilities=['game_profiles'],
            game_profiles=['fixture:game'], game_profile_catalog='catalog.json')))
        (plugin / 'plugin.py').write_text('raise AssertionError("entrypoint executed")')
        (plugin / 'catalog.json').write_text(json.dumps(self.value))
        def forbidden_config():
            raise AssertionError('user configuration read')
        manager = PluginManager(self.root, config_getter=forbidden_config)
        record = manager.records['fixture']
        with patch.object(manager, 'load', side_effect=AssertionError('plugin loaded')):
            result = read_profile_catalog(record)
            self.assertEqual(result, {'fixture:game': HEADER})
            result['fixture:game']['name'] = 'Mutation'
            self.assertEqual(read_profile_catalog(record)['fixture:game']['name'], 'Fixture')
        self.assertIsNone(record['context'])
        record['manifest'].pop('game_profile_catalog')
        self.assertIsNone(read_profile_catalog(record))

    def test_schema_ids_exact_manifest_set_and_no_recipe_fields(self):
        values = [None, [], {'schema_version': True, 'profiles': []},
                  {'schema_version': 1.0, 'profiles': [HEADER]},
                  self.value | {'schema_version': 2}, self.value | {'extra': True},
                  self.value | {'profiles': []}, self.value | {'profiles': [HEADER, HEADER]},
                  self.value | {'profiles': [HEADER | {'profile_id': 'fixture:other'}]},
                  self.value | {'profiles': [HEADER | {'profile_id': 'fixture:game\n'}]},
                  self.value | {'profiles': [HEADER | {'version': '1.0.0\n'}]},
                  self.value | {'profiles': [HEADER | {'sources': ['secret']}]},
                  self.value | {'profiles': [HEADER | {'superseded_for_detection_by': 'fixture:next'}]},
                  self.value | {'profiles': [HEADER | {'superseded_for_detection_by': {
                      'profile_id': 'fixture:next', 'version': '2.0.0\n'}}]}]
        for key in ('name', 'engine', 'edition'):
            for invalid in ('', '   ', '\x00', '\ud800', 'x' * 501, None, 5):
                values.append(self.value | {'profiles': [HEADER | {key: invalid}]})
        for value in values:
            with self.subTest(value=value), self.assertRaises(ProfileCatalogError) as raised:
                self.write(value)
                read_profile_catalog(self.record)
            self.assertNotIn(str(self.root), str(raised.exception))

    def test_malformed_duplicate_nonfinite_deep_and_oversized_json_is_safe(self):
        path = self.root / 'catalog.json'
        raw_cases = [b'\xff', b'{', b'{"schema_version":1,"schema_version":1,"profiles":[]}',
                     b'{"profiles":NaN}', b'[' * 2000 + b'0' + b']' * 2000,
                     b' ' * (MAX_PROFILE_CATALOG_BYTES + 1)]
        for raw in raw_cases:
            with self.subTest(size=len(raw)), self.assertRaises(ProfileCatalogError):
                path.write_bytes(raw)
                read_profile_catalog(self.record)

    def test_pinned_handle_size_bounds_reads_and_rejects_growth_or_shrink(self):
        path = self.root / 'catalog.json'
        raw = path.read_bytes()
        # A valid catalog exactly at the maximum remains accepted. Trailing
        # JSON whitespace is legal and consumes the same transport budget.
        with patch('scriptneko.game_assets.catalog.MAX_PROFILE_CATALOG_BYTES', len(raw)):
            self.assertEqual(read_profile_catalog(self.record), {'fixture:game': HEADER})
            path.write_bytes(raw + b' ')
            with self.assertRaises(ProfileCatalogError) as raised:
                read_profile_catalog(self.record)
            self.assertEqual(raised.exception.code, 'profile_catalog_limit')
        path.write_bytes(raw)
        # Model a file growing or shrinking between fstat and read on the same
        # open handle. A complete-looking prefix is never silently accepted.
        actual_stat = os.fstat
        for measured_size in (len(raw) - 1, len(raw) + 1):
            def measured_stat(descriptor):
                info = actual_stat(descriptor)
                return SimpleNamespace(st_size=measured_size, st_mode=info.st_mode)
            with self.subTest(size=measured_size), \
                 patch('scriptneko.game_assets.catalog.os.fstat',
                       side_effect=measured_stat), \
                 self.assertRaises(ProfileCatalogError):
                read_profile_catalog(self.record)

    def test_paths_cannot_escape_or_follow_reparse_links(self):
        for name in ('../catalog.json', '/catalog.json', 'C:/secret.json',
                     'a\\catalog.json', 'a//catalog.json', 'catalog.json:stream',
                     'catalog.txt', 'a/./catalog.json', 'CON.json'):
            with self.subTest(name=name), self.assertRaises(ProfileCatalogError):
                self.record['manifest']['game_profile_catalog'] = name
                read_profile_catalog(self.record)
        outside = self.root / 'outside'
        outside.mkdir()
        (outside / 'catalog.json').write_text(json.dumps(self.value))
        link = self.root / 'linked'
        if os.name == 'nt':
            import subprocess
            result = subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(outside)],
                                    capture_output=True)
            if result.returncode:
                self.skipTest('Junction creation unavailable')
        else:
            link.symlink_to(outside, target_is_directory=True)
        try:
            self.record['manifest']['game_profile_catalog'] = 'linked/catalog.json'
            with self.assertRaises(ProfileCatalogError):
                read_profile_catalog(self.record)
        finally:
            if os.name == 'nt':
                link.rmdir()
            else:
                link.unlink()

    def test_missing_file_does_not_reveal_host_paths(self):
        (self.root / 'catalog.json').unlink()
        with self.assertRaises(ProfileCatalogError) as raised:
            read_profile_catalog(self.record)
        self.assertEqual(raised.exception.code, 'profile_catalog_invalid')
        self.assertNotIn(str(self.root), str(raised.exception))

    def test_developer_generator_detects_drift_and_uses_registration_without_startup(self):
        plugin = self.root / 'fixture'
        plugin.mkdir()
        (plugin / 'plugin.json').write_text(json.dumps(dict(
            id='fixture', name='Fixture', version='1.0.0', api_version=2,
            min_sdk='2.19.0', capabilities=['game_profiles'],
            game_profiles=['fixture:game'], game_profile_catalog='catalog.json')))
        (plugin / 'plugin.py').write_text(
            'from scriptneko.sdk import GameProfile, GameSource, CodecRef, GameAssetRule\n'
            'def forbidden():\n raise AssertionError("startup executed")\n'
            'def setup(ctx):\n'
            ' ctx.on_start(forbidden)\n'
            ' ctx.register_game_profile(GameProfile("fixture:game", "1.0.0", "Registered",'
            ' "Engine", "Edition", (GameSource("source.bin", CodecRef("fixture:archive",'
            ' "1.0.0"), (GameAssetRule("*", "passthrough"),)),)))\n')
        successor = {'profile_id': 'fixture:other', 'version': '2.0.0'}
        indexed_header = HEADER | {'superseded_for_detection_by': successor}
        (plugin / 'catalog.json').write_text(json.dumps(self.value | {'profiles': [indexed_header]}))
        checked = run(self.root)
        self.assertEqual(len(checked['errors']), 1)
        self.assertIn('differs from registered profiles', checked['errors'][0])
        self.assertEqual(run(self.root, write=True)['errors'], [])
        self.assertEqual(run(self.root)['errors'], [])
        value = json.loads((plugin / 'catalog.json').read_text())
        self.assertEqual(value['profiles'], [indexed_header | {'name': 'Registered'}])
        self.assertFalse((plugin / 'plugin_data').exists())

    def test_optional_bundled_catalogs_match_actual_registration_inventory(self):
        result = run(ROOT / 'plugins')
        self.assertEqual(result['errors'], [])
        manifests = [json.loads(path.read_text(encoding='utf-8'))
                     for path in iter_plugin_manifests(ROOT / 'plugins')]
        manifests = [item for item in manifests if item.get('game_profiles')]
        # Engines and game profile packages are separately optional. A base
        # installation can intentionally have zero bundled game profiles;
        # synthetic registrations and data bundles cover nonempty catalogs.
        self.assertEqual(result['plugins'], len(manifests))
        self.assertEqual(result['profiles'], sum(len(item['game_profiles']) for item in manifests))


if __name__ == '__main__':
    unittest.main()
