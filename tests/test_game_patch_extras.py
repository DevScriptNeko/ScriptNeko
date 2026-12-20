"""Opaque custom patch files use disposable fixtures, never installed games."""
from copy import deepcopy
import os
import unittest
from zipfile import ZipFile

import test_game_patches as fixtures
from scriptneko.game_patches.embedded import inspect_executable
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.install import install_release, restore_originals
from scriptneko.game_patches.package_build import create_package
from scriptneko.game_patches.reader import checked_stream, load_release, validate_manifest


class ExtraPackageTests(unittest.TestCase):
    setUp = fixtures.PackageTests.setUp
    game = fixtures.PackageTests.game

    def extra(self, destination='tools/helper.exe', raw=b'MZ\0opaque-not-executed'):
        source = self.root / ('extra-' + str(len(list(self.root.glob('extra-*')))))
        source.write_bytes(raw)
        return {'path': destination, 'source': source, **fixtures.evidence(raw)}

    def package(self, extras):
        destination = self.root / ('custom-' + str(len(list(self.root.glob('custom-*.zip')))) + '.zip')
        result = create_package(destination, plan=self.plan, outputs=self.outputs, originals=self.originals,
                                profile=self.profile, locale='pl', branding=self.branding, extras=extras)
        folder = destination.with_suffix('')
        with ZipFile(destination) as archive:
            self.assertEqual(sorted(archive.namelist()), ['README.txt', 'ScriptNekoPatcher.exe'])
            archive.extractall(folder)
        return folder / 'ScriptNekoPatcher.exe', result

    def test_embeds_opaque_exe_nested_and_empty_files_inside_two_file_zip(self):
        extras = [self.extra(), self.extra('日本語/data/a.bin', b'\xff\0\x80'), self.extra('empty.txt', b'')]
        executable, result = self.package(extras)
        manifest = load_release(executable)
        self.assertEqual(result['changed_files'], 4)
        self.assertEqual(len(manifest['extras']), 3)
        self.assertEqual(set(inspect_executable(executable)),
                         {'patch.json', 'payload/0000.snd', 'extras/0000.bin', 'extras/0001.bin', 'extras/0002.bin'})
        for extra, item in zip(extras, manifest['extras'], strict=True):
            self.assertEqual(item['path'], extra['path'])
            with checked_stream(executable, item['payload']['path'], item['payload']) as stream:
                self.assertEqual(stream.read(), extra['source'].read_bytes())

    def test_allows_extra_only_release_with_unchanged_native_files(self):
        for output in self.outputs:
            raw = self.before[output['name']]
            output['path'].write_bytes(raw)
            output.update(fixtures.evidence(raw))
        executable, result = self.package([self.extra()])
        self.assertEqual(result['changed_files'], 1)
        self.assertTrue(all(row['payload'] is None for row in load_release(executable)['files']))

    def test_rejects_duplicate_native_parent_case_private_and_unsafe_destinations(self):
        for destination in [next(iter(self.before)), 'IMAGE.ARC', 'image.arc/file', 'data', '../bad.exe',
                            '/absolute', 'C:/bad.exe', 'bad\\file.exe', '.scriptneko/evil', 'aux.txt', 'tail.']:
            with self.subTest(destination=destination), self.assertRaises(PatchError):
                self.package([self.extra(destination)])
        for paths in [('same.txt', 'SAME.txt'), ('dir/file.txt', 'Dir/other.txt'), ('dir', 'dir/file.txt')]:
            with self.subTest(paths=paths), self.assertRaises(PatchError):
                self.package([self.extra(path) for path in paths])

    def test_changed_source_and_cancellation_publish_nothing(self):
        item = self.extra()
        item['source'].write_bytes(b'changed')
        with self.assertRaises(PatchError):
            self.package([item])
        self.assertFalse(list(self.root.glob('custom-*.zip')))
        item = self.extra()
        destination = self.root / 'cancelled.zip'

        def abort(value):
            if value['phase'] == 'extras':
                raise PatchError('aborted')

        with self.assertRaisesRegex(PatchError, 'aborted'):
            create_package(destination, plan=self.plan, outputs=self.outputs, originals=self.originals,
                           profile=self.profile, locale='en', branding=self.branding, extras=[item], on_progress=abort)
        self.assertFalse(destination.exists())

    def test_strict_manifest_and_old_runtime_cannot_hide_extras(self):
        executable, _ = self.package([self.extra()])
        manifest = load_release(executable)
        historical = deepcopy(manifest)
        historical['runtime_version'] = '1.3.0'
        self.assertEqual(validate_manifest(historical), historical)
        for mutate in [lambda value: value.update(runtime_version='1.2.0'),
                       lambda value: value['extras'][0]['payload'].update(path='extras/0001.bin'),
                       lambda value: value['extras'][0]['output'].update(size=True),
                       lambda value: value['extras'][0].update(path='image.arc')]:
            value = deepcopy(manifest)
            mutate(value)
            with self.assertRaises(PatchError):
                validate_manifest(value)

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_install_reapply_restore_overwrite_backup_and_remove_new_files(self):
        extras = [self.extra('game.exe'), self.extra('support/config/settings.ini', b'new config'),
                  self.extra('support/empty.txt', b'')]
        executable, _ = self.package(extras)
        game = self.game()
        (game / 'game.exe').write_bytes(b'old executable')
        self.assertEqual(install_release(executable, game, backup=True)['status'], 'completed')
        for item in extras:
            self.assertEqual((game / item['path']).read_bytes(), item['source'].read_bytes())
        install_release(executable, game, backup=True)
        restore_originals(executable, game)
        self.assertEqual((game / 'game.exe').read_bytes(), b'old executable')
        self.assertFalse((game / 'support/config/settings.ini').exists())
        self.assertFalse((game / 'support/empty.txt').exists())
        for name, raw in self.before.items():
            self.assertEqual((game / name).read_bytes(), raw)

    @unittest.skipUnless(os.name == 'nt', 'Native filesystem engine requires Windows')
    def test_corrupt_extra_prevents_all_game_writes(self):
        executable, _ = self.package([self.extra()])
        manifest = load_release(executable)
        from scriptneko.game_patches.embedded import _read_index
        with executable.open('rb') as stream:
            offset = _read_index(stream)['extras/0000.bin']['absolute_offset']
        with executable.open('r+b') as stream:
            stream.seek(offset)
            first = stream.read(1)
            stream.seek(offset)
            stream.write(bytes([first[0] ^ 255]))
        game = self.game()
        with self.assertRaises(PatchError):
            install_release(executable, game)
        self.assertFalse((game / '.scriptneko').exists())
        for item in manifest['files']:
            self.assertEqual(fixtures.evidence((game / item['path']).read_bytes()), item['original'])


if __name__ == '__main__':
    unittest.main()
