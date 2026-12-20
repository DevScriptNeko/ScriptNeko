"""Owned synthetic directories prove housekeeping is reversible and fails closed."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import organize_workspace as housekeeping  # noqa: E402


class WorkspaceHousekeepingTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='owned-workspace-housekeeping-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        subprocess.run(['git', '-C', str(self.root), 'init', '--quiet'], check=True, env=os.environ.copy())
        self.write('audit/owned.txt', 'Owned synthetic generated report')
        self.write('src/preserved.txt', 'Source code fixture')
        self.write('projects/preserved.txt', 'User data fixture')
        self.write('.runtime/preserved.txt', 'Runtime fixture')

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
        return path

    def test_git_keeps_empty_environment_values_on_both_queries(self):
        with patch.object(housekeeping.subprocess, 'run', wraps=subprocess.run) as called:
            with patch.dict(os.environ, {'SN_EMPTY_GIT_TEST': ''}):
                self.assertEqual(housekeeping._tracked(self.root), [])
            self.assertEqual(called.call_count, 2)
            for call in called.call_args_list:
                self.assertEqual(call.kwargs['env']['SN_EMPTY_GIT_TEST'], '')

    def applied(self):
        return housekeeping.apply(self.root, receipt_id='owned-test')

    def receipt(self, result):
        return Path(result['receipt'])

    def test_plan_is_read_only_and_metadata_only(self):
        value = housekeeping.plan(self.root)
        self.assertEqual(value['state'], 'planned')
        self.assertEqual([item['name'] for item in value['items']], ['audit'])
        self.assertEqual(value['items'][0]['metadata']['files'], 1)
        self.assertFalse((self.root / '.artifacts').exists())
        self.assertNotIn('owned.txt', json.dumps(value))
        self.assertNotIn('Owned synthetic generated report', json.dumps(value))
        self.assertTrue((self.root / 'audit/owned.txt').exists())

    def test_all_allowlisted_directories_move_and_restore(self):
        for name in housekeeping.TARGETS:
            self.write(name + '/nested/item.bin', 'Owned bytes ' + name)
        value = self.applied()
        self.assertEqual(value['state'], 'applied')
        receipt = self.receipt(value)
        for name in housekeeping.TARGETS:
            self.assertFalse((self.root / name).exists())
            self.assertEqual((receipt.parent / 'items' / name / 'nested/item.bin').read_text(),
                             'Owned bytes ' + name)
        self.assertIn('rollback', value['rollback_command'])
        restored = housekeeping.rollback(receipt, root=self.root)
        self.assertEqual(restored['state'], 'rolled_back')
        self.assertEqual((self.root / 'audit/owned.txt').read_text(), 'Owned synthetic generated report')
        for name in ('src', 'projects', '.runtime'):
            self.assertTrue((self.root / name / 'preserved.txt').exists())
        self.assertEqual(housekeeping.rollback(receipt, root=self.root)['state'], 'rolled_back')

    def test_tracked_file_rejects_entire_plan_before_any_move(self):
        self.write('build/owned.txt', 'Another owned generated fixture')
        subprocess.run(['git', '-C', str(self.root), 'add', '--', 'build/owned.txt'], check=True, env=os.environ.copy())
        with self.assertRaisesRegex(housekeeping.HousekeepingError, 'Tracked'):
            self.applied()
        self.assertTrue((self.root / 'audit/owned.txt').exists())
        self.assertFalse((self.root / '.artifacts').exists())

    def test_tracked_gitlink_directory_is_rejected(self):
        # Index entries are matched at the directory boundary, including gitlinks.
        with patch.object(housekeeping, '_tracked', return_value=['audit']):
            with self.assertRaisesRegex(housekeeping.HousekeepingError, 'Tracked'):
                housekeeping.plan(self.root)

    def test_missing_git_repository_rejected(self):
        with TemporaryDirectory(prefix='owned-no-git-') as temporary:
            with self.assertRaisesRegex(housekeeping.HousekeepingError, 'Git workspace'):
                housekeeping.plan(temporary)

    def test_git_ancestor_does_not_authorize_nested_workspace_moves(self):
        nested = self.root / 'nested'
        sentinel = self.write('nested/audit/preserved.txt', 'Keep nested owned data')
        for action in (lambda: housekeeping.plan(nested),
                       lambda: housekeeping.apply(nested, receipt_id='nested-workspace')):
            with self.subTest(action=action), self.assertRaisesRegex(housekeeping.HousekeepingError, 'Git workspace'):
                action()
            self.assertEqual(sentinel.read_text(), 'Keep nested owned data')
            self.assertFalse((nested / '.artifacts').exists())
            self.assertFalse((self.root / '.artifacts').exists())

    def test_separate_git_dir_spaced_unicode_worktree_root_moves_and_restores(self):
        with TemporaryDirectory(prefix='owned-git-worktree-') as temporary:
            base = Path(temporary)
            worktree, metadata = base / 'project with spaces 日本語', base / 'metadata'
            subprocess.run(['git', 'init', '--quiet', '--separate-git-dir', str(metadata), str(worktree)],
                           check=True, capture_output=True, env=os.environ.copy())
            pointer = worktree / '.git'
            self.assertTrue(pointer.is_file())
            original_pointer = pointer.read_bytes()
            (worktree / 'audit').mkdir()
            sentinel = worktree / 'audit/preserved.txt'
            sentinel.write_text('Keep worktree bytes', encoding='utf-8')
            planned = housekeeping.plan(worktree)
            self.assertEqual([item['name'] for item in planned['items']], ['audit'])
            self.assertFalse((worktree / '.artifacts').exists())
            applied = housekeeping.apply(worktree, receipt_id='worktree-root')
            self.assertEqual(applied['state'], 'applied')
            self.assertFalse(sentinel.exists())
            self.assertEqual((Path(applied['receipt']).parent / 'items/audit/preserved.txt').read_text(),
                             'Keep worktree bytes')
            self.assertEqual(housekeeping.rollback(applied['receipt'], root=worktree)['state'], 'rolled_back')
            self.assertEqual(sentinel.read_text(), 'Keep worktree bytes')
            self.assertEqual(pointer.read_bytes(), original_pointer)

    def test_existing_receipt_destination_is_not_overwritten(self):
        sentinel = self.write('.artifacts/workspace-history/owned-test/sentinel', 'Keep me')
        with self.assertRaisesRegex(housekeeping.HousekeepingError, 'already exists'):
            self.applied()
        self.assertEqual(sentinel.read_text(), 'Keep me')
        self.assertTrue((self.root / 'audit').exists())

    def test_traversal_receipt_identifier_is_rejected(self):
        for receipt_id in ('../outside', '..', '/absolute', 'x/y', 'x\\y', ''):
            with self.subTest(receipt_id=receipt_id):
                with self.assertRaisesRegex(housekeeping.HousekeepingError, 'identifier'):
                    housekeeping.apply(self.root, receipt_id=receipt_id)
        self.assertFalse((self.root / '.artifacts').exists())

    def test_links_are_rejected_without_touching_target(self):
        outside = TemporaryDirectory(prefix='owned-outside-housekeeping-')
        self.addCleanup(outside.cleanup)
        external = Path(outside.name)
        (external / 'preserved.txt').write_text('Keep outside', encoding='utf-8')
        link = self.root / 'audit/external'
        try:
            link.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest('Filesystem does not permit owned symbolic link fixture: ' + str(exc))
        with self.assertRaises(housekeeping.HousekeepingError):
            self.applied()
        self.assertEqual((external / 'preserved.txt').read_text(), 'Keep outside')
        self.assertFalse((self.root / '.artifacts').exists())

    def test_windows_junction_reparse_attribute_is_rejected(self):
        real_lstat = Path.lstat

        def lstat(path):
            details = real_lstat(path)
            if path == self.root / 'audit':
                return SimpleNamespace(st_mode=details.st_mode, st_file_attributes=0x400)
            return details

        with patch.object(Path, 'lstat', lstat):
            with self.assertRaisesRegex(housekeeping.HousekeepingError, 'reparse'):
                self.applied()
        self.assertTrue((self.root / 'audit/owned.txt').exists())
        self.assertFalse((self.root / '.artifacts').exists())

    def test_containment_validation_rejects_outside_paths(self):
        with self.assertRaisesRegex(housekeeping.HousekeepingError, 'escapes'):
            housekeeping._plain(self.root, self.root.parent / 'outside')

    def test_rollback_rejects_conflict_without_overwriting(self):
        result = self.applied()
        self.write('audit/new.txt', 'New generated data must survive')
        with self.assertRaisesRegex(housekeeping.HousekeepingError, 'overwrite'):
            housekeeping.rollback(self.receipt(result), root=self.root)
        self.assertEqual((self.root / 'audit/new.txt').read_text(), 'New generated data must survive')
        self.assertTrue((self.receipt(result).parent / 'items/audit/owned.txt').exists())

    def test_rollback_rejects_tampered_receipt_paths(self):
        result = self.applied()
        receipt = self.receipt(result)
        value = json.loads(receipt.read_text())
        value['items'][0]['source'] = '../outside'
        receipt.write_text(json.dumps(value), encoding='utf-8')
        with self.assertRaisesRegex(housekeeping.HousekeepingError, 'unauthorized'):
            housekeeping.rollback(receipt, root=self.root)
        self.assertFalse((self.root / 'audit').exists())

    def test_rollback_requires_exact_receipt_location(self):
        result = self.applied()
        copy = self.write('receipt.json', self.receipt(result).read_text())
        with self.assertRaisesRegex(housekeeping.HousekeepingError, 'exact'):
            housekeeping.rollback(copy, root=self.root)

    def test_rollback_rejects_modified_archive(self):
        result = self.applied()
        archived = self.receipt(result).parent / 'items/audit/owned.txt'
        archived.write_text('Changed archived fixture', encoding='utf-8')
        with self.assertRaisesRegex(housekeeping.HousekeepingError, 'no longer matches'):
            housekeeping.rollback(self.receipt(result), root=self.root)
        self.assertFalse((self.root / 'audit').exists())

    def test_interrupted_apply_can_be_rolled_back(self):
        self.write('build/owned.txt', 'Second directory')
        real_rename = Path.rename

        def rename(path, destination):
            if path == self.root / 'build':
                raise PermissionError('Synthetic file lock')
            return real_rename(path, destination)

        with patch.object(Path, 'rename', rename):
            with self.assertRaisesRegex(PermissionError, 'Synthetic'):
                self.applied()
        receipt = self.root / housekeeping.HISTORY / 'owned-test/receipt.json'
        self.assertEqual(json.loads(receipt.read_text())['state'], 'incomplete')
        self.assertFalse((self.root / 'audit').exists())
        self.assertTrue((self.root / 'build/owned.txt').exists())
        housekeeping.rollback(receipt, root=self.root)
        self.assertTrue((self.root / 'audit/owned.txt').exists())
        self.assertTrue((self.root / 'build/owned.txt').exists())


if __name__ == '__main__':
    unittest.main()
