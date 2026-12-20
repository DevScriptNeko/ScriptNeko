# SPDX-License-Identifier: GPL-3.0-only
"""FLOWERS Summer combined recipe. Uses bundled metadata and synthetic traces only."""
from pathlib import Path
import json
import unittest

from plugins.vn_innocent_grey import flowers_summer_opening as movie
from scriptneko.adapters import game_patch_flowers_summer as adapter
from scriptneko.adapters.game_library_profile_selection import superseded_selections
from scriptneko.game_assets.catalog import read_profile_catalog, HEADER_FIELDS
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.sdk import GameAssetError, profile_to_dict
from tests.profile_paths import plugin_path


class CombinedSummerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        owner = adapter.COMBINED_PROFILE[0].partition(':')[0]
        path = plugin_path(Path(__file__).resolve().parents[1] / 'plugins', owner)
        manifest = json.loads((path / 'plugin.json').read_bytes())
        cls.records = {owner: dict(path=path, manifest=manifest)}
        cls.headers = read_profile_catalog(cls.records[owner])
        cls.rows = {p.version: profile_to_dict(p) for p in read_profile_bundle(path, manifest)}

    def test_exact_sources_and_catalog_headers(self):
        combined = self.rows['1.6.0']
        self.assertEqual((combined['profile_id'], combined['version']), adapter.COMBINED_PROFILE)
        for key in HEADER_FIELDS:
            self.assertEqual(combined[key], self.headers[combined['profile_id']][key])
        self.assertEqual(combined['sources'][:4], self.rows['1.5.0']['sources'])
        self.assertEqual(combined['sources'][1:], self.rows['1.3.0']['sources'][1:])
        self.assertEqual(combined['sources'][0]['rules'][0]['codec']['codec_id'],
                         'vn_innocent_grey:summer-history-voice-channels')
        self.assertEqual(combined['sources'][-1]['archive']['config'], movie.EXPANDED_CONFIG)

    def test_auto_selection_and_legacy_fallback(self):
        matches = {v: (row['profile_id'], v, '', frozenset((s['name'], s['sha256']) for s in row['sources']))
                   for v, row in self.rows.items() if v in ('1.0.0', '1.2.0', '1.3.0', '1.4.0', '1.5.0', '1.6.0')}
        self.assertEqual(len(matches), 6)
        self.assertEqual(set(matches) - superseded_selections(matches, self.records), {'1.6.0'})
        latest = matches.pop('1.6.0')
        self.assertEqual(set(matches) - superseded_selections(matches, self.records), {'1.3.0'})
        matches['1.6.0'] = (*latest[:2], 'other', latest[3])
        self.assertEqual(set(matches) - superseded_selections(matches, self.records), {'1.3.0', '1.6.0'})

    def test_opening_windows_retain_protected_frames_and_audio(self):
        self.assertEqual(adapter.VARIANTS[adapter.COMBINED_PROFILE], movie.EXPANDED_CONFIG['variant'])
        self.assertEqual(adapter.VARIANTS[adapter.EXPANDED_PROFILE], movie.EXPANDED_CONFIG['variant'])
        self.assertEqual(adapter.VARIANTS[adapter.PROFILE], movie.CONFIG['variant'])
        self.assertEqual(adapter.EXPANDED_DISPLAY_EDITABLE, movie.EXPANDED_EDITABLE)
        self.assertEqual(len(adapter.EXPANDED_DISPLAY_EDITABLE), 17)
        original = [b'0,0,0,1,1,a'] * 3240 + [b'1,0,0,1,1,a'] * 4500
        changed = original.copy()
        changed[927] = b'0,0,0,1,1,b'
        adapter.compare_traces(original, changed, editable=adapter.EXPANDED_DISPLAY_EDITABLE)
        with self.assertRaises(GameAssetError):
            adapter.compare_traces(original, changed)
        for i in (2126, 2153, 3240):
            with self.subTest(frame=i), self.assertRaises(GameAssetError):
                invalid = changed.copy()
                invalid[i] = invalid[i][:-1] + b'b'
                adapter.compare_traces(original, invalid, editable=adapter.EXPANDED_DISPLAY_EDITABLE)
