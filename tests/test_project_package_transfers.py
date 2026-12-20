"""Coordinator integration and publication recovery on isolated installations."""
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from plugin_manager import PluginManager
from scriptneko.adapters.persistence.migrations import migrate
from scriptneko.adapters.persistence.package_people import export_person, portable_poll_votes
from scriptneko.adapters.persistence.sqlite import Connection, connect
from scriptneko.adapters.project_package_transfers import ProjectPackageTransfers, OWNER_FILE
from scriptneko.adapters.recipe_storage import STORAGE_VERSION, digest, encoded
from scriptneko.adapters.recipe_store import RecipeStore
from scriptneko.project_packages import PackageEngine, PackageLimits, PackageError
from scriptneko.project_packages.archive import json_bytes, tree_snapshot
from scriptneko.services.projects import ProjectError
import test_project_packages as package_fixture

RECIPE = package_fixture.RECIPE


class DeferredExecutor:
    """Deterministic worker admission; production coordinator is unchanged."""
    def __init__(self):
        self.pending = []
        self.submitted = 0

    def submit(self, callback, *args):
        self.submitted += 1
        self.pending.append((callback, args))
        return Mock()

    def drain(self):
        while self.pending:
            callback, args = self.pending.pop(0)
            callback(*args)


def installation(root, *, database=None, source_recipe=False):
    root = Path(root)
    root.mkdir(exist_ok=True)
    projects, recipes = root / 'projects', root / 'recipes'
    projects.mkdir(exist_ok=True)
    recipes.mkdir(exist_ok=True)
    (recipes / '.recipe-store-version').write_bytes((str(STORAGE_VERSION) + '\n').encode('ascii'))
    if source_recipe:
        record = dict(name=RECIPE['name'], revision=digest(RECIPE), deleted=False,
                      recipe=deepcopy(RECIPE), creations=[], receipt=None)
        (recipes / 'fixture.json').write_bytes(encoded(dict(storage_version=STORAGE_VERSION, record=record)))
    path = database or root / 'host.sqlite'
    if database is None:
        migrate(path)
        with connect(path) as connection:
            for identity, role, active in ((99, 'admin', 1), (100, 'translator', 1), (101, 'admin', 1), (102, 'translator', 0)):
                connection.execute('INSERT INTO translator_users(id,username,password_hash,role,is_active) VALUES (?,?,?,?,?)',
                                   (identity, 'local-' + str(identity), 'local-password', role, active))
            connection.commit()
    executor = DeferredExecutor()
    registry = Mock()
    runtime = SimpleNamespace(paths=SimpleNamespace(root=root, database=path, projects=projects),
        executor=lambda workers: executor, config={'default_project_prompt': 'Inherited instructions'},
        plugins=PluginManager(root / 'empty-plugins', data_root=root / 'plugin-state'),
        templates=SimpleNamespace(registry=registry, load_definitions=Mock()),
        closing=Event(), error_logger=Mock(), recipe_store=RecipeStore(recipes, registry))
    runtime.project_packages = ProjectPackageTransfers(runtime)
    return runtime, executor


