"""Operation-local read authority, disposable owned Windows files only."""
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scriptneko.game_application import native
from scriptneko.game_library import paths
from scriptneko.game_patches import install


def digest(raw):
    return {'size': len(raw), 'sha256': sha256(raw).hexdigest()}


@unittest.skipUnless(os.name == 'nt', 'Windows sharing and NT-relative authority')
class NativeReadScopeTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.root = self.base / 'game'
        self.root.mkdir()
        (self.root / 'nested').mkdir()
        self.first = self.root / 'first.bin'
        self.first.write_bytes(b'owned first')
        (self.root / 'nested' / 'second.bin').write_bytes(b'owned second')

    def test_scope_is_closed_and_cannot_grant_another_root_or_escape(self):
        (self.base / 'outside.bin').write_bytes(b'outside')
        with paths.read_scope(self.root) as reader:
            for bad in ('../outside.bin', '/outside.bin', 'C:/outside.bin', '..\\outside.bin',
                        'nested//second.bin', '', 'nested/..', 'first.bin\0', 'NUL'):
                with self.subTest(path=bad), self.assertRaises(paths.GameLibraryPathError):
                    with reader.open(bad):
                        self.fail('escape opened')
            delayed = reader.open('first.bin')
            with reader.open('first.bin') as source:
                self.assertEqual(source.read(), b'owned first')
        for context in (delayed, reader.open('first.bin')):
            with self.assertRaisesRegex(paths.GameLibraryPathError, 'closed_scope'):
                with context:
                    self.fail('closed scope opened')

    def test_child_directory_pin_rejects_non_components_and_expired_scope(self):
        with paths.pinned_child_directories(self.root) as pin:
            for name in ('..', 'nested/..', 'nested\\child', 'first.bin'):
                with self.subTest(name=name), self.assertRaises(paths.GameLibraryPathError):
                    with pin(name):
                        self.fail('invalid child directory was pinned')
            delayed = pin('nested')
        for context in (delayed, pin('nested')):
            with self.assertRaisesRegex(paths.GameLibraryPathError, 'closed_scope'):
                with context:
                    self.fail('expired directory pin was used')

    def test_scope_pins_root_but_file_and_relative_parents_are_fresh_and_bounded(self):
        api = paths._win()
        with patch.object(api, 'child', wraps=api.child) as child:
            with paths.read_scope(self.root) as reader:
                root_calls = child.call_count
                self.assertGreater(root_calls, 0)
                for _ in range(20):
                    with reader.open('nested/second.bin') as source:
                        self.assertEqual(source.read(), b'owned second')
                # The external chain opens once, no relative-handle cache.
                self.assertEqual(child.call_count - root_calls, 40)
                calls = child.call_args_list[root_calls:]
                self.assertTrue(all(call.kwargs == {'share': 3} for call in calls[::2]))
                self.assertTrue(all(call.kwargs == {'share': 1} for call in calls[1::2]))
        # File bytes are not cached, even for an equal-size replacement.
        with paths.read_scope(self.root) as reader:
            with reader.open('first.bin') as source:
                self.assertEqual(source.read(), b'owned first')
            self.first.write_bytes(b'newer first')
            with reader.open('first.bin') as source:
                self.assertEqual(source.read(), b'newer first')

    def test_source_lease_denies_write_delete_rename_and_hardlink_write(self):
        alias = self.base / 'alias.bin'
        os.link(self.first, alias)
        with paths.read_scope(self.root) as reader:
            with reader.open('first.bin') as source:
                for action in (lambda: self.first.write_bytes(b'bad'), self.first.unlink,
                               lambda: self.first.rename(self.root / 'renamed.bin'),
                               lambda: alias.write_bytes(b'bad')):
                    with self.assertRaises(OSError):
                        action()
                self.assertEqual(source.read(), b'owned first')
            # A closed file lease does not retain a deny-write file handle.
            self.first.write_bytes(b'newer first')
        self.assertEqual(alias.read_bytes(), b'newer first')

    def test_all_root_ancestors_pinned_but_other_children_can_be_atomically_replaced(self):
        with paths.read_scope(self.root) as reader:
            with self.assertRaises(OSError):
                self.root.rename(self.base / 'moved-game')
            with reader.open('nested/second.bin'):
                with self.assertRaises(OSError):
                    (self.root / 'nested').rename(self.root / 'moved-nested')
                temp = self.root / 'temporary.bin'
                temp.write_bytes(b'new child')
                os.replace(temp, self.first)
            with reader.open('first.bin') as source:
                self.assertEqual(source.read(), b'new child')

    def test_relative_and_root_reparse_points_are_rejected_without_following(self):
        import _winapi
        outside = self.base / 'outside'
        outside.mkdir()
        (outside / 'first.bin').write_bytes(b'outside sentinel')
        junction = self.root / 'alias'
        _winapi.CreateJunction(str(outside), str(junction))
        try:
            with paths.read_scope(self.root) as reader:
                with self.assertRaisesRegex(paths.GameLibraryPathError, 'linked_path'):
                    with reader.open('alias/first.bin'):
                        self.fail('junction followed')
            with self.assertRaisesRegex(paths.GameLibraryPathError, 'linked_path'):
                with paths.read_scope(junction):
                    self.fail('root junction followed')
            self.assertEqual((outside / 'first.bin').read_bytes(), b'outside sentinel')
        finally:
            junction.rmdir()

    def test_relative_directory_retargeted_between_reads_is_rechecked(self):
        import _winapi
        outside = self.base / 'outside'
        outside.mkdir()
        (outside / 'second.bin').write_bytes(b'outside sentinel')
        nested = self.root / 'nested'
        with paths.read_scope(self.root) as reader:
            with reader.open('nested/second.bin') as source:
                self.assertEqual(source.read(), b'owned second')
            nested.rename(self.root / 'previous-nested')
            _winapi.CreateJunction(str(outside), str(nested))
            try:
                with self.assertRaisesRegex(paths.GameLibraryPathError, 'linked_path'):
                    with reader.open('nested/second.bin'):
                        self.fail('retargeted parent followed')
            finally:
                nested.rmdir()

    def test_filesystem_hash_still_checks_identity_cancellation_and_fresh_content(self):
        with native._Filesystem(self.root) as fs:
            self.assertEqual(fs.hash('first.bin'), digest(b'owned first'))
            self.first.write_bytes(b'newer first')
            self.assertEqual(fs.hash('first.bin'), digest(b'newer first'))
            def cancel():
                raise native.GameApplicationError('aborted')
            with self.assertRaisesRegex(native.GameApplicationError, 'aborted'):
                fs.hash('first.bin', checkpoint=cancel)
            actual_identity = native.file_identity
            calls = 0
            def changed_identity(stream):
                nonlocal calls
                result = dict(actual_identity(stream))
                calls += 1
                if calls == 2:
                    result['size'] += 1
                return result
            with patch.object(native, 'file_identity', side_effect=changed_identity):
                with self.assertRaisesRegex(native.GameApplicationError, 'source_changed'):
                    fs.hash('first.bin')

    def plan(self):
        return {'schema_version': 1, 'project_id': 'a' * 32, 'source_import_id': 'b' * 32,
                'fingerprint': 'f' * 64, 'files': [
                    {'name': 'first.bin', 'path': 'first.bin', **digest(b'owned first')},
                    {'name': 'nested/second.bin', 'path': 'nested/second.bin', **digest(b'owned second')}]}

    def test_run_final_check_does_not_cache_an_unchanged_member_digest(self):
        replacement = self.base / 'replacement.bin'
        replacement.write_bytes(b'owned edit')
        outputs = [{'name': 'first.bin', 'path': replacement, **digest(b'owned edit')},
                   {'name': 'nested/second.bin', 'path': self.root / 'nested/second.bin', **digest(b'owned second')}]
        modified = False
        def observe(progress):
            nonlocal modified
            if progress['phase'] == 'applying' and progress.get('done') and not modified:
                modified = True
                (self.root / 'nested/second.bin').write_bytes(b'foreign edit')
        with self.assertRaisesRegex(native.GameApplicationError, 'recovery_required'):
            native.NativeGameApplication().run(self.root, self.plan(), outputs, 'c' * 32, on_progress=observe)
        self.assertTrue(modified)
        self.assertEqual(self.first.read_bytes(), b'owned first')
        self.assertEqual((self.root / 'nested/second.bin').read_bytes(), b'foreign edit')

    def test_restore_uses_scoped_hashes_and_revalidates_current_bytes(self):
        replacement = self.base / 'replacement.bin'
        replacement.write_bytes(b'owned edit')
        plan = self.plan()
        outputs = [{'name': 'first.bin', 'path': replacement, **digest(b'owned edit')},
                   {'name': 'nested/second.bin', 'path': self.root / 'nested/second.bin', **digest(b'owned second')}]
        native.NativeGameApplication().run(self.root, plan, outputs, 'c' * 32)
        manifest = {'plan': plan, 'files': [
            {'name': f['name'], 'path': f['path'], 'original': {'size': f['size'], 'sha256': f['sha256']}}
            for f in plan['files']]}
        original_hash = install._hash
        readers = []
        def observe_hash(*args, **kwargs):
            readers.append(kwargs.get('reader'))
            return original_hash(*args, **kwargs)
        with patch.object(install, 'load_release', return_value=manifest), patch.object(
                install, '_hash', side_effect=observe_hash):
            result = install.restore_originals(self.base / 'owned-package', self.root)
        self.assertEqual(result['changed'], 1)
        self.assertEqual(self.first.read_bytes(), b'owned first')
        self.assertTrue(readers)
        self.assertTrue(all(reader is readers[0] and reader is not None for reader in readers))
        with self.assertRaisesRegex(paths.GameLibraryPathError, 'closed_scope'):
            with readers[0].open('first.bin'):
                self.fail('restore reader leaked')


if __name__ == '__main__':
    unittest.main()
