# SPDX-License-Identifier: GPL-3.0-only
"""Discovery checks with synthetic, self-contained profiles. No game files."""
from importlib.util import find_spec
import json
import shutil
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from config import Config
from plugin_manager import PluginManager
from plugin_manifest import read_manifest, validate_manifest
from scriptneko.plugin_layout import (PLUGIN_CATEGORIES, category_directories, plugin_directories,
                                      plugin_directory)

EXAMPLE = Path(__file__).resolve().parents[1] / 'examples/game_plugins/profile_synthetic_game'


def put_profile(folder, provider):
    folder.mkdir(parents=True)
    for name in ('plugin.json', 'profiles.json'):
        text = (EXAMPLE / name).read_text(encoding='utf-8')
        (folder / name).write_text(text.replace('profile_synthetic_game', provider), encoding='utf-8')


class GroupedProfileTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.plugins = self.home / 'plugins'
        self.game = self.plugins / 'games/steam-12345-example'

    def discover(self):
        config = {'PLUGINS': {'profile_example_ui': {'enabled': True}}}
        manager = PluginManager(self.plugins, config_getter=lambda: config,
                                data_root=self.home / 'data/plugin_data')
        self.addCleanup(manager.shutdown)
        return manager

    def put_engine(self, directory):
        shutil.copytree(EXAMPLE.parent / 'vn_synthetic_engine', directory)

    def test_bundled_categories_keep_ids_and_separate_installed_plugins(self):
        pid = 'vn_synthetic_engine'
        package = self.plugins / 'engines' / pid
        self.put_engine(package)
        self.put_engine(self.plugins / 'other' / pid)
        self.put_engine(self.plugins / 'tools/archive' / pid)
        self.put_engine(self.home / 'data/plugins/engines' / pid)
        manager = self.discover()
        self.assertEqual(manager.discovery_errors, [])
        self.assertEqual(list(manager.records), [pid])
        self.assertFalse(manager.records[pid]['installed'])
        self.assertIn(pid + ':text', manager.load(pid).formats)
        self.assertEqual(plugin_directory(self.plugins, pid), package)
        self.assertEqual(plugin_directories(self.plugins), {pid: package})

    def test_discovery_rejects_mismatched_names_data_and_hardlinks_in_categories(self):
        self.put_engine(self.plugins / 'ai/wrong')
        put_profile(self.plugins / 'tools/profile_test', 'profile_test')
        engine = self.plugins / 'resources/vn_synthetic_engine'
        self.put_engine(engine)
        (self.home / 'alias.json').hardlink_to(engine / 'plugin.json')
        manager = self.discover()
        self.assertFalse(manager.records)
        self.assertEqual(len(manager.discovery_errors), 3)
        with self.assertRaises(ValueError):
            plugin_directory(self.plugins, 'vn_synthetic_engine')

    def test_legacy_flat_and_grouped_duplicate_ids_are_rejected(self):
        pid = 'vn_synthetic_engine'
        self.put_engine(self.plugins / pid)
        self.put_engine(self.plugins / 'engines' / pid)
        manager = self.discover()
        self.assertEqual(list(manager.records), [pid])
        self.assertEqual(len(manager.discovery_errors), 1)
        for lookup in (plugin_directories, lambda root: plugin_directory(root, pid)):
            with self.assertRaisesRegex(ValueError, 'Duplicate'):
                lookup(self.plugins)

    def test_bundled_python_paths_match_categories(self):
        import plugins
        root = Path(__file__).resolve().parents[1] / 'plugins'
        search_paths = {Path(path) for path in plugins.__path__ if Path(path).parent == root}
        self.assertEqual(search_paths, set(category_directories(root)))
        for category in PLUGIN_CATEGORIES:
            folder = root / category
            for manifest in folder.glob('*/plugin.json'):
                pid = manifest.parent.name
                with self.subTest(plugin=pid):
                    spec = find_spec('plugins.' + pid)
                    self.assertIn(manifest.parent, [Path(p) for p in spec.submodule_search_locations])

    def test_siblings_stay_independent_and_flat_install_still_works(self):
        put_profile(self.game / 'ui', 'profile_example_ui')
        put_profile(self.game / 'fonts', 'profile_example_fonts')
        put_profile(self.home / 'data/plugins/profile_added', 'profile_added')
        put_profile(self.home / 'data/plugins/games/local-example/code', 'profile_unexpected')
        manager = self.discover()
        self.assertEqual(manager.discovery_errors, [])
        self.assertEqual(set(manager.records), {'profile_example_ui', 'profile_example_fonts', 'profile_added'})
        self.assertTrue(manager.enabled('profile_example_ui'))
        self.assertFalse(manager.enabled('profile_example_fonts'))
        self.assertTrue(manager.records['profile_added']['installed'])
        self.assertFalse(manager.records['profile_example_ui']['installed'])
        self.assertIsNone(manager.records['profile_example_ui']['state'])
        self.assertEqual(plugin_directory(self.plugins, 'profile_example_fonts'), self.game / 'fonts')
        self.assertEqual(list(manager.load('profile_example_ui').game_profiles), ['profile_example_ui:demo'])

    def test_discovery_validates_once_and_installation_checks_current_manifest_and_bytes(self):
        package = self.game / 'ui'
        put_profile(package, 'profile_example_ui')
        with patch('plugin_manager.validate_manifest', wraps=validate_manifest) as validate:
            manager = self.discover()
            self.assertEqual(manager.discovery_errors, [])
            validate.assert_called_once_with(read_manifest(package / 'plugin.json'))
            manager.load('profile_example_ui')
            self.assertEqual(validate.call_count, 2)

        installed = self.home / 'data/plugins/profile_added'
        put_profile(installed, 'profile_added')
        manifest = read_manifest(installed / 'plugin.json')
        with self.assertRaisesRegex(ValueError, 'min_sdk'):
            manager.add_package_record(installed, manifest | {'min_sdk': '2.0.0'})
        profile = installed / 'profiles.json'
        original = profile.read_bytes()
        profile.write_bytes(b'!' * len(original))
        with self.assertRaises(ValueError):
            manager.add_package_record(installed, manifest)
        self.assertNotIn('profile_added', manager.records)
        profile.write_bytes(original)
        manager.add_package_record(installed, manifest)
        self.assertTrue(manager.records['profile_added']['installed'])

    def test_discovery_rejects_changed_installation_root_before_publication(self):
        manager = self.discover()
        put_profile(manager.install_root / 'profile_added', 'profile_added')
        original = Path.resolve

        def moved(path, *args, **kwargs):
            if path == manager.install_root:
                return self.home / 'moved'
            return original(path, *args, **kwargs)

        with patch.object(Path, 'resolve', moved):
            manager.discover()
        self.assertNotIn('profile_added', manager.records)
        self.assertEqual(len(manager.discovery_errors), 1)

    def test_only_direct_data_bundles_allowed(self):
        put_profile(self.game / 'localization', 'profile_valid')
        put_profile(self.game / 'localization/backup', 'profile_hidden')
        put_profile(self.plugins / 'games/notstandard/text', 'profile_malformed')
        put_profile(self.game / 'bad_name', 'profile_bad_name')
        put_profile(self.game / 'code', 'profile_code')
        code = self.game / 'code'
        manifest = json.loads((code / 'plugin.json').read_bytes())
        del manifest['game_profiles_file']
        manifest['entrypoint'] = 'plugin.py'
        (code / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
        (code / 'plugin.py').write_text('raise RuntimeError("never imported")', encoding='utf-8')
        manager = self.discover()
        self.assertEqual(set(manager.records), {'profile_valid'})
        self.assertEqual(len(manager.discovery_errors), 3)
        with self.assertRaises(ValueError):
            plugin_directories(self.plugins)

    def test_live_and_saved_flags_only_allow_legacy_ids_for_bundled_profiles(self):
        bundled = 'profile_milk_inside_graphics'
        installed = 'profile_highway_blossoms_graphics'
        put_profile(self.game / 'ui', bundled)
        put_profile(self.home / 'data/plugins' / installed, installed)
        config = Config(self.home / 'config.json')
        manager = PluginManager(self.plugins, config_getter=lambda: config,
                                data_root=self.home / 'data/plugin_data')
        self.addCleanup(manager.shutdown)
        self.assertTrue(manager.records[installed]['installed'])
        flags = {'profile_gierki_milk_inside_graphics': {'enabled': True},
                 'profile_gierki_highway_blossoms_graphics': {'enabled': True}}
        for override in (None, {}, {'enabled': False}, {'enabled': True}):
            with self.subTest(override=override):
                if override is not None:
                    flags[bundled] = override
                self.assertTrue(config.update({'PLUGINS': flags}))
                for snapshot in (None, config.get_all()):
                    self.assertEqual(manager.enabled(bundled, snapshot),
                                     override is None or override.get('enabled', False))
                    self.assertFalse(manager.enabled(installed, snapshot))

    def test_duplicate_provider_is_not_registered_twice(self):
        put_profile(self.game / 'ui', 'profile_same')
        put_profile(self.plugins / 'games/local-another/fonts', 'profile_same')
        manager = self.discover()
        self.assertEqual(set(manager.records), {'profile_same'})
        self.assertEqual(len(manager.discovery_errors), 1)
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            plugin_directories(self.plugins)

    def test_invalid_flat_name_and_linked_group_manifest_are_rejected(self):
        put_profile(self.plugins / 'wrong', 'profile_wrong')
        part = self.game / 'ui'
        put_profile(part, 'profile_example_ui')
        (self.home / 'hard-link.json').hardlink_to(part / 'plugin.json')
        manager = self.discover()
        self.assertEqual(manager.records, {})
        self.assertEqual(len(manager.discovery_errors), 2)
        with self.assertRaises(ValueError):
            plugin_directories(self.plugins)

    def test_no_local_library_labels_in_bundled_packages(self):
        # The base distribution may omit all game packages.
        root = Path(__file__).resolve().parents[1] / 'plugins'
        for pid, path in plugin_directories(root).items():
            if not pid.startswith('profile_'):
                continue
            with self.subTest(provider=pid):
                self.assertEqual(path.parent.parent, root / 'games')
                self.assertNotIn('gierki', pid)
                self.assertNotIn('gierki', path.relative_to(root).as_posix())

