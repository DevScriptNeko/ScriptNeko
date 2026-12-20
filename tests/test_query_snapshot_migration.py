"""Repair attachment snapshot invalidation without rewriting user data."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from scriptneko.adapters.persistence.migrations import MIGRATIONS, MigrationError, migrate
from scriptneko.adapters.persistence.project_identity_migration import identity_preflight
from scriptneko.adapters.persistence.sqlite import connect

V31_MIGRATIONS = MIGRATIONS[:31]


class QuerySnapshotMigrationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / 'synthetic.db'
        migrate(self.path, migrations=MIGRATIONS[:30])
        with connect(self.path) as conn:
            conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'admin','synthetic','admin')")
            conn.execute("INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,'Fixture','fixture',?)",
                         ('a' * 32, json.dumps({'folder': 'Fixture', 'templates': []})))
            conn.execute("INSERT INTO documents(id,project_id,file_key) VALUES (?,?,'a.json')", ('b' * 32, 'a' * 32))
            conn.execute("INSERT INTO translator_editor_entries(id,document_id,unit_id,source_text) VALUES (1,?,'one','Synthetic')", ('b' * 32,))
            conn.execute("INSERT INTO translator_editor_attachments(entry_id,document_id,filename,user_id) VALUES (1,?,'original.png',1)", ('b' * 32,))

    def dump(self):
        with connect(self.path) as conn:
            return list(conn.iterdump())

    @staticmethod
    def rows(conn):
        names = [row['name'] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return {name: [tuple(row) for row in conn.execute('SELECT * FROM "' + name + '"')]
                for name in names if name not in ('schema_migrations', 'dialogue_query_clock')}

    def test_preserves_all_rows_invalidates_old_pages_and_clocks_each_attachment_change(self):
        with connect(self.path) as conn:
            before = self.rows(conn)
            clock = dict(conn.execute('SELECT * FROM dialogue_query_clock').fetchone())
        self.assertEqual(migrate(self.path, migrations=V31_MIGRATIONS), 1)
        with connect(self.path) as conn:
            self.assertEqual(self.rows(conn), before)
            self.assertEqual(dict(conn.execute('SELECT * FROM dialogue_query_clock').fetchone()),
                             dict(clock, revision=clock['revision'] + 1))
            for sql in (
                "INSERT INTO translator_editor_attachments(entry_id,document_id,filename) VALUES (1,'" + 'b' * 32 + "','new.png')",
                "UPDATE translator_editor_attachments SET filename='changed.png' WHERE filename='new.png'",
                "DELETE FROM translator_editor_attachments WHERE filename='changed.png'",
            ):
                prior = conn.execute('SELECT revision FROM dialogue_query_clock').fetchone()[0]
                conn.execute(sql)
                self.assertEqual(conn.execute('SELECT revision FROM dialogue_query_clock').fetchone()[0], prior + 1)
            self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')), [])
            self.assertTrue(identity_preflight(conn)['ready'])
        before = self.dump()
        self.assertEqual(migrate(self.path, migrations=V31_MIGRATIONS), 0)
        self.assertEqual(self.dump(), before)

    def test_failure_after_repair_rolls_back_triggers_clock_and_ledger_then_retries(self):
        before = self.dump()
        def fail(conn, projects_file):
            MIGRATIONS[30].apply(conn, projects_file)
            raise RuntimeError('Synthetic failure before commit')
        with self.assertRaises(RuntimeError):
            migrate(self.path, migrations=(*MIGRATIONS[:30], replace(MIGRATIONS[30], apply=fail)))
        self.assertEqual(self.dump(), before)
        self.assertEqual(migrate(self.path, migrations=V31_MIGRATIONS), 1)

    def test_unknown_trigger_is_not_overwritten_or_partially_repaired(self):
        with connect(self.path) as conn:
            conn.execute('''CREATE TRIGGER query_clock_translator_editor_attachments_delete
                AFTER DELETE ON translator_editor_attachments BEGIN SELECT 1; END''')
        before = self.dump()
        with self.assertRaisesRegex(MigrationError, 'Unknown attachment query trigger'):
            migrate(self.path, migrations=V31_MIGRATIONS)
        self.assertEqual(self.dump(), before)

    def test_invalid_clock_blocks_upgrade_without_any_source_changes(self):
        with connect(self.path) as conn:
            conn.execute('UPDATE dialogue_query_clock SET revision=-1')
        before = self.dump()
        with self.assertRaisesRegex(MigrationError, 'Invalid dialogue query clock'):
            migrate(self.path, migrations=V31_MIGRATIONS)
        self.assertEqual(self.dump(), before)

    def test_readonly_preflight_detects_missing_clock_after_upgrade(self):
        migrate(self.path, migrations=V31_MIGRATIONS)
        with connect(self.path) as conn:
            self.assertEqual(identity_preflight(conn)['source_schema'], 31)
            conn.execute('DROP TRIGGER query_clock_translator_editor_attachments_update')
        before = self.dump()
        with connect(self.path) as conn:
            conn.execute('PRAGMA query_only=ON')
            report = identity_preflight(conn)
            self.assertFalse(report['ready'])
            self.assertIn('unsupported_query_snapshot_clock', {row['code'] for row in report['blockers']})
        self.assertEqual(self.dump(), before)
