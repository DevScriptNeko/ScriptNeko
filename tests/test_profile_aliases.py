"""Backwards compatibility for grouped declarative game profiles."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from plugin_manager import PluginManager
from scriptneko.adapters.plugin_administration import PluginAdministrationAdapter
from scriptneko.adapters.plugin_packages import _already_registered
from scriptneko.game_assets import (CodecRef, GameAssetError, GameAssetRegistry, GameAssetRule,
                                    GameProfile, GameSource, profile_to_dict)
from scriptneko.game_assets.profile_ids import canonical_profile_id, legacy_profile_id
from scriptneko.game_patches import caffeine_camera_rpa_stock, distant_exact_delta, distant_runtime_resource


PID = 'profile_milk_inside_graphics'
OLD = 'profile_gierki_milk_inside_graphics'
RECIPE = ':windows-en'


class ProfileAliasTests(unittest.TestCase):
    def test_exact_provider_matching_only(self):
        for suffix in ('', RECIPE, ':profile_gierki_milk_inside_graphics'):
            self.assertEqual(canonical_profile_id(OLD + suffix), PID + suffix)
            self.assertEqual(legacy_profile_id(PID + suffix), OLD + suffix)
        for other in (None, '', OLD + '_extra', 'profile_gierki_third_party:windows',
                      'profile_third_party:windows', 'engine:' + OLD):
            self.assertEqual(legacy_profile_id(other), other)
            self.assertEqual(canonical_profile_id(other), other)

    def test_saved_snapshot_and_enablement_survive_without_duplicate_listing(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        part = root / 'bundled/games/local-example/graphics'
        part.mkdir(parents=True)
        profile = GameProfile(PID + RECIPE, '1.0.0', 'Example', 'Example', 'Windows', (
            GameSource('scene.bin', CodecRef('example:archive', '1.0.0'),
                       (GameAssetRule('*', 'passthrough'),)),))
        manifest = dict(id=PID, name='Synthetic profiles', version='1.0.0',
                        api_version=2, min_sdk='2.20.0', capabilities=['game_profiles'],
                        enabled_by_default=False, game_profiles=[profile.profile_id],
                        game_profiles_file='profiles.json')
        (part / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
        (part / 'profiles.json').write_text(json.dumps(
            dict(schema_version=1, profiles=[profile_to_dict(profile)])), encoding='utf-8')
        saved = dict(profile_to_dict(profile), profile_id=OLD + RECIPE)
        config = {'SECRET_KEY': 'fixture', 'PLUGINS': {OLD: {'enabled': True}}}
        manager = PluginManager(root / 'bundled', data_root=root / 'data/plugin_data',
                                config_getter=lambda: deepcopy(config))
        self.addCleanup(manager.shutdown)
        self.assertFalse(manager.discovery_errors)
        self.assertTrue(_already_registered(manager.records, OLD))
        self.assertTrue(manager.enabled(PID))
        registry = GameAssetRegistry()
        manager.register_game_assets(registry)
        self.assertEqual(profile_to_dict(registry.get_profile(OLD + RECIPE, '1.0.0')), saved)
        self.assertEqual(registry.list_profiles(), (profile,))
        with self.assertRaises(GameAssetError):
            registry.get_profile(OLD + RECIPE, '1.0.1')
        with self.assertRaises(GameAssetError):
            registry.get_profile(OLD + ':other')
        admin = PluginAdministrationAdapter(manager, None)
        first = admin._snapshot(config, PID)[0]
        self.assertEqual(admin._profile_record(OLD + RECIPE)[0], PID + RECIPE)
        config['PLUGINS'][PID] = admin.prepare(PID, {'enabled': False})
        self.assertNotEqual(admin._snapshot(config, PID)[0], first)
        self.assertFalse(manager.enabled(PID))
        self.assertTrue(config['PLUGINS'][OLD]['enabled'])
        self.assertFalse(registry.list_profiles())
        with self.assertRaises(GameAssetError):
            registry.get_profile(OLD + RECIPE)

    def test_patch_guards_retain_exact_recipe_and_version(self):
        current, version = caffeine_camera_rpa_stock.PROFILE
        for pid in (current, legacy_profile_id(current)):
            self.assertTrue(caffeine_camera_rpa_stock.matches(dict(profile_id=pid, version=version)))
            self.assertFalse(caffeine_camera_rpa_stock.matches(dict(profile_id=pid, version='1.0.0')))
            self.assertFalse(caffeine_camera_rpa_stock.matches(dict(profile_id=pid + '-extra', version=version)))

    def test_frozen_stock_copy_recipe_accepts_current_provider(self):
        delta = distant_exact_delta
        source = dict(delta.STOCK, name=delta.SOURCE, path=delta.SOURCE)
        outputs = {delta.SOURCE: dict(size=source['size'] + 1, stock_exact_extents=((0, 0, 1),))}
        for identity in (delta.PROFILE_ID, canonical_profile_id(delta.PROFILE_ID)):
            profile = dict(profile_id=identity, version=delta.PROFILE_VERSION)
            self.assertTrue(distant_runtime_resource.selected(profile, {'files': [source]}, outputs))
            self.assertEqual(profile['profile_id'], identity)
