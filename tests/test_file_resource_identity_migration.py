"""V28 preservation and enforcement on isolated synthetic V27 databases."""
from pathlib import Path
from dataclasses import replace
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scriptneko.adapters.persistence.file_resource_identity_schema import (
    ASSIGNMENTS, GENERATIONS, GROUPS, MEMBERS, MEMORY, STATUS,
    TRIGGER_SQL, file_resource_identity, file_resource_identity_preflight,
)
from scriptneko.adapters.persistence.migrations import MIGRATIONS, MigrationError, migrate
from scriptneko.adapters.persistence.project_identity_migration import identity_preflight
from scriptneko.adapters.persistence.sqlite import connect


class FileResourceIdentityMigrationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / 'synthetic.db'
        self.assertEqual(migrate(self.path, migrations=MIGRATIONS[:27]), 27)
        with connect(self.path) as conn:
            conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'synthetic-admin','fixture','admin'),(2,'synthetic-member','fixture','translator')")
            conn.executemany('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',
                             [('active-id', 'ExactFolder', 'exactfolder', json.dumps({'folder': 'ExactFolder', 'secret': 'synthetic-secret'})),
                              ('other-id', 'OtherFolder', 'otherfolder', json.dumps({'folder': 'OtherFolder'})),
                              ('retired-id', 'RetiredFolder', 'retiredfolder', None)])
            conn.executemany('INSERT INTO documents(id,project_id,file_key) VALUES (?,?,?)',
                             [('active-doc', 'active-id', 'nested/file.json'),
                              ('missing-source-doc', 'active-id', 'missing.json'),
                              ('no-entries-doc', 'active-id', 'empty.json'),
                              ('other-doc', 'other-id', 'other.json'),
                              ('retired-doc', 'retired-id', 'old.json')])
            conn.execute("INSERT INTO translator_editor_entries(id,document_id,unit_id,source_text,target_text,revision) VALUES (7,'active-doc','unit','synthetic-source','synthetic-target',8)")
            conn.execute("INSERT INTO translator_editor_history(id,entry_id,old_text,new_text,revision,changes) VALUES (22,7,'old','synthetic-target',8,'{}')")
            conn.execute("INSERT INTO document_workflow_revisions(document_id,revision) VALUES ('active-doc',17),('no-entries-doc',6)")
            conn.execute("INSERT INTO translator_editor_file_status(project_folder,file_key,status,updated_by,updated_at,pipeline_status) VALUES ('ExactFolder','nested/file.json','complete',1,'2001-01-01','translated'),('ExactFolder','empty.json',NULL,NULL,NULL,NULL),('RetiredFolder','old.json','incomplete',2,'2002-02-02','pending')")
            conn.execute("INSERT INTO translator_file_assignments(project_folder,file_key,user_id,assigned_by,assigned_at) VALUES ('ExactFolder','missing.json',2,999,'1999-01-01'),('RetiredFolder','old.json',1,NULL,NULL)")
            conn.executemany('INSERT INTO translator_editor_file_groups(id,project_folder,group_name,file_keys,sort_order,created_at,revision) VALUES (?,?,?,?,?,?,?)',
                             [(7, 'ExactFolder', 'ordered duplicates', '["nested/file.json", "missing.json", "nested/file.json", "empty.json"]', 9, '1998-01-01', 18),
                              (8, 'ExactFolder', 'empty group', '[]', None, None, 3),
                              (9, 'RetiredFolder', 'retired group', '["old.json"]', 2, '1997-01-01', 4),
                              (900, 'ExactFolder', 'deleted group', '[]', 0, None, 0)])
            conn.execute('DELETE FROM translator_editor_file_groups WHERE id=900')
            conn.executemany('INSERT INTO translator_translation_memory(id,project_folder,source_text,target_text,usage_count,last_used_at,created_by,source_locale,target_locale) VALUES (?,?,?,?,?,?,?,?,?)',
                             [(31, 'ExactFolder', 'synthetic source', 'synthetic translation', 41, '1991-01-01', 2, 'ja', 'pl'),
                              (32, 'ExactFolder', 'synthetic source', 'different locale translation', None, None, None, 'en', 'de'),
                              (33, 'RetiredFolder', 'retired source', 'retired translation', 7, '1992-01-01', 1, 'en', 'pl'),
                              (990, 'ExactFolder', 'deleted source', 'deleted target', 1, None, None, 'en', 'pl')])
            conn.execute('DELETE FROM translator_translation_memory WHERE id=990')
            conn.execute("UPDATE tm_generations SET revision=77 WHERE project_folder='ExactFolder'")
            conn.execute("UPDATE tm_generations SET revision=12 WHERE project_folder='RetiredFolder'")
            # Different formatting and deleted group targets are historical evidence.
            conn.execute('INSERT INTO file_group_operations(actor_key,operation_id,fingerprint,result,created_at) VALUES (?,?,?,?,?)',
                         ('user:1', 'deleted-group-operation', 'unchanged fingerprint', '{ "success": true, "group": {"id": 900, "project_id": "active-id", "file_keys": ["deleted.json"], "revision": 1} }', '1989-01-01'))
            conn.execute('INSERT INTO file_workflow_operations(actor_key,operation_id,fingerprint,result,created_at) VALUES (?,?,?,?,?)',
                         ('user:1', 'workflow-operation', 'unchanged workflow fingerprint', '{ "success":true,"document_id":"active-doc", "revision":4,"status":"incomplete" }', '1988-01-01'))
            conn.execute("INSERT INTO queue_pause_operations(operation_id,actor_id,revision,result) VALUES ('pause',1,'unchanged revision','{}')")
            entry = dict(conn.execute('SELECT * FROM translator_editor_entries WHERE id=7').fetchone())
            entry.update(project_id='active-id', file_key='nested/file.json', target_text='historical target', revision=3)
            conn.execute('INSERT INTO edit_operations(actor_key,operation_id,fingerprint,result) VALUES (?,?,?,?)',
                         ('user:1', 'edit-operation', 'edit fingerprint', json.dumps({'entries': [entry]})))
            event = {'event_id': 'pending-event', 'project_id': 'active-id', 'document_id': 'active-doc',
                     'entry_id': 7, 'entry': dict(entry, folder='ExactFolder')}
            conn.execute('INSERT INTO edit_outbox(id,project_id,payload,attempts) VALUES (?,?,?,?)',
                         ('pending-event', 'active-id', json.dumps(event), 4))
            conn.execute("INSERT INTO event_deliveries(event_id,receiver,delivered_at,attempts,next_run,error_code) VALUES ('pending-event','export',NULL,4,900,'synthetic-error'),('pending-event','plugin',100,2,0,NULL)")
            conn.execute("""INSERT INTO translation_jobs(id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,
                state,lease_owner,lease_until,next_run,error_code,created_at,updated_at,control_revision)
                VALUES ('uncertain-job','ExactFolder','nested/file.json','active-id',1,'synthetic-provider',?,
                '{"project_id":"active-id","file_key":"nested/file.json"}',
                'uncertain','historical lease',111,222,'uncertain',10,20,3)""", ('a' * 64,))
            conn.execute("""INSERT INTO translation_batches(id,job_id,position,snapshot,state,result,operation_id,unit_count)
                VALUES ('batch','uncertain-job',0,'{"request":{"project_id":"active-id","file_key":"nested/file.json"}}',
                'dispatching',NULL,'batch-operation',1)""")
            conn.execute("INSERT INTO translation_attempts(id,batch_id,number,state,started_at,finished_at,error_code) VALUES ('attempt','batch',1,'uncertain',30,NULL,'uncertain')")
            conn.execute("INSERT INTO queue_start_operations(operation_id,actor_id,state) VALUES ('start',1,'pending')")
            conn.execute('INSERT INTO queue_start_items(operation_id,position,scope,state,error_code,job_id) VALUES (?,?,?, ?,?,?)',
                         ('start', 0, json.dumps({'project_id': 'active-id', 'folder': 'ExactFolder', 'file_key': 'nested/file.json',
                          'metadata_revision': 'b' * 64, 'source_hash': 'a' * 64, 'job_id': 'uncertain-job',
                          'revision': 3, 'action': 'resume', 'error': None}), 'pending', None, None))

    @staticmethod
    def rows(conn, table):
        return [dict(row) for row in conn.execute('SELECT * FROM ' + table)]

    def snapshot(self):
        with connect(self.path) as conn:
            return list(conn.iterdump())

    def clone(self, name):
        path = self.path.with_name(name + '.db')
        with connect(self.path) as source, connect(path) as target:
            source.backup(target)
        return path

    def assert_blocked(self, code, path=None):
        path = path or self.path
        with connect(path) as conn:
            before = list(conn.iterdump())
            conn.execute('PRAGMA query_only=ON')
            conn.execute('BEGIN')
            report = file_resource_identity_preflight(conn)
            self.assertFalse(report['ready'])
            self.assertIn(code, {issue['code'] for issue in report['blockers']})
            for secret in ('synthetic-secret', 'ExactFolder', 'synthetic source', 'secret-extension'):
                self.assertNotIn(secret, json.dumps(report))
        with self.assertRaisesRegex(MigrationError, 'reconcile'):
            migrate(path, migrations=MIGRATIONS[:28])
        with connect(path) as conn:
            self.assertEqual(list(conn.iterdump()), before)

    def test_fresh_v28_schema_and_repeat_noop(self):
        path = self.path.with_name('fresh.db')
        self.assertEqual(migrate(path, migrations=MIGRATIONS[:28]), 28)
        with connect(path) as conn:
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            for table in (STATUS, ASSIGNMENTS):
                columns = {row['name']: row for row in conn.execute('PRAGMA table_info(' + table + ')')}
                self.assertNotIn('project_folder', columns)
                self.assertNotIn('file_key', columns)
                self.assertEqual(columns['document_id']['notnull'], 1)
                self.assertEqual(columns['document_id']['pk'], 1)
            self.assertNotIn('file_keys', {row['name'] for row in conn.execute('PRAGMA table_info(' + GROUPS + ')')})
            before = list(conn.iterdump())
        self.assertEqual(migrate(path, migrations=MIGRATIONS[:28]), 0)
        with connect(path) as conn:
            self.assertEqual(list(conn.iterdump()), before)

    def test_all_values_ids_order_duplicates_empty_retired_and_highwater_survive(self):
        unchanged = ('projects', 'documents', 'translator_editor_entries', 'translator_editor_history',
                     'dialogue_query_clock', 'document_workflow_revisions', 'file_group_operations',
                     'file_workflow_operations', 'queue_pause_operations', 'queue_start_items',
                     'edit_operations', 'edit_outbox', 'event_deliveries', 'translation_jobs', 'translation_batches', 'translation_attempts',
                     'queue_start_operations', 'queue_start_fence')
        with connect(self.path) as conn:
            before = {table: self.rows(conn, table) for table in unchanged}
            original = {table: self.rows(conn, table) for table in (STATUS, ASSIGNMENTS, GROUPS, MEMORY, GENERATIONS)}
            sequences = {row['name']: row['seq'] for row in conn.execute('SELECT * FROM sqlite_sequence')}
            report = file_resource_identity_preflight(conn)
            self.assertTrue(report['ready'], report['blockers'])
            self.assertEqual(report['invariants']['membership']['count'], 5)
        self.assertEqual(migrate(self.path, migrations=MIGRATIONS[:28]), 1)
        with connect(self.path) as conn:
            for table in unchanged:
                self.assertEqual(self.rows(conn, table), before[table], table)
            keys = {('ExactFolder', 'nested/file.json'): 'active-doc', ('ExactFolder', 'empty.json'): 'no-entries-doc',
                    ('ExactFolder', 'missing.json'): 'missing-source-doc', ('RetiredFolder', 'old.json'): 'retired-doc'}
            for table in (STATUS, ASSIGNMENTS):
                expected = [dict({key: value for key, value in row.items() if key not in ('project_folder', 'file_key')},
                                 document_id=keys[(row['project_folder'], row['file_key'])]) for row in original[table]]
                self.assertEqual(self.rows(conn, table), expected)
            for table in (GROUPS, MEMORY, GENERATIONS):
                expected = [dict({key: value for key, value in row.items() if key not in ('project_folder', 'file_keys')},
                                 project_id='active-id' if row['project_folder'] == 'ExactFolder' else 'retired-id') for row in original[table]]
                self.assertEqual(self.rows(conn, table), expected)
            members = [tuple(row) for row in conn.execute('SELECT group_id,position,document_id FROM ' + MEMBERS + ' ORDER BY group_id,position')]
            self.assertEqual(members, [(7, 0, 'active-doc'), (7, 1, 'missing-source-doc'), (7, 2, 'active-doc'), (7, 3, 'no-entries-doc'), (9, 0, 'retired-doc')])
            self.assertEqual({row['name']: row['seq'] for row in conn.execute('SELECT * FROM sqlite_sequence')}, sequences)
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
        before = self.snapshot()
        self.assertEqual(migrate(self.path, migrations=MIGRATIONS[:28]), 0)
        self.assertEqual(self.snapshot(), before)

    def test_generation_copy_exact_then_insert_update_delete_and_project_movement(self):
        migrate(self.path, migrations=MIGRATIONS[:28])
        with connect(self.path) as conn:
            def generations():
                return {row['project_id']: row['revision'] for row in conn.execute('SELECT * FROM tm_generations')}
            self.assertEqual(generations(), {'active-id': 77, 'retired-id': 12})
            identity = conn.execute("INSERT INTO translator_translation_memory(project_id,source_text,target_text) VALUES ('other-id','other source','other target')").lastrowid
            self.assertGreater(identity, 990)
            self.assertEqual(generations(), {'active-id': 77, 'retired-id': 12, 'other-id': 1})
            conn.execute("UPDATE translator_translation_memory SET target_text='new target',usage_count=usage_count+1 WHERE id=?", (identity,))
            self.assertEqual(generations()['other-id'], 2)
            conn.execute("UPDATE translator_translation_memory SET project_id='active-id' WHERE id=?", (identity,))
            self.assertEqual(generations(), {'active-id': 78, 'retired-id': 12, 'other-id': 3})
            conn.execute('DELETE FROM translator_translation_memory WHERE id=?', (identity,))
            self.assertEqual(generations(), {'active-id': 79, 'retired-id': 12, 'other-id': 3})

    def test_complete_and_dedicated_v27_v28_preflight_are_readonly_and_safe(self):
        for version in (27, 28):
            with self.subTest(version=version):
                if version == 28:
                    migrate(self.path, migrations=MIGRATIONS[:28])
                before = self.snapshot()
                with connect(self.path) as conn:
                    conn.execute('PRAGMA query_only=ON')
                    conn.execute('BEGIN')
                    report = identity_preflight(conn)
                    self.assertEqual(report, identity_preflight(conn))
                    self.assertTrue(report['ready'], report['blockers'])
                    self.assertEqual(report['source_schema'], version)
                    self.assertEqual(report['invariants']['file_group_membership']['count'], 5)
                    dedicated = file_resource_identity_preflight(conn, canonical=version == 28)
                    self.assertTrue(dedicated['ready'], dedicated['blockers'])
                    for secret in ('synthetic-secret', 'synthetic source', 'ExactFolder', 'ordered duplicates', 'unchanged fingerprint'):
                        self.assertNotIn(secret, json.dumps(report))
                        self.assertNotIn(secret, json.dumps(dedicated))
                self.assertEqual(self.snapshot(), before)

    def test_missing_exact_document_blocks_without_creating_identity(self):
        with connect(self.path) as conn:
            conn.execute("UPDATE translator_file_assignments SET file_key='never-registered.json' WHERE project_folder='ExactFolder'")
            report = file_resource_identity_preflight(conn)
            self.assertFalse(report['ready'])
            self.assertIn('missing_document_identity', {issue['code'] for issue in report['blockers']})
        before = self.snapshot()
        with self.assertRaisesRegex(MigrationError, 'reconcile'):
            migrate(self.path, migrations=MIGRATIONS[:28])
        self.assertEqual(self.snapshot(), before)

    def test_unknown_folder_and_group_members_never_create_or_revive_catalog(self):
        for name, sql, code in (
            ('unknown-folder', "UPDATE translator_editor_file_status SET project_folder='unknown'", 'unmapped_project_folder'),
            ('unknown-group-key', "UPDATE translator_editor_file_groups SET file_keys='[\"unregistered.json\"]' WHERE id=7", 'missing_group_document_identity'),
            ('wrong-case-group-key', "UPDATE translator_editor_file_groups SET file_keys='[\"Nested/file.json\"]' WHERE id=7", 'missing_group_document_identity'),
        ):
            with self.subTest(name=name):
                path = self.clone(name)
                with connect(path) as conn:
                    conn.execute(sql)
                self.assert_blocked(code, path)

    def test_invalid_membership_json_shape_key_and_surrogates_block(self):
        for index, value in enumerate(('{', '{}', '[1]', '["../unsafe.json"]', '["a\\\\b.json"]', '["\\ud800.json"]', 'null')):
            with self.subTest(value=value):
                path = self.clone('invalid-json-' + str(index))
                with connect(path) as conn:
                    conn.execute('UPDATE translator_editor_file_groups SET file_keys=? WHERE id=7', (value,))
                self.assert_blocked('invalid_group_membership', path)

    def test_case_and_unicode_catalog_collisions_block_exact_mapping(self):
        cases = (
            ('case-project', "INSERT INTO projects(id,folder,storage_key) VALUES ('case-project','EXACTFOLDER','distinct')", 'project_folder_collision'),
            ('unicode-project', "INSERT INTO projects(id,folder,storage_key) VALUES ('u1','Café','café'),('u2','Café','café')", 'project_folder_collision'),
            ('case-document', "INSERT INTO documents(id,project_id,file_key) VALUES ('case-doc','active-id','NESTED/file.json')", 'document_file_collision'),
            ('unicode-document', "INSERT INTO documents(id,project_id,file_key) VALUES ('u1','active-id','Café.json'),('u2','active-id','Café.json')", 'document_file_collision'),
        )
        for name, sql, code in cases:
            with self.subTest(name=name):
                path = self.clone(name)
                with connect(path) as conn:
                    conn.execute(sql)
                self.assert_blocked(code, path)

    def test_unknown_ddl_index_trigger_view_and_inbound_fk_are_blocked(self):
        cases = (
            ('column', 'ALTER TABLE translator_editor_file_groups ADD COLUMN extension TEXT', 'unsupported_file_resource_schema'),
            ('index', 'CREATE INDEX secret_extension_index ON translator_editor_file_groups(group_name)', 'unsupported_file_resource_extensions'),
            ('trigger', "CREATE TRIGGER secret_extension_trigger AFTER UPDATE ON translator_translation_memory BEGIN SELECT 'secret-extension'; END", 'unsupported_file_resource_extensions'),
            ('view', 'CREATE VIEW secret_extension_view AS SELECT * FROM translator_editor_file_status', 'unsupported_file_resource_dependents'),
            ('inbound', 'CREATE TABLE secret_extension_child(id INTEGER PRIMARY KEY,group_id INTEGER REFERENCES translator_editor_file_groups(id))', 'unsupported_file_resource_dependents'),
        )
        for name, sql, code in cases:
            with self.subTest(name=name):
                path = self.clone('unknown-' + name)
                with connect(path) as conn:
                    conn.execute(sql)
                self.assert_blocked(code, path)

    def test_unknown_unrelated_table_is_hashed_without_disclosing_ddl_or_names(self):
        with connect(self.path) as conn:
            conn.execute('CREATE TABLE "secret-extension"(private TEXT)')
            conn.execute('INSERT INTO "secret-extension" VALUES (\'synthetic-secret\')')
            report = identity_preflight(conn)
            self.assertFalse(report['ready'])
            self.assertNotIn('secret-extension', json.dumps(report))
            self.assertNotIn('synthetic-secret', json.dumps(report))
        self.assert_blocked('unsupported_extension_table')

    def test_file_group_receipt_uses_its_group_scope_when_chat_group_id_collides(self):
        with connect(self.path) as conn:
            conn.execute("INSERT INTO translator_chat_groups(id,project_folder,name,created_by) VALUES (7,'OtherFolder','unrelated chat group',1)")
            conn.execute('INSERT INTO file_group_operations(actor_key,operation_id,fingerprint,result) VALUES (?,?,?,?)',
                         ('user:1', 'retained-group-operation', 'unchanged', json.dumps({'group': {'id': 7, 'project_id': 'active-id', 'file_keys': ['deleted.json'], 'revision': 1}})))
        for version in (27, 28):
            with self.subTest(version=version):
                if version == 28:
                    migrate(self.path, migrations=MIGRATIONS[:28])
                with connect(self.path) as conn:
                    report = identity_preflight(conn)
                    self.assertTrue(report['ready'], report['blockers'])

    def test_deleted_workflow_target_stays_historical_evidence_and_migration_keeps_receipt_bytes(self):
        with connect(self.path) as conn:
            conn.execute("INSERT INTO documents(id,project_id,file_key) VALUES ('deleted-doc','active-id','deleted.json')")
            conn.execute('INSERT INTO file_workflow_operations(actor_key,operation_id,fingerprint,result,created_at) VALUES (?,?,?,?,?)',
                         ('user:1', 'deleted-document-operation', 'historical deleted fingerprint',
                          '{ "success": true, "project_id":"active-id", "workflow": {"document_id":"deleted-doc", "file_key":"deleted.json", "revision":3, "pipeline_status":"approved", "assigned_to":null} }',
                          '1987-01-01'))
            conn.execute("DELETE FROM documents WHERE id='deleted-doc'")
            receipts = self.rows(conn, 'file_workflow_operations')
        for version in (27, 28):
            with self.subTest(version=version):
                if version == 28:
                    self.assertEqual(migrate(self.path, migrations=MIGRATIONS[:28]), 1)
                with connect(self.path) as conn:
                    conn.execute('PRAGMA query_only=ON')
                    conn.execute('BEGIN')
                    report = identity_preflight(conn)
                    self.assertTrue(report['ready'], report['blockers'])
                    self.assertIn(('file_workflow_operations', 'historical_target_missing'),
                                  {(issue['table'], issue['code']) for issue in report['observations']})
                    self.assertEqual(self.rows(conn, 'file_workflow_operations'), receipts)
                    self.assertIsNone(conn.execute("SELECT 1 FROM documents WHERE id='deleted-doc'").fetchone())

    def test_workflow_receipt_existing_target_wrong_project_still_blocks_complete_preflight(self):
        migrate(self.path, migrations=MIGRATIONS[:28])
        with connect(self.path) as conn:
            conn.execute('UPDATE file_workflow_operations SET result=? WHERE operation_id=?',
                         (json.dumps({'project_id': 'active-id', 'workflow': {'document_id': 'other-doc', 'file_key': 'other.json',
                                      'revision': 4, 'pipeline_status': 'approved', 'assigned_to': None}}), 'workflow-operation'))
            conn.commit()
            conn.execute('PRAGMA query_only=ON')
            conn.execute('BEGIN')
            report = identity_preflight(conn)
            self.assertFalse(report['ready'])
            self.assertIn('nested_document_mismatch', {issue['code'] for issue in report['blockers']})

    def test_workflow_receipt_old_file_label_survives_catalog_rename_in_v27_and_v28(self):
        with connect(self.path) as conn:
            conn.execute("INSERT INTO documents(id,project_id,file_key) VALUES ('workflow-only-doc','active-id','old-workflow.json')")
            result = '{ "success":true, "project_id":"active-id", "workflow": {"document_id":"workflow-only-doc", "file_key":"old-workflow.json", "pipeline_status":"approved", "revision":4, "assigned_to":null} }'
            conn.execute('INSERT INTO file_workflow_operations(actor_key,operation_id,fingerprint,result,created_at) VALUES (?,?,?,?,?)',
                         ('user:1', 'renamed-workflow-operation', 'unchanged old label fingerprint', result, '1986-01-01'))
            conn.execute("UPDATE documents SET file_key='new-workflow.json' WHERE id='workflow-only-doc'")
            receipts = self.rows(conn, 'file_workflow_operations')
        for version in (27, 28):
            with self.subTest(version=version):
                if version == 28:
                    self.assertEqual(migrate(self.path, migrations=MIGRATIONS[:28]), 1)
                with connect(self.path) as conn:
                    conn.execute('PRAGMA query_only=ON')
                    conn.execute('BEGIN')
                    report = identity_preflight(conn)
                    self.assertTrue(report['ready'], report['blockers'])
                    self.assertIn(('file_workflow_operations', 'historical_location_changed'),
                                  {(issue['table'], issue['code']) for issue in report['observations']})
                    self.assertEqual(self.rows(conn, 'file_workflow_operations'), receipts)
                    self.assertEqual(conn.execute("SELECT file_key FROM documents WHERE id='workflow-only-doc'").fetchone()[0], 'new-workflow.json')

    def test_invalid_generation_and_missing_user_fk_block_without_touching_source(self):
        for name, sql, code in (
            ('negative-generation', 'UPDATE tm_generations SET revision=-1', 'invalid_tm_generation'),
            ('text-generation', "UPDATE tm_generations SET revision='invalid'", 'invalid_tm_generation'),
            ('missing-user', 'UPDATE translator_file_assignments SET user_id=999', 'missing_file_resource_user'),
        ):
            with self.subTest(name=name):
                path = self.clone(name)
                with connect(path) as conn:
                    conn.execute('PRAGMA foreign_keys=OFF')
                    conn.execute(sql)
                self.assert_blocked(code, path)

    def test_partial_missing_and_newer_ledger_reports_are_safe_and_readonly(self):
        for name, sql in (
            ('partial', 'DELETE FROM schema_migrations WHERE version=26'),
            ('missing', 'DROP TABLE schema_migrations'),
            ('newer', "INSERT INTO schema_migrations(version,name) VALUES (28,'unknown ledger')"),
        ):
            with self.subTest(name=name):
                path = self.clone('ledger-' + name)
                with connect(path) as conn:
                    conn.execute(sql)
                with connect(path) as conn:
                    before = list(conn.iterdump())
                    conn.execute('PRAGMA query_only=ON')
                    conn.execute('BEGIN')
                    report = file_resource_identity_preflight(conn)
                    self.assertFalse(report['ready'])
                    self.assertIn('unsupported_ledger', {issue['code'] for issue in report['blockers']})
                with connect(path) as conn:
                    self.assertEqual(list(conn.iterdump()), before)

    def test_changed_known_tm_trigger_blocks_before_copy(self):
        with connect(self.path) as conn:
            conn.execute('DROP TRIGGER tm_generation_update')
            conn.execute('CREATE TRIGGER tm_generation_update AFTER UPDATE ON translator_translation_memory BEGIN SELECT 1; END')
        self.assert_blocked('unsupported_file_resource_schema')

    def test_runtime_fk_and_cross_project_member_and_parent_movement_guards(self):
        migrate(self.path, migrations=MIGRATIONS[:28])
        invalid = (
            "INSERT INTO translator_editor_file_status(document_id) VALUES ('unknown-document')",
            'INSERT INTO translator_editor_file_status(document_id) VALUES (NULL)',
            "INSERT INTO translator_file_assignments(document_id,user_id) VALUES ('unknown-document',1)",
            "INSERT INTO translator_file_assignments(document_id,user_id) VALUES ('no-entries-doc',888)",
            "INSERT INTO translator_editor_file_groups(project_id,group_name) VALUES ('unknown-project','group')",
            "INSERT INTO translator_translation_memory(project_id,source_text,target_text) VALUES ('unknown-project','source','target')",
            "INSERT INTO tm_generations(project_id,revision) VALUES ('unknown-project',1)",
            "INSERT INTO translator_editor_file_group_members(group_id,position,document_id) VALUES (7,10,'unknown-document')",
            "INSERT INTO translator_editor_file_group_members(group_id,position,document_id) VALUES (999,0,'active-doc')",
            "INSERT INTO translator_editor_file_group_members(group_id,position,document_id) VALUES (7,10,'other-doc')",
            "UPDATE translator_editor_file_group_members SET document_id='other-doc' WHERE group_id=7 AND position=0",
            'UPDATE translator_editor_file_group_members SET group_id=9,position=10 WHERE group_id=7 AND position=0',
            "UPDATE translator_editor_file_groups SET project_id='other-id' WHERE id=7",
            "UPDATE documents SET project_id='other-id' WHERE id='active-doc'",
            "UPDATE documents SET project_id='retired-id' WHERE id='no-entries-doc'",
            "DELETE FROM documents WHERE id='active-doc'",
            "DELETE FROM documents WHERE id='missing-source-doc'",
            "DELETE FROM projects WHERE id='retired-id'",
        )
        for sql in invalid:
            with self.subTest(sql=sql), connect(self.path) as conn:
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(sql)
                self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
        with connect(self.path) as conn:
            # Empty groups and ungrouped documents can legitimately move.
            conn.execute("UPDATE translator_editor_file_groups SET project_id='other-id' WHERE id=8")
            conn.execute("UPDATE documents SET project_id='active-id' WHERE id='other-doc'")
            conn.execute('DELETE FROM translator_editor_file_groups WHERE id=7')
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM translator_editor_file_group_members WHERE group_id=7').fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM documents WHERE id IN ('active-doc','missing-source-doc','no-entries-doc')").fetchone()[0], 3)

    def test_existing_user_delete_actions_and_assignment_provenance_survive(self):
        migrate(self.path, migrations=MIGRATIONS[:28])
        with connect(self.path) as conn:
            self.assertEqual(conn.execute("SELECT assigned_by FROM translator_file_assignments WHERE document_id='missing-source-doc'").fetchone()[0], 999)
            conn.execute('DELETE FROM translator_users WHERE id=2')
            self.assertIsNone(conn.execute("SELECT 1 FROM translator_file_assignments WHERE document_id='missing-source-doc'").fetchone())
            self.assertIsNone(conn.execute('SELECT created_by FROM translator_translation_memory WHERE id=31').fetchone()[0])
            self.assertIsNone(conn.execute("SELECT updated_by FROM translator_editor_file_status WHERE document_id='retired-doc'").fetchone()[0])
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_tm_locale_source_uniqueness_and_restrict_project_fk(self):
        migrate(self.path, migrations=MIGRATIONS[:28])
        with connect(self.path) as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO translator_translation_memory(project_id,source_locale,target_locale,source_text,target_text) VALUES ('active-id','ja','pl','synthetic source','duplicate')")
            conn.execute("INSERT INTO translator_translation_memory(project_id,source_locale,target_locale,source_text,target_text) VALUES ('other-id','ja','pl','synthetic source','other project'),('active-id','ja','de','synthetic source','other pair')")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("DELETE FROM projects WHERE id='other-id'")

    def test_all_rows_deleted_sequence_highwater_and_generations_survive(self):
        with connect(self.path) as conn:
            conn.execute('DELETE FROM translator_editor_file_groups')
            conn.execute('DELETE FROM translator_translation_memory')
            generations = self.rows(conn, GENERATIONS)
        migrate(self.path, migrations=MIGRATIONS[:28])
        with connect(self.path) as conn:
            self.assertEqual(self.rows(conn, GENERATIONS), [dict(project_id='active-id' if row['project_folder'] == 'ExactFolder' else 'retired-id', revision=row['revision']) for row in generations])
            self.assertGreater(conn.execute("INSERT INTO translator_editor_file_groups(project_id,group_name) VALUES ('active-id','new')").lastrowid, 900)
            self.assertGreater(conn.execute("INSERT INTO translator_translation_memory(project_id,source_text,target_text) VALUES ('active-id','new','new')").lastrowid, 990)
            self.assertEqual(self.rows(conn, MEMBERS), [])

    def test_membership_position_insert_update_constraints_match_canonical_preflight(self):
        migrate(self.path, migrations=MIGRATIONS[:28])
        for value in (-1, 'invalid', 1.5, None):
            with self.subTest(value=value), connect(self.path) as conn:
                before = self.rows(conn, MEMBERS)
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute('INSERT INTO translator_editor_file_group_members(group_id,position,document_id) VALUES (7,?,?)',
                                 (value, 'active-doc'))
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute('UPDATE translator_editor_file_group_members SET position=? WHERE group_id=7 AND position=0', (value,))
                self.assertEqual(self.rows(conn, MEMBERS), before)
        with connect(self.path) as conn:
            conn.execute('PRAGMA ignore_check_constraints=ON')
            conn.execute('UPDATE translator_editor_file_group_members SET position=-1 WHERE group_id=7 AND position=0')
            dedicated = file_resource_identity_preflight(conn, canonical=True)
            self.assertIn('invalid_group_member_position', {issue['code'] for issue in dedicated['blockers']})

    def test_corrupt_noninteger_member_positions_report_blockers_without_sorting_errors(self):
        migrate(self.path, migrations=MIGRATIONS[:28])
        for index, position in enumerate(('invalid', 1.5)):
            path = self.clone('corrupt-position-' + str(index))
            with self.subTest(position=position), connect(path) as conn:
                conn.execute('PRAGMA ignore_check_constraints=ON')
                conn.execute('UPDATE translator_editor_file_group_members SET position=? WHERE group_id=7 AND position=0', (position,))
                conn.commit()
                before = list(conn.iterdump())
                conn.execute('PRAGMA query_only=ON')
                conn.execute('BEGIN')
                report = file_resource_identity_preflight(conn, canonical=True)
                self.assertFalse(report['ready'])
                self.assertIn('invalid_group_member_position', {issue['code'] for issue in report['blockers']})
                self.assertEqual(report['invariants']['membership']['count'], 5)
                self.assertEqual(list(conn.iterdump()), before)

    def test_unsupported_catalog_value_types_produce_a_safe_blocking_report(self):
        with connect(self.path) as conn:
            conn.execute("UPDATE projects SET folder=?,storage_key=? WHERE id='other-id'", (b'synthetic-secret', b'synthetic-secret'))
        self.assert_blocked('invalid_project_identity')

    def test_legacy_nullable_and_unconstrained_group_revision_tm_usage_values_are_preserved(self):
        with connect(self.path) as conn:
            conn.execute('UPDATE translator_editor_file_groups SET revision=-2 WHERE id=7')
            conn.execute("UPDATE translator_translation_memory SET usage_count='historical usage' WHERE id=31")
            conn.execute('UPDATE translator_translation_memory SET usage_count=-1 WHERE id=33')
            generations = self.rows(conn, GENERATIONS)
        migrate(self.path, migrations=MIGRATIONS[:28])
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT revision FROM translator_editor_file_groups WHERE id=7').fetchone()[0], -2)
            self.assertEqual(conn.execute('SELECT usage_count FROM translator_translation_memory WHERE id=31').fetchone()[0], 'historical usage')
            self.assertEqual(conn.execute('SELECT usage_count FROM translator_translation_memory WHERE id=33').fetchone()[0], -1)
            self.assertIsNone(conn.execute('SELECT usage_count FROM translator_translation_memory WHERE id=32').fetchone()[0])
            self.assertEqual(self.rows(conn, GENERATIONS), [dict(project_id='active-id' if row['project_folder'] == 'ExactFolder' else 'retired-id', revision=row['revision']) for row in generations])

    def test_failure_after_copy_drop_members_and_before_commit_rolls_back_then_restarts(self):
        before = self.snapshot()
        execute = sqlite3.Connection.execute
        for target in ('DROP TABLE translator_editor_file_status',
                       'ALTER TABLE translator_editor_file_groups_v28 RENAME',
                       'CREATE TABLE translator_editor_file_group_members',
                       'CREATE TRIGGER tm_generation_insert'):
            def fail(conn, sql, *args):
                if sql.startswith(target):
                    raise RuntimeError('synthetic interruption')
                return execute(conn, sql, *args)
            with self.subTest(target=target), patch('scriptneko.adapters.persistence.sqlite.Connection.execute', fail):
                with self.assertRaisesRegex(RuntimeError, 'synthetic interruption'):
                    migrate(self.path, migrations=MIGRATIONS[:28])
            self.assertEqual(self.snapshot(), before)
        def fail_before_commit(conn, path):
            MIGRATIONS[27].apply(conn, path)
            raise KeyboardInterrupt('synthetic interruption before commit')
        registry = (*MIGRATIONS[:27], replace(MIGRATIONS[27], apply=fail_before_commit))
        with self.assertRaises(KeyboardInterrupt):
            migrate(self.path, migrations=registry)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(migrate(self.path, migrations=MIGRATIONS[:28]), 1)
        self.assertEqual(migrate(self.path, migrations=MIGRATIONS[:28]), 0)

    def test_actual_process_death_mid_parent_rebuild_rolls_back_and_restarts_once(self):
        before = self.snapshot()
        code = '''
import os,sqlite3,sys
from scriptneko.adapters.persistence.migrations import migrate
from scriptneko.adapters.persistence.sqlite import Connection
real_execute=sqlite3.Connection.execute
def crash(conn,sql,*args):
    if sql.startswith('ALTER TABLE translator_editor_file_groups_v28 RENAME'):
        os._exit(28)
    return real_execute(conn,sql,*args)
Connection.execute=crash
migrate(sys.argv[1])
'''
        result = subprocess.run([sys.executable, '-c', code, str(self.path)], check=False, capture_output=True)
        self.assertEqual(result.returncode, 28, result.stderr.decode())
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(migrate(self.path, migrations=MIGRATIONS[:28]), 1)
        self.assertEqual(migrate(self.path, migrations=MIGRATIONS[:28]), 0)
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_independent_before_and_after_backups_keep_original_schema_evidence(self):
        before_dump = self.snapshot()
        before = self.clone('before-v28')
        migrate(self.path, migrations=MIGRATIONS[:28])
        after_dump = self.snapshot()
        after = self.clone('after-v28')
        with connect(self.path) as conn:
            conn.execute("UPDATE translator_editor_file_groups SET group_name='changed' WHERE id=7")
            conn.execute("UPDATE translator_translation_memory SET target_text='changed' WHERE id=31")
        for path, dump, version in ((before, before_dump, 27), (after, after_dump, 28)):
            with self.subTest(version=version), connect(path) as conn:
                self.assertEqual(list(conn.iterdump()), dump)
                conn.execute('PRAGMA query_only=ON')
                conn.execute('BEGIN')
                self.assertTrue(identity_preflight(conn)['ready'])
                self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0], version)

    def test_canonical_preflight_detects_corrupt_fk_and_cross_project_membership(self):
        migrate(self.path, migrations=MIGRATIONS[:28])
        with connect(self.path) as conn:
            conn.execute('PRAGMA foreign_keys=OFF')
            conn.execute('DROP TRIGGER file_group_member_scope_update')
            conn.execute("UPDATE translator_editor_file_group_members SET document_id='other-doc' WHERE group_id=7 AND position=0")
            conn.execute(TRIGGER_SQL['file_group_member_scope_update'])
            conn.execute("UPDATE translator_file_assignments SET document_id='unknown-document' WHERE document_id='missing-source-doc'")
            dedicated = file_resource_identity_preflight(conn, canonical=True)
            self.assertFalse(dedicated['ready'])
            codes = {issue['code'] for issue in dedicated['blockers']}
            self.assertIn('group_document_project_mismatch', codes)
            self.assertIn('missing_document_identity', codes)
            self.assertIn('foreign_key_violation', codes)
            complete = identity_preflight(conn)
            self.assertFalse(complete['ready'])
            self.assertIn('group_document_project_mismatch', {issue['code'] for issue in complete['blockers']})

    def test_enforced_runtime_connection_cannot_run_the_rebuild_directly(self):
        before = self.snapshot()
        with connect(self.path) as conn:
            with self.assertRaisesRegex(MigrationError, 'isolated FK-safe'):
                file_resource_identity(conn, None)
        self.assertEqual(self.snapshot(), before)


if __name__ == '__main__':
    unittest.main()
