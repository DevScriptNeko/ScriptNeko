"""Synthetic ports plus one disposable system-utility copy; no real game or picker."""
import json
import os
from pathlib import Path
import shutil
import sqlite3
import struct
import subprocess
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from scriptneko.adapters.local_game_launcher import LocalGameLauncher, GameLaunchError, application_launch_id
from scriptneko.adapters.local_game_native import child_environment, launch_process, pinned_executable
from scriptneko.game_library.paths import GameLibraryPathError
from scriptneko.services.projects import ProjectError


PROJECT = 'a' * 32
OTHER_PROJECT = 'b' * 32


def pe_bytes(marker=0):
    data = bytearray(512)
    data[:2] = b'MZ'
    struct.pack_into('<I', data, 60, 64)
    data[64:68] = b'PE\0\0'
    struct.pack_into('<HH', data, 68, 0x14C, 1)
    struct.pack_into('<HH', data, 84, 224, 0x102)
    struct.pack_into('<H', data, 88, 0x10B)
    struct.pack_into('<H', data, 88 + 68, 2)
    data[-1] = marker
    return bytes(data)


class ManualExecutor:
    def __init__(self):
        self.jobs = []

    def submit(self, function, *args):
        self.jobs.append((function, args))

    def run(self):
        function, arguments = self.jobs.pop(0)
        function(*arguments)


class SyntheticPicker:
    """A function-backed test port with the same explicit native context contract."""
    def __init__(self, choose):
        self.choose = choose

    def capture_context(self):
        return None

    def __call__(self, *, initial_directory=None, context):
        return self.choose(initial_directory=initial_directory)


class LocalGameLauncherTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.game = self.root / 'game' / 'My game.exe'
        self.game.parent.mkdir()
        self.game.write_bytes(pe_bytes())
        self.authorized = {(1, PROJECT), (1, OTHER_PROJECT), (2, PROJECT)}
        self.executor, self.launches = ManualExecutor(), []
        self.picker_calls = 0

        def choose(*, initial_directory=None):
            self.picker_calls += 1
            return self.game

        self.service = self.make(picker=choose)
        self.sequence = 0
        self.launch_revisions = {}

    def authorize(self, actor, project_id):
        if (actor, project_id) not in self.authorized:
            raise ProjectError('forbidden', 'Synthetic authorization denied')

    def make(self, **options):
        defaults = dict(authorize=self.authorize, picker=lambda **_: self.game,
                        launcher=lambda path: self.launches.append(path),
                        executor=self.executor, supported=True)
        defaults.update(options)
        if not hasattr(defaults['picker'], 'capture_context'):
            defaults['picker'] = SyntheticPicker(defaults['picker'])
        if 'folder_picker' in defaults and not hasattr(defaults['folder_picker'], 'capture_context'):
            defaults['folder_picker'] = SyntheticPicker(defaults['folder_picker'])
        service = LocalGameLauncher(self.root / 'private-launcher', **defaults)
        self.addCleanup(service.stop)
        return service

    def launch_action(self, service, actor, project, operation):
        key = (actor, project, operation)
        if key not in self.launch_revisions:
            self.launch_revisions[key] = service.location(actor, project)['revision']
        return service.launch(actor, project, operation, expected_revision=self.launch_revisions[key])

    def lease_action(self, service, actor, project):
        revision = service.location(actor, project)['revision']
        return service.lease_directory(actor, project, expected_revision=revision)

    def operation(self):
        self.sequence += 1
        return f'{self.sequence:032x}'

    def select(self):
        operation = self.operation()
        receipt = self.service.select(1, PROJECT, operation)
        self.assertEqual(receipt['state'], 'selecting')
        self.executor.run()
        final = self.service.status(1, PROJECT, operation)
        self.assertEqual(final['state'], 'selected', final)
        return operation

    def test_select_is_async_and_does_not_launch_or_disclose_paths(self):
        self.assertEqual(self.service.location(1, PROJECT), dict(success=True, available=True, directory=None, executable=None, revision=self.service.location(1, PROJECT)['revision']))
        operation = self.select()
        self.assertEqual(self.picker_calls, 1)
        self.assertEqual(self.launches, [])
        self.assertEqual(self.service.location(1, PROJECT)['executable'], {'filename': self.game.name})
        receipt = self.service.status(1, PROJECT, operation)
        self.assertEqual(receipt['revision'], 2)
        self.assertNotIn(str(self.root), json.dumps(receipt))
        self.assertNotIn('sha256', json.dumps(receipt))
        self.assertFalse((self.game.parent / 'private-launcher').exists())

    def test_first_selection_uses_the_import_directory_without_exposing_it(self):
        directories, resolutions = [], []

        def resolve(actor, project):
            resolutions.append((actor, project))
            return self.game.parent

        def choose(*, initial_directory):
            directories.append(initial_directory)
            return self.game

        self.service = self.make(initial_directory=resolve, picker=choose)
        operation = self.select()
        self.assertEqual(directories, [self.game.parent])
        self.assertEqual(resolutions, [(1, PROJECT)])
        self.assertNotIn(str(self.game.parent), json.dumps(self.service.status(1, PROJECT, operation)))
        self.service.select(1, PROJECT, operation)
        self.service.location(1, PROJECT)
        launch = self.operation()
        self.launch_action(self.service, 1, PROJECT, launch)
        self.executor.run()
        self.assertEqual(resolutions, [(1, PROJECT)])
        self.assertEqual(self.launches, [self.game])

    def test_changing_executable_prefers_its_remembered_directory(self):
        self.select()
        seen = []
        self.service._initial_directory = lambda *_: self.fail('Import hint should not override the chosen EXE folder')
        self.service._picker = SyntheticPicker(lambda *, initial_directory: seen.append(initial_directory))
        operation = self.operation()
        self.service.select(1, PROJECT, operation)
        self.executor.run()
        self.assertEqual(seen, [self.game.parent])
        self.assertEqual(self.service.status(1, PROJECT, operation)['state'], 'cancelled')

    def choose_directory(self, path):
        self.service._folder_picker = SyntheticPicker(lambda **_: path)
        operation = self.operation()
        self.assertEqual(self.service.select_directory(1, PROJECT, operation)['state'], 'selecting')
        self.executor.run()
        receipt = self.service.status(1, PROJECT, operation)
        self.assertEqual(receipt['state'], 'selected', receipt)
        self.assertEqual(receipt['kind'], 'folder')
        return operation

    def test_executable_selection_remembers_import_root_even_for_nested_executable(self):
        imported = self.game.parent
        nested = imported / 'bin' / 'x64'
        nested.mkdir(parents=True)
        executable = nested / 'Nested.exe'
        executable.write_bytes(pe_bytes())
        self.service = self.make(initial_directory=lambda *_: imported, picker=lambda **_: executable)
        self.select()
        self.assertEqual(self.service.get_directory(1, PROJECT), imported)
        location = self.service.location(1, PROJECT)
        self.assertEqual(location['directory'], {'name': imported.name})
        self.assertEqual(location['executable'], {'filename': executable.name})
        self.assertNotIn(str(imported), json.dumps(location))

    def test_directory_selection_is_idempotent_and_changes_the_next_executable_picker(self):
        operation = self.choose_directory(self.game.parent)
        self.assertEqual(self.service.select_directory(1, PROJECT, operation)['state'], 'selected')
        self.assertFalse(self.executor.jobs)
        seen = []
        self.service._picker = SyntheticPicker(lambda *, initial_directory: seen.append(initial_directory))
        self.service.select(1, PROJECT, self.operation())
        self.executor.run()
        self.assertEqual(seen, [self.game.parent])
        receipt = self.service.status(1, PROJECT, operation)
        self.assertEqual(receipt['binding'], {'name': self.game.parent.name})
        self.assertNotIn(str(self.root), json.dumps(receipt))

    def test_directory_and_executable_selection_share_the_import_root_and_owner_capture(self):
        events, token = [], object()

        class FolderPicker:
            def capture_context(self):
                events.append('capture')
                return token

            def __call__(inner, *, initial_directory, context):
                events.append((initial_directory, context is token))
                return self.game.parent

        self.service = self.make(initial_directory=lambda *_: events.append('resolve') or self.game.parent,
                                 folder_picker=FolderPicker())
        operation = self.operation()
        self.service.select_directory(1, PROJECT, operation)
        self.assertEqual(events, ['capture'])
        self.executor.run()
        self.assertEqual(events, ['capture', 'resolve', (self.game.parent, True)])
        self.assertEqual(self.service.get_directory(1, PROJECT), self.game.parent)
        self.assertIsNone(self.service.location(1, PROJECT)['executable'])

    def test_choosing_another_root_clears_unrelated_executable_without_guessing_one(self):
        self.select()
        another = self.root / 'another-game'
        another.mkdir()
        (another / 'Other.exe').write_bytes(pe_bytes())
        self.choose_directory(another)
        self.assertEqual(self.service.get_directory(1, PROJECT), another)
        self.assertIsNone(self.service.location(1, PROJECT)['executable'])
        with self.assertRaises(GameLaunchError) as caught:
            self.launch_action(self.service, 1, PROJECT, self.operation())
        self.assertEqual(caught.exception.code, 'conflict')
        self.assertFalse(self.launches)

    def test_choosing_a_parent_root_retains_an_explicit_nested_executable(self):
        self.select()
        self.choose_directory(self.root)
        self.assertEqual(self.service.get_directory(1, PROJECT), self.root)
        self.assertEqual(self.service.location(1, PROJECT)['executable'], {'filename': self.game.name})

    def test_selecting_new_executable_outside_the_root_rebinds_to_its_parent(self):
        self.choose_directory(self.game.parent)
        another = self.root / 'another-game'
        another.mkdir()
        executable = another / 'Other.exe'
        executable.write_bytes(pe_bytes())
        self.service._picker = SyntheticPicker(lambda **_: executable)
        self.select()
        self.assertEqual(self.service.get_directory(1, PROJECT), another)

    def test_clearing_executable_keeps_directory_and_private_binding_survives_restart(self):
        self.select()
        self.service.clear(1, PROJECT)
        self.assertEqual(self.service.get_directory(1, PROJECT), self.game.parent)
        self.service.stop()
        restarted = self.make()
        self.assertEqual(restarted.get_directory(1, PROJECT), self.game.parent)
        self.assertIsNone(restarted.location(1, PROJECT)['executable'])
        self.assertIsNone(restarted.get_directory(2, PROJECT))
        self.assertIsNone(restarted.get_directory(1, OTHER_PROJECT))

    def test_replaced_root_does_not_inherit_permission_even_when_it_contains_identical_files(self):
        self.select()
        previous = self.game.parent.with_name('old-game')
        self.game.parent.rename(previous)
        self.game.parent.mkdir()
        self.game.write_bytes(pe_bytes())
        with self.assertRaises(GameLaunchError) as caught:
            self.service.get_directory(1, PROJECT)
        self.assertEqual(caught.exception.code, 'directory_changed')
        self.assertNotIn(str(self.root), str(caught.exception))

    def test_root_replacement_between_lookup_and_lease_pin_never_inherits_write_authority(self):
        self.select()
        revision = self.service.location(1, PROJECT)['revision']
        lookup = self.service.get_directory
        def replaced(actor, project):
            selected = lookup(actor, project)
            selected.rename(selected.with_name('old-game'))
            selected.mkdir()
            self.game.write_bytes(pe_bytes())
            return selected
        with patch.object(self.service, 'get_directory', side_effect=replaced):
            with self.assertRaises(GameLaunchError) as caught:
                with self.service.lease_directory(1, PROJECT, expected_revision=revision):
                    self.fail('A replacement directory acquired the old write consent')
        self.assertEqual(caught.exception.code, 'directory_changed')
        self.assertEqual(self.service._leases, {})

    @unittest.skipUnless(os.name == 'nt', 'Windows sharing mode denies directory replacement while writing')
    def test_application_lease_keeps_the_attested_directory_pinned_until_return(self):
        self.select()
        revision = self.service.location(1, PROJECT)['revision']
        with self.service.lease_directory(1, PROJECT, expected_revision=revision):
            with self.assertRaises(OSError):
                self.game.parent.rename(self.game.parent.with_name('moved-game'))
            (self.game.parent / 'translated.bin').write_bytes(b'Translated content')
        self.game.parent.rename(self.game.parent.with_name('moved-game'))

    def test_mutable_directory_content_does_not_revoke_the_same_directory_identity(self):
        self.select()
        (self.game.parent / 'new-file.bin').write_bytes(b'new translation')
        self.assertEqual(self.service.get_directory(1, PROJECT), self.game.parent)

    def test_apply_lease_blocks_mutations_and_launch_without_blocking_read_only_status(self):
        self.select()
        with self.lease_action(self.service, 1, PROJECT) as root:
            self.assertEqual(root, self.game.parent)
            self.assertEqual(self.service.get_directory(1, PROJECT), root)
            self.assertTrue(self.service.location(1, PROJECT)['available'])
            for action in [lambda: self.service.select(1, PROJECT, self.operation()),
                           lambda: self.service.select_directory(1, PROJECT, self.operation()),
                           lambda: self.launch_action(self.service, 1, PROJECT, self.operation()),
                           lambda: self.service.clear(1, PROJECT),
                           lambda: self.service.clear_directory(1, PROJECT)]:
                with self.assertRaises(GameLaunchError) as caught:
                    action()
                self.assertEqual(caught.exception.code, 'conflict')
            self.assertFalse(self.executor.jobs)
        operation = self.operation()
        self.launch_action(self.service, 1, PROJECT, operation)
        self.executor.run()
        self.assertEqual(self.service.status(1, PROJECT, operation)['state'], 'launched')

    def test_durable_application_pending_blocks_launch_and_reselection_but_not_its_own_lease(self):
        self.select()
        busy = []
        self.service._application_busy = lambda actor, project: busy.append((actor, project)) or True
        with self.lease_action(self.service, 1, PROJECT):
            pass
        self.assertFalse(busy)
        for action in [lambda: self.service.select(1, PROJECT, self.operation()),
                       lambda: self.service.select_directory(1, PROJECT, self.operation()),
                       lambda: self.launch_action(self.service, 1, PROJECT, self.operation()),
                       lambda: self.service.clear(1, PROJECT),
                       lambda: self.service.clear_directory(1, PROJECT)]:
            with self.assertRaises(GameLaunchError) as caught:
                action()
            self.assertEqual(caught.exception.code, 'conflict')
        self.assertEqual(len(busy), 5)

    def test_committed_application_handoff_excludes_only_its_own_durable_busy_record(self):
        self.select()
        application = self.operation()
        child = application_launch_id(application)
        observed = []
        def busy(actor, project, *, exclude_operation=None):
            observed.append((actor, project, exclude_operation))
            return exclude_operation != application
        self.service._application_busy = busy
        with self.assertRaises(GameLaunchError):
            self.launch_action(self.service, 1, PROJECT, self.operation())
        revision = self.service.location(1, PROJECT)['revision']
        result = self.service.launch_after_application(1, PROJECT, child,
            expected_revision=revision, application_id=application)
        self.assertEqual(result['state'], 'launching')
        self.executor.run()
        self.assertEqual(self.service.status(1, PROJECT, child)['state'], 'launched')
        self.assertEqual(self.launches, [self.game])
        self.assertEqual(observed, [(1, PROJECT, None), (1, PROJECT, application)])
        replay = self.service.launch_after_application(1, PROJECT, child,
            expected_revision=revision, application_id=application)
        self.assertEqual(replay['state'], 'launched')
        self.assertFalse(self.executor.jobs)

    def test_application_handoff_cannot_change_its_child_id_or_bypass_an_active_write_lease(self):
        self.select()
        application = self.operation()
        revision = self.service.location(1, PROJECT)['revision']
        with self.assertRaises(GameLaunchError) as caught:
            self.service.launch_after_application(1, PROJECT, self.operation(),
                expected_revision=revision, application_id=application)
        self.assertEqual(caught.exception.code, 'invalid')
        with self.service.lease_directory(1, PROJECT, expected_revision=revision):
            with self.assertRaises(GameLaunchError) as caught:
                self.service.launch_after_application(1, PROJECT, application_launch_id(application),
                    expected_revision=revision, application_id=application)
            self.assertEqual(caught.exception.code, 'conflict')
        self.assertFalse(self.launches)
        self.assertFalse(self.executor.jobs)

    def test_failed_application_releases_the_binding_lease(self):
        self.select()
        with self.assertRaisesRegex(RuntimeError, 'synthetic copy failed'):
            with self.lease_action(self.service, 1, PROJECT):
                raise RuntimeError('synthetic copy failed')
        self.assertEqual(self.service.clear(1, PROJECT)['executable'], None)

    def test_location_displays_import_folder_initially_and_keeps_stale_folder_repairable(self):
        self.service = self.make(initial_directory=lambda *_: self.game.parent)
        self.assertEqual(self.service.location(1, PROJECT)['directory'], {'name': self.game.parent.name})
        self.game.parent.rename(self.game.parent.with_name('moved-game'))
        self.assertEqual(self.service.location(1, PROJECT)['directory'], {'name': self.game.parent.name})
        with self.assertRaises(GameLaunchError) as caught:
            self.service.get_directory(1, PROJECT)
        self.assertEqual(caught.exception.code, 'directory_changed')

    def test_same_installation_in_another_project_cannot_launch_or_change_binding_during_apply(self):
        self.select()
        operation = self.operation()
        self.service.select(1, OTHER_PROJECT, operation)
        self.executor.run()
        with self.lease_action(self.service, 1, PROJECT):
            for action in [lambda: self.launch_action(self.service, 1, OTHER_PROJECT, self.operation()),
                           lambda: self.service.select(1, OTHER_PROJECT, self.operation()),
                           lambda: self.service.clear_directory(1, OTHER_PROJECT)]:
                with self.assertRaises(GameLaunchError) as caught:
                    action()
                self.assertEqual(caught.exception.code, 'conflict')
            with self.assertRaises(GameLaunchError):
                with self.lease_action(self.service, 1, OTHER_PROJECT):
                    self.fail('Overlapping installation lease acquired')
        self.assertFalse(self.launches)

    def test_pending_launch_also_blocks_another_project_applying_to_the_same_installation(self):
        self.select()
        self.service.select(1, OTHER_PROJECT, self.operation())
        self.executor.run()
        operation = self.operation()
        self.launch_action(self.service, 1, PROJECT, operation)
        with self.assertRaises(GameLaunchError) as caught:
            with self.lease_action(self.service, 1, OTHER_PROJECT):
                self.fail('Copy raced with another project launching this installation')
        self.assertEqual(caught.exception.code, 'conflict')
        self.executor.run()
        with self.lease_action(self.service, 1, OTHER_PROJECT):
            pass

    def test_folder_selection_cannot_rebind_an_unbound_project_into_an_active_installation(self):
        self.select()
        self.service._folder_picker = SyntheticPicker(lambda **_: self.game.parent)
        with self.lease_action(self.service, 1, PROJECT):
            operation = self.operation()
            self.service.select_directory(1, OTHER_PROJECT, operation)
            self.executor.run()
            self.assertEqual(self.service.status(1, OTHER_PROJECT, operation)['state'], 'failed')
            self.assertIsNone(self.service.get_directory(1, OTHER_PROJECT))

    def test_apply_lease_releases_the_lifecycle_lock_for_other_http_status_threads(self):
        from threading import Thread
        self.select()
        read = Event()
        with self.lease_action(self.service, 1, PROJECT):
            def status():
                self.service.location(1, PROJECT)
                read.set()
            worker = Thread(target=status)
            worker.start()
            responsive = read.wait(timeout=1)
        worker.join(timeout=1)
        self.assertTrue(responsive, 'Applying held the lifecycle lock across filesystem I/O')

    def test_installation_revision_is_stable_private_and_survives_restart(self):
        self.select()
        overview = self.service.location(1, PROJECT)
        revision = overview['revision']
        self.assertRegex(revision, '^[a-f0-9]{64}$')
        self.assertEqual(self.service.location(1, PROJECT)['revision'], revision)
        self.service.stop()
        restarted = self.make()
        self.assertEqual(restarted.location(1, PROJECT)['revision'], revision)
        self.assertNotIn(str(self.root), json.dumps(overview))
        self.assertNotIn('identity', overview)

    def test_stale_tab_cannot_apply_or_launch_after_another_tab_changes_the_game(self):
        self.select()
        before = self.service.location(1, PROJECT)['revision']
        another = self.root / 'another-game'
        another.mkdir()
        executable = another / 'Other.exe'
        executable.write_bytes(pe_bytes())
        self.choose_directory(another)
        self.service._picker = SyntheticPicker(lambda **_: executable)
        self.select()
        after = self.service.location(1, PROJECT)['revision']
        self.assertNotEqual(before, after)
        with self.assertRaises(GameLaunchError) as caught:
            self.service.launch(1, PROJECT, self.operation(), expected_revision=before)
        self.assertEqual(caught.exception.code, 'location_changed')
        with self.assertRaises(GameLaunchError) as caught:
            with self.service.lease_directory(1, PROJECT, expected_revision=before):
                self.fail('Stale application context granted')
        self.assertEqual(caught.exception.code, 'location_changed')
        self.assertFalse(self.executor.jobs)
        self.assertFalse(self.launches)
        with self.service.lease_directory(1, PROJECT, expected_revision=after) as selected:
            self.assertEqual(selected, another)
        operation = self.operation()
        self.service.launch(1, PROJECT, operation, expected_revision=after)
        self.executor.run()
        self.assertEqual(self.launches, [executable])

    def test_executable_change_in_the_same_folder_invalidates_the_previous_context(self):
        self.select()
        before = self.service.location(1, PROJECT)['revision']
        executable = self.game.with_name('Other.exe')
        executable.write_bytes(pe_bytes())
        self.service._picker = SyntheticPicker(lambda **_: executable)
        self.select()
        after = self.service.location(1, PROJECT)['revision']
        self.assertNotEqual(before, after)
        with self.assertRaises(GameLaunchError) as caught:
            with self.service.lease_directory(1, PROJECT, expected_revision=before):
                self.fail('Stale application context granted')
        self.assertEqual(caught.exception.code, 'location_changed')

    def test_launch_operation_is_bound_to_its_initial_installation_revision(self):
        self.select()
        before = self.service.location(1, PROJECT)['revision']
        operation = self.operation()
        self.service.launch(1, PROJECT, operation, expected_revision=before)
        self.executor.run()
        self.service.clear(1, PROJECT)
        after = self.service.location(1, PROJECT)['revision']
        self.assertNotEqual(before, after)
        self.assertEqual(self.service.launch(1, PROJECT, operation, expected_revision=before)['state'], 'launched')
        with self.assertRaises(GameLaunchError) as caught:
            self.service.launch(1, PROJECT, operation, expected_revision=after)
        self.assertEqual(caught.exception.code, 'conflict')
        self.assertEqual(self.launches, [self.game])

    def test_launch_and_apply_require_an_explicit_canonical_installation_revision(self):
        self.select()
        with self.assertRaises(TypeError):
            self.service.launch(1, PROJECT, self.operation())
        with self.assertRaises(TypeError):
            self.service.lease_directory(1, PROJECT)
        for revision in (None, True, 1, {}, '', 'a'*63, 'A'*64, 'a'*64+'\n'):
            with self.subTest(revision=revision), self.assertRaises(GameLaunchError) as caught:
                self.service.launch(1, PROJECT, self.operation(), expected_revision=revision)
            self.assertEqual(caught.exception.code, 'invalid')
            with self.subTest(revision=revision), self.assertRaises(GameLaunchError) as caught:
                with self.service.lease_directory(1, PROJECT, expected_revision=revision):
                    self.fail('Invalid revision granted application authority')
            self.assertEqual(caught.exception.code, 'invalid')
        self.assertFalse(self.executor.jobs)

    def test_storage_revision_migration_keeps_old_launch_receipts_readable_without_reexecution(self):
        self.select()
        operation = self.operation()
        self.launch_action(self.service, 1, PROJECT, operation)
        self.executor.run()
        revision = self.service.location(1, PROJECT)['revision']
        self.service.stop()
        with self.service._db() as connection:
            connection.execute('ALTER TABLE operations DROP COLUMN location_revision')
        restarted = self.make()
        self.assertEqual(restarted.status(1, PROJECT, operation)['state'], 'launched')
        with self.assertRaises(GameLaunchError) as caught:
            restarted.launch(1, PROJECT, operation, expected_revision=revision)
        self.assertEqual(caught.exception.code, 'conflict')
        self.assertFalse(self.executor.jobs)
        self.assertEqual(self.launches, [self.game])

    def test_pending_folder_selection_is_interrupted_after_restart_without_picker_replay(self):
        operation = self.operation()
        self.service.select_directory(1, PROJECT, operation)
        self.service.stop()
        restarted = self.make(executor=ManualExecutor())
        receipt = restarted.select_directory(1, PROJECT, operation)
        self.assertEqual(receipt['state'], 'failed')
        self.assertEqual(receipt['error']['code'], 'selection_interrupted')
        self.assertIsNone(restarted.get_directory(1, PROJECT))

    def test_read_only_directory_lookup_can_reuse_trusted_import_without_showing_a_picker(self):
        self.service = self.make(initial_directory=lambda *_: self.game.parent,
                                 picker=lambda **_: self.fail('No executable picker expected'))
        self.assertEqual(self.service.get_directory(1, PROJECT), self.game.parent)
        self.assertIsNone(self.service.location(1, PROJECT)['executable'])
        self.assertFalse(self.executor.jobs)

    def test_folder_cancel_and_invalid_folder_do_not_replace_the_remembered_binding(self):
        self.select()
        for selected, expected in [(None, 'cancelled'), (self.game, 'failed')]:
            self.service._folder_picker = SyntheticPicker(lambda **_: selected)
            operation = self.operation()
            self.service.select_directory(1, PROJECT, operation)
            self.executor.run()
            self.assertEqual(self.service.status(1, PROJECT, operation)['state'], expected)
            self.assertEqual(self.service.get_directory(1, PROJECT), self.game.parent)
            self.assertEqual(self.service.location(1, PROJECT)['executable'], {'filename': self.game.name})

    def test_browser_context_is_captured_before_queueing_and_import_io_without_persisting_it(self):
        events, token = [], object()
        game = self.game

        class ContextPicker:
            def capture_context(self):
                events.append('capture')
                return token

            def __call__(self, *, initial_directory=None, context):
                events.append(('picker', context is token, initial_directory))
                return None

        def resolve(*_):
            events.append('resolve')
            return game.parent

        service = self.make(initial_directory=resolve, picker=ContextPicker())
        operation = self.operation()
        first = service.select(1, PROJECT, operation)
        self.assertEqual(events, ['capture'])
        self.assertEqual(service.select(1, PROJECT, operation), first)
        self.assertEqual(events, ['capture'])
        self.executor.run()
        self.assertEqual(events, ['capture', 'resolve', ('picker', True, game.parent)])
        self.assertEqual(service.status(1, PROJECT, operation)['state'], 'cancelled')
        with service._db() as connection:
            intent = connection.execute('SELECT intent FROM operations WHERE operation_id=?', (operation,)).fetchone()[0]
        self.assertIsNone(intent)

    def test_context_capture_failure_never_queues_or_retries_the_picker(self):
        class UnavailablePicker:
            def capture_context(self):
                raise OSError('Private native context unavailable')

            def __call__(self, **_):
                raise AssertionError('Picker must not run')

        service = self.make(picker=UnavailablePicker())
        operation = self.operation()
        service.select(1, PROJECT, operation)
        self.assertFalse(self.executor.jobs)
        receipt = service.select(1, PROJECT, operation)
        self.assertEqual(receipt['state'], 'failed')
        self.assertNotIn(operation, service._active)
        self.assertFalse(service._selecting)

    def test_missing_remembered_folder_falls_back_to_original_import_directory(self):
        self.select()
        moved = self.game.parent.with_name('moved-game')
        self.game.parent.rename(moved)
        seen = []
        self.service._initial_directory = lambda *_: moved
        self.service._picker = SyntheticPicker(lambda *, initial_directory: seen.append(initial_directory))
        operation = self.operation()
        self.service.select(1, PROJECT, operation)
        self.executor.run()
        self.assertEqual(seen, [moved])
        self.assertEqual(self.service.status(1, PROJECT, operation)['state'], 'cancelled')

    def test_unavailable_or_invalid_import_hint_uses_the_system_default(self):
        for value in [None, 'relative-path', self.root / 'missing-folder', self.game]:
            with self.subTest(value=value):
                seen = []
                service = self.make(initial_directory=lambda *_: value,
                                    picker=lambda *, initial_directory: seen.append(initial_directory))
                operation = self.operation()
                service.select(1, PROJECT, operation)
                self.executor.run()
                self.assertEqual(seen, [None])
                self.assertEqual(service.status(1, PROJECT, operation)['state'], 'cancelled')

    def test_directory_resolution_authority_revocation_prevents_the_picker(self):
        def revoked(*_):
            raise ProjectError('forbidden', 'Private hint is no longer authorized')

        service = self.make(initial_directory=revoked, picker=lambda **_: self.fail('Picker opened after revocation'))
        operation = self.operation()
        service.select(1, PROJECT, operation)
        self.executor.run()
        receipt = service.status(1, PROJECT, operation)
        self.assertEqual(receipt['state'], 'failed')
        self.assertEqual(receipt['error']['code'], 'forbidden')

    def test_missing_import_folder_exception_does_not_leak_or_block_selection(self):
        def missing(*_):
            raise FileNotFoundError('Private path: ' + str(self.root))

        seen = []
        service = self.make(initial_directory=missing, picker=lambda *, initial_directory: seen.append(initial_directory))
        operation = self.operation()
        service.select(1, PROJECT, operation)
        self.executor.run()
        self.assertEqual(seen, [None])
        receipt = service.status(1, PROJECT, operation)
        self.assertEqual(receipt['state'], 'cancelled')
        self.assertNotIn(str(self.root), json.dumps(receipt))

    def test_launch_is_explicit_and_same_operation_never_starts_twice(self):
        self.select()
        operation = self.operation()
        receipt = self.launch_action(self.service, 1, PROJECT, operation)
        self.assertEqual(receipt['state'], 'launching')
        self.assertEqual(self.launches, [])
        self.assertEqual(self.launch_action(self.service, 1, PROJECT, operation), receipt)
        self.assertEqual(len(self.executor.jobs), 1)
        self.executor.run()
        final = self.launch_action(self.service, 1, PROJECT, operation)
        self.assertEqual(final['state'], 'launched')
        self.assertEqual(self.launches, [self.game])
        self.assertFalse(self.executor.jobs)

    def test_binding_and_receipts_survive_restart_without_relaunch(self):
        self.select()
        operation = self.operation()
        self.launch_action(self.service, 1, PROJECT, operation)
        self.executor.run()
        self.service.stop()
        restarted = self.make()
        self.assertEqual(restarted.location(1, PROJECT)['executable']['filename'], self.game.name)
        self.assertEqual(self.launch_action(restarted, 1, PROJECT, operation)['state'], 'launched')
        self.assertEqual(self.launches, [self.game])

    def test_inflight_launch_becomes_uncertain_after_restart_and_is_not_reexecuted(self):
        self.select()
        operation = self.operation()
        self.launch_action(self.service, 1, PROJECT, operation)
        self.service.stop()
        restarted = self.make(executor=ManualExecutor())
        receipt = self.launch_action(restarted, 1, PROJECT, operation)
        self.assertEqual(receipt['state'], 'uncertain')
        self.assertEqual(receipt['error']['code'], 'uncertain')
        self.assertEqual(self.launches, [])

    def test_pending_selection_after_restart_is_failed_and_never_reopens_a_dialog(self):
        operation = self.operation()
        self.service.select(1, PROJECT, operation)
        self.service.stop()
        restarted = self.make(executor=ManualExecutor())
        receipt = restarted.select(1, PROJECT, operation)
        self.assertEqual(receipt['state'], 'failed')
        self.assertEqual(receipt['error']['code'], 'selection_interrupted')
        self.assertEqual(self.picker_calls, 0)

    def test_changed_same_size_executable_requires_explicit_reselection(self):
        self.select()
        self.game.write_bytes(pe_bytes(1))
        operation = self.operation()
        self.launch_action(self.service, 1, PROJECT, operation)
        self.executor.run()
        receipt = self.service.status(1, PROJECT, operation)
        self.assertEqual(receipt['state'], 'failed')
        self.assertEqual(receipt['error']['code'], 'source_changed')
        self.assertEqual(self.launches, [])

    def test_identity_change_even_for_identical_bytes_requires_reselection(self):
        self.select()
        old = self.game.with_suffix('.old')
        self.game.rename(old)
        self.game.write_bytes(pe_bytes())
        operation = self.operation()
        self.launch_action(self.service, 1, PROJECT, operation)
        self.executor.run()
        self.assertEqual(self.service.status(1, PROJECT, operation)['error']['code'], 'source_changed')
        self.assertEqual(self.launches, [])

    def test_cancel_keeps_previous_binding_and_never_launches(self):
        self.select()
        self.service._picker = SyntheticPicker(lambda **_: None)
        operation = self.operation()
        self.service.select(1, PROJECT, operation)
        self.executor.run()
        receipt = self.service.status(1, PROJECT, operation)
        self.assertEqual(receipt['state'], 'cancelled')
        self.assertIsNone(receipt['error'])
        self.assertEqual(self.service.location(1, PROJECT)['executable']['filename'], self.game.name)

    def test_authorization_is_checked_before_private_read_and_again_in_worker(self):
        self.select()
        self.authorized.remove((1, PROJECT))
        for action in [lambda: self.service.location(1, PROJECT), lambda: self.service.clear(1, PROJECT),
                       lambda: self.service.select(1, PROJECT, self.operation())]:
            with self.assertRaises(ProjectError) as caught:
                action()
            self.assertEqual(caught.exception.code, 'forbidden')
        self.authorized.add((1, PROJECT))
        operation = self.operation()
        self.launch_action(self.service, 1, PROJECT, operation)
        self.authorized.remove((1, PROJECT))
        self.executor.run()
        self.authorized.add((1, PROJECT))
        self.assertEqual(self.service.status(1, PROJECT, operation)['error']['code'], 'forbidden')
        self.assertEqual(self.launches, [])

    def test_binding_and_operation_ownership_are_project_and_actor_scoped(self):
        operation = self.select()
        self.assertIsNone(self.service.location(2, PROJECT)['executable'])
        self.assertIsNone(self.service.location(1, OTHER_PROJECT)['executable'])
        for actor, project_id in [(2, PROJECT), (1, OTHER_PROJECT)]:
            for action in [lambda: self.service.status(actor, project_id, operation),
                           lambda: self.launch_action(self.service, actor, project_id, operation)]:
                with self.assertRaises(GameLaunchError) as caught:
                    action()
                self.assertEqual(caught.exception.code, 'not_found')

    def test_clear_removes_binding_but_retains_launch_idempotency_receipts(self):
        self.select()
        operation = self.operation()
        self.launch_action(self.service, 1, PROJECT, operation)
        self.executor.run()
        self.assertIsNone(self.service.clear(1, PROJECT)['executable'])
        self.assertEqual(self.launch_action(self.service, 1, PROJECT, operation)['state'], 'launched')
        self.assertEqual(self.launches, [self.game])
        with self.assertRaises(GameLaunchError):
            self.launch_action(self.service, 1, PROJECT, self.operation())

    def test_active_selection_and_owner_operations_are_bounded(self):
        first = self.operation()
        self.service.select(1, PROJECT, first)
        for action in [lambda: self.service.select(2, PROJECT, self.operation()),
                       lambda: self.service.select(1, PROJECT, self.operation()),
                       lambda: self.service.clear(1, PROJECT)]:
            with self.assertRaises(GameLaunchError) as caught:
                action()
            self.assertEqual(caught.exception.code, 'conflict')
        self.assertEqual(len(self.executor.jobs), 1)

    def test_history_capacity_refuses_new_work_instead_of_forgetting_launch_receipts(self):
        self.service._limit = 2
        self.select()
        operation = self.operation()
        self.launch_action(self.service, 1, PROJECT, operation)
        self.executor.run()
        self.assertEqual(self.launch_action(self.service, 1, PROJECT, operation)['state'], 'launched')
        with self.assertRaises(GameLaunchError) as caught:
            self.launch_action(self.service, 1, PROJECT, self.operation())
        self.assertEqual(caught.exception.code, 'limit')

    def test_unknown_or_noncanonical_ids_are_rejected_without_scheduling(self):
        for operation in [None, True, 2, '../x', 'a' * 32 + '\n', 'A' * 32, '__proto__']:
            with self.assertRaises(GameLaunchError):
                self.service.select(1, PROJECT, operation)
        for actor in [None, True, -1, '1']:
            with self.assertRaises(GameLaunchError):
                self.service.location(actor, PROJECT)
        with self.assertRaises(GameLaunchError):
            self.service.select(1, PROJECT, {'path': str(self.game)})
        self.assertFalse(self.executor.jobs)

    def test_invalid_executable_and_redacted_port_failures_do_not_persist_authority(self):
        for contents in [b'hello', b'MZ' + b'\0' * 510, pe_bytes()[:100]]:
            self.game.write_bytes(contents)
            operation = self.operation()
            self.service.select(1, PROJECT, operation)
            self.executor.run()
            self.assertEqual(self.service.status(1, PROJECT, operation)['error']['code'], 'invalid_executable')
            self.assertIsNone(self.service.location(1, PROJECT)['executable'])
        self.service._picker = SyntheticPicker(lambda **_: (_ for _ in ()).throw(RuntimeError('secret-token ' + str(self.game))))
        operation = self.operation()
        self.service.select(1, PROJECT, operation)
        self.executor.run()
        self.assertNotIn('secret-token', json.dumps(self.service.status(1, PROJECT, operation)))

    def test_unknown_launcher_failure_is_uncertain_and_never_replayed(self):
        self.select()
        calls = []

        def ambiguous(path):
            calls.append(path)
            raise RuntimeError('failure after process may have started')

        self.service._launcher = ambiguous
        operation = self.operation()
        self.launch_action(self.service, 1, PROJECT, operation)
        self.executor.run()
        self.assertEqual(self.launch_action(self.service, 1, PROJECT, operation)['state'], 'uncertain')
        self.assertEqual(calls, [self.game])

    def test_os_error_after_entering_launch_port_is_conservatively_uncertain(self):
        self.select()
        calls = []

        def ambiguous(path):
            calls.append(path)
            raise OSError('Process may have started before this acknowledgement failed')

        self.service._launcher = ambiguous
        operation = self.operation()
        self.launch_action(self.service, 1, PROJECT, operation)
        self.executor.run()
        self.assertEqual(self.launch_action(self.service, 1, PROJECT, operation)['state'], 'uncertain')
        self.assertEqual(calls, [self.game])

    def test_launch_intent_is_durable_before_the_process_port_is_called(self):
        self.select()
        operation = self.operation()

        def launch(_path):
            connection = sqlite3.connect(self.root / 'private-launcher' / 'launches.sqlite3')
            try:
                row = connection.execute('SELECT state,intent FROM operations WHERE operation_id=?', (operation,)).fetchone()
            finally:
                connection.close()
            self.assertEqual(row[0], 'launching')
            self.assertEqual(json.loads(row[1])['path'], str(self.game))

        self.service._launcher = launch
        self.launch_action(self.service, 1, PROJECT, operation)
        self.executor.run()
        self.assertEqual(self.service.status(1, PROJECT, operation)['state'], 'launched')

    def test_ambiguous_scheduler_failure_does_not_allow_a_queued_launch(self):
        self.select()
        original_submit = self.executor.submit

        def ambiguous(*arguments):
            original_submit(*arguments)
            raise RuntimeError('acknowledgement lost')

        self.executor.submit = ambiguous
        operation = self.operation()
        self.launch_action(self.service, 1, PROJECT, operation)
        self.executor.run()
        self.assertEqual(self.service.status(1, PROJECT, operation)['state'], 'uncertain')
        self.assertEqual(self.launches, [])

    def test_status_reconciles_a_lost_post_launch_database_ack_without_restart(self):
        self.select()
        operation = self.operation()
        self.launch_action(self.service, 1, PROJECT, operation)
        with patch.object(self.service, '_finish', side_effect=sqlite3.OperationalError('synthetic disk full')):
            with self.assertRaises(sqlite3.OperationalError):
                self.executor.run()
        self.assertNotIn(operation, self.service._active)
        self.assertEqual(self.launches, [self.game])
        self.assertEqual(self.service.status(1, PROJECT, operation)['state'], 'uncertain')
        self.assertEqual(self.launch_action(self.service, 1, PROJECT, operation)['state'], 'uncertain')
        self.assertFalse(self.executor.jobs)

    def test_failed_schedule_and_failed_receipt_storage_do_not_leave_active_flags(self):
        self.select()
        operation = self.operation()
        self.executor.submit = lambda *_: (_ for _ in ()).throw(RuntimeError('scheduler unavailable'))
        with patch.object(self.service, '_finish', side_effect=sqlite3.OperationalError('synthetic disk full')):
            with self.assertRaises(sqlite3.OperationalError):
                self.launch_action(self.service, 1, PROJECT, operation)
        self.assertNotIn(operation, self.service._active)
        self.assertEqual(self.launch_action(self.service, 1, PROJECT, operation)['state'], 'uncertain')
        self.assertEqual(self.launches, [])

    def test_events_deliver_revisions_and_end_after_completion(self):
        operation = self.operation()
        self.service.select(1, PROJECT, operation)
        events = self.service.events(1, PROJECT, operation, heartbeat=0.001)
        self.assertEqual(next(events)['state'], 'selecting')
        self.assertIsNone(next(events))
        self.executor.run()
        self.assertEqual(next(events)['state'], 'selected')
        with self.assertRaises(StopIteration):
            next(events)

    def test_stop_cancels_picker_port_without_owning_or_terminating_game_processes(self):
        class Picker:
            def capture_context(self):
                return None

            def __call__(self, *, initial_directory=None, context):
                return None

            def cancel(self):
                self.cancelled = True

        picker = Picker()
        self.service._picker = picker
        self.select_without_picker = self.service.location(1, PROJECT)
        self.service.stop()
        self.assertTrue(picker.cancelled)
        self.assertFalse(self.service.location(1, PROJECT)['available'])
        with self.assertRaises(GameLaunchError):
            self.launch_action(self.service, 1, PROJECT, self.operation())

    def test_running_picker_worker_is_released_on_stop(self):
        entered, released, finished = Event(), Event(), Event()

        class BlockingPicker:
            def capture_context(self):
                return None

            def __call__(self, *, initial_directory=None, context):
                entered.set()
                released.wait(timeout=5)
                finished.set()
                return None

            def cancel(self):
                released.set()

        service = self.make(executor=None, picker=BlockingPicker())
        service.select(1, PROJECT, self.operation())
        self.assertTrue(entered.wait(timeout=2))
        service.stop()
        self.assertTrue(finished.wait(timeout=2))
        service._executor.shutdown(wait=True)

    def test_unsupported_host_never_invokes_native_ports(self):
        unsupported = self.make(supported=False, picker=lambda **_: self.fail('native picker used'))
        self.assertEqual(unsupported.location(1, PROJECT), dict(success=True, available=False, directory=None, executable=None, revision=None))
        with self.assertRaises(GameLaunchError):
            unsupported.select(1, PROJECT, self.operation())

    @unittest.skipUnless(os.name == 'nt', 'Win32 sharing semantics')
    def test_windows_pinned_executable_blocks_write_and_replacement_until_launch_returns(self):
        with pinned_executable(self.game):
            with self.assertRaises(PermissionError):
                self.game.open('wb')
            with self.assertRaises(PermissionError):
                self.game.rename(self.game.with_name('replaced.exe'))
            with self.assertRaises(PermissionError):
                self.game.parent.rename(self.game.parent.with_name('replaced-directory'))
        self.game.rename(self.game.with_name('released.exe'))

    @unittest.skipUnless(os.name == 'nt', 'Windows loader compatibility')
    def test_windows_loader_accepts_read_lease_for_a_disposable_system_utility_copy(self):
        # This is the only process integration case: execute a disposable copy
        # of Microsoft's no-argument where utility, never a game or its original.
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetSystemDirectoryW.argtypes = [wintypes.LPWSTR, wintypes.UINT]
        kernel.GetSystemDirectoryW.restype = wintypes.UINT
        buffer = ctypes.create_unicode_buffer(32768)
        length = kernel.GetSystemDirectoryW(buffer, len(buffer))
        self.assertTrue(0 < length < len(buffer))
        source = Path(buffer.value) / 'where.exe'
        self.assertTrue(source.is_file())
        copied = self.root / 'where-copy.exe'
        self.assertTrue(copied.resolve().is_relative_to(self.root.resolve()))
        shutil.copyfile(source, copied)
        real_popen = subprocess.Popen

        def hidden(*args, **options):
            options['creationflags'] |= subprocess.CREATE_NO_WINDOW
            return real_popen(*args, **options)

        with patch('scriptneko.adapters.local_game_native.subprocess.Popen', side_effect=hidden):
            with pinned_executable(copied):
                process = launch_process(copied)
                try:
                    self.assertIsInstance(process.wait(timeout=5), int)
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait(timeout=5)

    def test_popen_has_explicit_application_no_arguments_or_secret_environment(self):
        with patch.dict(os.environ, {'SystemRoot': 'C:\\Windows', 'PATH': 'C:\\Windows\\System32',
                                     'SCRIPTNEKO_DEVICE_TOKEN': 'private', 'OPENAI_API_KEY': 'private',
                                     'CUSTOM_VENDOR_PASSWORD': 'private'}, clear=True):
            with patch('scriptneko.adapters.local_game_native.subprocess.Popen') as popen:
                launch_process(self.game)
        args, options = popen.call_args
        self.assertEqual(args, ([str(self.game)],))
        self.assertEqual(options['executable'], str(self.game))
        self.assertEqual(options['cwd'], str(self.game.parent))
        self.assertIs(options['shell'], False)
        self.assertIs(options['close_fds'], True)
        self.assertEqual({key.upper(): value for key, value in options['env'].items()}, {'SYSTEMROOT': 'C:\\Windows', 'PATH': 'C:\\Windows\\System32'})
        self.assertEqual(child_environment({'API_KEY': 'no', 'Temp': 'safe'}), {'Temp': 'safe'})

    def test_shortcuts_relative_paths_and_linked_executables_are_not_accepted(self):
        for path in [Path('relative.exe'), self.game.with_suffix('.bat'), self.game.with_suffix('.lnk')]:
            with self.assertRaises(GameLibraryPathError):
                with pinned_executable(path):
                    self.fail('Unsafe executable accepted')
        link = self.game.with_name('linked.exe')
        try:
            link.symlink_to(self.game)
        except (OSError, NotImplementedError):
            return
        with self.assertRaises(GameLibraryPathError):
            with pinned_executable(link):
                self.fail('Linked executable accepted')

    @unittest.skipUnless(os.name == 'nt', 'Windows path syntax')
    def test_network_device_and_alternate_stream_paths_are_rejected_without_network_access(self):
        for value in ['\\\\invalid.example\\share\\game.exe', '\\\\?\\C:\\game.exe',
                      'C:relative.exe', str(self.game) + ':hidden', str(self.game) + ' --argument']:
            with self.assertRaises(GameLibraryPathError):
                with pinned_executable(value):
                    self.fail('Unsafe Windows path accepted')


if __name__ == '__main__':
    unittest.main()
