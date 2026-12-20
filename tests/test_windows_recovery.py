"""The offline Windows command must never replace a live installation or expose a raw report."""
from contextlib import closing, redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from scriptneko.bootstrap.locking import DataDirectoryLock
import windows_recovery as recovery


class WindowsRecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='offline ś ')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.data = self.root / 'private-data'
        self.data.mkdir()
        self.secret = 'private-example-no-logs'
        (self.data / 'config.json').write_text(json.dumps({'SECRET_KEY': self.secret}), encoding='utf-8')
        (self.data / 'error_log_xliff.txt').write_text(self.secret, encoding='utf-8')
        self.original = Path('game_assets') / 'owned' / 'source.bin'
        (self.data / self.original.parent).mkdir(parents=True)
        (self.data / self.original).write_bytes(b'private source')
        with closing(sqlite3.connect(self.data / 'translator.db')) as db:
            db.execute('create table owned(content text)')
            db.execute('insert into owned values(?)', (self.secret,))
            db.commit()
        self.previous = self.package('earlier', old=True)
        self.current = self.package('latest')
        self.enterContext(patch.object(recovery, 'PACKAGE', self.current))
        self.enterContext(patch.dict(os.environ, {'SCRIPTNEKO_DATA_DIR': str(self.data)}))
        self.archive = self.root / 'recovery.zip'
        self.target = self.root / 'upgraded'
        self.command = ('update', '--from', self.previous, '--to', self.target, '--output', self.archive)

    def package(self, version, *, old=False):
        root = self.root / version
        app = root / 'system/app'
        app.mkdir(parents=True)
        (root / 'ScriptNeko.exe').write_bytes(b'inert fixture')
        names = ('app.py', 'pyproject.toml', 'uv.lock', 'source-manifest.json', 'ScriptNeko-source.zip')
        files = {}
        for name in names:
            content = (name + '-' + version).encode()
            (app / name).write_bytes(content)
            files[name] = sha256(content).hexdigest()
        distribution = 'scriptneko-windows-local-r19' if old else recovery.WINDOWS_DISTRIBUTION
        inner = dict(distribution=distribution, version=version, format=2, files=files)
        raw = json.dumps(inner).encode()
        (app / 'RELEASE.json').write_bytes(raw)
        outer = {f'system/app/{name}': digest for name, digest in files.items()}
        outer['system/app/RELEASE.json'] = sha256(raw).hexdigest()
        (root / 'RELEASE.json').write_text(json.dumps(dict(distribution=distribution, version=version,
                                                            format=1 if old else 4, files=outer)), encoding='utf-8')
        return root

    def execute(self, *args, status=0):
        console, errors = StringIO(), StringIO()
        with redirect_stdout(console), redirect_stderr(errors):
            code = recovery.main(list(map(str, args)))
        self.assertEqual(code, status, errors.getvalue())
        self.assertNotIn(self.secret, console.getvalue() + errors.getvalue())
        self.assertNotIn('Traceback', errors.getvalue())
        return console.getvalue()

    def test_backup_verify_and_restore_to_new_folder(self):
        self.execute('backup', '--data-dir', self.data)
        archive, = (self.root / 'recovery').glob('*.zip')
        self.execute('verify', archive)
        with zipfile.ZipFile(archive) as source:
            self.assertNotIn('data/error_log_xliff.txt', source.namelist())
            self.assertEqual(source.read('code/ScriptNeko-source.zip'), b'ScriptNeko-source.zip-latest')
        self.execute('restore', archive, '--to', self.target)
        self.assertEqual((self.target / 'data' / self.original).read_bytes(), b'private source')
        self.assertEqual((self.target / 'data/config.json').read_bytes(), (self.data / 'config.json').read_bytes())
        self.execute('restore', archive, '--to', self.target, status=2)
        self.execute('backup', '--output', archive, status=2)

    def test_migration_uses_new_code_on_private_restored_copy(self):
        before = (self.data / 'translator.db').read_bytes()

        def validate(code, data):
            self.assertTrue(self.archive.is_file())
            self.assertFalse(self.target.exists())
            self.assertEqual((code / 'app.py').read_bytes(), b'app.py-latest')
            self.assertEqual((data / self.original).read_bytes(), b'private source')
            with closing(sqlite3.connect(data / 'translator.db')) as db:
                db.execute('create table migrated(n integer)')
                db.commit()

        with patch.object(recovery, 'validate_candidate', side_effect=validate) as called:
            self.execute(*self.command)
            called.assert_called_once()
        self.assertTrue((self.target / 'UPGRADE.json').is_file())
        self.assertEqual((self.data / 'translator.db').read_bytes(), before)
        self.execute('restore', self.archive, '--to', self.root / 'rollback')
        self.assertEqual((self.root / 'rollback/code/app.py').read_bytes(), b'app.py-earlier')

    def test_failure_retains_complete_rollback_archive(self):
        with patch.object(recovery, 'validate_candidate', side_effect=RuntimeError(self.secret)):
            self.execute(*self.command, status=1)
        self.assertFalse(self.target.exists())
        self.execute('verify', self.archive)
        self.assertEqual((self.data / self.original).read_bytes(), b'private source')

    def test_busy_or_tampered_installation_cannot_publish(self):
        with DataDirectoryLock(self.data):
            self.execute(*self.command, status=2)
        self.assertFalse(self.archive.exists())
        (self.previous / 'system/app/app.py').write_bytes(b'changed')
        self.execute(*self.command, status=1)
        self.assertFalse(self.target.exists())
        self.assertFalse(self.archive.exists())

    def test_slow_candidate_is_bounded_and_timeout_keeps_the_rollback_copy(self):
        error = subprocess.TimeoutExpired([self.secret], timeout=600, stderr=self.secret.encode())
        errors = StringIO()
        with patch('installation.subprocess.run', side_effect=error) as start, redirect_stderr(errors):
            self.assertEqual(recovery.main(list(map(str, self.command))), 1)
        start.assert_called_once()
        self.assertEqual(start.call_args.kwargs['timeout'], 600)
        self.assertIn('600 s', errors.getvalue())
        self.assertNotIn(self.secret, errors.getvalue())
        self.assertFalse(self.target.exists())
        self.assertEqual((self.data / self.original).read_bytes(), b'private source')
        self.execute('verify', self.archive)

    def test_reject_overlaps_and_corrupt_zip(self):
        self.execute('backup', '--output', self.data / 'bad.zip', status=1)
        self.execute('backup', '--output', self.current / 'bad.zip', status=1)
        self.execute('update', '--from', self.previous, '--to', self.data / 'unsafe', status=1)
        self.execute('diagnose', '--output', self.data / 'unsafe.json', status=1)
        self.archive.write_bytes(b'corrupt')
        self.execute('verify', self.archive, status=1)
        self.execute('restore', self.archive, '--to', self.target, status=1)
        self.assertFalse(self.target.exists())

    def test_diagnostics_are_aggregate_only(self):
        manifest = self.current / 'RELEASE.json'
        values = json.loads(manifest.read_bytes())
        manifest.write_text(json.dumps(values | {'version': '1.0.0rc1'}), encoding='utf-8')
        output = self.root / 'help.json'
        self.execute('diagnose', '--output', output)
        raw = output.read_text(encoding='utf-8')
        self.assertNotIn(self.secret, raw)
        self.assertNotIn('private-data', raw)
        self.assertNotIn('source.bin', raw)
        self.assertNotIn('owned', raw)
        self.assertEqual(json.loads(raw)['database'], {'status': 'readable'})
        self.assertEqual(json.loads(raw)['packages']['scriptneko'], '1.0.0rc1')
        self.assertEqual(json.loads(self.execute('diagnose')), json.loads(raw))
        manifest.write_text(json.dumps(values | {'version': self.secret}), encoding='utf-8')
        self.assertNotIn(self.secret, self.execute('diagnose'))
        self.execute('diagnose', '--output', output, status=2)
