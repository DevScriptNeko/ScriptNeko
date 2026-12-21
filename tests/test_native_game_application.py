"""Real disposable Windows files and fault injection; never installed game data."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scriptneko.game_application.native import GameApplicationError, NativeGameApplication
from scriptneko.game_library.paths import open_readonly, pinned_directory


PROJECT = 'a' * 32
SOURCE = 'b' * 32
FIRST = 'c' * 32
SECOND = 'd' * 32


def digest(content):
    return {'size': len(content), 'sha256': sha256(content).hexdigest()}


class PowerLoss(BaseException):
    pass


@unittest.skipUnless(os.name == 'nt', 'The native application host is Windows-only')
class NativeGameApplicationTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.temporary = Path(temporary.name)
        self.root = self.temporary / 'game'
        self.root.mkdir()
        self.exports = self.temporary / 'exports'
        self.exports.mkdir()
        self.before = {'scene.arc': b'original scenario', 'data/image.arc': b'original image'}
        self.after = {'scene.arc': b'translated scenario', 'data/image.arc': b'translated image'}
        for name, content in self.before.items():
            path = self.root / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(content)
        self.plan = {'schema_version': 1, 'project_id': PROJECT, 'source_import_id': SOURCE,
                     'fingerprint': 'f' * 64,
                     'files': [{'name': name, 'path': name, **digest(content)} for name, content in self.before.items()]}
        self.outputs = self.output_files(self.after)
        self.engine = NativeGameApplication()

    def output_files(self, data):
        result = []
        for index, (name, content) in enumerate(data.items()):
            path = self.exports / str(index)
            path.write_bytes(content)
            result.append({'name': name, 'path': path, **digest(content)})
        return result

    def bytes(self):
        return {name: (self.root / name).read_bytes() for name in self.before}

    def operation(self, identity=FIRST):
        return self.root / '.scriptneko' / 'operations' / identity

    def journal(self):
        return self.root / '.scriptneko' / 'application.json'

    def expect_code(self, code, action):
        with self.assertRaises(GameApplicationError) as raised:
            action()
        self.assertEqual(raised.exception.code, code)

    def crash_after_first_replacement(self):
        def fault(event, details):
            if event == 'after_replace' and details['path'] == 'scene.arc':
                raise PowerLoss()
        with self.assertRaises(PowerLoss):
            NativeGameApplication(fault=fault).run(self.root, self.plan, self.outputs, FIRST)

    def test_first_apply_has_per_operation_original_backup_and_browser_state(self):
        progress = []
        result = self.engine.run(self.root, self.plan, self.outputs, FIRST, on_progress=progress.append)
        self.assertEqual(result, {'status': 'completed', 'changed': 2, 'backup': True,
                                 'operationId': FIRST, 'cleanupPending': False})
        self.assertEqual(self.bytes(), self.after)
        self.assertFalse(self.journal().exists())
        self.assertEqual((self.operation() / 'originals' / '0.bin').read_bytes(), self.before['scene.arc'])
        receipt = json.loads((self.operation() / 'receipt.json').read_text())
        self.assertEqual(receipt['engine'], 'native')
        self.assertEqual(receipt['schema_version'], 2)
        state = json.loads((self.root / '.scriptneko' / ('state-' + PROJECT + '.json')).read_text())
        self.assertEqual(state['schema_version'], 1)
        self.assertEqual(state['files'][0]['applied'], digest(self.after['scene.arc']))
        self.assertEqual(progress[-1]['phase'], 'completed')

    def test_noop_and_second_revision_keep_original_backup(self):
        self.engine.run(self.root, self.plan, self.outputs, FIRST)
        result = self.engine.run(self.root, self.plan, self.outputs, SECOND)
        self.assertEqual(result['changed'], 0)
        self.assertFalse(result['backup'], 'No additional backup was written')
        self.assertFalse(self.operation(SECOND).exists())
        newer = {name: content + b' revised' for name, content in self.after.items()}
        self.engine.run(self.root, self.plan, self.output_files(newer), SECOND)
        self.assertEqual(self.bytes(), newer)
        self.assertEqual((self.operation(FIRST) / 'originals' / '0.bin').read_bytes(), self.before['scene.arc'])
        self.assertEqual((self.operation(SECOND) / 'originals' / '0.bin').read_bytes(), self.after['scene.arc'])

    def test_without_permanent_backup_still_rolls_back_then_removes_private_bytes(self):
        result = self.engine.run(self.root, self.plan, self.outputs, FIRST, backup=False)
        self.assertFalse(result['backup'])
        self.assertFalse(self.operation().exists())
        self.assertEqual(self.bytes(), self.after)

    def test_output_hash_mismatch_never_changes_game(self):
        self.outputs[1]['sha256'] = '0' * 64
        self.expect_code('output_mismatch', lambda: self.engine.run(self.root, self.plan, self.outputs, FIRST))
        self.assertEqual(self.bytes(), self.before)
        self.assertFalse(self.journal().exists())

    def test_wrong_folder_and_external_changes_are_not_overwritten(self):
        (self.root / 'scene.arc').write_bytes(b'unknown')
        self.expect_code('wrong_folder', lambda: self.engine.run(self.root, self.plan, self.outputs, FIRST))
        self.assertEqual((self.root / 'scene.arc').read_bytes(), b'unknown')
        (self.root / 'scene.arc').write_bytes(self.before['scene.arc'])
        self.engine.run(self.root, self.plan, self.outputs, FIRST)
        (self.root / 'scene.arc').write_bytes(b'modified independently')
        self.expect_code('source_changed', lambda: self.engine.run(self.root, self.plan, self.outputs, SECOND))
        self.assertEqual((self.root / 'scene.arc').read_bytes(), b'modified independently')

    def test_partial_store_repair_and_unknown_same_size_revision_never_overwrite(self):
        self.engine.run(self.root, self.plan, self.outputs, FIRST)
        state = self.root / '.scriptneko' / ('state-' + PROJECT + '.json')
        saved = state.read_bytes()
        (self.root / 'scene.arc').write_bytes(self.before['scene.arc'])
        with self.assertRaises(GameApplicationError) as error:
            self.engine.run(self.root, self.plan, self.outputs, SECOND)
        self.assertEqual(error.exception.code, 'source_changed')
        self.assertEqual(error.exception.differences, ('scene.arc',))
        unknown = b'?' * len(self.before['data/image.arc'])
        (self.root / 'data/image.arc').write_bytes(unknown)
        self.expect_code('source_changed', lambda: self.engine.run(self.root, self.plan, self.outputs, SECOND))
        self.assertEqual(self.bytes(), {'scene.arc': self.before['scene.arc'], 'data/image.arc': unknown})
        self.assertEqual(state.read_bytes(), saved)
        self.assertFalse(self.operation(SECOND).exists())

    def test_crash_after_complete_store_repair_rolls_back_to_verified_stock(self):
        self.engine.run(self.root, self.plan, self.outputs, FIRST, backup=False)
        for path, content in self.before.items():
            (self.root / path).write_bytes(content)
        def fail(event, details):
            if event == 'after_replace' and details['path'] == 'scene.arc':
                raise PowerLoss()
        with self.assertRaises(PowerLoss):
            NativeGameApplication(fault=fail).run(self.root, self.plan, self.outputs, SECOND)
        self.assertEqual(self.engine.recover(self.root, self.plan)['status'], 'recovered')
        self.assertEqual(self.bytes(), self.before)
        state = json.loads((self.root / '.scriptneko' / ('state-' + PROJECT + '.json')).read_text())
        self.assertTrue(all(item['applied'] == item['original'] for item in state['files']))
        self.assertEqual(self.engine.run(self.root, self.plan, self.outputs, SECOND)['changed'], 2)

    def test_regular_failure_after_atomic_swap_rolls_back_all_files(self):
        triggered = False
        def fault(event, details):
            nonlocal triggered
            if not triggered and event == 'after_replace' and details['path'] == 'data/image.arc':
                triggered = True
                raise OSError('injected storage failure')
        self.expect_code('filesystem_error', lambda: NativeGameApplication(fault=fault).run(
            self.root, self.plan, self.outputs, FIRST, backup=False))
        self.assertEqual(self.bytes(), self.before)
        self.assertFalse(self.journal().exists())
        self.assertFalse((self.root / '.scriptneko' / ('state-' + PROJECT + '.json')).exists())

    def test_restart_recovery_blocks_new_apply_until_explicit_recovery(self):
        self.crash_after_first_replacement()
        inspection = self.engine.inspect(self.root, self.plan)
        self.assertTrue(inspection['pending'])
        self.assertEqual(inspection['operationId'], FIRST)
        self.expect_code('recovery_required', lambda: self.engine.run(self.root, self.plan, self.outputs, SECOND))
        result = self.engine.recover(self.root, self.plan)
        self.assertEqual(result, {'status': 'recovered', 'operationId': FIRST})
        self.assertEqual(self.bytes(), self.before)
        self.assertEqual(self.engine.inspect(self.root, self.plan), {'pending': False})

    def test_recovery_preserves_unknown_external_edit(self):
        self.crash_after_first_replacement()
        (self.root / 'scene.arc').write_bytes(b'external edit after interruption')
        self.expect_code('recovery_required', lambda: self.engine.recover(self.root, self.plan))
        self.assertEqual((self.root / 'scene.arc').read_bytes(), b'external edit after interruption')
        self.assertTrue(self.journal().exists())
        self.assertTrue((self.operation() / 'originals' / '0.bin').exists())

    def test_corrupted_backup_is_not_used(self):
        self.crash_after_first_replacement()
        (self.operation() / 'originals' / '0.bin').write_bytes(b'corrupted backup')
        self.expect_code('recovery_required', lambda: self.engine.recover(self.root, self.plan))
        self.assertEqual((self.root / 'scene.arc').read_bytes(), self.after['scene.arc'])

    def test_crash_during_staging_can_retire_without_complete_backups(self):
        def fault(event, details):
            if event == 'after_replace' and details['path'].endswith('/stage/0.bin'):
                raise PowerLoss()
        with self.assertRaises(PowerLoss):
            NativeGameApplication(fault=fault).run(self.root, self.plan, self.outputs, FIRST)
        self.assertEqual(self.bytes(), self.before)
        self.assertEqual(self.engine.recover(self.root, self.plan)['status'], 'recovered')
        self.assertFalse(self.journal().exists())

    def test_lost_completed_ack_is_recognized_without_rollback(self):
        def fault(event, details):
            if event == 'after_replace' and details['path'] == '.scriptneko/application.json':
                value = json.loads(self.journal().read_text())
                if value['phase'] == 'completed':
                    raise OSError('ack lost after atomic replace')
        result = NativeGameApplication(fault=fault).run(self.root, self.plan, self.outputs, FIRST)
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(self.bytes(), self.after)

    def test_restart_after_completed_publication_only_cleans_up(self):
        def fault(event, details):
            if event == 'after_replace' and details['path'] == '.scriptneko/application.json':
                if json.loads(self.journal().read_text())['phase'] == 'completed':
                    raise PowerLoss()
        with self.assertRaises(PowerLoss):
            NativeGameApplication(fault=fault).run(self.root, self.plan, self.outputs, FIRST)
        self.assertFalse(self.engine.inspect(self.root, self.plan)['pending'])
        self.assertEqual(self.engine.recover(self.root, self.plan)['status'], 'completed')
        self.assertEqual(self.bytes(), self.after)

    def test_browser_pending_journal_is_never_ignored_or_removed(self):
        meta = self.root / '.scriptneko'
        meta.mkdir()
        payload = b'{"schema_version":1,"operation_id":"browser-transaction"}'
        self.journal().write_bytes(payload)
        for action in (lambda: self.engine.inspect(self.root, self.plan),
                       lambda: self.engine.run(self.root, self.plan, self.outputs, FIRST),
                       lambda: self.engine.recover(self.root, self.plan)):
            self.expect_code('foreign_recovery_required', action)
            self.assertEqual(self.journal().read_bytes(), payload)
        self.assertEqual(self.bytes(), self.before)

    def test_malicious_journal_traversal_and_identity_do_not_touch_outside(self):
        self.crash_after_first_replacement()
        outside = self.temporary / 'outside'
        outside.write_bytes(b'protected')
        payload = json.loads(self.journal().read_text())
        payload['entries'][0]['path'] = '../../outside'
        self.journal().write_text(json.dumps(payload))
        self.expect_code('invalid_journal', lambda: self.engine.recover(self.root, self.plan))
        self.assertEqual(outside.read_bytes(), b'protected')
        payload['entries'][0]['path'] = 'scene.arc'
        payload['operation_id'] = '../escape'
        self.journal().write_text(json.dumps(payload))
        self.expect_code('invalid_journal', lambda: self.engine.recover(self.root, self.plan))

    def test_journal_type_confusion_is_rejected(self):
        self.crash_after_first_replacement()
        payload = json.loads(self.journal().read_text())
        for field, value in [('phase', []), ('entries', [None])]:
            changed = deepcopy(payload)
            changed[field] = value
            self.journal().write_text(json.dumps(changed))
            self.expect_code('invalid_journal', lambda: self.engine.recover(self.root, self.plan))

    def test_indexed_intent_rejects_wrong_owner_digest_and_bounds(self):
        self.crash_after_first_replacement()
        cursor = self.operation() / 'intent.json'
        original = json.loads(cursor.read_bytes())
        self.assertEqual(original['attempted'], 1)
        for field, value in (('attempted', -1), ('attempted', 3), ('attempted', True),
                             ('operation_id', SECOND), ('journal_sha256', '0' * 64)):
            cursor.write_text(json.dumps({**original, field: value}))
            self.expect_code('invalid_journal', lambda: self.engine.recover(self.root, self.plan))
            self.assertEqual((self.root / 'scene.arc').read_bytes(), self.after['scene.arc'])
        cursor.write_text(json.dumps(original))
        self.engine.recover(self.root, self.plan)
        self.assertEqual(self.bytes(), self.before)

    def test_old_per_file_journal_remains_recoverable(self):
        self.crash_after_first_replacement()
        payload = json.loads(self.journal().read_bytes())
        payload['phase'] = 'applying'
        payload['entries'][0]['status'] = 'applying'
        self.journal().write_text(json.dumps(payload))
        (self.operation() / 'intent.json').unlink()
        self.assertEqual(self.engine.recover(self.root, self.plan)['status'], 'recovered')
        self.assertEqual(self.bytes(), self.before)

    def test_crash_before_commit_and_again_during_rollback_can_resume(self):
        def fail(event, details):
            if event == 'after_replace' and details['path'].startswith('.scriptneko/state-'):
                raise PowerLoss()
        with self.assertRaises(PowerLoss):
            NativeGameApplication(fault=fail).run(self.root, self.plan, self.outputs, FIRST)
        self.assertEqual(self.bytes(), self.after)
        def interrupt(event, details):
            if event == 'after_replace' and details['path'] == 'data/image.arc':
                raise PowerLoss()
        with self.assertRaises(PowerLoss):
            NativeGameApplication(fault=interrupt).recover(self.root, self.plan)
        self.assertEqual(self.engine.recover(self.root, self.plan)['status'], 'recovered')
        self.assertEqual(self.bytes(), self.before)
        self.assertFalse(self.journal().exists())

    def test_plan_is_pinned_and_full_journal_writes_are_constant(self):
        count = 12
        files = {f'{i}.arc': b'original' for i in range(count)}
        for path, raw in files.items():
            (self.root / path).write_bytes(raw)
        self.plan['files'] = [dict(name=name, path=name, **digest(raw)) for name, raw in files.items()]
        outputs = self.output_files({path: b'translated' for path in files})
        full, intents = [], []
        def record(event, details):
            if event != 'after_replace':
                return
            relative = details['path']
            if relative == '.scriptneko/application.json':
                full.append(json.loads(self.journal().read_bytes())['phase'])
            if relative.endswith('/intent.json'):
                intents.append((self.root / relative).stat().st_size)
            if relative in files or relative.endswith('/stage/0.bin'):
                with self.assertRaises(OSError):
                    self.journal().write_bytes(b'invalid')
        result = NativeGameApplication(fault=record).run(self.root, self.plan, outputs, FIRST)
        self.assertEqual(result['changed'], count)
        self.assertEqual(full, ['prepared', 'applying_indexed', 'completed'])
        self.assertEqual(len(intents), count + 1)
        self.assertLess(max(intents), 256)
        self.assertFalse((self.operation() / 'intent.json').exists())

    def test_revocation_during_apply_rolls_back_ignoring_revoked_progress_on_recovery(self):
        def guard(progress):
            if progress['phase'] == 'applying':
                raise GameApplicationError('forbidden')
        self.expect_code('forbidden', lambda: self.engine.run(self.root, self.plan, self.outputs, FIRST, on_progress=guard))
        self.assertEqual(self.bytes(), self.before)
        self.assertFalse(self.journal().exists())

    def test_concurrent_application_is_rejected(self):
        checked = False
        def guard(progress):
            nonlocal checked
            if not checked:
                checked = True
                self.expect_code('busy', lambda: self.engine.run(self.root, self.plan, self.outputs, SECOND))
        self.engine.run(self.root, self.plan, self.outputs, FIRST, on_progress=guard)
        self.assertTrue(checked)

    def test_hardlinked_original_does_not_modify_other_name(self):
        outside = self.temporary / 'hardlinked-original'
        os.link(self.root / 'scene.arc', outside)
        self.engine.run(self.root, self.plan, self.outputs, FIRST)
        self.assertEqual(outside.read_bytes(), self.before['scene.arc'])
        self.assertEqual((self.root / 'scene.arc').read_bytes(), self.after['scene.arc'])

    def test_linked_destination_is_rejected(self):
        outside = self.temporary / 'outside-file'
        outside.write_bytes(self.before['scene.arc'])
        (self.root / 'scene.arc').unlink()
        try:
            (self.root / 'scene.arc').symlink_to(outside)
        except OSError:
            self.skipTest('Windows developer-mode symlink permission is unavailable')
        self.expect_code('wrong_folder', lambda: self.engine.run(self.root, self.plan, self.outputs, FIRST))
        self.assertEqual(outside.read_bytes(), self.before['scene.arc'])

    def test_junction_in_metadata_and_destination_is_rejected_without_following(self):
        import _winapi
        outside = self.temporary / 'outside-directory'
        outside.mkdir()
        sentinel = outside / 'sentinel'
        sentinel.write_bytes(b'protected')
        link = self.root / '.scriptneko'
        _winapi.CreateJunction(str(outside), str(link))
        self.expect_code('unsafe_path', lambda: self.engine.run(self.root, self.plan, self.outputs, FIRST))
        self.assertEqual(sorted(path.name for path in outside.iterdir()), ['sentinel'])
        link.rmdir()
        (self.root / 'data').rename(self.root / 'old-data')
        (outside / 'image.arc').write_bytes(self.before['data/image.arc'])
        _winapi.CreateJunction(str(outside), str(self.root / 'data'))
        self.expect_code('wrong_folder', lambda: self.engine.run(self.root, self.plan, self.outputs, FIRST))
        self.assertEqual((outside / 'image.arc').read_bytes(), self.before['data/image.arc'])
        self.assertEqual(sentinel.read_bytes(), b'protected')

    def test_state_publication_failure_restores_prior_successful_revision(self):
        self.engine.run(self.root, self.plan, self.outputs, FIRST)
        newer = {name: content + b' edited' for name, content in self.after.items()}
        triggered = False
        def fault(event, details):
            nonlocal triggered
            if not triggered and event == 'after_replace' and details['path'].startswith('.scriptneko/state-'):
                triggered = True
                raise OSError('state acknowledgement lost')
        self.expect_code('filesystem_error', lambda: NativeGameApplication(fault=fault).run(
            self.root, self.plan, self.output_files(newer), SECOND))
        self.assertEqual(self.bytes(), self.after)
        state = json.loads((self.root / '.scriptneko' / ('state-' + PROJECT + '.json')).read_text())
        self.assertEqual(state['files'][0]['applied'], digest(self.after['scene.arc']))
        self.assertFalse(self.journal().exists())

    def test_revocation_after_one_file_was_installed_restores_it(self):
        triggered = False
        def guard(progress):
            nonlocal triggered
            if progress['phase'] == 'applying' and (self.root / 'scene.arc').read_bytes() == self.after['scene.arc']:
                triggered = True
                raise GameApplicationError('forbidden')
        self.expect_code('forbidden', lambda: self.engine.run(self.root, self.plan, self.outputs, FIRST, on_progress=guard))
        self.assertTrue(triggered)
        self.assertEqual(self.bytes(), self.before)

    def test_failure_during_rollback_retains_a_recoverable_journal(self):
        replacements = 0
        def fault(event, details):
            nonlocal replacements
            if event == 'after_replace' and details['path'] == 'scene.arc':
                replacements += 1
                if replacements == 1:
                    raise OSError('force rollback')
            if event == 'before_replace' and details['path'] == 'scene.arc' and replacements == 1:
                raise OSError('rollback disk temporarily unavailable')
        self.expect_code('recovery_required', lambda: NativeGameApplication(fault=fault).run(
            self.root, self.plan, self.outputs, FIRST))
        self.assertEqual((self.root / 'scene.arc').read_bytes(), self.after['scene.arc'])
        self.assertTrue(self.journal().exists())
        self.assertEqual(json.loads(self.journal().read_text())['phase'], 'recovery_required')
        self.assertEqual(self.engine.recover(self.root, self.plan)['status'], 'recovered')
        self.assertEqual(self.bytes(), self.before)

    def test_pinned_ancestor_cannot_be_renamed_but_child_atomic_replace_works(self):
        with pinned_directory(self.root / 'data'):
            with self.assertRaises(OSError):
                (self.root / 'data').rename(self.root / 'renamed')
            temporary = self.root / 'data' / 'test.tmp'
            temporary.write_bytes(b'new')
            os.replace(temporary, self.root / 'data' / 'image.arc')
        self.assertEqual((self.root / 'data' / 'image.arc').read_bytes(), b'new')

    def test_file_read_lease_denies_replacement_while_parent_can_accept_other_file(self):
        with open_readonly(self.root, 'scene.arc', prevent_changes=True, writable_parents=True):
            with self.assertRaises(OSError):
                (self.root / 'scene.arc').write_bytes(b'bad')
            temporary = self.root / 'test.tmp'
            temporary.write_bytes(b'new')
            os.replace(temporary, self.root / 'unrelated.arc')

    def test_plan_paths_and_aliases_are_independently_validated(self):
        for bad in ('../outside', 'C:/outside', 'data\\scene.arc', '.scriptneko/state.json',
                    'data/CON.txt', 'data/../scene.arc', 'data/scene.arc.', 'data/\ud800'):
            changed = deepcopy(self.plan)
            changed['files'][0]['path'] = bad
            self.expect_code('invalid_plan', lambda: self.engine.run(self.root, changed, self.outputs, FIRST))
        changed = deepcopy(self.plan)
        changed['files'][0]['path'] = 'DATA/scene.arc'
        self.expect_code('invalid_plan', lambda: self.engine.run(self.root, changed, self.outputs, FIRST))

    def test_inspection_of_pristine_folder_has_no_side_effect(self):
        self.assertEqual(self.engine.inspect(self.root, self.plan), {'pending': False})
        self.assertFalse((self.root / '.scriptneko').exists())

    def test_zero_length_export_and_large_chunked_transfer(self):
        after = {'scene.arc': b'', 'data/image.arc': b'x' * (2 * 1024**2 + 17)}
        result = self.engine.run(self.root, self.plan, self.output_files(after), FIRST)
        self.assertEqual(result['changed'], 2)
        self.assertEqual(self.bytes(), after)

    def test_separate_cancel_checkpoints_restore_files_before_the_commit_cutoff(self):
        for phase in ('checking', 'staging', 'backup', 'committing'):
            with self.subTest(phase=phase):
                def checkpoint(current):
                    if current == phase:
                        raise GameApplicationError('aborted')
                self.expect_code('aborted', lambda: self.engine.run(
                    self.root, self.plan, self.outputs, FIRST, checkpoint=checkpoint))
                self.assertEqual(self.bytes(), self.before)
                self.assertFalse(self.journal().exists())
                self.assertEqual(self.engine.inspect(self.root, self.plan), {'pending': False})

    def test_cancel_after_an_installed_replacement_rolls_back_without_cancelling_rollback(self):
        requested = False
        phases = []
        def fault(event, details):
            nonlocal requested
            if event == 'after_replace' and details['path'] == 'scene.arc':
                requested = True
        def checkpoint(phase):
            phases.append(phase)
            if requested:
                raise GameApplicationError('aborted')
        progress = []
        self.expect_code('aborted', lambda: NativeGameApplication(fault=fault).run(
            self.root, self.plan, self.outputs, FIRST, checkpoint=checkpoint, on_progress=progress.append))
        self.assertTrue(requested)
        self.assertTrue(any(value['phase'] == 'rolling_back' for value in progress))
        self.assertNotIn('rolling_back', phases)
        self.assertEqual(self.bytes(), self.before)
        self.assertFalse(self.journal().exists())

    def test_commit_checkpoint_is_last_for_both_changed_and_noop_success(self):
        for operation in (FIRST, SECOND):
            phases = []
            result = self.engine.run(self.root, self.plan, self.outputs, operation, checkpoint=phases.append)
            self.assertEqual(phases[-1], 'committing')
            self.assertEqual(phases.count('committing'), 1)
            self.assertEqual(result['changed'], 2 if operation == FIRST else 0)
            self.assertEqual(self.bytes(), self.after)

    def test_disk_budget_is_checked_before_any_installed_write(self):
        with patch('scriptneko.game_application.native.shutil.disk_usage') as usage:
            usage.return_value.free = 1
            self.expect_code('storage_full', lambda: self.engine.run(self.root, self.plan, self.outputs, FIRST))
        self.assertEqual(self.bytes(), self.before)
        self.assertFalse(self.journal().exists())


if __name__ == '__main__':
    unittest.main()
