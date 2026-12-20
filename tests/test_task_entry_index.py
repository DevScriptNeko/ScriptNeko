"""The dialogue-task index upgrades existing installations without rewriting tasks."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
from unittest import TestCase

from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate
from scriptneko.adapters.persistence.sqlite import connect


class TaskEntryMigrationTests(TestCase):
    def test_v41_index_rollback_preserves_task_and_retry_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "fixture.sqlite3"
            migrate(database, migrations=MIGRATIONS[:40])
            with connect(database) as conn:
                conn.execute("INSERT INTO projects(id,folder,storage_key,metadata) VALUES ('p','Fixture','fixture','{}')")
                conn.execute("INSERT INTO translator_tasks(project_id,title,context_snapshot) VALUES ('p','Retained',?)", (json.dumps(dict(version=1, project_id='p', folder='Fixture', document_id=None, entry_id=None, file_key=None, unit_id=None)),))
                before = dict(conn.execute("SELECT * FROM translator_tasks").fetchone())

            def fail(conn, projects_file):
                MIGRATIONS[40].apply(conn, projects_file)
                raise RuntimeError("Interrupted task index upgrade")

            with self.assertRaises(RuntimeError):
                migrate(database, migrations=(*MIGRATIONS[:40], replace(MIGRATIONS[40], apply=fail)))
            with connect(database) as conn:
                self.assertEqual(conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0], 40)
                self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='tasks_entry'").fetchone())
                self.assertEqual(dict(conn.execute("SELECT * FROM translator_tasks").fetchone()), before)
            # Qualify the interrupted V41 upgrade separately from later releases.
            self.assertEqual(migrate(database, migrations=MIGRATIONS[:41]), 1)
            self.assertEqual(migrate(database, migrations=MIGRATIONS[:41]), 0)
            with connect(database) as conn:
                self.assertEqual(conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0], 41)
                self.assertEqual([row['name'] for row in conn.execute("PRAGMA index_info(tasks_entry)")], ['project_id', 'entry_id', 'id'])
                self.assertEqual(dict(conn.execute("SELECT * FROM translator_tasks").fetchone()), before)
                self.assertEqual(list(conn.execute("PRAGMA foreign_key_check")), [])
                plan = conn.execute("EXPLAIN QUERY PLAN SELECT id FROM translator_tasks WHERE project_id=? AND entry_id=?", ('p', 1)).fetchall()
                self.assertTrue(any('tasks_entry' in row['detail'] for row in plan))
            self.assertEqual(migrate(database), len(MIGRATIONS) - 41)
            self.assertEqual(migrate(database), 0)
            with connect(database) as conn:
                self.assertEqual([tuple(row) for row in conn.execute(
                    "SELECT version,name FROM schema_migrations ORDER BY version")],
                    [(item.version, item.name) for item in MIGRATIONS])
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0], len(MIGRATIONS))
                self.assertEqual(conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0], MIGRATIONS[-1].version)
                current = dict(conn.execute("SELECT * FROM translator_tasks").fetchone())
                self.assertEqual({key: current[key] for key in before}, before)
                self.assertEqual([row['name'] for row in conn.execute("PRAGMA index_info(tasks_entry)")], ['project_id', 'entry_id', 'id'])
                self.assertEqual(list(conn.execute("PRAGMA foreign_key_check")), [])
