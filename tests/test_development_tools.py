"""Source recovery and fixture DB backup; never imports the application."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from source_snapshot import create, restore, source_files


class DevelopmentToolsTests(unittest.TestCase):
    def test_packaged_root_modules_exist_in_the_source_checkpoint(self):
        root = Path(__file__).resolve().parents[1]
        project = tomllib.loads((root / 'pyproject.toml').read_text(encoding='utf-8'))
        included = set(source_files(root))
        for module in project['tool']['setuptools']['py-modules']:
            with self.subTest(module=module):
                path = root / (module + '.py')
                self.assertTrue(path.is_file(), 'Package references a missing module')
                self.assertIn(path, included, 'Source checkpoint cannot reproduce the package')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'source'
        self.source.mkdir()
        (self.source / 'app.py').write_text('# synthetic source\n', encoding='utf-8')
        (self.source / 'source-manifest.json').write_text(json.dumps({
            'files': ['app.py'], 'trees': {'plugins': ['.py', '.json']}}))

    def test_checkpoint_restores_source_and_excludes_runtime_data(self):
        plugin = self.source / 'plugins' / 'example'
        plugin.mkdir(parents=True)
        (plugin / 'plugin.py').write_text('# synthetic plugin', encoding='utf-8')
        (plugin / 'config.json').write_text('{"secret": "fixture-only"}')
        (self.source / 'translator.db').write_bytes(b'private fixture')
        (self.source / 'projects').mkdir()
        (self.source / 'projects' / 'text.py').write_text('# private fixture')
        archive = self.root / 'snapshot.zip'
        self.assertEqual(create(archive, self.source), 2)
        target = self.root / 'restored'
        self.assertEqual(restore(archive, target), 2)
        self.assertEqual((target / 'app.py').read_bytes(), (self.source / 'app.py').read_bytes())
        self.assertFalse((target / 'translator.db').exists())
        self.assertFalse((target / 'plugins/example/config.json').exists())
        with self.assertRaises(ValueError):
            restore(archive, target)

    def test_restore_checks_entire_archive_before_writing(self):
        archive = self.root / 'bad.zip'
        with zipfile.ZipFile(archive, 'w') as output:
            output.writestr('app.py', 'changed')
            output.writestr('SNAPSHOT_HASHES.json', json.dumps({'app.py': hashlib.sha256(b'original').hexdigest()}))
        target = self.root / 'restored'
        with self.assertRaises(ValueError):
            restore(archive, target)
        self.assertFalse(target.exists())

    def test_manifest_cannot_explicitly_include_private_config(self):
        (self.source / 'config.json').write_text('{}')
        (self.source / 'source-manifest.json').write_text(json.dumps({'files': ['config.json'], 'trees': {}}))
        with self.assertRaises(ValueError):
            source_files(self.source)

    def test_inventory_resolves_each_file_and_rechecks_the_root(self):
        plugin = self.source / 'plugins' / 'example'
        plugin.mkdir(parents=True)
        paths = {self.source / 'app.py', plugin / 'plugin.py', plugin / 'plugin.json'}
        for path in paths:
            path.touch()
        original = Path.resolve
        resolved = []

        def resolve(path):
            resolved.append(path)
            return original(path)

        with patch.object(Path, 'resolve', resolve):
            self.assertEqual(set(source_files(self.source)), paths)
        self.assertCountEqual(resolved, [self.source, *paths, self.source])

        def changed(path):
            if path == self.source and self.source in resolved:
                return self.root / 'moved'
            return resolve(path)

        resolved.clear()
        with patch.object(Path, 'resolve', changed), self.assertRaisesRegex(ValueError, 'root changed'):
            source_files(self.source)

        def outside(path):
            return self.root / 'outside.json' if path == plugin / 'plugin.json' else original(path)

        with patch.object(Path, 'resolve', outside), self.assertRaisesRegex(ValueError, 'escapes root'):
            source_files(self.source)

    def test_nested_research_and_runtime_files_never_enter_source_checkpoint(self):
        plugin = self.source / 'plugins' / 'example'
        plugin.mkdir(parents=True)
        normal = plugin / 'plugin.py'
        normal.write_text('# synthetic plugin', encoding='utf-8')
        private = []
        for name in ('.artifacts', '.runtime', '.tooling', '.venv'):
            directory = plugin / name
            directory.mkdir()
            path = directory / 'private.json'
            path.write_text('{"fixture": "private research data"}', encoding='utf-8')
            private.append(path)
        self.assertEqual(set(source_files(self.source)), {self.source / 'app.py', normal})
        for path in private:
            with self.subTest(path=path):
                (self.source / 'source-manifest.json').write_text(json.dumps({
                    'files': [path.relative_to(self.source).as_posix()], 'trees': {}}))
                with self.assertRaises(ValueError):
                    source_files(self.source)

    def test_sqlite_fixture_backup_restores_committed_wal_data(self):
        original, backup = self.root / 'fixture.db', self.root / 'backup.db'
        with closing(sqlite3.connect(original)) as connection:
            connection.execute('PRAGMA journal_mode=WAL')
            connection.execute('CREATE TABLE entries (id INTEGER PRIMARY KEY, target TEXT)')
            connection.execute('INSERT INTO entries VALUES (?, ?)', (1, 'Synthetic translation'))
            connection.commit()
            with closing(sqlite3.connect(backup)) as copy:
                connection.backup(copy)
        with closing(sqlite3.connect(backup)) as restored:
            self.assertEqual(restored.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(restored.execute('SELECT target FROM entries').fetchone()[0], 'Synthetic translation')


if __name__ == '__main__':
    unittest.main()
