import json
import sqlite3
import unittest

from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate
from scriptneko.adapters.persistence.sqlite import connect
from test_ai_team_coordinator_migration import CoordinatorMigrationTests


class AutonomousMigrationTests(unittest.TestCase):
    def setUp(self):
        # Construct real historical V56 rows, then adopt only the V57 boundary.
        CoordinatorMigrationTests.setUp(self)
        migrate(self.database, migrations=MIGRATIONS[:57])

    def test_unfinished_history_is_inert_without_publishing_or_altering_paid_exchanges(self):
        with connect(self.database) as conn:
            attempts = [tuple(row) for row in conn.execute('SELECT * FROM ai_team_attempts ORDER BY id')]
            entries = [tuple(row) for row in conn.execute('SELECT * FROM translator_editor_entries ORDER BY id')]
            plans = [tuple(row) for row in conn.execute('SELECT id,snapshot,settings,calls_used,tokens_used FROM ai_team_runs ORDER BY id')]
            identities = [tuple(row)[:3] for row in conn.execute('SELECT * FROM ai_team_operations ORDER BY operation_id')]
        self.assertEqual(migrate(self.database), len(MIGRATIONS) - 57)
        with connect(self.database) as conn:
            self.assertEqual([tuple(row) for row in conn.execute('SELECT * FROM ai_team_attempts ORDER BY id')], attempts)
            self.assertEqual([tuple(row) for row in conn.execute('SELECT * FROM translator_editor_entries ORDER BY id')], entries)
            self.assertEqual([tuple(row) for row in conn.execute('SELECT id,snapshot,settings,calls_used,tokens_used FROM ai_team_runs ORDER BY id')], plans)
            self.assertEqual([tuple(row)[:3] for row in conn.execute('SELECT * FROM ai_team_operations ORDER BY operation_id')], identities)
            for row in conn.execute('SELECT * FROM ai_team_runs'):
                self.assertEqual(row['state'], 'imported')
                self.assertIsNone(row['lease_owner'])
                self.assertIsNone(row['lease_until'])
                self.assertIsNone(row['control_request'])
            for row in conn.execute('SELECT * FROM ai_team_proposals'):
                self.assertEqual(row['state'], 'superseded')
                self.assertIsNone(row['execution'])
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM package_attributions').fetchone()[0], 3)
            self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')), [])
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            for row in conn.execute('SELECT result FROM ai_team_operations'):
                self.assertNotEqual(json.loads(row['result'])['run']['state'], 'awaiting_review')
        self.assertEqual(migrate(self.database), 0)

    def test_current_schema_rejects_human_review_state_and_invalid_execution_json(self):
        migrate(self.database)
        with connect(self.database) as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE ai_team_runs SET state='awaiting_review'")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE ai_team_proposals SET execution='broken-json'")
            conn.rollback()
