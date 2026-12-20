"""Restart acceptance uses a killed child and isolated local/team applications."""
from fixture_data import fixture_project_id
from contextlib import closing
from pathlib import Path
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch
import test_plugin_app as fixture
from scriptneko import create_app
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork
from scriptneko.services.projects import ProjectError
from scriptneko.bootstrap.migration import migrate_data
from scriptneko.bootstrap.recovery import create_backup, restore_backup


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.runtime.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.admin = self.runtime.app.test_client()
        fixture.authenticate(self.admin)
        self.project = self.runtime.projects.get(1, fixture_project_id(self.runtime, 'Fixture'))
        self.file = self.runtime.paths.projects / 'Fixture/a.json'
        self.file.write_bytes(b'{"1":"preserved fixture"}')
        fixture.data().grant(2, 'Fixture', 1)
        fixture.data().assign_roles(2, 'Fixture', ['editor'])
        self.storage = self.runtime.project_retirements
        self.directory, self.journal, self.quarantine = self.storage.paths(self.project['id'])
        self.url = '/api/v1/projects/' + self.project['id']

    def crash(self, phase):
        child = subprocess.run([sys.executable,
            str(Path(__file__).with_name('project_retirement_crash.py')),
            str(self.runtime.paths.database), str(self.runtime.paths.projects),
            self.project['id'], phase], capture_output=True, timeout=30)
        self.assertEqual(child.returncode, 73, child.stderr.decode(errors='replace'))

    def restart(self):
        self.runtime.close()
        app = create_app(self.runtime.paths.root, testing=True, environ={})
        app.test_client_class = fixture.BrowserClient
        self.addCleanup(app.extensions['scriptneko'].close)
        app.config['SCRIPTNEKO_PROFILE'] = self.profile
        client = app.test_client()
        fixture.authenticate(client)
        return app, client

    def test_process_exit_before_commit_preserves_project_files(self):
        before = self.file.read_bytes()
        self.crash('before_commit')
        app, client = self.restart()
        self.assertEqual(client.get('/api/v1/projects/' + self.project['id']).status_code, 200)
        self.assertTrue(self.file.is_file(), 'Active project lost its files after process exit')
        self.assertEqual(self.file.read_bytes(), before)
        self.assertFalse(self.directory.exists())
        self.assertEqual(client.get(self.url + '/members/2/roles').json['roles'], ['editor'])
        self.assertEqual(client.delete(self.url, json={'delete_folder':True}).status_code, 204)
        self.assertFalse(self.file.parent.exists())

    def test_process_exit_before_move_keeps_original_and_allows_retain(self):
        before = self.file.read_bytes()
        self.crash('before_move')
        _, client = self.restart()
        self.assertEqual(self.file.read_bytes(), before)
        self.assertFalse(self.directory.exists())
        self.assertEqual(client.delete(self.url, json={'delete_folder':False}).status_code, 204)
        self.assertEqual(self.file.read_bytes(), before)

    def assert_retired_after_restart(self, phase):
        (self.file.parent / 'b.json').write_bytes(b'other fixture')
        self.crash(phase)
        # Another process/user may populate the original name. Never erase it.
        self.file.parent.mkdir(exist_ok=True)
        foreign = self.file.parent / 'unrelated.txt'
        foreign.write_bytes(b'keep unrelated files')
        _, client = self.restart()
        self.assertEqual(client.get(self.url).status_code, 404)
        self.assertEqual(foreign.read_bytes(), b'keep unrelated files')
        self.assertFalse(self.directory.exists())
        self.assertFalse(fixture.project_member(2, 'Fixture'))
        self.assertEqual(fixture.data().project_roles(2, 'Fixture'), [])

    def test_process_exit_after_commit_finishes_erasing_quarantine(self):
        self.assert_retired_after_restart('after_commit')

    def test_process_exit_during_recursive_erase_resumes_partial_cleanup(self):
        self.assert_retired_after_restart('during_erase')

    def test_process_exit_after_erase_clears_journal_without_touching_original(self):
        self.assert_retired_after_restart('after_erase')

    def test_locked_quarantine_is_deferred_without_restoring_retired_project(self):
        with patch('shutil.rmtree', side_effect=PermissionError('fixture open file')):
            response = self.admin.delete(self.url, json={'delete_folder':True})
        self.assertEqual(response.status_code, 204)
        self.assertEqual(self.admin.get(self.url).status_code, 404)
        self.assertTrue(self.journal.is_file())
        self.assertTrue((self.quarantine / 'a.json').is_file())
        self.restart()
        self.assertFalse(self.directory.exists())

    def test_exception_after_real_commit_never_restores_deleted_project(self):
        commit = ProjectsUnitOfWork.commit
        def uncertain(work):
            commit(work)
            raise sqlite3.OperationalError('fixture acknowledgement lost')
        with patch.object(ProjectsUnitOfWork, 'commit', uncertain):
            self.assertEqual(self.admin.delete(self.url, json={'delete_folder':True}).status_code, 503)
        self.assertEqual(self.admin.get(self.url).status_code, 404)
        self.assertFalse(self.file.parent.exists())
        self.assertFalse(self.directory.exists())

    def test_erase_does_not_hold_the_database_writer(self):
        erase = shutil.rmtree
        def concurrent_write(path, *args, **kwargs):
            if Path(path) == self.quarantine:
                with closing(sqlite3.connect(self.runtime.paths.database, timeout=0.2)) as conn:
                    conn.execute('BEGIN IMMEDIATE')
                    self.assertIsNone(conn.execute('SELECT metadata FROM projects WHERE id=?',
                                                   (self.project['id'],)).fetchone()[0])
            return erase(path, *args, **kwargs)
        with patch('shutil.rmtree', concurrent_write):
            self.assertEqual(self.admin.delete(self.url, json={'delete_folder':True}).status_code, 204)
        self.assertFalse(self.directory.exists())

    def test_replaced_quarantine_is_preserved_and_active_conflict_stops_startup(self):
        self.crash('before_commit')
        saved = self.directory / 'preserved'
        self.quarantine.rename(saved)
        self.quarantine.mkdir()
        foreign = self.quarantine / 'foreign.txt'
        foreign.write_bytes(b'foreign data')
        with self.assertRaises(ProjectError):
            self.restart()
        self.assertEqual(foreign.read_bytes(), b'foreign data')
        self.assertEqual((saved / 'a.json').read_bytes(), b'{"1":"preserved fixture"}')
        self.assertTrue(self.journal.is_file())

    def test_replaced_original_is_preserved_when_rollback_needs_restoration(self):
        self.crash('before_commit')
        self.file.parent.mkdir()
        self.file.write_bytes(b'foreign original')
        with self.assertRaises(ProjectError):
            self.storage.recover()
        self.assertEqual(self.file.read_bytes(), b'foreign original')
        self.assertTrue((self.quarantine / 'a.json').is_file())
        # Retain must not accidentally commit a tombstone for unresolved files.
        self.assertEqual(self.admin.delete(self.url, json={'delete_folder':False}).status_code, 503)
        self.assertEqual(self.admin.get(self.url).status_code, 200)

    def test_corrupted_evidence_never_grants_directory_ownership(self):
        self.crash('before_commit')
        record = json.loads(self.journal.read_text(encoding='utf-8'))
        self.journal.write_text(json.dumps(record | {'folder':'../outside'}), encoding='utf-8')
        with self.assertRaises(ProjectError):
            self.storage.recover()
        self.assertTrue((self.quarantine / 'a.json').is_file())

    def test_nested_junction_is_not_followed_or_erased(self):
        if os.name != 'nt':
            self.skipTest('Windows junction acceptance')
        outside = self.runtime.paths.root / 'unrelated'
        outside.mkdir()
        (outside / 'keep.txt').write_bytes(b'keep outside data')
        self.crash('after_commit')
        link = self.quarantine / 'linked'
        env = dict(os.environ, SCRIPTNEKO_TEST_LINK=str(link), SCRIPTNEKO_TEST_TARGET=str(outside))
        subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                        'New-Item -ItemType Junction -Path $env:SCRIPTNEKO_TEST_LINK -Target $env:SCRIPTNEKO_TEST_TARGET -ErrorAction Stop | Out-Null'],
                       env=env, check=True, capture_output=True, timeout=15)
        self.addCleanup(link.rmdir)
        self.storage.recover()
        self.assertEqual((outside / 'keep.txt').read_bytes(), b'keep outside data')
        self.assertTrue(link.is_junction())
        self.assertTrue(self.journal.is_file())

    def test_migration_refuses_changed_copied_files_without_touching_source(self):
        self.crash('before_commit')
        self.runtime.close()
        original = (self.quarantine / 'a.json').read_bytes()
        copy = shutil.copy2
        def changed(source, target, **kwargs):
            result = copy(source, target, **kwargs)
            if Path(source) == self.quarantine / 'a.json':
                Path(target).write_bytes(b'changed by fixture')
            return result
        with tempfile.TemporaryDirectory(prefix='retirement refused copy ') as temp:
            destination = Path(temp) / 'copy'
            with patch('shutil.copy2', changed), self.assertRaises(ProjectError):
                migrate_data(self.runtime.paths.root, destination)
            self.assertFalse(destination.exists())
            self.assertEqual(list(Path(temp).iterdir()), [])
        self.assertEqual((self.quarantine / 'a.json').read_bytes(), original)
        self.assertTrue(self.journal.is_file())

    def test_migration_refuses_foreign_directory_identity(self):
        self.crash('before_commit')
        self.runtime.close()
        record = json.loads(self.journal.read_text(encoding='utf-8'))
        self.journal.write_text(json.dumps(record | {'directory_id':[0, 1]}), encoding='utf-8')
        before = self.journal.read_bytes()
        with tempfile.TemporaryDirectory(prefix='retirement foreign copy ') as temp:
            destination = Path(temp) / 'copy'
            with self.assertRaises(ValueError):
                migrate_data(self.runtime.paths.root, destination)
            self.assertFalse(destination.exists())
        self.assertEqual(self.journal.read_bytes(), before)
        self.assertTrue((self.quarantine / 'a.json').is_file())

    def copied_retirement(self, phase, backup):
        before = self.file.read_bytes()
        self.crash(phase)
        self.runtime.close()
        source = self.runtime.paths.root
        snapshot = {p.relative_to(source):p.read_bytes() for p in source.rglob('*')
                    if p.is_file() and p.name != '.scriptneko.lock'}
        with tempfile.TemporaryDirectory(prefix='retirement copy ') as temp:
            destination = Path(temp) / 'copied'
            if backup:
                root = Path(__file__).resolve().parents[1]
                code = {name:root / name for name in ('app.py','pyproject.toml','uv.lock','source-manifest.json')}
                archive = Path(temp) / 'backup.zip'
                create_backup(source, archive, code_files=code, version='fixture')
                restore_backup(archive, destination)
                destination /= 'data'
            else:
                migrate_data(source, destination)
            app = create_app(destination, testing=True, environ={})
            runtime = app.extensions['scriptneko']
            try:
                client = app.test_client()
                fixture.authenticate(client)
                retired = phase == 'after_commit'
                self.assertEqual(client.get(self.url).status_code, 404 if retired else 200)
                copied = destination / 'projects/Fixture/a.json'
                self.assertEqual(copied.exists(), not retired)
                if not retired:
                    self.assertEqual(copied.read_bytes(), before)
                self.assertEqual(list((destination / 'project-retirements').iterdir()), [])
            finally:
                runtime.close()
        self.assertEqual(snapshot, {p.relative_to(source):p.read_bytes() for p in source.rglob('*')
                                   if p.is_file() and p.name != '.scriptneko.lock'})

    def test_migration_restores_uncommitted_retirement_only_in_copy(self):
        self.copied_retirement('before_commit', False)

    def test_migration_finishes_committed_retirement_only_in_copy(self):
        self.copied_retirement('after_commit', False)

    def test_backup_restore_recovers_uncommitted_retirement(self):
        self.copied_retirement('before_commit', True)

    def test_backup_restore_recovers_committed_retirement(self):
        self.copied_retirement('after_commit', True)


class LocalRecoveryTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamRecoveryTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