class ProjectPackageTransferTests(unittest.TestCase):
    def test_typed_transfer_limits_fit_each_legal_operation(self):
        limits=PackageLimits()
        self.assertLessEqual(2*limits.max_bytes,limits.max_pending_bytes)
        self.assertLessEqual(2*limits.max_compressed_bytes+limits.max_bytes,limits.max_pending_bytes)
        self.assertGreater(limits.min_free_bytes,0)

    def test_reservations_share_capacity_and_fail_before_storage_on_full_disk(self):
        from concurrent.futures import ThreadPoolExecutor
        limits=replace(self.service.engine.limits,max_bytes=32,max_compressed_bytes=64,max_pending_bytes=24,min_free_bytes=0)
        def upload(_):
            try:
                return self.service.upload(99,dict(operation_id=uuid4().hex,filename='bounded.zip',size=8))['status']
            except ProjectError as error:
                return error.code
        with patch.object(self.service.engine,'limits',limits), ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(upload,range(2))),['too_large','uploading'])
        self.assertEqual(len(list(self.service.directory.iterdir())),1)
        with patch.object(self.service.engine,'limits',replace(limits,max_pending_bytes=256)), patch('scriptneko.adapters.project_package_transfers.shutil.disk_usage',return_value=SimpleNamespace(free=0)):
            with self.assertRaises(ProjectError) as rejected:
                self.service.upload(99,dict(operation_id=uuid4().hex,filename='no-space.zip',size=8))
            self.assertEqual(rejected.exception.code,'too_large')
        self.assertEqual(len(list(self.service.directory.iterdir())),1)

    def test_upload_counts_retained_zip_when_export_snapshot_disappears_during_admission(self):
        source = self.source.project_packages
        with patch.object(source, '_cleanup_completed') as cleanup:
            size = len(self.exported())
        identity, kind = cleanup.call_args.args
        snapshot = source._directory(identity) / 'snapshot'
        is_file = Path.is_file

        def finish_cleanup(path):
            regular = is_file(path)
            if regular and path.is_relative_to(snapshot):
                source._cleanup_completed(identity, kind)
            return regular

        limits = replace(source.engine.limits, max_pending_bytes=size + 7)
        command = dict(operation_id=uuid4().hex, filename='new.zip', size=4)
        with patch.object(source.engine, 'limits', limits), patch.object(Path, 'is_file', finish_cleanup):
            with self.assertRaises(ProjectError) as rejected:
                source.upload(1, command)
            self.assertEqual(rejected.exception.code, 'too_large')
        self.assertFalse(snapshot.exists())
        with patch.object(source.engine, 'limits', replace(limits, max_pending_bytes=size + 8)):
            self.assertEqual(source.upload(1, command)['status'], 'uploading')

    def test_small_export_reserves_project_inventory_instead_of_maximum_package(self):
        identity = uuid4().hex
        service = self.source.project_packages
        service.export(1, self.fixture.project, dict(operation_id=identity))
        with connect(self.source.paths.database) as connection:
            request = json.loads(connection.execute('SELECT request FROM project_package_operations WHERE id=?', (identity,)).fetchone()[0])
        self.assertLess(request['_reservation_bytes'], service.engine.limits.max_bytes // 4)
        self.assertGreater(request['_reservation_bytes'], (self.fixture.folder / 'a.json').stat().st_size)
        replay = service.export(1, self.fixture.project, dict(operation_id=identity))
        self.assertEqual(replay['id'], identity)
        self.assertEqual(self.source_executor.submitted, 1)

    def test_validated_inventory_changes_reservation_before_preview_is_published(self):
        identity = self.uploaded()
        package = self.service.engine.preview(self.service._directory(identity) / 'incoming.zip')
        with connect(self.destination.paths.database) as connection:
            values = json.loads(connection.execute('SELECT request FROM project_package_operations WHERE id=?', (identity,)).fetchone()[0])
        self.assertEqual(values['_reservation_bytes'], values['size'] + package.staging_bytes * 2)
        self.assertEqual(self.service.get(99, identity)['status'], 'preview')

    def test_budget_resize_keeps_all_other_operation_reservations(self):
        first, second = uuid4().hex, uuid4().hex
        self.service.upload(99, dict(operation_id=first, filename='a.zip', size=8))
        self.service.upload(99, dict(operation_id=second, filename='b.zip', size=8))
        with patch.object(self.service.engine, 'limits', replace(self.service.engine.limits, max_pending_bytes=40)):
            with self.assertRaises(ProjectError) as rejected:
                self.service._reserve(second, 32)
            self.assertEqual(rejected.exception.code, 'too_large')
            self.service._reserve(second, 24)

    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.fixture = package_fixture.ProjectPackagesTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        projects = self.fixture.root / 'projects'
        projects.mkdir()
        self.fixture.folder.rename(projects / 'Source')
        self.fixture.folder = projects / 'Source'
        self.task, self.option = self.fixture.seed_complete()
        self.source, self.source_executor = installation(self.fixture.root, database=self.fixture.database, source_recipe=True)
        self.destination, self.executor = installation(Path(self.stack.enter_context(TemporaryDirectory())) / 'destination')
        self.service = self.destination.project_packages

    def exported(self, **options):
        identity = uuid4().hex
        self.source.project_packages.export(1, self.fixture.project, dict(operation_id=identity, **options))
        self.source_executor.drain()
        operation = self.source.project_packages.get(1, identity)
        self.assertEqual(operation['status'], 'completed', operation)
        return self.source.project_packages.content(1, identity)[0].read_bytes()

    def uploaded(self, raw=None, *, service=None, actor=99):
        service = service or self.service
        raw = self.exported(include_chat=True) if raw is None else raw
        identity = uuid4().hex
        service.upload(actor, dict(operation_id=identity, filename='synthetic.zip', size=len(raw)))
        service.part(actor, identity, 0, raw, sha256(raw).hexdigest())
        service.validate(actor, identity)
        if service is self.service:
            self.executor.drain()
        return identity

    def imported(self, choices=None):
        identity = self.uploaded()
        self.service.apply(99, identity, choices or {'name': 'Imported synthetic'})
        self.executor.drain()
        operation = self.service.get(99, identity)
        self.assertEqual(operation['status'], 'completed', operation)
        return identity, operation

    def assert_no_publication(self):
        with connect(self.destination.paths.database) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM projects').fetchone()[0], 0)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM documents').fetchone()[0], 0)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM translator_editor_entries').fetchone()[0], 0)
        self.assertEqual(list(self.destination.paths.projects.iterdir()), [])
        self.assertEqual(list(self.destination.recipe_store.directory.glob('recipe-*.json')), [])

    def test_two_installation_roundtrip_covers_every_exported_module_and_new_identity(self):
        identity = self.uploaded()
        incoming = self.service.engine.preview(self.service._directory(identity) / 'incoming.zip')
        self.service.apply(99, identity, {'name': 'Imported synthetic'})
        self.executor.drain()
        operation = self.service.get(99, identity)
        self.assertEqual(operation['status'], 'completed', operation)
        result = operation['result']
        self.assertNotEqual(result['project_id'], self.fixture.project)
        self.assertTrue(result['folder'].startswith('project-'))
        target = self.destination.paths.projects / result['folder']
        self.assertEqual((target / 'a.json').read_bytes(), (self.fixture.folder / 'a.json').read_bytes())
        self.assertEqual((target / 'output/a.json').read_bytes(), (self.fixture.folder / 'output/a.json').read_bytes())
        self.assertEqual((target / 'assets/game.bin').read_bytes(), b'game\x00\xff')
        with connect(self.destination.paths.database) as connection:
            self.assertNotIn('translator_chat_group_members', incoming.sections)
            for table, rows in incoming.sections.items():
                if table == 'task_poll_votes':
                    imported_task = connection.execute('SELECT id FROM translator_tasks').fetchone()[0]
                    self.assertEqual(len(portable_poll_votes(connection, [imported_task])), len(rows), table)
                else:
                    self.assertEqual(connection.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0], len(rows), table)
            entries = list(connection.execute('SELECT * FROM translator_editor_entries ORDER BY id'))
            self.assertEqual([entry['target_text'] for entry in entries], [None, '', 'Text'])
            self.assertEqual([entry['revision'] for entry in entries], [7, 7, 7])
            self.assertEqual([entry['entry_status'] for entry in entries], ['untranslated', 'translated', 'proofread'])
            self.assertEqual(export_person(connection, 'translator_editor_entries', entries[0]['id'], 'last_edited_by')['label'], 'Synthetic Alice')
            self.assertNotEqual(entries[0]['document_id'], 'doc')
            self.assertNotIn(entries[0]['id'], (10, 11, 12))
            task = connection.execute('SELECT * FROM translator_tasks').fetchone()
            snapshot = json.loads(task['context_snapshot'])
            self.assertEqual(snapshot['entry_id'], entries[0]['id'])
            self.assertEqual(snapshot['document_id'], entries[0]['document_id'])
            self.assertEqual(snapshot['project_id'], result['project_id'])
            metadata = json.loads(connection.execute('SELECT metadata FROM projects').fetchone()[0])
            self.assertEqual(metadata['name'], 'Imported synthetic')
            self.assertNotEqual(metadata['_configuration']['characters'][0]['id'], 'a' * 32)
            self.assertEqual(metadata['_configuration']['characters'][0]['name'], 'Alice')
            self.assertEqual(connection.execute('SELECT content FROM project_covers').fetchone()[0], package_fixture.COVER_BYTES)
            self.assertEqual(connection.execute('SELECT content FROM character_portraits').fetchone()[0], package_fixture.PORTRAIT_BYTES)
            attachment = connection.execute('SELECT entry_id,filename FROM translator_editor_attachments').fetchone()
            self.assertEqual((target / 'attachments' / str(attachment['entry_id']) / attachment['filename']).read_bytes(),
                             package_fixture.EDITOR_IMAGE_BYTES)
            for table in ('translator_project_access', 'translator_user_project_roles', 'translator_chat_group_members',
                          'translation_jobs', 'edit_operations', 'translator_editor_notifications', 'task_reads'):
                self.assertEqual(connection.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0], 0, table)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM translator_users').fetchone()[0], 4)
            self.assertEqual(list(connection.execute('PRAGMA foreign_key_check')), [])
        second = uuid4().hex
        self.service.export(99, result['project_id'], dict(operation_id=second, include_chat=True))
        self.executor.drain()
        archive = self.service.engine.preview(self.service.content(99, second)[0])
        self.assertNotIn('translator_chat_group_members', archive.sections)
        self.assertEqual(archive.summary()['counts'], incoming.summary()['counts'])
        self.assertEqual(len(archive.participants), 2)
        self.assertEqual(archive.sections['translator_editor_entries'][0]['target_text'], None)
        self.assertEqual(archive.sections['translator_chat_group_messages'][0]['body'], 'Chat text')

    def test_duplicate_commands_and_apply_choices_are_idempotent_without_overwrite(self):
        identity = self.uploaded()
        first = self.service.get(99, identity)
        raw = (self.service._directory(identity) / 'incoming.zip').read_bytes()
        replay = self.service.upload(99, dict(operation_id=identity, filename='synthetic.zip', size=len(raw)))
        self.assertEqual(replay, first)
        self.service.apply(99, identity, {'name': 'First'})
        self.executor.drain()
        completed = self.service.get(99, identity)
        self.assertEqual(self.service.apply(99, identity, {'name': 'First'}), completed)
        with self.assertRaises(ProjectError):
            self.service.apply(99, identity, {'name': 'Different'})
        with self.assertRaises(ProjectError):
            self.service.apply(99, identity, {'name': 'First', 'project_id': self.fixture.project})
        with connect(self.destination.paths.database) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM projects').fetchone()[0], 1)

    def test_completed_import_discard_restart_and_apply_replay_preserve_receipt_and_project(self):
        choices = {'name': 'Stable imported receipt'}
        identity, operation = self.imported(choices)
        result = operation['result']
        project = self.destination.paths.projects / result['folder']
        snapshot = tree_snapshot(project)
        self.assertFalse((self.service._directory(identity) / 'incoming.zip').exists())
        self.assertEqual(self.service.discard(99, identity), {'success': True})
        receipt = self.service.get(99, identity)
        self.assertEqual(receipt['status'], 'completed')
        self.assertEqual(receipt['result'], result)
        self.assertFalse(self.service._directory(identity).exists())
        before = self.executor.submitted
        restarted = ProjectPackageTransfers(self.destination)
        restarted.recover()
        self.assertEqual(restarted.apply(99, identity, choices), receipt)
        self.assertEqual(self.executor.submitted, before)
        self.assertEqual(tree_snapshot(project), snapshot)
        with self.assertRaises(ProjectError) as rejected:
            restarted.apply(99, identity, {'name': 'Different choices'})
        self.assertEqual(rejected.exception.code, 'conflict')
        with connect(self.destination.paths.database) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM projects').fetchone()[0], 1)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM project_package_operations').fetchone()[0], 1)

    def test_package_restore_does_not_use_source_import_exfat_gate(self):
        # Package restore has its own owner + byte-snapshot journal. Do not
        # mistake this mock-based routing test for an exFAT recovery audit.
        with patch('scriptneko.adapters.project_creations.filesystem_name', return_value='exFAT'), \
             patch('scriptneko.adapters.project_archives.filesystem_name', return_value='exFAT'):
            identity, operation = self.imported({'name': 'Package restore'})
        self.assertEqual(operation['status'], 'completed')
        self.assertTrue((self.destination.paths.projects / operation['result']['folder']).is_dir())

    def test_seven_day_expiry_releases_private_storage_and_quota_without_reusing_operation_ids(self):
        source = self.source.project_packages
        export_id, upload_id = uuid4().hex, uuid4().hex
        command = dict(operation_id=export_id)
        source.export(1, self.fixture.project, command)
        self.source_executor.drain()
        exported = source.get(1, export_id)
        self.assertEqual(exported['status'], 'completed', exported)
        source.upload(1, dict(operation_id=upload_id, filename='idle.zip', size=4))
        source.part(1, upload_id, 0, b'idle')
        with connect(self.source.paths.database) as connection:
            connection.execute("UPDATE project_package_operations SET updated_at=datetime('now','-8 days') WHERE id IN (?,?)", (export_id, upload_id))
            connection.commit()
        next_id = uuid4().hex
        quota = 8
        with patch.object(source.engine, 'limits', replace(source.engine.limits, max_pending_bytes=quota)):
            admitted = source.upload(1, dict(operation_id=next_id, filename='new.zip', size=4))
            self.assertEqual(admitted['status'], 'uploading')
            with self.assertRaises(ProjectError) as rejected:
                source.upload(1, dict(operation_id=uuid4().hex, filename='excess.zip', size=4))
            self.assertEqual(rejected.exception.code, 'too_large')
        expired = source.get(1, export_id)
        self.assertEqual(expired['status'], 'expired')
        self.assertEqual(expired['result'], exported['result'])
        self.assertIsNone(expired['summary'])
        self.assertFalse(source._directory(export_id).exists())
        self.assertFalse(source._directory(upload_id).exists())
        before = self.source_executor.submitted
        self.assertEqual(source.export(1, self.fixture.project, command), expired)
        self.assertEqual(source.upload(1, dict(operation_id=upload_id, filename='idle.zip', size=4))['status'], 'expired')
        self.assertEqual(self.source_executor.submitted, before)
        with self.assertRaises(ProjectError):
            source.content(1, export_id)
        with self.assertRaises(ProjectError):
            source.part(1, upload_id, 0, b'idle')
        with connect(self.source.paths.database) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM projects').fetchone()[0], 1)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM project_package_operations').fetchone()[0], 3)
        self.assertEqual((self.fixture.folder / 'a.json').read_bytes(), b'{"entries":[]}\n')

    def test_admin_only_and_cross_owner_authority_with_explicit_participant_mapping(self):
        raw = self.exported()
        for actor in (None, 100, 102):
            with self.subTest(actor=actor), self.assertRaises(ProjectError):
                self.service.upload(actor, dict(operation_id=uuid4().hex, filename='safe.zip', size=len(raw)))
        identity = self.uploaded(raw)
        for method, args in ((self.service.get, (101, identity)), (self.service.content, (101, identity)),
                             (self.service.discard, (101, identity)), (self.service.apply, (101, identity, {}))):
            with self.assertRaises(ProjectError) as rejected:
                method(*args)
            self.assertEqual(rejected.exception.code, 'not_found')
        for mapping in ({'unknown': 99}, {'user:1': 102}, {'user:1': 9999}):
            with self.subTest(mapping=mapping), self.assertRaises(ProjectError):
                self.service.apply(99, identity, {'actor_map': mapping})
        self.service.apply(99, identity, {'actor_map': {'user:1': 99}})
        self.executor.drain()
        with connect(self.destination.paths.database) as connection:
            self.assertEqual(connection.execute('SELECT last_edited_by FROM translator_editor_entries ORDER BY id').fetchone()[0], 99)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM translator_users').fetchone()[0], 4)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM translator_project_access').fetchone()[0], 0)

    def test_chunk_replay_digest_mismatch_changed_storage_and_incomplete_seal(self):
        identity = uuid4().hex
        self.service.upload(99, dict(operation_id=identity, filename='safe.zip', size=4))
        with self.assertRaises(ProjectError):
            self.service.validate(99, identity)
        with self.assertRaises(ProjectError):
            self.service.part(99, identity, 0, b'data', '0' * 64)
        first = self.service.part(99, identity, 0, b'data')
        replay = self.service.part(99, identity, 0, b'data')
        self.assertEqual(first['progress'], replay['progress'])
        with self.assertRaises(ProjectError) as rejected:
            self.service.part(99, identity, 0, b'else')
        self.assertEqual(rejected.exception.code, 'conflict')
        (self.service._directory(identity) / 'part-0').write_bytes(b'else')
        with self.assertRaises(ProjectError):
            self.service.part(99, identity, 0, b'data')
        self.service.validate(99, identity)
        self.executor.drain()
        self.assertEqual(self.service.get(99, identity)['status'], 'failed')
        self.assert_no_publication()

    def test_invalid_zip_oversize_and_pending_quota_fail_without_project_side_effects(self):
        identity = self.uploaded(b'not-a-zip')
        self.assertEqual(self.service.get(99, identity)['status'], 'failed')
        limited = ProjectPackageTransfers(self.destination, engine=PackageEngine(limits=PackageLimits(max_compressed_bytes=4)))
        with self.assertRaises(ProjectError) as rejected:
            limited.upload(99, dict(operation_id=uuid4().hex, filename='safe.zip', size=5))
        self.assertEqual(rejected.exception.code, 'too_large')
        with patch.object(self.service.engine, 'limits', replace(self.service.engine.limits, max_pending_bytes=3)):
            with self.assertRaises(ProjectError):
                self.service.upload(99, dict(operation_id=uuid4().hex, filename='safe.zip', size=4))
        self.assert_no_publication()

    def test_host_preview_rejects_damaged_pixels_and_mime_spoof_with_valid_zip_inventory(self):
        package = self.fixture.export()
        for raw, mime in ((b'\x89PNG\r\n\x1a\ntruncated-image', 'image/png'),
                          (package_fixture.COVER_BYTES, 'image/jpeg')):
            with self.subTest(mime=mime, size=len(raw)):
                def mutate(values):
                    row = deepcopy(package.sections['project_covers'][0])
                    row.update(digest=sha256(raw).hexdigest(), mime=mime)
                    self.fixture.change_data(values, row['content']['asset'], raw)
                    self.fixture.change_data(values, 'data/project_covers.jsonl', json_bytes(row))
                path = self.fixture.rewrite(package, mutate)
                with self.assertRaises(PackageError):
                    self.service.engine.preview(path)
                identity = self.uploaded(path.read_bytes())
                operation = self.service.get(99, identity)
                self.assertEqual(operation['status'], 'failed', operation)
                self.assertEqual(operation['error_code'], 'invalid')
                self.assert_no_publication()

    def test_staging_rename_and_commit_failures_rollback_complete_graph(self):
        for phase in ('stage', 'rename', 'commit'):
            with self.subTest(phase=phase):
                identity = self.uploaded()
                if phase == 'stage':
                    context = patch.object(self.service.engine, 'stage', side_effect=OSError('synthetic stage failure'))
                elif phase == 'rename':
                    original = Path.rename
                    def failing_rename(path, destination):
                        if path.name == 'project' and path.parent.name.startswith('stage-'):
                            raise OSError('synthetic rename failure')
                        return original(path, destination)
                    context = patch.object(Path, 'rename', failing_rename)
                else:
                    original = Connection.commit
                    def failing_commit(connection):
                        row = connection.execute("SELECT status FROM project_package_operations WHERE id=?", (identity,)).fetchone()
                        if row and row[0] == 'completed' and connection.in_transaction:
                            raise OSError('synthetic commit failure')
                        return original(connection)
                    context = patch.object(Connection, 'commit', failing_commit)
                self.service.apply(99, identity, {})
                with context:
                    self.executor.drain()
                self.assertEqual(self.service.get(99, identity)['status'], 'failed')
                self.assert_no_publication()

    def test_progress_events_end_on_terminal_state_and_reauthorize_owner(self):
        identity = self.uploaded()
        events = list(self.service.events(99, identity))
        self.assertEqual(len(events), 1)
        self.assertIn('event: progress', events[0])
        self.assertIn('"status": "preview"', events[0])
        with self.assertRaises(ProjectError):
            next(self.service.events(101, identity))

    def test_journal_restart_returns_owned_uncommitted_files_and_retains_modified_foreign_content(self):
        for modified in (False, True):
            with self.subTest(modified=modified):
                identity = self.service.upload(99, dict(operation_id=uuid4().hex, filename='safe.zip', size=4))['id']
                project_id = uuid4().hex
                folder = 'project-' + project_id
                target = self.destination.paths.projects / folder
                target.mkdir()
                owner = dict(operation_id=identity, project_id=project_id, nonce=uuid4().hex)
                (target / OWNER_FILE).write_bytes(json_bytes(owner))
                (target / 'a.txt').write_bytes(b'owned')
                journal = dict(project_id=project_id, folder=folder, owner=owner,
                               snapshot=tree_snapshot(target), recipes=[])
                (self.service._directory(identity) / 'publication.json').write_bytes(json_bytes(journal))
                if modified:
                    (target / 'a.txt').write_bytes(b'new-user-work')
                restarted = ProjectPackageTransfers(self.destination)
                restarted.recover()
                if modified:
                    self.assertEqual((target / 'a.txt').read_bytes(), b'new-user-work')
                    self.assertTrue((self.service._directory(identity) / 'publication.json').exists())
                    self.assertEqual(self.service.get(99, identity)['error_code'], 'conflict')
                else:
                    self.assertFalse(target.exists())
                    recovered = self.service._directory(identity) / ('recovered-' + project_id)
                    self.assertEqual((recovered / 'a.txt').read_bytes(), b'owned')
                    self.assertFalse((self.service._directory(identity) / 'publication.json').exists())

    def test_recovery_journal_cannot_claim_another_operations_owned_folder(self):
        identity = self.service.upload(99, dict(operation_id=uuid4().hex, filename='safe.zip', size=4))['id']
        project_id = uuid4().hex
        target = self.destination.paths.projects / ('project-' + project_id)
        target.mkdir()
        owner = dict(operation_id=uuid4().hex, project_id=project_id, nonce=uuid4().hex)
        (target / OWNER_FILE).write_bytes(json_bytes(owner))
        (target / 'other-operation.txt').write_bytes(b'retain foreign publication')
        journal = dict(project_id=project_id, folder=target.name, owner=owner,
                       snapshot=tree_snapshot(target), recipes=[])
        journal_path = self.service._directory(identity) / 'publication.json'
        journal_path.write_bytes(json_bytes(journal))
        restarted = ProjectPackageTransfers(self.destination)
        restarted.recover()
        self.assertTrue(target.is_dir(), 'Recovery must retain a publication owned by another operation')
        self.assertEqual((target / 'other-operation.txt').read_bytes(), b'retain foreign publication')
        self.assertTrue(journal_path.exists())
        self.assertEqual(self.service.get(99, identity)['error_code'], 'conflict')

    def test_ambiguous_commit_uses_completed_database_receipt_without_duplicate_import(self):
        identity = self.uploaded()
        original, raised = Connection.commit, []
        def ambiguous_commit(connection):
            row = connection.execute('SELECT status FROM project_package_operations WHERE id=?', (identity,)).fetchone()
            completed = row and row[0] == 'completed' and connection.in_transaction
            original(connection)
            if completed and not raised:
                raised.append(True)
                raise OSError('synthetic lost commit acknowledgement')
        self.service.apply(99, identity, {})
        with patch.object(Connection, 'commit', ambiguous_commit):
            self.executor.drain()
        operation = self.service.get(99, identity)
        self.assertEqual(operation['status'], 'completed', operation)
        target = self.destination.paths.projects / operation['result']['folder']
        self.assertEqual((target / 'assets/game.bin').read_bytes(), b'game\x00\xff')
        restarted = ProjectPackageTransfers(self.destination)
        restarted.recover()
        before = self.executor.submitted
        self.assertEqual(restarted.apply(99, identity, {}), operation)
        self.assertEqual(self.executor.submitted, before)
        with connect(self.destination.paths.database) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM projects').fetchone()[0], 1)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM translator_editor_entries').fetchone()[0], 3)
            self.assertEqual(list(connection.execute('PRAGMA foreign_key_check')), [])

    def test_mismatched_completed_receipt_never_rolls_back_committed_project_or_discards_journal(self):
        identity = self.service.upload(99, dict(operation_id=uuid4().hex, filename='safe.zip', size=4))['id']
        project_id = uuid4().hex
        target = self.destination.paths.projects / ('project-' + project_id)
        target.mkdir()
        owner = dict(operation_id=identity, project_id=project_id, nonce=uuid4().hex)
        (target / OWNER_FILE).write_bytes(json_bytes(owner))
        (target / 'saved-user-work.txt').write_bytes(b'committed project')
        journal_path = self.service._directory(identity) / 'publication.json'
        journal_path.write_bytes(json_bytes(dict(project_id=project_id, folder=target.name, owner=owner,
                                                snapshot=tree_snapshot(target), recipes=[])))
        with connect(self.destination.paths.database) as connection:
            metadata = deepcopy(self.fixture.metadata) | {'folder': target.name, 'name': 'Committed original'}
            connection.execute('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',
                               (project_id, target.name, target.name.casefold(), json.dumps(metadata)))
            connection.commit()
        self.service._update(identity, status='completed', result={'project_id': uuid4().hex})
        restarted = ProjectPackageTransfers(self.destination)
        restarted.recover()
        self.assertEqual((target / 'saved-user-work.txt').read_bytes(), b'committed project')
        self.assertTrue(journal_path.exists())
        self.assertEqual(self.service.get(99, identity)['error_code'], 'conflict')
        with self.assertRaises(PackageError) as rejected:
            restarted.discard(99, identity)
        self.assertEqual(rejected.exception.code, 'conflict')
        self.assertTrue(journal_path.exists())
        with connect(self.destination.paths.database) as connection:
            self.assertEqual(connection.execute('SELECT id FROM projects').fetchone()[0], project_id)


if __name__ == '__main__':
    unittest.main()
