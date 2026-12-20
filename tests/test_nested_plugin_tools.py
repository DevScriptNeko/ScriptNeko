# SPDX-License-Identifier: GPL-3.0-only
"""Use the synthetic SDK fixture to verify nested source and flat ZIP layouts."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from scriptneko.plugin_layout import plugin_directory
from tools import materialize_narcissu_compact_profile as narcissu
from tools.package_game_plugins import build_packages, new_profile_destination

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, 'path', [str(ROOT / 'tools'), *sys.path]):
    from tools.check_manual import topic
    from tools.license_audit import component
    from tools.source_snapshot import source_files
    from tools.user_distribution import projection


class NestedPluginToolsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).absolute()
        self.plugins = self.root / 'plugins'
        self.identity = 'profile_synthetic_game'
        self.folder = self.plugins / 'games/steam-123456-synthetic-game/localization'
        shutil.copytree(ROOT / 'examples/game_plugins' / self.identity, self.folder)
        (self.folder / 'README.md').write_text('# Synthetic profile\n', encoding='utf-8')

    def test_explicit_and_default_selection_match_the_same_flat_package(self):
        default = build_packages(self.root / 'default', plugin_root=self.plugins)
        selected = build_packages(self.root / 'selected', plugin_root=self.plugins, only=[self.identity])
        self.assertEqual(default, selected)
        package, = selected['plugins']
        self.assertEqual(package['id'], self.identity)
        self.assertTrue(package['host_zip_inspected'])
        self.assertTrue(package['data_only'])
        with ZipFile(self.root / 'selected' / package['archive']) as archive:
            names = {self.identity + '/' + file.name for file in self.folder.iterdir()}
            self.assertEqual(set(archive.namelist()), names)
            self.assertEqual(archive.read(self.identity + '/profiles.json'), (self.folder / 'profiles.json').read_bytes())

    def test_engine_category_is_not_part_of_the_public_zip(self):
        pid = 'vn_synthetic_engine'
        engine = self.plugins / 'engines' / pid
        shutil.copytree(ROOT / 'examples/game_plugins' / pid, engine)
        (engine / 'README.md').write_text('# Synthetic engine\n', encoding='utf-8')
        result = build_packages(self.root / 'out', plugin_root=self.plugins, only=[pid])
        package, = result['plugins']
        self.assertTrue(package['host_zip_inspected'])
        self.assertFalse(package['data_only'])
        with ZipFile(self.root / 'out' / package['archive']) as archive:
            self.assertTrue(all(name.startswith(pid + '/') for name in archive.namelist()))
            self.assertEqual(archive.read(pid + '/plugin.py'), (engine / 'plugin.py').read_bytes())

    def test_local_materialization_cannot_shadow_bundled_profiles(self):
        with self.assertRaises(FileExistsError):
            new_profile_destination(self.plugins, self.identity)
        self.assertEqual(new_profile_destination(self.plugins, 'profile_owned'), self.plugins / 'profile_owned')

    def test_duplicate_identity_fails_before_publication(self):
        shutil.copytree(self.folder, self.plugins / self.identity)
        with self.assertRaises(ValueError):
            build_packages(self.root / 'out', plugin_root=self.plugins, only=[self.identity])
        self.assertFalse((self.root / 'out').exists())

    def test_nested_profile_is_selected_by_id_and_stays_data_only(self):
        with self.assertRaises(ValueError):
            build_packages(self.root / 'out', plugin_root=self.plugins, only=['profile_localization'])
        (self.folder / 'plugin.py').write_text('raise AssertionError()\n', encoding='utf-8')
        with self.assertRaises(ValueError):
            build_packages(self.root / 'out', plugin_root=self.plugins, only=[self.identity])
        self.assertFalse((self.root / 'out').exists())

    def test_narcissu_materializer_uses_only_the_pinned_revisions(self):
        source = plugin_directory(ROOT / 'plugins', narcissu.PARENT.partition(':')[0])
        target = self.plugins / 'games/steam-264380-narcissu/voices-en'
        target.mkdir(parents=True)
        shutil.copyfile(source / 'plugin.json', target / 'plugin.json')
        path = target / 'profiles.json'
        data = json.loads((source / 'profiles.json').read_bytes())
        data['profiles'].append({'version': '199.0.0'})
        path.write_text(json.dumps(data), encoding='utf-8')
        with patch.object(narcissu, 'ROOT', self.root):
            self.assertEqual(narcissu.recipe()['profile_id'], narcissu.PROFILE[0])
            data['profiles'][1]['name'] = 'Unreviewed mutation'
            path.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'profile changed'):
                narcissu.recipe()

    def test_release_and_audit_keep_the_profile_directory(self):
        relative = self.folder.relative_to(self.root)
        notice = (relative / 'LICENSE').as_posix()
        manifest = {'files': [notice], 'trees': {'plugins': ['.md', '.json']}}
        (self.root / 'source-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
        files = {path.relative_to(self.root).as_posix(): '' for path in source_files(self.root)}
        expected = {path.relative_to(self.root).as_posix() for path in self.folder.iterdir()}
        self.assertEqual(projection(self.root, files), {name: name for name in expected})
        for name in expected:
            self.assertEqual(component(Path(name)), relative.as_posix())
            self.assertEqual(topic(name), 'development/game-plugins.md')
