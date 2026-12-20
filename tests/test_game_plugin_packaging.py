"""Owned tiny plugin sources; packaging never imports their executable code."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from scriptneko.sdk import CodecRef, GameAssetRule, GameProfile, GameSource, profile_to_dict
from tools import package_game_plugins
from tools.package_game_plugins import build_packages, RECEIPT


class GamePluginPackagingTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).absolute()
        self.plugins = self.root / 'plugins'
        self.plugins.mkdir()
        self.folder = self.plugins / 'vn_owned'
        self.folder.mkdir()
        self.manifest = {'id': 'vn_owned', 'name': 'Owned synthetic codec', 'version': '1.0.0',
                         'api_version': 2, 'min_sdk': '2.20.0', 'capabilities': ['archive_codecs'],
                         'archive_codecs': ['vn_owned:raw'], 'entrypoint': 'plugin.py',
                         'enabled_by_default': False}
        self.license = b'Own synthetic license notice; preserve these bytes.\r\n'
        self.write('plugin.json', json.dumps(self.manifest).encode())
        self.write('plugin.py', b'raise AssertionError("Packaging must never import this source")\n')
        self.write('README.md', b'# Owned synthetic source fixture\n')
        self.write('LICENSE', self.license)
        self.enterContext(patch('plugin_manager.PluginManager.load', side_effect=AssertionError('No plugin load')))
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No HTTP')))

    def write(self, name, raw):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    def build(self, name='delivery', only=None):
        return build_packages(self.root / name, plugin_root=self.plugins, only=only)

    def profile(self):
        folder = self.plugins / 'profile_owned'
        folder.mkdir()
        profile = GameProfile('profile_owned:edition', '1.0.0', 'Owned synthetic game',
                              'Owned synthetic codec', 'Synthetic edition',
                              (GameSource('own.dat', CodecRef('vn_owned:raw', '1.0.0'),
                                          (GameAssetRule('*', 'passthrough'),)),))
        manifest = {'id': 'profile_owned', 'name': 'Owned synthetic profile', 'version': '1.0.0',
                    'api_version': 2, 'min_sdk': '2.20.0', 'capabilities': ['game_profiles'],
                    'game_profiles': [profile.profile_id], 'game_profiles_file': 'profiles.json',
                    'game_profile_catalog': 'profile-catalog.json', 'enabled_by_default': False}
        catalog = {'schema_version': 1, 'profiles': [{key: getattr(profile, key)
                   for key in ('profile_id', 'version', 'name', 'engine', 'edition')}]}
        files = {'plugin.json': json.dumps(manifest).encode(),
                 'profiles.json': json.dumps({'schema_version': 1, 'profiles': [profile_to_dict(profile)]}).encode(),
                 'profile-catalog.json': json.dumps(catalog).encode(), 'README.md': b'# Own inert data\n',
                 'LICENSE': self.license}
        for name, raw in files.items():
            (folder / name).write_bytes(raw)
        return folder, catalog

    def test_codec_license_receipt_and_host_roundtrip_without_execution(self):
        with patch('tools.package_game_plugins.inspect_archive', wraps=__import__(
                'scriptneko.adapters.plugin_packages', fromlist=['inspect_archive']).inspect_archive) as inspect:
            result = self.build()
        inspect.assert_called_once()
        self.assertFalse(result['published'])
        self.assertFalse(result['plugin_code_executed'])
        item, = result['plugins']
        self.assertEqual((item['id'], item['version'], item['capabilities']),
                         ('vn_owned', '1.0.0', ['archive_codecs']))
        payload = (self.root / 'delivery' / item['archive']).read_bytes()
        self.assertEqual((len(payload), sha256(payload).hexdigest()), (item['size'], item['sha256']))
        with ZipFile(BytesIO(payload)) as archive:
            self.assertEqual(archive.read('vn_owned/LICENSE'), self.license)
            self.assertEqual(set(archive.namelist()), {'vn_owned/' + entry['path'] for entry in item['files']})
            for entry in item['files']:
                raw = archive.read('vn_owned/' + entry['path'])
                self.assertEqual((len(raw), sha256(raw).hexdigest()), (entry['size'], entry['sha256']))
        self.assertEqual(json.loads((self.root / 'delivery' / RECEIPT).read_text()), result)

    def test_reviewed_renpy_resources_are_allowed_only_at_the_declared_codec_root(self):
        names = ('kindred_residual_ui_catalogue.json', 'sekimeiya_choice_locations.json')
        for name in names:
            self.write(name, b'{}')
        with self.assertRaisesRegex(ValueError, 'outside the source allowlist'):
            self.build('not-renpy')
        renamed = self.plugins / 'vn_renpy_container'
        self.folder.rename(renamed)
        self.folder = renamed
        self.manifest.update(id='vn_renpy_container', archive_codecs=['vn_renpy_container:test'])
        self.write('plugin.json', json.dumps(self.manifest).encode())
        package, = self.build('renpy-reviewed')['plugins']
        self.assertTrue(set(names) <= {entry['path'] for entry in package['files']})
        self.write('unreviewed.json', b'{}')
        with self.assertRaisesRegex(ValueError, 'outside the source allowlist'):
            self.build('renpy-unreviewed')

    def test_system4_scope_allowed_only_for_the_codec_at_its_root(self):
        scope = 'joint_ain_scope.json'
        self.write(scope, b'{}')
        with self.assertRaisesRegex(ValueError, 'outside the source allowlist'):
            self.build('other-codec')
        name = 'vn_alicesoft_system4'
        self.folder = self.folder.rename(self.plugins / name)
        self.manifest.update(id=name, archive_codecs=[name + ':test'])
        self.write('plugin.json', json.dumps(self.manifest).encode())
        package, = self.build('approved-scope')['plugins']
        self.assertIn(scope, {item['path'] for item in package['files']})
        self.write('nested/' + scope, b'{}')
        with self.assertRaisesRegex(ValueError, 'outside the source allowlist'):
            self.build('wrong-path')

    def test_inert_profile_and_catalog_are_packaged_without_python(self):
        self.profile()
        result = self.build(only=['profile_owned'])
        item, = result['plugins']
        self.assertTrue(item['data_only'])
        self.assertEqual({entry['path'] for entry in item['files']},
                         {'plugin.json', 'profiles.json', 'profile-catalog.json', 'README.md', 'LICENSE'})
        self.assertFalse(any(entry['path'].endswith('.py') for entry in item['files']))

    def test_exact_reference_mit_notice_is_retained_verbatim_without_arbitrary_text_files(self):
        notice = b'MIT License\r\nOwned upstream attribution; preserve exact bytes.\r\n'
        self.write('REFERENCE-MIT.txt', notice)
        item, = self.build('retained-notice')['plugins']
        with ZipFile(self.root / 'retained-notice' / item['archive']) as archive:
            self.assertEqual(archive.read('vn_owned/REFERENCE-MIT.txt'), notice)
            self.assertEqual(archive.read('vn_owned/LICENSE'), self.license)
        for name in ('game.txt', 'other-MIT.txt', 'nested/REFERENCE-MIT.txt'):
            with self.subTest(name=name):
                self.write(name, b'Owned fixture outside the explicit notice allowlist')
                with self.assertRaisesRegex(ValueError, 'outside the source allowlist'):
                    self.build('refused-notice')
                self.assertFalse((self.root / 'refused-notice').exists())
                path = self.folder / name
                path.unlink()
                if path.parent != self.folder:
                    path.parent.rmdir()

    def test_resource_codec_namespace_uses_same_static_host_verified_package_path(self):
        renamed = self.plugins / 'resource_owned'
        self.folder.rename(renamed)
        self.folder = renamed
        self.manifest.update(id='resource_owned', archive_codecs=['resource_owned:raw'])
        self.write('plugin.json', json.dumps(self.manifest).encode())
        default = self.build('default-resource')
        explicit = self.build('explicit-resource', only=['resource_owned'])
        self.assertEqual(default, explicit)
        item, = default['plugins']
        self.assertEqual(item['id'], 'resource_owned')
        self.assertFalse(item['data_only'])
        self.assertTrue(item['host_zip_inspected'])
        self.assertFalse(default['plugin_code_executed'])
        with ZipFile(self.root / 'default-resource' / item['archive']) as archive:
            self.assertEqual(archive.read('resource_owned/LICENSE'), self.license)
            self.assertIn('resource_owned/plugin.py', archive.namelist())
        self.write('state.json', b'{}')
        with self.assertRaises(ValueError):
            self.build('forbidden-resource-file', only=['resource_owned'])
        self.assertFalse((self.root / 'forbidden-resource-file').exists())
        (self.folder / 'state.json').unlink()
        with patch('tools.package_game_plugins.MAX_PLUGIN_BYTES', 8), self.assertRaises(ValueError):
            self.build('oversized-resource', only=['resource_owned'])
        self.assertFalse((self.root / 'oversized-resource').exists())

    def test_resource_namespace_cannot_package_noncodec_capabilities(self):
        manifest = dict(self.manifest, id='resource_owned', capabilities=['game_profiles'],
                        game_profiles=['resource_owned:game'])
        manifest.pop('archive_codecs')
        with self.assertRaisesRegex(ValueError, 'may declare only'):
            package_game_plugins._manifest(json.dumps(manifest).encode(), 'resource_owned')

    def test_default_selection_does_not_read_or_package_utility_plugins(self):
        utility = self.plugins / 'some_utility'
        utility.mkdir()
        (utility / '.env').write_bytes(b'Owned private fixture, never release')
        result = self.build()
        self.assertEqual([item['id'] for item in result['plugins']], ['vn_owned'])
        self.assertEqual((utility / '.env').read_bytes(), b'Owned private fixture, never release')

    def test_assets_reference_and_hidden_private_paths_are_rejected_without_output(self):
        for name in ('assets/own.png', 'ref/own.py', '.env', '.hidden/own.md', 'secrets.json', 'config.json'):
            with self.subTest(name=name):
                self.write(name, b'Owned fixture excluded from release')
                with self.assertRaises(ValueError):
                    self.build()
                self.assertFalse((self.root / 'delivery').exists())
                path = self.folder / name
                path.unlink()
                if path.parent != self.folder:
                    path.parent.rmdir()

    def test_unexpected_json_and_binary_or_renamed_binary_are_rejected(self):
        for name, raw in (('state.json', b'{}'), ('own.dll', b'own fixture'),
                          ('own.py', b'MZ\0own fixture'), ('own.md', b'\xff\xfe')):
            with self.subTest(name=name):
                self.write(name, raw)
                with self.assertRaises(ValueError):
                    self.build()
                self.assertFalse((self.root / 'delivery').exists())
                (self.folder / name).unlink()

    def test_generated_bytecode_is_omitted_without_reading_it(self):
        self.write('__pycache__/own.pyc', b'\0own generated bytecode fixture')
        result = self.build()
        self.assertFalse(any('__pycache__' in item['path'] for item in result['plugins'][0]['files']))

    def test_symlink_or_windows_junction_is_rejected(self):
        outside = self.root / 'private'
        outside.mkdir()
        (outside / 'own.py').write_bytes(b'Own excluded linked file')
        link = self.folder / 'linked'
        try:
            link.symlink_to(outside, target_is_directory=True)
        except OSError:
            if os.name != 'nt':
                self.skipTest('Symbolic links are unavailable')
            made = subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(outside)],
                                  capture_output=True, check=False)
            if made.returncode:
                self.skipTest('Neither symlinks nor Windows junctions are available')
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse((self.root / 'delivery').exists())

    def test_bad_ids_and_path_traversal_never_select_sources(self):
        for value in ('../vn_owned', 'vn_owned/../../private', 'some_utility', '/vn_owned', 'resource_',
                      'vn_owned\\child', 'https://example.invalid/plugin.zip'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.build(only=[value])
        self.assertFalse((self.root / 'delivery').exists())

    def test_hard_linked_source_is_rejected(self):
        outside = self.root / 'own-outside.py'
        outside.write_bytes(b'Own linked source fixture')
        os.link(outside, self.folder / 'linked.py')
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse((self.root / 'delivery').exists())

    def test_existing_destination_and_receipt_are_not_overwritten(self):
        destination = self.root / 'delivery'
        destination.mkdir()
        path = destination / RECEIPT
        path.write_bytes(b'Own existing receipt')
        with self.assertRaises(ValueError):
            self.build()
        self.assertEqual(path.read_bytes(), b'Own existing receipt')
        self.assertEqual(list(destination.iterdir()), [path])

    def test_write_failure_leaves_no_published_batch_or_private_stage(self):
        with patch('tools.package_game_plugins.os.fsync', side_effect=OSError('Owned simulated disk failure')):
            with self.assertRaises(OSError):
                self.build()
        self.assertFalse((self.root / 'delivery').exists())
        self.assertEqual(list(self.root.iterdir()), [self.plugins])

    def test_late_destination_collision_cannot_replace_even_an_empty_directory(self):
        publish = package_game_plugins._publish_stage
        for name, populated in (('raced-empty', False), ('raced-populated', True)):
            destination = self.root / name
            def race(stage, target):
                self.assertFalse(target.exists())
                target.mkdir()
                if populated:
                    (target / 'owned-existing.md').write_bytes(b'Own preexisting data')
                publish(stage, target)
            with self.subTest(populated=populated), patch('tools.package_game_plugins._publish_stage', side_effect=race):
                with self.assertRaises(OSError):
                    self.build(name)
            expected = ['owned-existing.md'] if populated else []
            self.assertEqual(sorted(path.name for path in destination.iterdir()), expected)
            if populated:
                self.assertEqual((destination / 'owned-existing.md').read_bytes(), b'Own preexisting data')
            self.assertFalse(any(path.name.startswith('.game-plugin-packages-') for path in self.root.iterdir()))

    def test_license_required_and_profile_code_or_stale_catalog_rejected(self):
        (self.folder / 'LICENSE').unlink()
        with self.assertRaises(ValueError):
            self.build()
        folder, catalog = self.profile()
        (folder / 'plugin.py').write_bytes(b'raise AssertionError("Inert profiles cannot contain code")')
        with self.assertRaises(ValueError):
            self.build(only=['profile_owned'])
        (folder / 'plugin.py').unlink()
        catalog['profiles'][0]['edition'] = 'Different synthetic edition'
        (folder / 'profile-catalog.json').write_text(json.dumps(catalog), encoding='utf-8')
        with self.assertRaises(ValueError):
            self.build(only=['profile_owned'])
        self.assertFalse((self.root / 'delivery').exists())

    def test_count_and_byte_limits_fail_before_destination_creation(self):
        for constant, value in (('MAX_FILE_BYTES', 8), ('MAX_FILES', 2), ('MAX_PLUGIN_BYTES', 8),
                                ('MAX_BATCH_BYTES', 8)):
            with self.subTest(constant=constant), patch('tools.package_game_plugins.' + constant, value):
                with self.assertRaises(ValueError):
                    self.build()
                self.assertFalse((self.root / 'delivery').exists())

    def test_identical_inputs_produce_identical_archives_and_receipts(self):
        first = self.build('first')
        second = self.build('second')
        self.assertEqual(first, second)
        filename = first['plugins'][0]['archive']
        self.assertEqual((self.root / 'first' / filename).read_bytes(), (self.root / 'second' / filename).read_bytes())


if __name__ == '__main__':
    unittest.main()
