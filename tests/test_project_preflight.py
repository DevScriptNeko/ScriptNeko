"""Offline identity inspection uses synthetic stopped installations only."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.bootstrap.locking import DataDirectoryBusy, DataDirectoryLock
from scriptneko.bootstrap.project_preflight import preflight, publish_report
from scriptneko.bootstrap.recovery import restore_backup, verify_backup

ROOT = Path(__file__).resolve().parents[1]


class ProjectPreflightTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='neko preflight ż ')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.data = self.root / 'data'
        self.data.mkdir()
        self.database = self.data / 'translator.db'
        self.archive = self.root / 'before.zip'
        self.code = {name: ROOT / name for name in ('app.py', 'pyproject.toml', 'uv.lock', 'source-manifest.json')}
        (self.data / 'config.json').write_text('{"private_secret":"synthetic-secret"}', encoding='utf-8')
        (self.data / 'installation-id').write_text('synthetic-installation', encoding='utf-8')
        (self.data / 'projects' / 'Synthetic').mkdir(parents=True)
        (self.data / 'projects' / 'Synthetic' / 'story.json').write_text('{"text":"private-story"}', encoding='utf-8')
        migrate(self.database, migrations=MIGRATIONS[:25])
        with connect(self.database) as conn:
            conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'private-account','secret-hash','admin')")
            conn.execute('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',
                         ('synthetic-project', 'Synthetic', 'synthetic', json.dumps({'folder': 'Synthetic'})))
            conn.execute("INSERT INTO translator_project_access(user_id,project_folder,granted_by) VALUES (1,'Synthetic',1)")

    def run_preflight(self):
        return preflight(self.data, self.archive, code_files=self.code, version='fixture')

    def source_bytes(self):
        return {path.relative_to(self.data).as_posix(): path.read_bytes()
                for path in self.data.rglob('*') if path.is_file() and path.name != '.scriptneko.lock'}

    def test_v25_report_and_recovery_leave_original_bytes_and_ledger_unchanged(self):
        before = self.source_bytes()
        result = self.run_preflight()
        self.assertTrue(result['ready'], result['blockers'])
        self.assertEqual(result['source_schema'], 25)
        self.assertEqual(before, self.source_bytes())
        self.assertEqual(len(verify_backup(self.archive)['database_schema']), 25)
        self.assertEqual(result['recovery']['format'], 2)
        encoded = json.dumps(result)
        for private in ('synthetic-secret', 'private-story', 'private-account', 'secret-hash', 'Synthetic', str(self.data)):
            self.assertNotIn(private, encoded)
        restored = self.root / 'restored'
        restore_backup(self.archive, restored)
        self.assertEqual((restored / 'data/config.json').read_bytes(), (self.data / 'config.json').read_bytes())
        with closing(sqlite3.connect(restored / 'data/translator.db')) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM schema_migrations').fetchone()[0], 25)
            self.assertEqual(conn.execute('SELECT project_folder FROM translator_project_access').fetchone()[0], 'Synthetic')

    def test_v26_inspection_does_not_run_another_migration(self):
        migrate(self.database, migrations=MIGRATIONS[:26])
        before = self.source_bytes()
        result = self.run_preflight()
        self.assertTrue(result['ready'], result['blockers'])
        self.assertEqual(result['source_schema'], 26)
        self.assertEqual(before, self.source_bytes())

    def test_blocked_mapping_preserves_backup_and_source(self):
        with connect(self.database) as conn:
            conn.execute("UPDATE translator_project_access SET project_folder='Missing'")
        before = self.source_bytes()
        result = self.run_preflight()
        self.assertFalse(result['ready'])
        self.assertFalse(result['access']['ready'])
        self.assertEqual(before, self.source_bytes())
        self.assertEqual(len(verify_backup(self.archive)['database_schema']), 25)

    def test_host_lease_blocks_backup_before_database_inspection(self):
        with DataDirectoryLock(self.data), self.assertRaises(DataDirectoryBusy):
            self.run_preflight()
        self.assertFalse(self.archive.exists())

    def test_source_database_is_never_opened_even_readonly(self):
        real_connect = sqlite3.connect

        def check_path(database, *args, **kwargs):
            self.assertNotEqual(Path(str(database)).resolve(), self.database.resolve())
            self.assertNotEqual(str(database), self.database.as_uri() + '?mode=ro')
            return real_connect(database, *args, **kwargs)

        with patch('sqlite3.connect', side_effect=check_path):
            self.assertTrue(self.run_preflight()['ready'])

    def test_committed_wal_is_in_backup_without_source_checkpoint(self):
        conn = sqlite3.connect(self.database)
        self.addCleanup(conn.close)
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('PRAGMA wal_autocheckpoint=0')
        conn.execute("INSERT INTO documents(id,project_id,file_key) VALUES ('wal-document','synthetic-project','wal.json')")
        conn.commit()
        before = self.source_bytes()
        result = self.run_preflight()
        self.assertEqual(before, self.source_bytes())
        self.assertEqual(result['invariants']['documents']['count'], 1)

    def test_cli_report_exit_codes_and_existing_paths_do_not_overwrite(self):
        report = self.root / 'report.json'
        arguments = [sys.executable, str(ROOT / 'tools/installation.py'), 'preflight',
                     '--data-dir', str(self.data), '--backup', str(self.archive), '--output', str(report)]
        # Both full backups include thousands of source files and verify the
        # published archive. Early refusal of an existing report stays bounded separately.
        backup_timeout = 420
        result = subprocess.run(arguments, cwd=ROOT, capture_output=True, text=True, timeout=backup_timeout)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), json.loads(report.read_text(encoding='utf-8')))
        archive_bytes, report_bytes = self.archive.read_bytes(), report.read_bytes()
        result = subprocess.run(arguments, cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.archive.read_bytes(), archive_bytes)
        self.assertEqual(report.read_bytes(), report_bytes)
        with connect(self.database) as conn:
            conn.execute("UPDATE translator_project_access SET project_folder='Missing'")
        arguments[-1] = str(self.root / 'blocked.json')
        arguments[arguments.index('--backup') + 1] = str(self.root / 'blocked.zip')
        result = subprocess.run(arguments, cwd=ROOT, capture_output=True, text=True, timeout=backup_timeout)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertFalse(json.loads(result.stdout)['ready'])
        self.assertTrue((self.root / 'blocked.zip').exists())

    def test_report_inside_data_is_refused_before_backup(self):
        result = subprocess.run([sys.executable, str(ROOT / 'tools/installation.py'), 'preflight',
                                 '--data-dir', str(self.data), '--backup', str(self.archive),
                                 '--output', str(self.data / 'report.json')], cwd=ROOT,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 1)
        self.assertFalse(self.archive.exists())
        self.assertFalse((self.data / 'report.json').exists())

    def test_failed_report_publication_does_not_leave_partial_json(self):
        destination = self.root / 'report.json'
        with patch('scriptneko.bootstrap.project_preflight.os.link', side_effect=OSError('synthetic failure')):
            with self.assertRaises(OSError):
                publish_report({'ready': True}, destination)
        self.assertFalse(destination.exists())
        self.assertEqual(list(self.root.glob('.scriptneko-report-*')), [])
        destination.write_text('existing', encoding='utf-8')
        with self.assertRaises(FileExistsError):
            publish_report({'ready': True}, destination)
        self.assertEqual(destination.read_text(encoding='utf-8'), 'existing')
        self.assertEqual(list(self.root.glob('.scriptneko-report-*')), [])

    def test_newer_ledger_is_reported_without_trying_to_downgrade(self):
        with connect(self.database) as conn:
            conn.execute("INSERT INTO schema_migrations(version,name) VALUES (27,'synthetic-future')")
        before = self.source_bytes()
        result = self.run_preflight()
        self.assertFalse(result['ready'])
        self.assertEqual(before, self.source_bytes())
        self.assertEqual(len(verify_backup(self.archive)['database_schema']), 26)


if __name__ == '__main__':
    unittest.main()
