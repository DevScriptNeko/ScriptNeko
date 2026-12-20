"""Offline V29→V30 identity, preservation, refusal and crash recovery."""
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from scriptneko.adapters.persistence.job_identity_schema import job_identity_preflight
from scriptneko.adapters.persistence.migrations import MIGRATIONS, MigrationError, migrate
from scriptneko.adapters.persistence.project_identity_migration import identity_preflight
from scriptneko.adapters.persistence.sqlite import connect

V30_MIGRATIONS = MIGRATIONS[:30]


class JobIdentityMigrationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / 'synthetic.db'
        migrate(self.path, migrations=MIGRATIONS[:29])
        with connect(self.path) as conn:
            conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'admin','synthetic','admin')")
            conn.executemany('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',
                             [('p-a','A','a','{"folder":"A","templates":[]}'),
                              ('p-b','B','b','{"folder":"B","templates":[]}')])
            conn.executemany('INSERT INTO documents(id,project_id,file_key) VALUES (?,?,?)',
                             [('d-a','p-a','a.json'),('d-b','p-b','a.json')])
            conn.execute("INSERT INTO translator_editor_entries(id,document_id,unit_id,source_text,revision) VALUES (7,'d-a','one','private-source',8)")
            conn.executemany('''INSERT INTO translation_jobs
                (rowid,id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,state,created_at,updated_at,control_revision,error_message)
                VALUES (?,?,?,?,?,1,'fixture','hash','{"private":"settings","max_retries":2}',?,11,12,14,'private-error')''',
                [(3,'old','A','a.json','p-a','cancelled'),(8,'active','A','a.json','p-a','uncertain'),
                 (20,'gone','A','missing.json','p-a','completed')])
            snapshot = json.dumps({'entries':[dict(id=7,project_id='p-a',document_id='d-a',unit_id='one',revision=8)],
                                   'request':dict(project_id='p-a',file_key='a.json'), 'units':[['one','N','private-source','']]})
            conn.execute("INSERT INTO translation_batches(id,job_id,position,snapshot,state,result,operation_id,unit_count) VALUES ('batch','active',0,?,'received','{\"one\":\"private-result\"}','edit-op',1)", (snapshot,))
            conn.execute("INSERT INTO translation_attempts(id,batch_id,number,state,started_at,finished_at,error_code) VALUES ('attempt','batch',1,'received',13,15,'uncertain')")
            summary = dict(id='active',folder='A',file_key='a.json',state='paused',revision=9)
            conn.execute("INSERT INTO job_control_operations(operation_id,actor_id,job_id,request_hash,result,created_at) VALUES ('control',1,'active','opaque-control',?,'1990-01-01')",
                         (json.dumps(dict(job_id='active',job=summary,operation_id='control',replayed=False)),))
            conn.execute("INSERT INTO job_submission_operations(operation_id,actor_id,project_id,request_hash,result,created_at) VALUES ('submit',1,'p-a','opaque-submission',?,'1991-01-01')",
                         (json.dumps(dict(project_id='p-a',job=summary,operation_id='submit',replayed=False)),))
            conn.execute("INSERT INTO queue_start_operations(operation_id,actor_id,state) VALUES ('manifest',1,'pending')")
            scope = dict(project_id='p-a',folder='A',file_key='a.json',job_id='active',revision=14,
                         action='resume',metadata_revision='a'*64,source_hash='b'*64,error=None)
            conn.execute("INSERT INTO queue_start_items(operation_id,position,scope) VALUES ('manifest',0,?)", (json.dumps(scope),))

    def snapshot(self):
        with connect(self.path) as conn:
            return {r['name']: [dict(row) for row in conn.execute('SELECT * FROM "' + r['name'] + '"')]
                    for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}

    def test_nonempty_preserves_ids_order_private_payloads_and_opaque_receipts(self):
        before = self.snapshot()
        with connect(self.path) as conn:
            report = job_identity_preflight(conn)
            self.assertTrue(report['ready'], report['blockers'])
            self.assertNotIn('private-', json.dumps(report))
        self.assertEqual(migrate(self.path, migrations=V30_MIGRATIONS), 1)
        after = self.snapshot()
        for table, rows in before.items():
            if table not in ('translation_jobs','job_control_operations','job_submission_operations','queue_start_items','schema_migrations'):
                self.assertEqual(after[table], rows, table)
        for old, new in zip(before['translation_jobs'], after['translation_jobs'], strict=True):
            self.assertEqual({key:new[key] for key in old}, old)
        with connect(self.path) as conn:
            self.assertEqual([tuple(r) for r in conn.execute('SELECT rowid,id,document_id FROM translation_jobs ORDER BY rowid')],
                             [(3,'old',None),(8,'active','d-a'),(20,'gone',None)])
            for table in ('job_control_operations','job_submission_operations'):
                original, current = before[table][0], after[table][0]
                self.assertEqual(current['request_hash'], original['request_hash'])
                old_result, result = json.loads(original['result']), json.loads(current['result'])
                self.assertEqual(result['job'], old_result['job'] | {'project_id':'p-a','document_id':'d-a'})
                self.assertEqual(result | {'job':old_result['job']}, old_result)
            old_scope = json.loads(before['queue_start_items'][0]['scope'])
            self.assertEqual(json.loads(after['queue_start_items'][0]['scope']), old_scope | {'document_id':'d-a'})
            self.assertTrue(job_identity_preflight(conn, canonical=True)['ready'])
            report = identity_preflight(conn)
            self.assertTrue(report['ready'], report['blockers'])
        self.assertEqual(migrate(self.path, migrations=V30_MIGRATIONS), 0)

    def test_missing_active_target_blocks_without_adopting_a_document(self):
        with connect(self.path) as conn:
            conn.execute("UPDATE translation_jobs SET file_key='missing-active.json' WHERE id='old'")
            conn.execute("UPDATE translation_jobs SET state='queued' WHERE id='old'")
        before = self.snapshot()
        with self.assertRaises(MigrationError) as caught:
            migrate(self.path, migrations=V30_MIGRATIONS)
        self.assertIn('missing_active_job_document', {r['code'] for r in caught.exception.report['blockers']})
        self.assertEqual(self.snapshot(), before)

    def test_snapshot_cross_project_mismatch_blocks_and_redacts(self):
        with connect(self.path) as conn:
            conn.execute("UPDATE translation_batches SET snapshot=? WHERE id='batch'",
                         (json.dumps({'entries':[dict(id=7,project_id='p-a',document_id='d-b')]}),))
        before = self.snapshot()
        with self.assertRaises(MigrationError) as caught:
            migrate(self.path, migrations=V30_MIGRATIONS)
        self.assertNotIn('private-', json.dumps(caught.exception.report))
        self.assertEqual(self.snapshot(), before)

    def test_unknown_dependency_is_not_silently_removed(self):
        with connect(self.path) as conn:
            conn.execute('CREATE VIEW plugin_job_view AS SELECT id FROM translation_jobs')
        before = self.snapshot()
        with self.assertRaises(MigrationError) as caught:
            migrate(self.path, migrations=V30_MIGRATIONS)
        self.assertIn('unsupported_job_dependents', {r['code'] for r in caught.exception.report['blockers']})
        self.assertEqual(self.snapshot(), before)

    def test_completed_deleted_target_does_not_attach_to_reused_key(self):
        with connect(self.path) as conn:
            conn.execute("UPDATE translation_jobs SET state='completed' WHERE id='active'")
            conn.execute("DELETE FROM translator_editor_entries WHERE document_id='d-a'")
            conn.execute("DELETE FROM documents WHERE id='d-a'")
            conn.execute("INSERT INTO documents(id,project_id,file_key) VALUES ('replacement','p-a','a.json')")
        migrate(self.path, migrations=V30_MIGRATIONS)
        with connect(self.path) as conn:
            row = conn.execute("SELECT document_id,source_context FROM translation_jobs WHERE id='active'").fetchone()
            self.assertIsNone(row['document_id'])
            self.assertEqual(json.loads(row['source_context'])['document_id'], 'd-a')

    def test_active_uniqueness_and_immutable_binding_survive_folder_reuse(self):
        migrate(self.path, migrations=V30_MIGRATIONS)
        with connect(self.path) as conn:
            conn.execute("UPDATE projects SET folder='Moved',storage_key='moved' WHERE id='p-a'")
            conn.execute("UPDATE projects SET folder='A',storage_key='a' WHERE id='p-b'")
            conn.execute("INSERT INTO translation_jobs(id,folder,file_key,project_id,document_id,source_context,actor_id,provider,source_hash,snapshot,state,created_at,updated_at) VALUES ('other','A','a.json','p-b','d-b','{\"version\":1,\"document_id\":\"d-b\"}',1,'fixture','hash','{}','queued',1,1)")
            for sql in ("UPDATE translation_jobs SET project_id='p-b' WHERE id='active'",
                        "UPDATE translation_jobs SET document_id='d-b' WHERE id='active'",
                        "UPDATE translation_jobs SET folder='Moved' WHERE id='active'",
                        "DELETE FROM documents WHERE id='d-a'"):
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(sql)
            conn.execute("UPDATE translation_jobs SET state='cancelled' WHERE id='active'")
            conn.execute("DELETE FROM translator_editor_entries WHERE document_id='d-a'")
            conn.execute("DELETE FROM documents WHERE id='d-a'")
            self.assertIsNone(conn.execute("SELECT document_id FROM translation_jobs WHERE id='active'").fetchone()[0])

    def test_compacted_terminal_history_without_target_proof_stays_detached(self):
        with connect(self.path) as conn:
            conn.execute("UPDATE translation_jobs SET state='completed' WHERE id='active'")
            conn.execute("DELETE FROM translation_attempts WHERE batch_id='batch'")
            conn.execute("DELETE FROM translation_batches WHERE job_id='active'")
            conn.execute("DELETE FROM translator_editor_entries WHERE document_id='d-a'")
            conn.execute("DELETE FROM documents WHERE id='d-a'")
            conn.execute("INSERT INTO documents(id,project_id,file_key) VALUES ('replacement','p-a','a.json')")
        migrate(self.path, migrations=V30_MIGRATIONS)
        with connect(self.path) as conn:
            for row in conn.execute("SELECT document_id,source_context FROM translation_jobs WHERE file_key='a.json'"):
                self.assertIsNone(row['document_id'])
                self.assertEqual(json.loads(row['source_context'])['document_id'], None)

    def test_duplicate_private_context_keys_are_rejected_by_preflight(self):
        migrate(self.path, migrations=V30_MIGRATIONS)
        with connect(self.path) as conn:
            conn.execute('DROP TRIGGER translation_job_identity_update')
            conn.execute("UPDATE translation_jobs SET source_context=? WHERE id='active'",
                         ('{"version":1,"document_id":"wrong","document_id":"d-a"}',))
            from scriptneko.adapters.persistence.job_identity_schema import TRIGGER_SQL
            conn.execute(TRIGGER_SQL['translation_job_identity_update'])
            report = job_identity_preflight(conn, canonical=True)
            self.assertFalse(report['ready'])
            self.assertIn('invalid_job_target_snapshot', {r['code'] for r in report['blockers']})

    def test_exception_and_process_death_roll_back_before_retry(self):
        before = self.snapshot()
        original = MIGRATIONS[-1]
        def fail(conn, source):
            original.apply(conn, source)
            raise RuntimeError('synthetic stop')
        with self.assertRaises(RuntimeError):
            migrate(self.path, migrations=(*MIGRATIONS[:-1], replace(original, apply=fail)))
        self.assertEqual(self.snapshot(), before)
        code = '''import os,sys
from dataclasses import replace
from scriptneko.adapters.persistence.migrations import MIGRATIONS,migrate
original=MIGRATIONS[-1]
def kill(conn,source):
    original.apply(conn,source)
    os._exit(71)
migrate(sys.argv[1],migrations=(*MIGRATIONS[:-1],replace(original,apply=kill)))
'''
        child = subprocess.run([sys.executable,'-c',code,str(self.path)], capture_output=True, text=True)
        self.assertEqual(child.returncode, 71, child.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(migrate(self.path, migrations=V30_MIGRATIONS), 1)


if __name__ == '__main__':
    unittest.main()
