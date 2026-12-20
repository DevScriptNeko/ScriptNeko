from pathlib import Path
import tempfile
import unittest

from scriptneko.adapters.persistence.sqlite import UnitOfWork, connect


class SavepointEffectsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.database = Path(temporary.name) / 'savepoints.sqlite'
        with connect(self.database) as conn:
            conn.execute('CREATE TABLE records(id INTEGER PRIMARY KEY)')
            conn.commit()

    def test_rolled_back_item_discards_its_effects_but_not_other_committed_items(self):
        published = []
        with UnitOfWork(self.database, write=True) as work:
            work.after_commit(lambda: published.append('aggregate'))
            with self.assertRaisesRegex(RuntimeError, 'item failed'):
                with work.savepoint('failed_item'):
                    work.connection.execute('INSERT INTO records VALUES (1)')
                    work.after_commit(lambda: published.append('phantom'))
                    raise RuntimeError('item failed')
            with work.savepoint('saved_item'):
                work.connection.execute('INSERT INTO records VALUES (2)')
                work.after_commit(lambda: published.append('saved'))
            self.assertEqual(published, [])
            work.commit()
        self.assertEqual(published, ['aggregate', 'saved'])
        with connect(self.database) as conn:
            self.assertEqual([row[0] for row in conn.execute('SELECT id FROM records')], [2])

    def test_nested_failure_discards_inner_effects_and_outer_rollback_discards_both(self):
        published = []
        with UnitOfWork(self.database, write=True) as work:
            with self.assertRaises(RuntimeError):
                with work.savepoint('outer_item'):
                    work.connection.execute('INSERT INTO records VALUES (1)')
                    work.after_commit(lambda: published.append('outer'))
                    with work.savepoint('inner_item'):
                        work.connection.execute('INSERT INTO records VALUES (2)')
                        work.after_commit(lambda: published.append('inner'))
                    raise RuntimeError('outer failed')
            work.commit()
        self.assertEqual(published, [])
        with connect(self.database) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM records').fetchone()[0], 0)

    def test_unsafe_names_readers_and_premature_commit_are_rejected(self):
        with UnitOfWork(self.database) as work:
            with self.assertRaises(ValueError), work.savepoint('reader'):
                pass
        with UnitOfWork(self.database, write=True) as work:
            for name in ('x; DROP TABLE records', 'x y', '', None):
                with self.assertRaises(ValueError), work.savepoint(name):
                    pass
            with work.savepoint('valid_item'):
                with self.assertRaises(ValueError):
                    work.commit()
            work.commit()
