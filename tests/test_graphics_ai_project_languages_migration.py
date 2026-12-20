"""Disposable V59 adoption: exact evidence survives, paid work cannot resume."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import test_project_packages as package_fixture
import test_graphic_ai_workflow_transfer as workflow_fixture
from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate
from scriptneko.adapters.persistence.module_access_schema import module_access
from scriptneko.domain.ai_team import digest
from scriptneko.services.graphic_ai_workflow import defaults


class GraphicsProjectLanguagesMigrationTests(unittest.TestCase):
    seed_graphic = workflow_fixture.GraphicAiWorkflowTransferTests.seed_graphic
    seed_workflow = workflow_fixture.GraphicAiWorkflowTransferTests.seed_workflow

    def setUp(self):
        with patch.object(package_fixture, 'migrate', lambda path: migrate(path, migrations=MIGRATIONS[:59])):
            workflow_fixture.GraphicAiWorkflowTransferTests.setUp(self)
        # The graphics transfer fixture changes the project identity with FK
        # enforcement suspended. Keep its empty context clock consistent too.
        self.conn.execute('UPDATE project_context_versions SET project_id=? WHERE project_id=?',
                          (self.project, 'source-project'))
        self.conn.commit()

    def historical(self, **options):
        old = defaults() | {'source_locale': 'en'}
        schema = list(self.conn.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name'))
        # The current graphics seeder reads later deletion/module policies.
        # Empty lookup tables preserve the historical defaults only while
        # building synthetic rows; remove them before exercising V59 -> V60.
        self.conn.execute('CREATE TABLE project_graphic_version_deletions(version_id TEXT)')
        module_access(self.conn, None)
        self.conn.commit()
        try:
            with patch('test_graphic_ai_workflow_transfer.defaults', lambda: deepcopy(old)):
                return self.seed_workflow(**options)
        finally:
            for table in ('project_graphic_version_deletions', 'module_access_operations',
                          'project_module_access', 'account_module_access'):
                self.conn.execute('DROP TABLE ' + table)
            self.conn.commit()
            self.assertEqual(list(self.conn.execute(
                'SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')), schema)
            self.assertEqual(self.conn.execute('SELECT max(version) FROM schema_migrations').fetchone()[0], 59)

    def rows(self, *tables):
        return {table: [tuple(row) for row in self.conn.execute('SELECT * FROM '+table+' ORDER BY 1')]
                for table in tables}

    def test_completed_history_records_actual_source_without_altering_content_or_exchanges(self):
        run, _ = self.historical()
        receipt = {'success': True, 'operation_id': 'completed-start',
                   'run': {'id': run['id'], 'state': 'completed', 'revision': 0, 'settings': run['settings']}}
        self.conn.execute('INSERT INTO ai_team_operations VALUES (?,?,?,?)',
                          ('user:1', 'completed-start', 'unchanged-fingerprint', json.dumps(receipt)))
        self.conn.commit()
        evidence = self.rows('ai_team_attempts', 'project_graphic_versions', 'project_graphic_blobs',
            'project_graphic_comments', 'translator_tasks', 'task_graphic_links', 'graphic_analysis_cache', 'graphic_image_edits')
        self.assertEqual(migrate(self.database, migrations=MIGRATIONS[:60]), 1)
        row = self.conn.execute('SELECT * FROM ai_team_runs WHERE id=?', (run['id'],)).fetchone()
        saved, snapshot = json.loads(row['settings']), json.loads(row['snapshot'])
        self.assertNotIn('source_locale', saved)
        self.assertEqual(snapshot['context']['source_locale'], 'en')
        self.assertEqual(snapshot['context']['target_locale'], 'pl')
        self.assertEqual(snapshot['provider_plan'], run['snapshot']['provider_plan'])
        self.assertEqual(snapshot['graphics'], run['snapshot']['graphics'])
        self.assertEqual(snapshot['settings_revision'], digest(saved))
        self.assertEqual(row['state'], 'completed')
        operation = self.conn.execute('SELECT * FROM ai_team_operations').fetchone()
        updated = json.loads(operation['result'])
        self.assertNotIn('source_locale', updated['run']['settings'])
        self.assertEqual(updated['run']['state'], 'completed')
        self.assertEqual(updated['operation_id'], 'completed-start')
        self.assertEqual(operation['fingerprint'], 'unchanged-fingerprint')
        metadata = json.loads(self.conn.execute('SELECT metadata FROM projects WHERE id=?', (self.project,)).fetchone()[0])
        self.assertEqual(metadata['source_locale'], 'ja')
        self.assertNotIn('source_locale', metadata['_graphics_ai'])
        self.assertEqual(self.rows(*evidence), evidence)
        self.assertEqual(migrate(self.database, migrations=MIGRATIONS[:60]), 0)
        self.assertEqual(list(self.conn.execute('PRAGMA foreign_key_check')), [])

    def test_active_work_is_inert_refunding_only_proven_undispatched_jobs(self):
        run, _ = self.historical(count=6, active=True, attempt_count=3)
        cases = [('queued', 0, 'cancelled'), ('running', 0, 'cancelled'),
                 ('running', 1, 'uncertain'), ('received', 1, 'cancelled'),
                 ('ready', 1, 'cancelled'), ('uncertain', 1, 'uncertain')]
        for job_id, (state, dispatched, _) in zip(self.job_ids, cases):
            self.conn.execute('UPDATE graphic_image_edits SET state=?,dispatch_started=?,lease_owner=?,lease_until=? WHERE id=?',
                              (state, dispatched, 'old-host', 9999, job_id))
            known = state in {'received', 'ready'}
            self.conn.execute('INSERT INTO ai_assistant_token_reservations VALUES (?,?,?,?,?,NULL,?,?,?,?,?)',
                (job_id, 1, self.project, 100, 17 if known else 100, 17 if known else None,
                 'settled' if known else 'reserved', '2026-10-14', '2026-10', 1000.))
        attempts = self.conn.execute('SELECT id FROM ai_team_attempts ORDER BY number').fetchall()
        self.conn.execute("UPDATE ai_team_attempts SET state='dispatching' WHERE id=?", (attempts[0]['id'],))
        self.conn.execute("UPDATE ai_team_attempts SET state='received' WHERE id=?", (attempts[1]['id'],))
        self.conn.execute("UPDATE ai_team_attempts SET state='dispatching',request=NULL,response=NULL,results=NULL,usage_tokens=NULL WHERE id=?", (attempts[2]['id'],))
        self.conn.execute('INSERT INTO ai_assistant_token_reservations VALUES (?,?,?,?,?,NULL,NULL,?,?,?,?)',
            (attempts[0]['id'], 1, self.project, 100, 100, 'reserved', '2026-10-14', '2026-10', 1000.))
        self.conn.execute('INSERT INTO ai_assistant_token_reservations VALUES (?,?,?,?,?,NULL,NULL,?,?,?,?)',
            (attempts[2]['id'], 1, self.project, 100, 100, 'reserved', '2026-10-14', '2026-10', 1000.))
        self.conn.execute("UPDATE ai_team_runs SET lease_owner='old-host',lease_until=9999,control_request='pause' WHERE id=?", (run['id'],))
        receipt = {'success': True, 'operation_id': 'old-operation', 'settings': run['settings'],
                   'run': {'id': run['id'], 'state': 'paused', 'revision': 0, 'settings': run['settings']}}
        self.conn.execute('INSERT INTO ai_team_operations VALUES (?,?,?,?)',
                          ('user:1', 'old-operation', 'unchanged-fingerprint', json.dumps(receipt)))
        self.conn.commit()
        exchanges = [tuple(row) for row in self.conn.execute('SELECT id,request,response,results,token_reservation FROM ai_team_attempts ORDER BY id')]
        output = [tuple(row) for row in self.conn.execute('SELECT id,request,input_image,raw_output,output_image,output_metadata,reserved_tokens,tokens_used FROM graphic_image_edits ORDER BY id')]
        migrate(self.database, migrations=MIGRATIONS[:60])
        row = self.conn.execute('SELECT * FROM ai_team_runs WHERE id=?', (run['id'],)).fetchone()
        self.assertEqual(row['state'], 'imported')
        self.assertEqual((row['lease_owner'], row['lease_until'], row['control_request']), (None, None, None))
        for job_id, (prior, dispatched, state) in zip(self.job_ids, cases):
            job = self.conn.execute('SELECT * FROM graphic_image_edits WHERE id=?', (job_id,)).fetchone()
            ledger = self.conn.execute('SELECT * FROM ai_assistant_token_reservations WHERE exchange_id=?', (job_id,)).fetchone()
            self.assertEqual((job['state'], job['cancel_requested'], job['lease_owner'], job['lease_until']), (state, 1, None, None))
            self.assertEqual((ledger['state'], ledger['charged_tokens']),
                ('settled', 0) if not dispatched else (('settled', 17) if prior in {'received', 'ready'} else ('unknown', 100)))
        self.assertEqual(self.conn.execute('SELECT state FROM ai_team_attempts WHERE id=?', (attempts[0]['id'],)).fetchone()[0], 'uncertain')
        self.assertEqual(self.conn.execute('SELECT state FROM ai_team_attempts WHERE id=?', (attempts[1]['id'],)).fetchone()[0], 'received')
        self.assertEqual(self.conn.execute('SELECT state FROM ai_assistant_token_reservations WHERE exchange_id=?', (attempts[0]['id'],)).fetchone()[0], 'unknown')
        unpaid = self.conn.execute('SELECT * FROM ai_team_attempts WHERE id=?', (attempts[2]['id'],)).fetchone()
        ledger = self.conn.execute('SELECT * FROM ai_assistant_token_reservations WHERE exchange_id=?', (attempts[2]['id'],)).fetchone()
        self.assertEqual((unpaid['state'], unpaid['usage_tokens'], unpaid['error_code']), ('failed', 0, 'imported'))
        self.assertEqual((ledger['state'], ledger['reported_tokens'], ledger['charged_tokens']), ('settled', 0, 0))
        self.assertEqual(self.conn.execute("SELECT count(*) FROM ai_team_graphic_workflow_items WHERE state='failed' AND error_code='imported'").fetchone()[0], 6)
        self.assertEqual([tuple(row) for row in self.conn.execute('SELECT id,request,response,results,token_reservation FROM ai_team_attempts ORDER BY id')], exchanges)
        self.assertEqual([tuple(row) for row in self.conn.execute('SELECT id,request,input_image,raw_output,output_image,output_metadata,reserved_tokens,tokens_used FROM graphic_image_edits ORDER BY id')], output)
        updated = json.loads(self.conn.execute('SELECT result FROM ai_team_operations').fetchone()[0])
        self.assertNotIn('source_locale', updated['settings'])
        self.assertNotIn('source_locale', updated['run']['settings'])
        self.assertEqual(updated['run']['state'], 'imported')
        self.assertEqual(updated['operation_id'], 'old-operation')
        self.assertEqual(self.conn.execute('SELECT fingerprint FROM ai_team_operations').fetchone()[0], 'unchanged-fingerprint')
        self.assertEqual(list(self.conn.execute('PRAGMA foreign_key_check')), [])
        self.assertEqual(self.conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')

    def test_bad_historical_language_rolls_back_metadata_history_and_migration_ledger(self):
        run, _ = self.historical(active=True)
        saved = deepcopy(run['settings']);saved['source_locale'] = '../invalid'
        self.conn.execute('UPDATE ai_team_runs SET settings=? WHERE id=?', (json.dumps(saved), run['id']))
        self.conn.commit()
        before = list(self.conn.iterdump())
        with self.assertRaises(ValueError):
            migrate(self.database, migrations=MIGRATIONS[:60])
        self.assertEqual(list(self.conn.iterdump()), before)
        self.assertEqual(self.conn.execute('SELECT max(version) FROM schema_migrations').fetchone()[0], 59)


if __name__ == '__main__':
    unittest.main()
