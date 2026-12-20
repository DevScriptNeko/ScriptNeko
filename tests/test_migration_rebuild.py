"""SQLite parent replacement preserves children and rolls back invalid rebuilds."""
from pathlib import Path
import sqlite3
import tempfile
import unittest

from scriptneko.adapters.persistence.migrations import MIGRATIONS, Migration, MigrationError, migrate
from scriptneko.adapters.persistence.sqlite import connect


class MigrationRebuildTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'synthetic.db'
        migrate(self.path)
        with connect(self.path) as conn:
            conn.execute('CREATE TABLE synthetic_parent(id INTEGER PRIMARY KEY, value TEXT)')
            conn.execute('''CREATE TABLE synthetic_history(id INTEGER PRIMARY KEY,
                         parent_id INTEGER NOT NULL REFERENCES synthetic_parent(id) ON DELETE CASCADE,
                         value TEXT)''')
            conn.execute("INSERT INTO synthetic_parent VALUES (7,'parent')")
            conn.execute("INSERT INTO synthetic_history VALUES (99,7,'historical evidence')")

    @staticmethod
    def rebuild(conn, _, *, broken=False, fail=False):
        conn.execute('CREATE TABLE synthetic_parent_new(id INTEGER PRIMARY KEY, value TEXT NOT NULL UNIQUE)')
        if not broken:
            conn.execute('INSERT INTO synthetic_parent_new SELECT * FROM synthetic_parent')
        conn.execute('DROP TABLE synthetic_parent')
        if fail:
            raise RuntimeError('Synthetic crash after parent drop')
        conn.execute('ALTER TABLE synthetic_parent_new RENAME TO synthetic_parent')

    def registry(self, apply=None):
        return (*MIGRATIONS, Migration(len(MIGRATIONS) + 1, 'synthetic-parent-rebuild',
                                      apply or self.rebuild, rebuild_foreign_keys=True))

    def snapshot(self):
        with connect(self.path) as conn:
            return list(conn.iterdump())

    def test_parent_replacement_preserves_child_history_and_runtime_enforcement(self):
        registry = self.registry()
        self.assertEqual(migrate(self.path, migrations=registry), 1)
        with connect(self.path) as conn:
            self.assertEqual(tuple(conn.execute('SELECT * FROM synthetic_history').fetchone()), (99, 7, 'historical evidence'))
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.assertEqual(conn.execute('PRAGMA foreign_keys').fetchone()[0], 1)
            with self.assertRaisesRegex(sqlite3.IntegrityError, 'FOREIGN KEY'):
                conn.execute("INSERT INTO synthetic_history VALUES (100,8,'invalid')")
        before = self.snapshot()
        self.assertEqual(migrate(self.path, migrations=registry), 0)
        self.assertEqual(self.snapshot(), before)

    def test_missing_parent_rolls_back_schema_data_and_ledger(self):
        before = self.snapshot()
        registry = self.registry(lambda conn, value: self.rebuild(conn, value, broken=True))
        with self.assertRaisesRegex(MigrationError, 'foreign key check failed'):
            migrate(self.path, migrations=registry)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(migrate(self.path, migrations=self.registry()), 1)

    def test_failure_after_drop_preserves_old_parent_and_child_on_restart(self):
        before = self.snapshot()
        registry = self.registry(lambda conn, value: self.rebuild(conn, value, fail=True))
        with self.assertRaisesRegex(RuntimeError, 'Synthetic crash'):
            migrate(self.path, migrations=registry)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(migrate(self.path, migrations=self.registry()), 1)


if __name__ == '__main__':
    unittest.main()
