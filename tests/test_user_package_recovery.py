"""A lean installation keeps its complete source capsule through offline recovery."""
from contextlib import closing, redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import installation
from source_archive import ARCHIVE_NAME, SourceArchive, create
from source_snapshot import restore as restore_source, source_files
from user_distribution import projection_manifest


class UserPackageRecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='owned lean recovery ż ')
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.full = self.work / 'preferred source'
        self.full.mkdir()
        names = {
            'app.py': '# owned runnable fixture\n',
            'pyproject.toml': '[project]\nversion="1.2.3"\n',
            'uv.lock': '# owned fixture lock\n',
            'SOURCE.txt': 'Owned source fixture\n',
            'tests/test_owned.py': '# retained source-only test\n',
            'docs/development/OWNED.md': '# retained developer material\n',
            'docs/security/OWNED.md': '# retained source review\n',
        }
        for name, content in names.items():
            path = self.full / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding='utf-8')
        (self.full / 'source-manifest.json').write_text(json.dumps({'files': [*names, 'source-manifest.json'], 'trees': {}}), encoding='utf-8')
        self.hashes = {p.relative_to(self.full).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files(self.full)}
        self.app = self.work / 'runnable application'
        self.app.mkdir()
        for name in ('app.py', 'pyproject.toml', 'uv.lock', 'SOURCE.txt'):
            (self.app / name).write_bytes((self.full / name).read_bytes())
        self.delivery = create(self.app / ARCHIVE_NAME, self.full, self.hashes)
        (self.app / 'source-manifest.json').write_bytes(projection_manifest(p.name for p in self.app.iterdir()))
        self.data = self.work / 'owned data'
        self.data.mkdir()
        (self.data / 'config.json').write_text('{}', encoding='utf-8')
        with closing(sqlite3.connect(self.data / 'translator.db')) as conn:
            conn.execute('CREATE TABLE sample(value TEXT)')
            conn.execute("INSERT INTO sample VALUES ('owned retained value')")
            conn.commit()

    def run_tool(self, arguments):
        output = StringIO()
        with patch.object(installation, 'ROOT', self.app), redirect_stdout(output):
            self.assertEqual(installation.main(arguments), 0)
        return json.loads(output.getvalue())

    def assert_code(self, code):
        self.assertFalse((code / 'tests').exists())
        self.assertFalse((code / 'docs').exists())
        self.assertIn(code / ARCHIVE_NAME, source_files(code))
        self.assertEqual((code / ARCHIVE_NAME).read_bytes(), (self.app / ARCHIVE_NAME).read_bytes())
        with SourceArchive(code / ARCHIVE_NAME, self.delivery) as source:
            self.assertEqual(source.files, self.hashes)
            self.assertEqual(source.read('tests/test_owned.py'), (self.full / 'tests/test_owned.py').read_bytes())

    def test_real_installation_backup_restore_upgrade_preserve_capsule_and_flat_inventory(self):
        backup = self.work / 'backup.zip'
        self.run_tool(['backup', '--data-dir', str(self.data), '--output', str(backup)])
        self.run_tool(['verify', str(backup)])
        with zipfile.ZipFile(backup) as archive:
            self.assertIn('code/' + ARCHIVE_NAME, archive.namelist())
            self.assertFalse(any(name.startswith('code/tests/') for name in archive.namelist()))
        restored = self.work / 'restored'
        self.run_tool(['restore', str(backup), '--to', str(restored)])
        self.assert_code(restored / 'code')

        def validate(code, data):
            self.assert_code(code)
            with closing(sqlite3.connect(data / 'translator.db')) as conn:
                self.assertEqual(conn.execute('SELECT value FROM sample').fetchone()[0], 'owned retained value')

        upgraded = self.work / 'upgraded'
        with patch.object(installation, 'validate_candidate', side_effect=validate) as checked:
            self.run_tool(['upgrade', str(backup), '--to', str(upgraded)])
        checked.assert_called_once()
        self.assert_code(upgraded / 'code')
        self.assertEqual(json.loads((upgraded / 'UPGRADE.json').read_bytes())['candidate_files'][ARCHIVE_NAME], hashlib.sha256((self.app / ARCHIVE_NAME).read_bytes()).hexdigest())

    def test_capsule_restores_original_complete_source_manifest_into_new_directory(self):
        restored = self.work / 'extracted preferred source'
        self.assertEqual(restore_source(self.app / ARCHIVE_NAME, restored), len(self.hashes))
        self.assertEqual({p.relative_to(restored).as_posix() for p in source_files(restored)}, set(self.hashes))
        self.assertTrue((restored / 'tests/test_owned.py').is_file())
        self.assertTrue((restored / 'docs/security/OWNED.md').is_file())
        self.assertFalse((restored / ARCHIVE_NAME).exists())

    def test_actual_preflight_backup_also_keeps_source_capsule(self):
        backup = self.work / 'preflight.zip'
        output = StringIO()
        with patch.object(installation, 'ROOT', self.app), redirect_stdout(output):
            code = installation.main(['preflight', '--data-dir', str(self.data), '--backup', str(backup)])
        result = json.loads(output.getvalue())
        self.assertEqual(code, 0 if result['ready'] else 2)
        self.assertIn('recovery', result)
        with zipfile.ZipFile(backup) as archive:
            self.assertEqual(archive.read('code/' + ARCHIVE_NAME), (self.app / ARCHIVE_NAME).read_bytes())

    def test_missing_allowlisted_capsule_refuses_backup_before_data_is_changed(self):
        (self.app / ARCHIVE_NAME).unlink()
        before = (self.data / 'translator.db').read_bytes()
        destination = self.work / 'must not publish.zip'
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            self.run_tool(['backup', '--data-dir', str(self.data), '--output', str(destination)])
        self.assertEqual(error.exception.code, 1)
        self.assertFalse(destination.exists())
        self.assertEqual(before, (self.data / 'translator.db').read_bytes())


if __name__ == '__main__':
    unittest.main()
