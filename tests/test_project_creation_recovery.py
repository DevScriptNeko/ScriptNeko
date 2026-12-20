"""Real SQLite/process death: rollback can retry, committed/foreign files survive."""
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
import sqlite3
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scriptneko.adapters.persistence.migrations import migrate
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.adapters.project_creations import ProjectCreations
from scriptneko.services.projects import ProjectsService, ProjectError
from scriptneko.bootstrap.migration import migrate_data
from scriptneko.bootstrap.recovery import create_backup, restore_backup


class ProjectCreationRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='project creation ')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.data = self.root / 'data'
        self.data.mkdir()
        self.database = self.data / 'translator.db'
        migrate(self.database)
        with connect(self.database) as conn:
            conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'owner','synthetic','admin')")
        self.work = partial(ProjectsUnitOfWork, self.database)
        self.reports = []
        self.storage = ProjectCreations(self.data / 'projects', self.work, lambda *args: self.reports.append(args))
        self.service = ProjectsService(self.work, self.storage)
        (self.data / 'config.json').write_text('{"SECRET_KEY":"synthetic-only"}', encoding='utf-8')

    def crash(self, phase):
        result = subprocess.run([sys.executable, str(Path(__file__).with_name('project_creation_crash.py')),
                                 str(self.database), str(self.storage.root), phase], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 73, result.stderr.decode(errors='replace'))

    def assert_rollback_allows_retry(self, phase):
        # Each crash boundary gets a fresh complete installation. Retired
        # identities and their evidence must never be hard-deleted for cleanup.
        self.crash(phase)
        self.storage.recover()
        self.assertFalse((self.storage.root / 'Crash').exists())
        self.assertEqual(self.service.list(1)['total'], 0)
        created = self.service.create(1, {'name': 'Retry', 'folder': 'Crash'})
        self.assertEqual(self.service.get(1, created['id']), created)
        self.assertTrue((self.storage.root / 'Crash').is_dir())

    def test_process_exit_before_commit_releases_name_and_allows_retry(self):
        self.assert_rollback_allows_retry('before_commit')

    def test_process_exit_before_journal_releases_name_and_allows_retry(self):
        self.assert_rollback_allows_retry('before_journal')

    def test_process_exit_after_journal_releases_name_and_allows_retry(self):
        self.assert_rollback_allows_retry('after_journal')

    def test_process_exit_before_publish_releases_name_and_allows_retry(self):
        self.assert_rollback_allows_retry('before_publish')

    def test_process_exit_after_publish_releases_name_and_allows_retry(self):
        self.assert_rollback_allows_retry('after_publish')

    def assert_committed_crash(self, phase):
        self.crash(phase)
        before = self.service.list(1)['items'][0]
        file = self.storage.root / 'Crash/new.json'
        file.write_bytes(b'keep committed content')
        self.storage.recover()
        self.assertEqual(self.service.get(1, before['id']), before)
        self.assertEqual(file.read_bytes(), b'keep committed content')
        self.assertEqual(list(self.storage.directory.iterdir()), [])

    def test_process_exit_after_commit_preserves_identity_and_new_file_contents(self):
        self.assert_committed_crash('after_commit')

    def test_process_exit_during_evidence_cleanup_preserves_committed_project(self):
        self.assert_committed_crash('before_forget')

    def test_exception_after_real_commit_never_removes_committed_project(self):
        commit = ProjectsUnitOfWork.commit

        def uncertain(work):
            commit(work)
            raise sqlite3.OperationalError('synthetic lost ACK')

        with patch.object(ProjectsUnitOfWork, 'commit', uncertain), self.assertRaises(sqlite3.OperationalError):
            self.service.create(1, {'name': 'Committed', 'folder': 'Committed'})
        self.assertEqual(self.service.list(1)['total'], 1)
        self.assertTrue((self.storage.root / 'Committed').is_dir())
        self.assertEqual(list(self.storage.directory.iterdir()), [])

    def test_foreign_contents_and_replaced_directory_are_preserved(self):
        self.crash('after_publish')
        directory = self.storage.root / 'Crash'
        directory.rename(self.root / 'saved-original')
        directory.mkdir()
        foreign = directory / 'foreign.json'
        foreign.write_bytes(b'foreign content')
        with self.assertRaises(ProjectError):
            self.storage.recover()
        self.assertEqual(foreign.read_bytes(), b'foreign content')
        self.assertTrue(any(self.storage.directory.iterdir()))

    def test_nonempty_owned_directory_after_rollback_is_not_erased(self):
        self.crash('after_publish')
        foreign = self.storage.root / 'Crash/new.json'
        foreign.write_bytes(b'preserve added content')
        with self.assertRaises(ProjectError):
            self.storage.recover()
        self.assertEqual(foreign.read_bytes(), b'preserve added content')

    def test_two_concurrent_creates_publish_one_identity(self):
        def create():
            try:
                return self.service.create(1, {'name': 'Concurrent', 'folder': 'Concurrent'})
            except ProjectError as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: create(), range(2)))
        self.assertEqual(sum(isinstance(item, dict) for item in results), 1)
        self.assertIn('conflict', results)
        self.assertEqual(self.service.list(1)['total'], 1)
        self.assertEqual(list(self.storage.directory.iterdir()), [])

    def test_corrupt_or_duplicate_evidence_never_removes_owned_storage(self):
        self.crash('after_publish')
        container = next(self.storage.directory.iterdir())
        journal = container / 'intent.json'
        original = journal.read_text(encoding='utf-8')
        record = json.loads(original)
        for invalid in ('{', original[:-1] + ',"version":1}',
                        json.dumps(record | {'unexpected': True}),
                        json.dumps(record | {'directory_id': [False, 1]})):
            with self.subTest(evidence=invalid[:40]):
                journal.write_text(invalid, encoding='utf-8')
                with self.assertRaises(ProjectError):
                    self.storage.recover()
                self.assertTrue((self.storage.root / 'Crash').is_dir())
                self.assertEqual(journal.read_text(encoding='utf-8'), invalid)
        journal.write_text(original, encoding='utf-8')
        self.storage.recover()
        self.assertFalse((self.storage.root / 'Crash').exists())

    def test_committed_cleanup_failure_is_deferred_and_restart_reconciles(self):
        unlink = Path.unlink

        def denied(path, *args, **kwargs):
            if path.name == 'intent.json':
                raise PermissionError('synthetic cleanup denied')
            return unlink(path, *args, **kwargs)

        with patch.object(Path, 'unlink', denied):
            created = self.service.create(1, {'name': 'Deferred', 'folder': 'Deferred'})
        self.assertEqual(self.service.get(1, created['id'])['id'], created['id'])
        contents = self.storage.root / 'Deferred/new.txt'
        contents.write_bytes(b'committed work after response')
        self.assertTrue(any(self.storage.directory.iterdir()))
        self.storage.recover()
        self.assertEqual(contents.read_bytes(), b'committed work after response')
        self.assertEqual(list(self.storage.directory.iterdir()), [])

    def test_committed_creation_backup_preserves_files_and_rebinds_only_copy(self):
        self.crash('after_commit')
        created = self.service.list(1)['items'][0]
        content = self.storage.root / 'Crash/work.txt'
        content.write_bytes(b'committed translation work')
        journal = next(self.storage.directory.iterdir()) / 'intent.json'
        original = journal.read_bytes()
        destination = self.root / 'committed-copy'
        migrate_data(self.data, destination)
        self.assertEqual(journal.read_bytes(), original)
        self.assertEqual((destination / 'projects/Crash/work.txt').read_bytes(), content.read_bytes())
        copied = ProjectsService(partial(ProjectsUnitOfWork, destination / 'translator.db'))
        self.assertEqual(copied.get(1, created['id'])['id'], created['id'])
        self.assertEqual(list((destination / 'project-creations').iterdir()), [])
        code_root = Path(__file__).resolve().parents[1]
        code = {name: code_root / name for name in ('app.py', 'pyproject.toml', 'uv.lock', 'source-manifest.json')}
        archive = self.root / 'committed-backup.zip'
        create_backup(self.data, archive, code_files=code, version='synthetic')
        restored = self.root / 'committed-restored'
        restore_backup(archive, restored)
        self.assertEqual((restored / 'data/projects/Crash/work.txt').read_bytes(), content.read_bytes())
        self.assertEqual(journal.read_bytes(), original)
        self.assertEqual(list((restored / 'data/project-creations').iterdir()), [])

    def test_migration_and_backup_reconcile_only_their_private_copy(self):
        self.crash('after_publish')
        original = {p.relative_to(self.data): p.read_bytes() for p in self.data.rglob('*') if p.is_file()}
        destination = self.root / 'copied'
        migrate_data(self.data, destination)
        self.assertFalse((destination / 'projects/Crash').exists())
        self.assertEqual(list((destination / 'project-creations').iterdir()), [])
        code_root = Path(__file__).resolve().parents[1]
        code = {name: code_root / name for name in ('app.py', 'pyproject.toml', 'uv.lock', 'source-manifest.json')}
        archive = self.root / 'backup.zip'
        create_backup(self.data, archive, code_files=code, version='synthetic')
        restored = self.root / 'restored'
        restore_backup(archive, restored)
        self.assertFalse((restored / 'data/projects/Crash').exists())
        after = {p.relative_to(self.data): p.read_bytes() for p in self.data.rglob('*')
                 if p.is_file() and p.name != '.scriptneko.lock'}
        self.assertEqual(after, original)

    def test_pending_create_and_rollback_retirement_reconcile_in_private_copy(self):
        self.crash('after_commit')
        created = self.service.list(1)['items'][0]
        content = b'work between deferred creation cleanup and retirement'
        (self.storage.root / 'Crash/work.txt').write_bytes(content)
        result = subprocess.run([sys.executable, str(Path(__file__).with_name('project_retirement_crash.py')),
                                 str(self.database), str(self.storage.root), created['id'], 'before_commit'],
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 73, result.stderr.decode(errors='replace'))
        self.assertFalse((self.storage.root / 'Crash').exists())
        original = {p.relative_to(self.data): p.read_bytes() for p in self.data.rglob('*') if p.is_file()}
        copied = self.root / 'joint-copy'
        migrate_data(self.data, copied)
        self.assertEqual((copied / 'projects/Crash/work.txt').read_bytes(), content)
        self.assertEqual(ProjectsService(partial(ProjectsUnitOfWork, copied / 'translator.db'))
                         .get(1, created['id'])['id'], created['id'])
        for name in ('project-creations', 'project-retirements'):
            self.assertEqual(list((copied / name).iterdir()), [])
        code_root = Path(__file__).resolve().parents[1]
        code = {name: code_root / name for name in ('app.py', 'pyproject.toml', 'uv.lock', 'source-manifest.json')}
        archive, restored = self.root / 'joint-backup.zip', self.root / 'joint-restored'
        create_backup(self.data, archive, code_files=code, version='synthetic')
        restore_backup(archive, restored)
        self.assertEqual((restored / 'data/projects/Crash/work.txt').read_bytes(), content)
        after = {p.relative_to(self.data): p.read_bytes() for p in self.data.rglob('*')
                 if p.is_file() and p.name != '.scriptneko.lock'}
        self.assertEqual(after, original)
