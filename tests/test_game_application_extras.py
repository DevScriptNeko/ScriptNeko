"""Custom patch files, using disposable game roots and real Windows handles."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scriptneko.game_application.native import GameApplicationError, NativeGameApplication


def digest(content):
    return {'size': len(content), 'sha256': sha256(content).hexdigest()}


class PowerLoss(BaseException):
    pass


@unittest.skipUnless(os.name == 'nt', 'Native installation requires Windows')
class ExtraFilesTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.temp = Path(temporary.name)
        self.root = self.temp / 'game'
        self.root.mkdir()
        self.sources = self.temp / 'sources'
        self.sources.mkdir()
        self.original = b'original game script'
        self.translated = b'translated game script'
        (self.root / 'scene.arc').write_bytes(self.original)
        self.plan = {'schema_version': 1, 'project_id': 'a' * 32, 'source_import_id': 'b' * 32,
                     'fingerprint': 'f' * 64,
                     'files': [{'name': 'scene.arc', 'path': 'scene.arc', **digest(self.original)}]}
        self.engine = NativeGameApplication()
        self.counter = 0

    def source(self, content):
        self.counter += 1
        source = self.sources / str(self.counter)
        source.write_bytes(content)
        return source

    def outputs(self, content=None):
        content = self.translated if content is None else content
        return [{'name': 'scene.arc', 'path': self.source(content), **digest(content)}]

    def extra(self, path, content):
        return {'path': path, 'source': self.source(content), **digest(content)}

    def run_patch(self, *, extras=None, operation='c', backup=True, content=None, restore=False, engine=None):
        return (engine or self.engine).run(self.root, self.plan, self.outputs(content), operation * 32,
                                          backup, extras=extras, restore_extras=restore)

    def expect_code(self, code, callback):
        with self.assertRaises(GameApplicationError) as caught:
            callback()
        self.assertEqual(caught.exception.code, code)

    def state(self):
        return json.loads((self.root / '.scriptneko' / ('state-' + 'a' * 32 + '.json')).read_text())

    def receipt(self, operation='c'):
        return json.loads((self.root / '.scriptneko' / 'operations' / (operation * 32) / 'receipt.json').read_text())

    def test_binary_executable_and_nested_empty_file_are_only_copied(self):
        executable = b'MZ\x00\x01opaque executable bytes'
        extras = [self.extra('custom-launcher.exe', executable), self.extra('fonts/nested/empty.dat', b'')]
        with patch('subprocess.Popen', side_effect=AssertionError('must not execute installed files')):
            result = self.run_patch(extras=extras)
        self.assertEqual(result['changed'], 3)
        self.assertEqual((self.root / 'custom-launcher.exe').read_bytes(), executable)
        self.assertEqual((self.root / 'fonts/nested/empty.dat').read_bytes(), b'')
        self.assertEqual(self.receipt()['schema_version'], 3)

    def test_overwrite_retains_original_even_with_optional_backups_disabled(self):
        (self.root / 'game.exe').write_bytes(b'original executable')
        result = self.run_patch(extras=[self.extra('game.exe', b'new executable')], backup=False)
        self.assertTrue(result['backup'])
        extra = self.state()['extras'][0]
        self.assertEqual((self.root / extra['original_backup']).read_bytes(), b'original executable')
        self.assertTrue(self.receipt()['backup'])
        self.run_patch(content=self.original, operation='d', restore=True)
        self.assertEqual((self.root / 'scene.arc').read_bytes(), self.original)
        self.assertEqual((self.root / 'game.exe').read_bytes(), b'original executable')

    def test_restore_removes_only_files_originally_absent(self):
        (self.root / 'config.ini').write_bytes(b'original settings')
        self.run_patch(extras=[self.extra('config.ini', b'patched settings'), self.extra('mods/font.ttf', b'font')])
        (self.root / 'mods/keep.txt').write_bytes(b'unrelated')
        self.run_patch(content=self.original, operation='d', restore=True)
        self.assertEqual((self.root / 'config.ini').read_bytes(), b'original settings')
        self.assertFalse((self.root / 'mods/font.ttf').exists())
        self.assertEqual((self.root / 'mods/keep.txt').read_bytes(), b'unrelated')
        self.assertIsNone(self.state()['extras'][1]['applied'])

    def test_extra_only_patch_does_not_require_native_changes(self):
        result = self.run_patch(content=self.original, extras=[self.extra('font.ttf', b'font')], backup=False)
        self.assertEqual(result['changed'], 1)
        self.assertFalse(result['backup'])
        self.assertFalse((self.root / '.scriptneko/operations' / ('c' * 32)).exists())
        self.run_patch(content=self.original, restore=True, operation='d')
        self.assertFalse((self.root / 'font.ttf').exists())

    def test_reapply_is_noop_and_update_preserves_first_original(self):
        (self.root / 'game.exe').write_bytes(b'baseline')
        first = [self.extra('game.exe', b'first'), self.extra('folder/new.txt', b'new')]
        self.run_patch(extras=first, backup=False)
        backup = self.state()['extras'][0]['original_backup']
        self.assertEqual(self.run_patch(extras=first, operation='d', backup=False)['changed'], 0)
        self.run_patch(extras=[self.extra('game.exe', b'second')], operation='e', backup=False)
        self.assertEqual(self.state()['extras'][0]['original_backup'], backup)
        self.assertEqual((self.root / backup).read_bytes(), b'baseline')
        self.assertEqual((self.root / 'folder/new.txt').read_bytes(), b'new')
        self.run_patch(content=self.original, operation='f', restore=True)
        self.assertEqual((self.root / 'game.exe').read_bytes(), b'baseline')
        self.assertFalse((self.root / 'folder/new.txt').exists())

    def test_reapply_after_restore_recreates_added_files(self):
        extra = self.extra('mods/new.dat', b'opaque')
        self.run_patch(extras=[extra])
        self.run_patch(content=self.original, operation='d', restore=True)
        self.run_patch(extras=[extra], operation='e')
        self.assertEqual((self.root / 'mods/new.dat').read_bytes(), b'opaque')
        self.run_patch(content=self.original, operation='f', restore=True)
        self.assertFalse((self.root / 'mods/new.dat').exists())

    def test_omitted_extras_are_not_removed_by_native_update(self):
        self.run_patch(extras=[self.extra('new.dat', b'retain')])
        self.run_patch(content=b'next translation', operation='d')
        self.assertEqual((self.root / 'new.dat').read_bytes(), b'retain')
        self.assertEqual(len(self.state()['extras']), 1)

    def test_external_extra_edit_blocks_all_changes_and_restore(self):
        self.run_patch(extras=[self.extra('new.dat', b'ours')])
        (self.root / 'new.dat').write_bytes(b'external')
        self.expect_code('source_changed', lambda: self.run_patch(content=b'new translation', operation='d'))
        self.expect_code('source_changed', lambda: self.run_patch(content=self.original, operation='e', restore=True))
        self.assertEqual((self.root / 'scene.arc').read_bytes(), self.translated)
        self.assertEqual((self.root / 'new.dat').read_bytes(), b'external')

    def test_missing_mandatory_original_backup_blocks_update(self):
        (self.root / 'game.exe').write_bytes(b'baseline')
        self.run_patch(extras=[self.extra('game.exe', b'first')])
        (self.root / self.state()['extras'][0]['original_backup']).unlink()
        self.expect_code('invalid_backup', lambda: self.run_patch(extras=[self.extra('game.exe', b'second')], operation='d'))
        self.assertEqual((self.root / 'game.exe').read_bytes(), b'first')

    def test_partial_store_repair_is_blocked_then_complete_repair_renews_backup(self):
        executable = self.root / 'game.exe'
        executable.write_bytes(b'baseline')
        extras = [self.extra('game.exe', b'first'), self.extra('added.ini', b'new')]
        self.run_patch(extras=extras)
        backup = self.root / self.state()['extras'][0]['original_backup']
        (self.root / 'scene.arc').write_bytes(self.original)
        self.expect_code('source_changed', lambda: self.run_patch(extras=extras, operation='d'))
        self.assertEqual((self.root / 'scene.arc').read_bytes(), self.original)
        self.assertEqual(executable.read_bytes(), b'first')
        executable.write_bytes(b'baseline')
        (self.root / 'added.ini').unlink()
        backup.unlink()
        self.assertEqual(self.run_patch(extras=extras, operation='d')['changed'], 3)
        self.run_patch(content=self.original, restore=True, operation='e')
        self.assertEqual(executable.read_bytes(), b'baseline')
        self.assertFalse((self.root / 'added.ini').exists())
        self.assertEqual((self.root / 'scene.arc').read_bytes(), self.original)

    def test_unknown_file_that_already_matches_extra_is_not_owned_or_removed(self):
        (self.root / 'existing.dat').write_bytes(b'already there')
        self.run_patch(extras=[self.extra('existing.dat', b'already there')])
        self.assertNotIn('extras', self.state())
        self.run_patch(content=self.original, operation='d', restore=True)
        self.assertEqual((self.root / 'existing.dat').read_bytes(), b'already there')

    def test_regular_failure_rolls_back_native_overwritten_and_new_extras(self):
        (self.root / 'old.dat').write_bytes(b'baseline')
        triggered = False
        def fault(event, details):
            nonlocal triggered
            if not triggered and event == 'after_replace' and details['path'] == 'folder/new.dat':
                triggered = True
                raise OSError('failure after final replacement')
        self.expect_code('filesystem_error', lambda: self.run_patch(
            extras=[self.extra('old.dat', b'patched'), self.extra('folder/new.dat', b'new')],
            engine=NativeGameApplication(fault=fault), backup=False))
        self.assertEqual((self.root / 'scene.arc').read_bytes(), self.original)
        self.assertEqual((self.root / 'old.dat').read_bytes(), b'baseline')
        self.assertFalse((self.root / 'folder/new.dat').exists())
        self.assertFalse((self.root / '.scriptneko/application.json').exists())

    def test_power_loss_recovers_native_and_new_extra_together(self):
        def fault(event, details):
            if event == 'after_replace' and details['path'] == 'folder/new.dat':
                raise PowerLoss()
        with self.assertRaises(PowerLoss):
            self.run_patch(extras=[self.extra('folder/new.dat', b'new')], engine=NativeGameApplication(fault=fault))
        self.assertTrue(self.engine.inspect(self.root, self.plan)['pending'])
        self.expect_code('recovery_required', lambda: self.run_patch(operation='d'))
        self.assertEqual(self.engine.recover(self.root, self.plan)['status'], 'recovered')
        self.assertFalse((self.root / 'folder/new.dat').exists())
        self.assertEqual((self.root / 'scene.arc').read_bytes(), self.original)

    def test_power_loss_during_restore_deletion_recreates_patch_file(self):
        self.run_patch(extras=[self.extra('new.dat', b'patch file')])
        def fault(event, details):
            if event == 'after_remove' and details['path'] == 'new.dat':
                raise PowerLoss()
        with self.assertRaises(PowerLoss):
            self.run_patch(content=self.original, restore=True, operation='d', engine=NativeGameApplication(fault=fault))
        self.assertFalse((self.root / 'new.dat').exists())
        self.engine.recover(self.root, self.plan)
        self.assertEqual((self.root / 'new.dat').read_bytes(), b'patch file')
        self.assertEqual((self.root / 'scene.arc').read_bytes(), self.translated)

    def test_recovery_preserves_external_file_created_after_failed_new_install(self):
        def fault(event, details):
            if event == 'after_replace' and details['path'] == 'new.dat':
                raise PowerLoss()
        with self.assertRaises(PowerLoss):
            self.run_patch(extras=[self.extra('new.dat', b'ours')], engine=NativeGameApplication(fault=fault))
        (self.root / 'new.dat').write_bytes(b'external after interruption')
        self.expect_code('recovery_required', lambda: self.engine.recover(self.root, self.plan))
        self.assertEqual((self.root / 'new.dat').read_bytes(), b'external after interruption')

    def test_staging_corruption_never_changes_any_game_file(self):
        extra = self.extra('new.dat', b'bytes')
        extra['sha256'] = '0' * 64
        self.expect_code('output_mismatch', lambda: self.run_patch(extras=[extra]))
        self.assertEqual((self.root / 'scene.arc').read_bytes(), self.original)
        self.assertFalse((self.root / 'new.dat').exists())

    def test_path_traversal_reserved_names_private_paths_and_collisions_rejected(self):
        invalid = ['../outside.exe', '/absolute.exe', 'C:/absolute.exe', 'bad\\name.exe', 'AUX.txt',
                   'file:stream', '.scriptneko/custom', 'folder/.scriptneko-hidden/x', 'folder/../x',
                   'scene.arc', 'SCENE.ARC', 'scene.arc/child', 'x/CON', 'name.', 'file\x00.exe']
        for path in invalid:
            with self.subTest(path=path):
                with self.assertRaises(GameApplicationError):
                    self.run_patch(extras=[self.extra(path, b'payload')])
        for paths in [('A/file', 'a/other'), ('dir', 'dir/file'), ('x.dat', 'X.dat')]:
            with self.subTest(paths=paths):
                with self.assertRaises(GameApplicationError):
                    self.run_patch(extras=[self.extra(path, b'payload') for path in paths])
        self.assertEqual((self.root / 'scene.arc').read_bytes(), self.original)

    def test_collision_with_previously_owned_extra_is_rejected(self):
        self.run_patch(extras=[self.extra('folder/a', b'ours')])
        self.expect_code('invalid_plan', lambda: self.run_patch(extras=[self.extra('FOLDER/b', b'new')], operation='d'))

    def test_existing_directory_is_not_replaced_by_a_file(self):
        (self.root / 'folder').mkdir()
        (self.root / 'folder/keep').write_bytes(b'keep')
        with self.assertRaises(GameApplicationError):
            self.run_patch(extras=[self.extra('folder', b'file')])
        self.assertEqual((self.root / 'folder/keep').read_bytes(), b'keep')
        self.assertEqual((self.root / 'scene.arc').read_bytes(), self.original)

    def test_junction_in_extra_destination_is_rejected_without_writing_outside(self):
        import _winapi
        outside = self.temp / 'outside'
        outside.mkdir()
        (outside / 'keep.txt').write_bytes(b'protected')
        link = self.root / 'linked'
        _winapi.CreateJunction(str(outside), str(link))
        try:
            self.expect_code('unsafe_path', lambda: self.run_patch(extras=[self.extra('linked/new.exe', b'payload')]))
            self.assertEqual(sorted(path.name for path in outside.iterdir()), ['keep.txt'])
            self.assertEqual((self.root / 'scene.arc').read_bytes(), self.original)
        finally:
            link.rmdir()

    def test_hardlinked_extra_original_is_backed_up_and_replaced_without_mutating_alias(self):
        original = self.root / 'game.exe'
        original.write_bytes(b'baseline executable')
        outside = self.temp / 'alias.exe'
        os.link(original, outside)
        self.run_patch(extras=[self.extra('game.exe', b'new executable')], backup=False)
        self.assertEqual(outside.read_bytes(), b'baseline executable')
        self.assertEqual(original.read_bytes(), b'new executable')
        self.run_patch(content=self.original, operation='d', restore=True)
        self.assertEqual(original.read_bytes(), b'baseline executable')

    def test_absent_destination_creation_does_not_clobber_a_racing_file(self):
        def fault(event, details):
            if event == 'before_replace' and details['path'] == 'new.dat':
                (self.root / 'new.dat').write_bytes(b'racing external')
        self.expect_code('recovery_required', lambda: self.run_patch(
            extras=[self.extra('new.dat', b'ours')], engine=NativeGameApplication(fault=fault)))
        self.assertEqual((self.root / 'new.dat').read_bytes(), b'racing external')
        self.assertEqual((self.root / 'scene.arc').read_bytes(), self.original)

    def test_cancel_after_added_file_restores_original_absence(self):
        cancelled = False
        def fault(event, details):
            nonlocal cancelled
            if event == 'after_replace' and details['path'] == 'new.dat':
                cancelled = True
        def checkpoint(_phase):
            if cancelled:
                raise GameApplicationError('aborted')
        self.expect_code('aborted', lambda: NativeGameApplication(fault=fault).run(
            self.root, self.plan, self.outputs(), 'c' * 32,
            extras=[self.extra('new.dat', b'ours')], checkpoint=checkpoint))
        self.assertEqual((self.root / 'scene.arc').read_bytes(), self.original)
        self.assertFalse((self.root / 'new.dat').exists())

    def test_cancel_before_all_original_backups_restores_prepared_transaction(self):
        (self.root / 'game.exe').write_bytes(b'baseline')
        def checkpoint(phase):
            if phase == 'backup':
                raise GameApplicationError('aborted')
        self.expect_code('aborted', lambda: self.engine.run(
            self.root, self.plan, self.outputs(), 'c' * 32,
            extras=[self.extra('game.exe', b'patched'), self.extra('nested/new.dat', b'new')], checkpoint=checkpoint))
        self.assertEqual((self.root / 'game.exe').read_bytes(), b'baseline')
        self.assertEqual((self.root / 'scene.arc').read_bytes(), self.original)
        self.assertFalse((self.root / 'nested/new.dat').exists())
        self.assertFalse((self.root / '.scriptneko/application.json').exists())
        self.assertFalse((self.root / '.scriptneko/operations' / ('c' * 32)).exists())

    def test_power_loss_during_staging_recovers_without_missing_backups(self):
        (self.root / 'game.exe').write_bytes(b'baseline')
        def fault(event, details):
            if event == 'after_replace' and details['path'].endswith('/stage/0.bin'):
                raise PowerLoss()
        with self.assertRaises(PowerLoss):
            self.run_patch(extras=[self.extra('game.exe', b'patched'), self.extra('nested/new.dat', b'new')],
                           engine=NativeGameApplication(fault=fault))
        self.assertTrue(self.engine.inspect(self.root, self.plan)['pending'])
        self.engine.recover(self.root, self.plan)
        self.assertEqual((self.root / 'game.exe').read_bytes(), b'baseline')
        self.assertEqual((self.root / 'scene.arc').read_bytes(), self.original)
        self.assertFalse((self.root / 'nested/new.dat').exists())
        self.assertFalse((self.root / '.scriptneko/application.json').exists())

    def test_pending_extra_created_externally_with_equal_bytes_is_preserved(self):
        def fault(event, details):
            if event == 'after_replace' and details['path'].endswith('/stage/0.bin'):
                (self.root / 'new.dat').write_bytes(b'ours')
                raise PowerLoss()
        with self.assertRaises(PowerLoss):
            self.run_patch(extras=[self.extra('new.dat', b'ours')], engine=NativeGameApplication(fault=fault))
        self.expect_code('recovery_required', lambda: self.engine.recover(self.root, self.plan))
        self.assertEqual((self.root / 'new.dat').read_bytes(), b'ours')
        self.assertEqual((self.root / 'scene.arc').read_bytes(), self.original)

    def test_malicious_backup_reference_or_receipt_is_rejected(self):
        (self.root / 'game.exe').write_bytes(b'original')
        self.run_patch(extras=[self.extra('game.exe', b'patched')])
        state_path = self.root / '.scriptneko' / ('state-' + 'a' * 32 + '.json')
        state = self.state()
        tampered = deepcopy(state)
        tampered['extras'][0]['original_backup'] = '../escape'
        state_path.write_text(json.dumps(tampered))
        with self.assertRaises(GameApplicationError):
            self.run_patch(operation='d', restore=True, content=self.original)
        state_path.write_text(json.dumps(state))
        receipt_path = self.root / '.scriptneko/operations' / ('c' * 32) / 'receipt.json'
        receipt = self.receipt()
        receipt['entries'][-1]['before'] = digest(b'forged')
        receipt_path.write_text(json.dumps(receipt))
        self.expect_code('invalid_backup', lambda: self.run_patch(operation='d', restore=True, content=self.original))
        self.assertEqual((self.root / 'game.exe').read_bytes(), b'patched')

    def test_combined_file_and_byte_limits_apply_to_extras(self):
        with patch('scriptneko.game_application.native.MAX_EXTRA_FILES', 1):
            self.expect_code('invalid_outputs', lambda: self.run_patch(
                extras=[self.extra('one', b'1'), self.extra('two', b'2')]))
        with patch('scriptneko.game_application.native.MAX_FILES', 2):
            self.expect_code('invalid_outputs', lambda: self.run_patch(
                extras=[self.extra('one', b'1'), self.extra('two', b'2')]))
        extra = self.extra('big', b'1')
        extra['size'] = 16 * 1024**3
        self.expect_code('invalid_outputs', lambda: self.run_patch(extras=[extra]))


if __name__ == '__main__':
    unittest.main()
