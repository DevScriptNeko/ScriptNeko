"""Recovery receipts use synthetic files, real SQLite WAL and child processes."""
from fixture_data import fixture_project_id

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import struct
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from scriptneko import create_app
from scriptneko.bootstrap.locking import DataDirectoryBusy, DataDirectoryLock
from scriptneko.bootstrap.migration import migrate_data
from scriptneko.bootstrap.recovery import create_backup, restore_backup, verify_backup, safe_name, prepare_upgrade
from scriptneko.adapters.persistence.legacy_schema import SCHEMA
from scriptneko.adapters.persistence.migrations import MIGRATIONS
from scriptneko.adapters.persistence.sqlite import connect

from scriptneko.resources import application_root

# These tests can run from a separate QA directory in a compact installation.
ROOT = application_root()


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='scriptneko recovery ż ')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data = self.root / 'data'
        self.data.mkdir()
        self.archive = self.root / 'backup.zip'
        self.code = {name: ROOT / name for name in ('app.py', 'pyproject.toml', 'uv.lock', 'source-manifest.json')}

    def populated(self):
        (self.data / 'config.json').write_text(json.dumps({'PLUGINS': {'synthetic': {'secret': 'local-only'}},
                                                        'UI_TEMPLATE': 'plum'}), encoding='utf-8')
        (self.data / 'installation-id').write_text('synthetic-identity', encoding='utf-8')
        for name in ('projects/A/Empty', 'devices', 'plugin_data/custom', 'bin', 'game_templates'):
            (self.data / name).mkdir(parents=True)
        for name, content in {'projects/A/dialogue.json': '{"1":"sample"}',
                              'devices/native.json': '{"opacity":75,"theme":"plum"}',
                              'plugin_data/custom/state.json': '{"version":2}',
                              'bin/tool.exe': 'synthetic binary',
                              'error_log_xliff.txt': 'not in backup',
                              'ignored.env': 'not in backup'}.items():
            (self.data / name).write_text(content, encoding='utf-8')
        conn = sqlite3.connect(self.data / 'translator.db')
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('PRAGMA wal_autocheckpoint=0')
        conn.execute('CREATE TABLE sample(value TEXT)')
        conn.execute("INSERT INTO sample VALUES ('saved only in WAL')")
        conn.commit()
        self.addCleanup(conn.close)
        return conn

    def backup(self):
        return create_backup(self.data, self.archive, code_files=self.code, version='fixture')

    def rewrite(self, change, name='modified.zip'):
        corrupt = self.root / name
        with zipfile.ZipFile(self.archive) as original:
            entries = {name: original.read(name) for name in original.namelist()}
        change(entries)
        with zipfile.ZipFile(corrupt, 'x') as out:
            for name, data in entries.items():
                out.writestr(name, data)
        return corrupt

    def test_backup_accepts_pre_zip_dates_without_touching_original_files(self):
        self.populated()
        # Reproducible source tarballs can carry a Unix epoch timestamp.
        stub = self.root / 'app.py'
        stub.write_bytes(b'# fixture source')
        self.code['app.py'] = stub
        dialogue = self.data / 'projects/A/dialogue.json'
        files = {'code/app.py': stub, 'data/projects/A/dialogue.json': dialogue}
        for path in files.values():
            os.utime(path, (86400, 86400))
        snapshots = {name: (p.stat().st_mtime_ns, p.read_bytes()) for name, p in files.items()}

        self.backup()
        restored = self.root / 'restored'
        restore_backup(self.archive, restored)
        with zipfile.ZipFile(self.archive) as archive:
            self.assertEqual(archive.getinfo('code/app.py').date_time, (1980, 1, 1, 0, 0, 0))
            for name, path in files.items():
                timestamp, original = snapshots[name]
                self.assertEqual((path.stat().st_mtime_ns, path.read_bytes()), (timestamp, original))
                self.assertEqual(archive.read(name), original)
                self.assertEqual((restored / name).read_bytes(), original)

    def test_wal_identity_preferences_plugin_state_and_paired_code_roundtrip(self):
        self.populated()
        before = {p.relative_to(self.data): p.read_bytes() for p in self.data.rglob('*') if p.is_file()}
        self.assertTrue((self.data / 'translator.db-wal').stat().st_size > 0)
        self.backup()
        after = {p.relative_to(self.data): p.read_bytes() for p in self.data.rglob('*')
                 if p.is_file() and p.name != '.scriptneko.lock'}
        self.assertEqual(before, after)
        self.assertEqual(verify_backup(self.archive)['application_version'], 'fixture')
        target = self.root / 'restored 日本語'
        restore_backup(self.archive, target)
        with closing(sqlite3.connect(target / 'data/translator.db')) as conn:
            self.assertEqual(conn.execute('SELECT value FROM sample').fetchone()[0], 'saved only in WAL')
        for name in ('config.json', 'installation-id', 'projects/A/dialogue.json', 'devices/native.json',
                     'plugin_data/custom/state.json', 'bin/tool.exe'):
            self.assertEqual((self.data / name).read_bytes(), (target / 'data' / name).read_bytes())
        self.assertTrue((target / 'data/projects/A/Empty').is_dir())
        self.assertFalse((target / 'data/error_log_xliff.txt').exists())
        self.assertFalse((target / 'data/ignored.env').exists())
        for name, path in self.code.items():
            self.assertEqual(path.read_bytes(), (target / 'code' / name).read_bytes())
        with self.assertRaises(FileExistsError):
            self.backup()
        with self.assertRaises(FileExistsError):
            restore_backup(self.archive, target)

    def test_interrupted_legacy_transaction_rolls_back_only_on_private_copy(self):
        (self.data / 'config.json').write_text('{}', encoding='utf-8')
        database = self.data / 'translator.db'
        with closing(sqlite3.connect(database)) as conn:
            conn.execute('PRAGMA journal_mode=DELETE')
            conn.execute('CREATE TABLE sample(value TEXT)')
            conn.executemany('INSERT INTO sample VALUES (?)', [('a' * 4096,)] * 40)
            conn.commit()
        # Force dirty pages out to the database, then lose the process before
        # COMMIT. An integrity check alone accepts the partially written state.
        subprocess.run([sys.executable, '-I', '-B', '-c', """
import os, sqlite3, sys
conn = sqlite3.connect(sys.argv[1])
conn.execute('PRAGMA cache_size=2')
conn.execute('BEGIN IMMEDIATE')
conn.execute("UPDATE sample SET value=replace(value,'a','b')")
os._exit(0)
""", str(database)], check=True, timeout=30)
        journal = self.data / 'translator.db-journal'
        before = (database.read_bytes(), journal.read_bytes())
        self.assertIn(b'b' * 512, before[0])
        migrate_data(self.data, self.root / 'copied')
        self.backup()
        restore_backup(self.archive, self.root / 'restored')
        self.assertEqual((database.read_bytes(), journal.read_bytes()), before)
        for root in (self.root / 'copied', self.root / 'restored/data'):
            with closing(sqlite3.connect(root / 'translator.db')) as conn:
                self.assertEqual(conn.execute('SELECT value FROM sample').fetchall(), [('a' * 4096,)] * 40)

    def test_restored_native_project_exports_and_interrupted_upload_resumes(self):
        from uuid import uuid4
        from test_game_asset_exports import NativeExportTests
        from test_plugin_app import application_fixture

        with application_fixture():
            native = NativeExportTests()
            native.setUp()
            native.imported()
            source = native.runtime.paths.root
            pending = uuid4().hex
            native.service.begin(1, native.values | dict(
                operation_id=pending, folder='Pending-' + pending[:12],
                files=[dict(name=name, size=len(raw)) for name, raw in native.inputs.items()]))
            raw = native.inputs['scene.int']
            native.service.part(1, pending, 'scene.int', 0, raw, hashlib.sha256(raw).hexdigest())
            native.runtime.close()
            create_backup(source, self.archive, code_files=self.code, version='fixture')
            verify_backup(self.archive)
            restore_backup(self.archive, self.root / 'restored')
        runtime = create_app(self.root / 'restored/data', testing=True, environ={}).extensions['scriptneko']
        self.addCleanup(runtime.close)
        with runtime.context():
            native.setUp()  # Register the same synthetic formats on the restored host.
            identity, result = native.export()
            for output in result['outputs']:
                path, _ = runtime.game_asset_exports.file(1, native.project_id, identity, output['name'])
                self.assertEqual(path.read_bytes(), native.inputs[output['name']])
            self.assertEqual(native.service.status(1, pending)['upload']['received_bytes'], len(raw))
            image = native.inputs['image.int']
            native.service.part(1, pending, 'image.int', 0, image, hashlib.sha256(image).hexdigest())
            native.service.seal(1, pending)
            native.operation = pending
            self.assertTrue(native.ready()['upload']['sealed'])

    def test_project_transfer_and_offline_migration_journals_survive_copy_and_restore(self):
        self.populated()
        files = {'package-transfers/' + 'a' * 32 + '/part-0': b'pending',
                 'package-transfers/' + 'b' * 32 + '/publication.json': b'{}',
                 'native-context-migrations/' + 'c' * 32 + '/journal.json': b'{}'}
        for name, content in files.items():
            path = self.data / name
            path.parent.mkdir(parents=True)
            path.write_bytes(content)
        migrate_data(self.data, self.root / 'copied')
        self.backup()
        restore_backup(self.archive, self.root / 'restored')
        for root in (self.root / 'copied', self.root / 'restored/data'):
            for name, content in files.items():
                self.assertEqual((root / name).read_bytes(), content)

    def test_live_factory_blocks_second_factory_backup_and_migration_until_close(self):
        app = create_app(self.data, testing=True, environ={})
        runtime = app.extensions['scriptneko']
        try:
            with self.assertRaises(DataDirectoryBusy):
                create_app(self.data, testing=True, environ={})
            with self.assertRaises(DataDirectoryBusy):
                self.backup()
            with self.assertRaises(DataDirectoryBusy):
                migrate_data(self.data, self.root / 'migrated')
        finally:
            runtime.close()
        self.backup()
        other = create_app(self.data, testing=True, environ={})
        other.extensions['scriptneko'].close()

    def test_appearance_raster_and_configuration_survive_data_copy_and_recovery(self):
        from io import BytesIO
        from PIL import Image
        self.populated()
        buffer = BytesIO()
        Image.new('RGB', (12, 12), '#123456').save(buffer, format='JPEG')
        image = buffer.getvalue()
        identity = hashlib.sha256(image).hexdigest()
        name = 'appearance-assets/' + identity + '.jpg'
        (self.data / 'appearance-assets').mkdir()
        (self.data / name).write_bytes(image)
        config = json.loads((self.data / 'config.json').read_text(encoding='utf-8'))
        config['APPEARANCE_CUSTOMIZATION'] = {
            'palettes': {'light': {'primary': '#123456'}, 'dark': {}},
            'images': {'sidebar': identity, 'topbar': identity}}
        (self.data / 'config.json').write_text(json.dumps(config), encoding='utf-8')
        copied = self.root / 'copied'
        migrate_data(self.data, copied)
        self.assertEqual((copied / name).read_bytes(), image)
        self.assertEqual(json.loads((copied / 'config.json').read_text(encoding='utf-8')), config)
        self.backup()
        verify_backup(self.archive)
        with zipfile.ZipFile(self.archive) as archive:
            self.assertIn('data/' + name, archive.namelist())
        restored = self.root / 'restored'
        restore_backup(self.archive, restored)
        self.assertEqual((restored / 'data' / name).read_bytes(), image)
        self.assertEqual(json.loads((restored / 'data/config.json').read_text(encoding='utf-8')), config)

    def test_shutdown_timeout_retains_lease(self):
        runtime = create_app(self.data, testing=True, environ={}).extensions['scriptneko']
        runtime.active_requests = 1
        try:
            with self.assertRaises(TimeoutError):
                runtime.close(timeout=0)
            with self.assertRaises(DataDirectoryBusy):
                self.backup()
        finally:
            runtime.active_requests = 0
            runtime.close()
        self.backup()

    def test_os_releases_lease_after_killed_process_and_failed_factory(self):
        program = """
import sys
from scriptneko.bootstrap.locking import DataDirectoryLock
lease = DataDirectoryLock(sys.argv[1]).acquire()
print('locked', flush=True)
sys.stdin.read()
"""
        child = subprocess.Popen([sys.executable, '-u', '-c', program, str(self.data)],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            self.assertEqual(child.stdout.readline().strip(), 'locked')
            with self.assertRaises(DataDirectoryBusy):
                DataDirectoryLock(self.data).acquire()
        finally:
            child.kill()
            child.communicate(timeout=10)
        with DataDirectoryLock(self.data):
            pass
        (self.data / 'config.json').write_text('{broken', encoding='utf-8')
        with self.assertRaises(RuntimeError):
            create_app(self.data, environ={})
        with DataDirectoryLock(self.data):
            pass

    def test_tampered_file_unknown_entry_and_traversal_are_rejected_before_publish(self):
        self.populated()
        self.backup()
        changes = [lambda e: e.update({'data/config.json': b'{}'}),
                   lambda e: e.update({'data/unlisted': b'x'})]
        for index, change in enumerate(changes):
            corrupt = self.rewrite(change)
            try:
                with self.assertRaises(ValueError):
                    restore_backup(corrupt, self.root / f'refused-{index}')
                self.assertFalse((self.root / f'refused-{index}').exists())
            finally:
                corrupt.unlink()
        for name in ('../escape', '/absolute', 'data/../../escape', 'data\\escape', 'data/a:b',
                     'data/AUX.txt', 'data/bad.', 'data//a', 'data/./a', 'data/bad*'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                safe_name(name)

    def test_verified_hashes_do_not_replace_sqlite_integrity_check(self):
        self.populated()
        self.backup()
        def broken_database(entries):
            data = b'not a sqlite database'
            entries['data/translator.db'] = data
            manifest = json.loads(entries['RECOVERY.json'])
            manifest['files']['data/translator.db'] = {'sha256': hashlib.sha256(data).hexdigest(), 'size': len(data)}
            entries['RECOVERY.json'] = json.dumps(manifest).encode()
        corrupt = self.rewrite(broken_database)
        with self.assertRaises(sqlite3.DatabaseError):
            restore_backup(corrupt, self.root / 'refused')
        self.assertFalse((self.root / 'refused').exists())
        self.assertFalse(list(self.root.glob('.scriptneko-recovery-*')))

    def test_interrupted_backup_and_restore_leave_source_and_existing_backups(self):
        self.populated()
        with patch('scriptneko.bootstrap.recovery.os.link', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.backup()
        self.assertFalse(self.archive.exists())
        self.assertFalse(list(self.root.glob('.scriptneko-recovery-*')))
        self.backup()
        original = self.archive.read_bytes()
        with patch('scriptneko.bootstrap.recovery.shutil.copyfileobj', side_effect=OSError('interrupted')):
            with self.assertRaises(OSError):
                restore_backup(self.archive, self.root / 'refused')
        self.assertEqual(original, self.archive.read_bytes())
        self.assertFalse((self.root / 'refused').exists())
        self.assertFalse(list(self.root.glob('.scriptneko-recovery-*')))

    @unittest.skipUnless(os.name == 'posix', 'POSIX owner-only file permissions')
    def test_zip_is_private_before_the_first_write_even_with_broad_umask(self):
        self.populated()
        write = zipfile.ZipFile.write
        open_file = os.open
        observed = []
        created = []
        def check_creation(path, flags, mode=0o777, *, dir_fd=None):
            descriptor = open_file(path, flags, mode, dir_fd=dir_fd)
            if Path(path).name == 'bundle.zip':
                created.append(stat.S_IMODE(os.fstat(descriptor).st_mode))
                self.assertEqual(created[-1], 0o600)
                self.assertTrue(flags & os.O_EXCL)
            return descriptor
        def check_private(archive, *args, **kwargs):
            observed.append(stat.S_IMODE(Path(archive.filename).stat().st_mode))
            self.assertEqual(observed[-1], 0o600)
            return write(archive, *args, **kwargs)
        previous = os.umask(0)
        try:
            with (patch.object(zipfile.ZipFile, 'write', check_private),
                  patch('scriptneko.bootstrap.recovery.os.open', check_creation)):
                self.backup()
        finally:
            os.umask(previous)
        self.assertTrue(observed)
        self.assertEqual(created, [0o600])
        self.assertEqual(stat.S_IMODE(self.archive.stat().st_mode), 0o600)

    def test_unsupported_compression_is_rejected_before_reading_any_entry(self):
        self.populated()
        self.backup()
        with zipfile.ZipFile(self.archive) as archive:
            start = archive.start_dir
            count = len(archive.infolist())
            self.assertEqual({entry.compress_type for entry in archive.infolist()}, {zipfile.ZIP_DEFLATED})
        # Rewrite only central-directory metadata. No unsupported compressor or
        # decompressor is invoked, and a bad method in the last entry must also
        # prevent the very first read of RECOVERY.json.
        for method in (zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA, 93, 999):
            for index in (0, count - 1):
                with self.subTest(method=method, index=index):
                    content = bytearray(self.archive.read_bytes())
                    offset = start
                    for _ in range(index):
                        name, extra, comment = struct.unpack_from('<HHH', content, offset + 28)
                        offset += 46 + name + extra + comment
                    self.assertEqual(content[offset:offset + 4], b'PK\x01\x02')
                    struct.pack_into('<H', content, offset + 10, method)
                    unsupported = self.root / f'compression-{method}-{index}.zip'
                    unsupported.write_bytes(content)
                    target = self.root / f'refused-{method}-{index}'
                    with (patch.object(zipfile.ZipFile, 'read', side_effect=AssertionError('Read before validation')),
                          patch.object(zipfile.ZipFile, 'open', side_effect=AssertionError('Open before validation'))):
                        with self.assertRaisesRegex(ValueError, 'Unsupported recovery compression'):
                            verify_backup(unsupported)
                        with self.assertRaisesRegex(ValueError, 'Unsupported recovery compression'):
                            restore_backup(unsupported, target)
                    self.assertFalse(target.exists())
                    self.assertFalse(list(self.root.glob('.scriptneko-recovery-*')))

    def test_portable_name_collisions_rejected(self):
        self.populated()
        self.code['APP.py'] = self.code['app.py']
        with self.assertRaises(ValueError):
            self.backup()
        self.assertFalse(self.archive.exists())

    def test_migration_keeps_installation_identity(self):
        self.populated()
        migrate_data(self.data, self.root / 'moved')
        self.assertEqual((self.root / 'moved/installation-id').read_bytes(),
                         (self.data / 'installation-id').read_bytes())

    def pending_publication(self):
        from scriptneko.adapters.project_import_recovery import ImportPublication, identity
        self.populated()
        receipt = {'upload_id':'a' * 32, 'sha256':'b' * 64, 'name':'A', 'actor_id':1}
        intent = ImportPublication(self.data / 'projects', 'A', receipt)
        intent.path.parent.mkdir()
        intent.path.write_text(json.dumps({'version':1, 'folder':'A', 'receipt':receipt,
                                         'directory_id':identity(self.data / 'projects/A')}))
        return intent

    def test_pending_project_publication_evidence_survives_copy_and_backup(self):
        from scriptneko.adapters.project_import_recovery import ImportPublication, identity
        intent = self.pending_publication()
        receipt = intent.receipt
        before = intent.path.read_bytes()
        migrate_data(self.data, self.root / 'moved')
        self.backup()
        restore_backup(self.archive, self.root / 'restored')
        for destination in (self.root / 'moved', self.root / 'restored/data'):
            with self.subTest(destination=destination.name):
                copied = ImportPublication(destination / 'projects', 'A', receipt)
                self.assertNotEqual(copied.path.read_bytes(), before)
                self.assertTrue(copied.prepare(self.data / 'projects/A'))
                self.assertEqual(copied.record['directory_id'], identity(destination / 'projects/A'))
                self.assertEqual((destination / 'projects/A/dialogue.json').read_bytes(),
                                 (self.data / 'projects/A/dialogue.json').read_bytes())
        self.assertEqual(intent.path.read_bytes(), before)

    def test_manual_copy_and_old_backup_do_not_authorize_rebinding(self):
        from scriptneko.adapters.project_import_recovery import ImportPublication
        from scriptneko.services.projects import ProjectError
        intent = self.pending_publication()
        shutil.copytree(self.data, self.root / 'manual')
        self.backup()
        def legacy(entries):
            manifest = json.loads(entries['RECOVERY.json'])
            manifest['format'] = 1
            del manifest['import_publications']
            entries['RECOVERY.json'] = json.dumps(manifest).encode()
        old = self.rewrite(legacy)
        self.assertEqual(verify_backup(old)['format'], 1)
        self.assertEqual(restore_backup(old, self.root / 'legacy')['format'], 1)
        for data in (self.root / 'manual', self.root / 'legacy/data'):
            candidate = ImportPublication(data / 'projects', 'A', intent.receipt)
            before = candidate.path.read_bytes()
            with self.assertRaises(ProjectError):
                candidate.prepare(self.data / 'projects/A')
            self.assertEqual(candidate.path.read_bytes(), before)

    def test_rebound_publication_survives_another_backup_and_restore(self):
        from scriptneko.adapters.project_import_recovery import ImportPublication
        intent = self.pending_publication()
        migrate_data(self.data, self.root / 'moved')
        create_backup(self.root / 'moved', self.archive, code_files=self.code, version='fixture')
        restore_backup(self.archive, self.root / 'restored')
        create_backup(self.root / 'restored/data', self.root / 'second.zip', code_files=self.code, version='fixture')
        restore_backup(self.root / 'second.zip', self.root / 'second')
        candidate = ImportPublication(self.root / 'second/data/projects', 'A', intent.receipt)
        self.assertTrue(candidate.prepare(self.data / 'projects/A'))

    def test_replaced_directory_and_unknown_intent_are_preserved_without_claim(self):
        intent = self.pending_publication()
        original = self.root / 'original-project'
        (self.data / 'projects/A').rename(original)
        shutil.copytree(original, self.data / 'projects/A')
        unknown = intent.path.parent / ('c' * 64 + '.json')
        unknown.write_text('{"version":999}')
        evidence = {p.name:p.read_bytes() for p in intent.path.parent.iterdir()}
        result = migrate_data(self.data, self.root / 'moved')
        self.assertEqual(result['import_publications'], [])
        self.backup()
        with zipfile.ZipFile(self.archive) as archive:
            self.assertEqual(json.loads(archive.read('RECOVERY.json'))['import_publications'], [])
        restore_backup(self.archive, self.root / 'restored')
        for root in (self.data, self.root / 'moved', self.root / 'restored/data'):
            self.assertEqual({p.name:p.read_bytes() for p in (root / 'import-recovery').iterdir()}, evidence)

    def test_changed_copy_aborts_migration_and_backup_without_touching_source(self):
        intent = self.pending_publication()
        before = intent.path.read_bytes()
        copy = shutil.copy2
        def changed(source, target, *args, **kwargs):
            result = copy(source, target, *args, **kwargs)
            if Path(target).name == 'dialogue.json':
                Path(target).write_text('Changed during copy')
            return result
        with patch('scriptneko.bootstrap.migration.shutil.copy2', changed):
            with self.assertRaises(ValueError):
                migrate_data(self.data, self.root / 'refused')
            with self.assertRaises(ValueError):
                self.backup()
        self.assertFalse((self.root / 'refused').exists())
        self.assertFalse(self.archive.exists())
        self.assertEqual(intent.path.read_bytes(), before)
        self.assertEqual((self.data / 'projects/A/dialogue.json').read_text(), '{"1":"sample"}')
        self.assertFalse(list(self.root.glob('.scriptneko-*')))

    def test_invalid_backup_claims_are_rejected_before_publication(self):
        self.pending_publication()
        self.backup()
        with zipfile.ZipFile(self.archive) as archive:
            claim = json.loads(archive.read('RECOVERY.json'))['import_publications'][0]
        for index, value in enumerate((None, [claim, claim], ['../outside'], ['import-recovery/' + 'd' * 64 + '.json'])):
            with self.subTest(value=value):
                def invalid(entries):
                    manifest = json.loads(entries['RECOVERY.json'])
                    manifest['import_publications'] = value
                    entries['RECOVERY.json'] = json.dumps(manifest).encode()
                damaged = self.rewrite(invalid, f'claim-{index}.zip')
                with self.assertRaises(ValueError):
                    restore_backup(damaged, self.root / 'refused')
                self.assertFalse((self.root / 'refused').exists())
        def old_with_claim(entries):
            manifest = json.loads(entries['RECOVERY.json'])
            manifest['format'] = 1
            entries['RECOVERY.json'] = json.dumps(manifest).encode()
        with self.assertRaises(ValueError):
            verify_backup(self.rewrite(old_with_claim))

    def test_restore_checks_extracted_bytes_and_rebind_failure_leaves_no_destination(self):
        intent = self.pending_publication()
        self.backup()
        archive_bytes, source = self.archive.read_bytes(), intent.path.read_bytes()
        copy = shutil.copyfileobj
        def changed(incoming, output, *args, **kwargs):
            copy(incoming, output, *args, **kwargs)
            if Path(output.name).name == 'dialogue.json':
                output.write(b'Unexpected suffix')
        with patch('scriptneko.bootstrap.recovery.shutil.copyfileobj', changed):
            with self.assertRaises(ValueError):
                restore_backup(self.archive, self.root / 'refused')
        with patch('scriptneko.bootstrap.import_publications.atomic_write', side_effect=OSError('Synthetic journal failure')):
            with self.assertRaises(OSError):
                restore_backup(self.archive, self.root / 'refused')
            with self.assertRaises(OSError):
                migrate_data(self.data, self.root / 'refused-migration')
        self.assertFalse((self.root / 'refused').exists())
        self.assertFalse((self.root / 'refused-migration').exists())
        self.assertFalse(list(self.root.glob('.scriptneko-*')))
        self.assertEqual(self.archive.read_bytes(), archive_bytes)
        self.assertEqual(intent.path.read_bytes(), source)

    def test_restored_pending_native_import_resumes_only_in_restored_copy(self):
        from scriptneko.desktop.preferences import Preferences
        from scriptneko.desktop.drafts import DraftStore
        import os

        self.populated()
        identity = dict(server_id='server', project_id='project', actor_id=1)
        source = self.data / 'devices/old.json'
        source.write_text('{"font_size":19}', encoding='utf-8')
        source.with_suffix('.drafts.json').write_text('{"8":{"content":"Szkic"}}', encoding='utf-8')
        preferences = Preferences(identity, root=self.data)
        link = os.link

        def fail(origin, target):
            if target == preferences.path:
                raise OSError('Synthetic disk failure')
            link(origin, target)

        with patch('scriptneko.desktop.preferences.os.link', side_effect=fail):
            with self.assertRaises(OSError):
                preferences.import_legacy(source)
        self.backup()
        archive_bytes = self.archive.read_bytes()
        restore_backup(self.archive, self.root / 'restored')
        restored_data = self.root / 'restored/data'
        restored = Preferences(identity, root=restored_data)
        with self.assertRaisesRegex(ValueError, 'Unfinished'):
            restored.load({})
        restored.import_legacy(restored_data / 'devices/old.json')
        self.assertEqual(restored.load({}), {'font_size': 19})
        self.assertTrue(DraftStore(restored.path.with_suffix('.drafts.json')).get(8)['unverified'])
        self.assertFalse(preferences.path.exists())
        self.assertTrue(preferences.import_path.exists())
        self.assertEqual(self.archive.read_bytes(), archive_bytes)

    def test_historical_installation_upgrade_restart_and_paired_restore(self):
        """Exercise actual factory migrations, not only copying arbitrary tables."""
        files = {
            'config.json': '{"UI_TEMPLATE":"neko","BATCH_SIZE":7}',
            'installation-id': '11111111-1111-4111-8111-111111111111',
            'projects.json': json.dumps({'projects': [{'folder': 'Island', 'name': 'Wyspa',
                'status': 'paused', 'custom_plugin_setting': {'nested': True}}]}),
            'projects/Island/dialogue.json': '{"54.660":"Hot outside"}',
            'projects/Island/dialogue.json.done': '',
            'projects/Island/output/dialogue.json.progress': '["54.660"]',
            'devices/old.json': '{"font_size":19}',
            'devices/old.drafts.json': '{"8":{"content":"Szkic","revision":0}}',
        }
        for name, content in files.items():
            path = self.data / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding='utf-8')
        with connect(self.data / 'translator.db') as conn:
            conn.executescript(SCHEMA)
            conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'owner','hash','admin'),(2,'member','hash','translator')")
            conn.execute("INSERT INTO translator_project_access(user_id,project_folder,granted_by) VALUES (2,'Island',1)")
            conn.execute("INSERT INTO translator_editor_entries(id,project_folder,file_key,unit_id,source_text,target_text,is_locked) VALUES (8,'Island','dialogue.json','54.660','Hot outside','Gorąco',1)")
            conn.execute("INSERT INTO translator_editor_history(entry_id,user_id,old_text,new_text) VALUES (8,2,'old','Gorąco')")
            conn.execute("INSERT INTO translator_translation_memory(id,project_folder,source_text,target_text,usage_count,created_by) VALUES (12,'Island','Hot outside','Gorąco',4,2)")
            conn.execute("INSERT INTO translator_glossary(id,project_folder,term,translation,notes,created_by) VALUES (9,'Island','Island','Wyspa','Notatka',2)")
        original = {p.relative_to(self.data): p.read_bytes() for p in self.data.rglob('*') if p.is_file()}
        self.backup()
        self.assertEqual(verify_backup(self.archive)['database_schema'], [])
        archive_bytes = self.archive.read_bytes()

        def validate(code, data):
            runtime = create_app(data, environ={}, testing=True).extensions['scriptneko']
            runtime.close()

        target = self.root / 'upgraded'
        prepare_upgrade(self.archive, target, code_files=self.code, validate=validate)
        candidate = target / 'data'
        runtime = create_app(candidate, environ={}, testing=True).extensions['scriptneko']
        try:
            project = runtime.projects.get(1, fixture_project_id(runtime, 'Island'))
            identity = project['id']
            self.assertEqual(runtime.projects.get(2, identity)['id'], identity)
            self.assertEqual(runtime.project_catalog.get(fixture_project_id(runtime, 'Island'))['custom_plugin_setting'], {'nested': True})
            runtime.projects.set_status(1, identity, 'active')
        finally:
            runtime.close()
        # JSON still says paused; restart must read the new value from SQLite.
        validate(target / 'code', candidate)
        runtime = create_app(candidate, environ={}, testing=True).extensions['scriptneko']
        try:
            self.assertEqual(runtime.projects.get(1, identity)['status'], 'active')
        finally:
            runtime.close()
        with connect(candidate / 'translator.db') as conn:
            self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0], len(MIGRATIONS))
            self.assertEqual(tuple(conn.execute('SELECT id,unit_id,target_text,is_locked FROM translator_editor_entries').fetchone()), (8, '54.660', 'Gorąco', 1))
            self.assertEqual(tuple(conn.execute('SELECT user_id,new_text FROM translator_editor_history').fetchone()), (2, 'Gorąco'))
            self.assertEqual(tuple(conn.execute('SELECT id,usage_count,created_by,source_locale,target_locale FROM translator_translation_memory').fetchone()), (12, 4, 2, 'en', 'pl'))
            self.assertEqual(tuple(conn.execute('SELECT id,notes,created_by FROM translator_glossary').fetchone()), (9, 'Notatka', 2))
            self.assertEqual(conn.execute('SELECT target_text FROM legacy_translation_memory_v3').fetchone()[0], 'Gorąco')
            self.assertEqual(conn.execute('SELECT notes FROM legacy_glossary_v3').fetchone()[0], 'Notatka')
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM translation_jobs').fetchone()[0], 0)
        rollback = self.root / 'restored'
        restore_backup(self.archive, rollback)
        with connect(rollback / 'data/translator.db') as conn:
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='schema_migrations'").fetchone())
            self.assertEqual(conn.execute('SELECT target_text FROM translator_editor_entries').fetchone()[0], 'Gorąco')
        for name in files:
            expected = (self.data / name).read_bytes()
            if name == 'config.json':
                # Bootstrap adds current defaults to the candidate only.
                settings = json.loads((candidate / name).read_text(encoding='utf-8'))
                for key, value in json.loads(expected).items():
                    self.assertEqual(settings[key], value)
            else:
                self.assertEqual((candidate / name).read_bytes(), expected)
            self.assertEqual((rollback / 'data' / name).read_bytes(), expected)
        for name, path in self.code.items():
            self.assertEqual((rollback / 'code' / name).read_bytes(), path.read_bytes())
        self.assertEqual(self.archive.read_bytes(), archive_bytes)
        self.assertEqual({p.relative_to(self.data): p.read_bytes() for p in self.data.rglob('*')
                          if p.is_file() and p.name != '.scriptneko.lock'}, original)

    def test_failed_upgrade_does_not_publish_and_retry_preserves_preferences(self):
        self.populated()
        self.backup()
        original = self.archive.read_bytes()
        def interrupted(code, data):
            with closing(sqlite3.connect(data / 'translator.db')) as conn:
                conn.execute("UPDATE sample SET value='partial migration'")
                conn.commit()
            raise RuntimeError('interrupted')
        with self.assertRaises(RuntimeError):
            prepare_upgrade(self.archive, self.root / 'candidate', code_files=self.code, validate=interrupted)
        self.assertFalse((self.root / 'candidate').exists())
        self.assertFalse(list(self.root.glob('.scriptneko-recovery-*')))
        self.assertEqual(original, self.archive.read_bytes())
        def validate(code, data):
            self.assertEqual((code / 'app.py').read_bytes(), (ROOT / 'app.py').read_bytes())
            with closing(sqlite3.connect(data / 'translator.db')) as conn:
                self.assertEqual(conn.execute('SELECT value FROM sample').fetchone()[0], 'saved only in WAL')
                conn.execute("UPDATE sample SET value='upgraded'")
                conn.commit()
        prepare_upgrade(self.archive, self.root / 'candidate', code_files=self.code, validate=validate)
        self.assertTrue((self.root / 'candidate/UPGRADE.json').is_file())
        self.assertEqual((self.root / 'candidate/data/config.json').read_bytes(), (self.data / 'config.json').read_bytes())
        self.assertEqual((self.root / 'candidate/data/devices/native.json').read_bytes(), (self.data / 'devices/native.json').read_bytes())
        restore_backup(self.archive, self.root / 'rollback')
        with closing(sqlite3.connect(self.root / 'rollback/data/translator.db')) as conn:
            self.assertEqual(conn.execute('SELECT value FROM sample').fetchone()[0], 'saved only in WAL')

    def test_candidate_factory_rejects_newer_schema_without_touching_original(self):
        runtime = create_app(self.data, environ={}, testing=True).extensions['scriptneko']
        runtime.close()
        with closing(sqlite3.connect(self.data / 'translator.db')) as conn:
            conn.execute("INSERT INTO schema_migrations(version,name) VALUES (999,'future')")
            conn.commit()
        self.backup()
        def validate(code, data):
            runtime = create_app(data, environ={}, testing=True).extensions['scriptneko']
            runtime.close()
        with self.assertRaises(RuntimeError):
            prepare_upgrade(self.archive, self.root / 'candidate', code_files=self.code, validate=validate)
        self.assertFalse((self.root / 'candidate').exists())
        self.assertEqual(verify_backup(self.archive)['database_schema'][-1], [999, 'future'])

    def test_process_death_during_upgrade_never_exposes_candidate(self):
        self.populated()
        self.backup()
        original = self.archive.read_bytes()
        program = """
import os, sys
from pathlib import Path
from scriptneko.bootstrap.recovery import prepare_upgrade
root = Path(sys.argv[3])
code = {name: root / name for name in ('app.py', 'pyproject.toml', 'uv.lock', 'source-manifest.json')}
def die(code, data):
    (data / 'config.json').write_text('{}')
    os._exit(39)
prepare_upgrade(sys.argv[1], sys.argv[2], code_files=code, validate=die)
"""
        destination = self.root / 'candidate'
        result = subprocess.run([sys.executable, '-c', program, str(self.archive), str(destination), str(ROOT)],
                                capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 39, result.stderr)
        self.assertFalse(destination.exists())
        self.assertTrue(list(self.root.glob('.scriptneko-recovery-*')))
        self.assertEqual(original, self.archive.read_bytes())
        prepare_upgrade(self.archive, destination, code_files=self.code, validate=lambda *_: None)
        self.assertEqual((destination / 'data/config.json').read_bytes(), (self.data / 'config.json').read_bytes())


if __name__ == '__main__':
    unittest.main()
