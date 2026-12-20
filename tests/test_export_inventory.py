from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scriptneko.adapters.export_inventory import digest, inventory
from scriptneko.bootstrap.locking import DataDirectoryLock


class ExportInventoryTests(unittest.TestCase):
    def test_allocated_totals_include_unknown_nested_files_without_reading_or_removing_them(self):
        with tempfile.TemporaryDirectory() as temporary, closing(sqlite3.connect(':memory:')) as connection:
            data = Path(temporary)
            connection.row_factory = sqlite3.Row
            connection.executescript('''CREATE TABLE projects(id,folder,metadata);
                CREATE TABLE documents(id,project_id,file_key);
                CREATE TABLE export_artifacts(id,document_id,output_hash,created_at);''')
            document, identity = 'a' * 32, 'b' * 64
            directory = data / 'exports' / document
            directory.mkdir(parents=True)
            tracked = b'current'
            (directory / (identity + '.txt')).write_bytes(tracked)
            connection.execute('INSERT INTO export_artifacts VALUES (?,?,?,?)',
                               (identity, document, sha256(tracked).hexdigest(), 'synthetic'))
            unknown = data / 'exports/unknown/nested'
            unknown.mkdir(parents=True)
            (unknown / 'large-file').write_bytes(b'X' * 70)
            legacy = b'legacy at root'
            (data / 'exports/legacy').write_bytes(legacy)
            before = {path.relative_to(data): path.read_bytes() for path in data.rglob('*') if path.is_file()}
            with patch('scriptneko.adapters.export_inventory.digest', wraps=digest) as reads:
                report = inventory(data, connection)
            self.assertEqual(reads.call_count, 1)
            self.assertEqual(report['allocated_files'], 3)
            self.assertEqual(report['allocated_bytes'], len(tracked) + 70 + len(legacy))
            self.assertEqual(report['measured_files'], 1)
            self.assertEqual(report['measured_bytes'], len(tracked))
            self.assertEqual(report['files'][0]['state'], 'verified')
            self.assertEqual({item['path'] for item in report['issues']}, {'legacy', 'unknown'})
            self.assertEqual({path.relative_to(data): path.read_bytes() for path in data.rglob('*') if path.is_file()}, before)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM export_artifacts').fetchone()[0], 1)

    @unittest.skipUnless(os.name == 'posix', 'Synthetic POSIX symlinks')
    def test_missing_and_linked_cache_are_reported_without_reading_linked_bytes(self):
        with tempfile.TemporaryDirectory() as temporary, closing(sqlite3.connect(':memory:')) as connection:
            data = Path(temporary) / 'data'
            data.mkdir()
            connection.row_factory = sqlite3.Row
            connection.executescript('''CREATE TABLE projects(id,folder,metadata);
                CREATE TABLE documents(id,project_id,file_key);
                CREATE TABLE export_artifacts(id,document_id,output_hash,created_at);''')
            outside = Path(temporary) / 'outside'
            outside.mkdir()
            evidence = outside / 'synthetic.txt'
            evidence.write_bytes(b'preserve synthetic evidence')
            with patch('scriptneko.adapters.export_inventory.digest', side_effect=AssertionError('Unsafe read')):
                report = inventory(data, connection)
                self.assertEqual(report['issues'], [{'path': 'exports', 'kind': 'export_cache_missing'}])
                (data / 'exports').symlink_to(outside, target_is_directory=True)
                report = inventory(data, connection)
                self.assertEqual(report['issues'], [{'path': 'exports', 'kind': 'export_cache_requires_review'}])
                (data / 'exports').unlink()
                directory = data / 'exports' / ('a' * 32)
                directory.mkdir(parents=True)
                linked = directory / 'linked.txt'
                linked.symlink_to(evidence)
                report = inventory(data, connection)
                self.assertEqual(report['allocated_files'], 0)
                self.assertEqual(report['allocated_bytes'], 0)
                self.assertEqual(report['measured_files'], 0)
                self.assertEqual(report['issues'], [{'path': 'a' * 32 + '/linked.txt', 'kind': 'file_requires_review'}])
            self.assertTrue(linked.is_symlink())
            self.assertEqual(evidence.read_bytes(), b'preserve synthetic evidence')

    def test_shared_blob_reports_every_revision_without_deleting_history(self):
        with tempfile.TemporaryDirectory() as temporary, closing(sqlite3.connect(':memory:')) as connection:
            data = Path(temporary)
            connection.row_factory = sqlite3.Row
            connection.executescript('''CREATE TABLE projects(id,folder,metadata);
                CREATE TABLE documents(id,project_id,file_key);
                CREATE TABLE export_artifacts(id,document_id,output_hash,created_at);''')
            project, document = 'a' * 32, 'b' * 32
            content = b'shared synthetic bytes'
            fingerprint = sha256(content).hexdigest()
            directory = data / 'exports' / document
            directory.mkdir(parents=True)
            (directory / ('blob-' + fingerprint + '.txt')).write_bytes(content)
            connection.execute('INSERT INTO projects VALUES (?,?,?)', (project, 'Work', '{}'))
            connection.execute('INSERT INTO documents VALUES (?,?,?)', (document, project, 'a.txt'))
            identities = ['c' * 64, 'd' * 64]
            for identity in identities:
                connection.execute('INSERT INTO export_artifacts VALUES (?,?,?,?)',
                                   (identity, document, fingerprint, 'synthetic'))
            report = inventory(data, connection)
            self.assertEqual(report['metadata_records'], 2)
            self.assertEqual(report['measured_files'], 1)
            self.assertEqual(report['measured_bytes'], len(content))
            self.assertEqual(report['missing_records'], [])
            self.assertEqual(report['files'][0]['state'], 'verified')
            self.assertEqual(report['files'][0]['artifact_ids'], identities)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM export_artifacts').fetchone()[0], 2)

    def test_offline_tool_refuses_active_lease_and_changes_no_data(self):
        with tempfile.TemporaryDirectory() as temporary:
            data = Path(temporary)
            project, document, artifact = 'a' * 32, 'b' * 32, 'c' * 64
            content = b'owned synthetic export'
            directory = data / 'exports' / document
            directory.mkdir(parents=True)
            (directory / (artifact + '.json')).write_bytes(content)
            database = data / 'translator.db'
            with closing(sqlite3.connect(database)) as connection:
                connection.executescript('''CREATE TABLE projects(id,folder,metadata);
                    CREATE TABLE documents(id,project_id,file_key);
                    CREATE TABLE export_artifacts(id,document_id,output_hash,created_at);''')
                connection.execute('INSERT INTO projects VALUES (?,?,?)', (project, 'Work', '{}'))
                connection.execute('INSERT INTO documents VALUES (?,?,?)', (document, project, 'a.json'))
                connection.execute('INSERT INTO export_artifacts VALUES (?,?,?,?)',
                                   (artifact, document, sha256(content).hexdigest(), 'synthetic'))
                connection.commit()
            tool = Path(__file__).resolve().parents[1] / 'tools/export_inventory.py'
            command = [sys.executable, str(tool), '--data-dir', str(data)]

            def data_bytes():
                # The lease owns a locked marker byte on Windows. It is not
                # application data and cannot be read while the lease is held.
                return {p.relative_to(data): p.read_bytes() for p in data.rglob('*')
                        if p.is_file() and p.name != '.scriptneko.lock'}

            before = data_bytes()
            with DataDirectoryLock(data):
                denied = subprocess.run(command, capture_output=True, text=True, timeout=20)
                self.assertEqual(denied.returncode, 1)
                self.assertEqual(denied.stdout, '')
                self.assertIn('Stop the server', denied.stderr)
                self.assertEqual(data_bytes(), before)
            accepted = subprocess.run(command, capture_output=True, text=True, timeout=20)
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            report = json.loads(accepted.stdout)
            self.assertEqual(report['mode'], 'inventory_only')
            self.assertFalse(report['deletion_enabled'])
            self.assertEqual(report['metadata_records'], 1)
            self.assertEqual(report['measured_bytes'], len(content))
            self.assertEqual(report['files'][0]['state'], 'verified')
            self.assertEqual(data_bytes(), before)

    def test_inventory_preserves_all_copies_metadata_and_unknown_contents(self):
        with tempfile.TemporaryDirectory() as temporary, closing(sqlite3.connect(':memory:')) as connection:
            data = Path(temporary)
            connection.row_factory = sqlite3.Row
            connection.executescript('''CREATE TABLE projects(id,folder,metadata);
                CREATE TABLE documents(id,project_id,file_key);
                CREATE TABLE export_artifacts(id,document_id,output_hash,created_at);''')
            project, document = 'a' * 32, 'b' * 32
            connection.execute('INSERT INTO projects VALUES (?,?,?)', (project, 'Work', '{}'))
            connection.execute('INSERT INTO documents VALUES (?,?,?)', (document, project, 'a.json'))
            directory = data / 'exports' / document
            directory.mkdir(parents=True)
            output = data / 'projects/Work/output/a.json'
            output.parent.mkdir(parents=True)
            output.write_bytes(b'current')
            for index, content in enumerate((b'old', b'current', b'tampered')):
                identity = str(index) * 64
                (directory / (identity + '.json')).write_bytes(content)
                fingerprint = sha256(content if index < 2 else b'expected').hexdigest()
                connection.execute('INSERT INTO export_artifacts VALUES (?,?,?,?)', (identity, document, fingerprint, 'synthetic'))
            connection.execute('INSERT INTO export_artifacts VALUES (?,?,?,?)', ('f' * 64, document, 'missing', 'synthetic'))
            (directory / 'untracked.txt').write_bytes(b'unknown contents')
            unknown = data / 'exports/unknown'
            unknown.mkdir()
            (unknown / 'evidence').write_bytes(b'preserve')
            before = {p.relative_to(data): p.read_bytes() for p in data.rglob('*') if p.is_file()}
            report = inventory(data, connection)
            self.assertFalse(report['deletion_enabled'])
            self.assertEqual(report['metadata_records'], 4)
            self.assertEqual(report['measured_files'], 4)
            self.assertEqual(sum(item['matches_current_projection'] for item in report['files']), 1)
            self.assertEqual({item['state'] for item in report['files']}, {'verified', 'hash_mismatch', 'untracked'})
            self.assertEqual(len(report['missing_records']), 1)
            self.assertEqual(report['issues'], [{'path': 'unknown', 'kind': 'unknown_or_unsafe_directory'}])
            after = {p.relative_to(data): p.read_bytes() for p in data.rglob('*') if p.is_file()}
            self.assertEqual(after, before)
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM export_artifacts').fetchone()[0], 4)
            connection.execute('UPDATE projects SET metadata=NULL')
            self.assertFalse(any(item['matches_current_projection'] for item in inventory(data, connection)['files']))
