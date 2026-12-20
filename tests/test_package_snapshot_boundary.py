"""A frozen project snapshot blocks writers, without blocking remote preparation."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest

from scriptneko.adapters.persistence.sqlite import connect, mutation_boundary


class SnapshotBoundaryTests(unittest.TestCase):
    def test_connection_cursor_and_script_writers_wait_for_the_snapshot(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'database.sqlite'
            with connect(path) as conn:
                conn.execute('CREATE TABLE content(value TEXT)')
                conn.commit()
            for mode in ('connection', 'cursor', 'script'):
                with self.subTest(mode=mode), ThreadPoolExecutor(1) as executor:
                    started, finished = Event(), Event()

                    def write():
                        with connect(path) as conn:
                            started.set()
                            if mode == 'script':
                                conn.executescript("INSERT INTO content VALUES ('script');")
                            else:
                                target = conn.cursor() if mode == 'cursor' else conn
                                target.execute('INSERT INTO content VALUES (?)', (mode,))
                                conn.commit()
                        finished.set()

                    with mutation_boundary(path):
                        future = executor.submit(write)
                        self.assertTrue(started.wait(2))
                        self.assertFalse(finished.wait(.1))
                        with connect(path) as conn:
                            self.assertEqual(conn.execute('SELECT COUNT(*) FROM content WHERE value=?', (mode,)).fetchone()[0], 0)
                    future.result(2)
                    self.assertTrue(finished.is_set())

    def test_rollback_and_native_context_commit_release_writer_and_other_installations_are_independent(self):
        with TemporaryDirectory() as directory, ThreadPoolExecutor(1) as executor:
            first, second = [Path(directory) / name for name in ('one.sqlite', 'two.sqlite')]
            for path in (first, second):
                with connect(path) as conn:
                    conn.execute('CREATE TABLE content(value TEXT)')
            with mutation_boundary(first):
                def other():
                    with connect(second) as conn:
                        conn.execute("INSERT INTO content VALUES ('other')")
                executor.submit(other).result(2)
            with connect(first) as conn:
                conn.execute("INSERT INTO content VALUES ('rolled back')")
                conn.rollback()
            def committed():
                with connect(first) as conn:
                    conn.execute("INSERT INTO content VALUES ('committed')")
            executor.submit(committed).result(2)
            with connect(first) as conn:
                self.assertEqual([row[0] for row in conn.execute('SELECT value FROM content')], ['committed'])


if __name__ == '__main__':
    unittest.main()
