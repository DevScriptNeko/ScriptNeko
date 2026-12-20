"""V26 ACL upgrade on synthetic databases only; no host/runtime fixtures."""
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scriptneko.adapters.persistence.migrations import MIGRATIONS, MigrationError, migrate
from scriptneko.adapters.persistence.project_identity_migration import access_preflight, identity_preflight
from scriptneko.adapters.persistence.sqlite import connect


class ProjectIdentityMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'synthetic.db'
        self.assertEqual(migrate(self.path, migrations=MIGRATIONS[:25]), 25)
        with connect(self.path) as conn:
            conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'synthetic-admin','fixture','admin'),(2,'synthetic-member','fixture','translator')")
            for identity, folder, metadata in [('active-id', 'ExactFolder', {'folder': 'ExactFolder', 'secret': 'synthetic-secret'}),
                                               ('retired-id', 'RetiredFolder', None)]:
                conn.execute('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',
                             (identity, folder, folder.casefold(), json.dumps(metadata) if metadata else None))
            conn.execute("INSERT INTO documents(id,project_id,file_key) VALUES ('document-id','active-id','nested/file.json')")
            conn.execute("INSERT INTO translator_project_access(id,user_id,project_folder,granted_at,granted_by) VALUES (7,2,'ExactFolder','2001-02-03 04:05:06',1),(9,2,'RetiredFolder',NULL,1)")
            conn.execute("INSERT INTO translator_user_project_roles VALUES (2,'ExactFolder','translator'),(2,'ExactFolder','editor'),(2,'RetiredFolder','proofreader')")
            conn.execute("INSERT INTO translator_project_access(id,user_id,project_folder,granted_by) VALUES (900,1,'ExactFolder',1)")
            conn.execute('DELETE FROM translator_project_access WHERE id=900')
            conn.execute("INSERT INTO edit_operations(actor_key,operation_id,fingerprint,result) VALUES ('user:2','operation-fixture','unchanged','{\"private\":\"synthetic-secret\"}')")
            conn.execute("INSERT INTO queue_pause_operations(operation_id,actor_id,revision,result) VALUES ('pause-fixture',1,'hash','{\"unchanged\":true}')")
            conn.execute("INSERT INTO queue_start_operations(operation_id,actor_id,state) VALUES ('start-fixture',1,'pending')")
            conn.execute('INSERT INTO queue_start_items(operation_id,position,scope) VALUES (?,?,?)',
                         ('start-fixture', 0, json.dumps({'project_id': 'active-id', 'folder': 'ExactFolder', 'file_key': 'nested/file.json',
                          'metadata_revision': 'a'*64, 'source_hash': 'b'*64, 'job_id': None, 'revision': None, 'action': 'create', 'error': None})))

    def snapshot(self):
        with connect(self.path) as conn:
            return {'schema': [tuple(row) for row in conn.execute('SELECT * FROM sqlite_master ORDER BY name')],
                    'data': list(conn.iterdump())}

    def check_blocked(self, expected):
        original = self.snapshot()
        with connect(self.path) as conn:
            report = access_preflight(conn)
        self.assertFalse(report['ready'])
        self.assertIn(expected, {issue['code'] for issue in report['blockers']})
        with self.assertRaises(MigrationError) as error:
            migrate(self.path, migrations=MIGRATIONS[:26])
        self.assertIn('reconcile', str(error.exception))
        self.assertNotIn('synthetic-secret', str(error.exception))
        self.assertEqual(self.snapshot(), original)

    def test_fresh_database_upgrades_and_second_run_is_noop(self):
        path = Path(self.temp.name) / 'fresh.db'
        self.assertEqual(migrate(path, migrations=MIGRATIONS[:26]), 26)
        self.assertEqual(migrate(path, migrations=MIGRATIONS[:26]), 0)
        with connect(path) as conn:
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
            for table in ('translator_project_access', 'translator_user_project_roles'):
                columns = {row['name']: row for row in conn.execute('PRAGMA table_info(' + table + ')')}
                self.assertNotIn('project_folder', columns)
                self.assertEqual(columns['project_id']['notnull'], 1)

    def test_history_retired_ids_row_values_and_access_sequence_survive(self):
        with connect(self.path) as conn:
            before = {table: [tuple(row) for row in conn.execute('SELECT * FROM ' + table)] for table in
                      ('projects', 'documents', 'edit_operations', 'queue_pause_operations', 'queue_start_operations', 'queue_start_items')}
            report = access_preflight(conn)
        self.assertTrue(report['ready'])
        self.assertEqual(report['invariants']['access_sequence'], 900)
        self.assertNotIn('synthetic-secret', json.dumps(report))
        self.assertEqual(migrate(self.path, migrations=MIGRATIONS[:26]), 1)
        with connect(self.path) as conn:
            self.assertEqual([tuple(row) for row in conn.execute('SELECT * FROM translator_project_access ORDER BY id')],
                             [(7, 2, 'active-id', '2001-02-03 04:05:06', 1), (9, 2, 'retired-id', None, 1)])
            self.assertEqual({tuple(row) for row in conn.execute('SELECT * FROM translator_user_project_roles')},
                             {(2, 'active-id', 'translator'), (2, 'active-id', 'editor'), (2, 'retired-id', 'proofreader')})
            for table, rows in before.items():
                self.assertEqual([tuple(row) for row in conn.execute('SELECT * FROM ' + table)], rows)
            self.assertEqual(conn.execute('SELECT seq FROM sqlite_sequence WHERE name=?', ('translator_project_access',)).fetchone()[0], 900)
            new_id = conn.execute("INSERT INTO translator_project_access(user_id,project_id,granted_by) VALUES (1,'active-id',1)").lastrowid
            self.assertGreater(new_id, 900)
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        state = self.snapshot()
        self.assertEqual(migrate(self.path, migrations=MIGRATIONS[:26]), 0)
        self.assertEqual(self.snapshot(), state)

    def test_deleted_all_grants_keep_high_water(self):
        with connect(self.path) as conn:
            conn.execute('DELETE FROM translator_project_access')
        migrate(self.path, migrations=MIGRATIONS[:26])
        with connect(self.path) as conn:
            self.assertGreater(conn.execute("INSERT INTO translator_project_access(user_id,project_id,granted_by) VALUES (1,'active-id',1)").lastrowid, 900)

    def test_unknown_and_case_variant_folder_are_never_guessed(self):
        for folder in ('UnknownFolder', 'exactfolder'):
            with self.subTest(folder=folder):
                with connect(self.path) as conn:
                    conn.execute('UPDATE translator_project_access SET project_folder=? WHERE id=7', (folder,))
                self.check_blocked('unmapped_project_folder')

    def test_unknown_role_project_is_never_revived(self):
        with connect(self.path) as conn:
            conn.execute("INSERT INTO translator_user_project_roles VALUES (2,'UnknownRoleProject','translator')")
        self.check_blocked('unmapped_project_folder')

    def test_metadata_folder_mismatch_and_invalid_json_block_referenced_project(self):
        for metadata in (json.dumps({'folder': 'DifferentFolder', 'secret': 'synthetic-secret'}), '{synthetic-secret'):
            with self.subTest(metadata=metadata):
                with connect(self.path) as conn:
                    conn.execute('UPDATE projects SET metadata=? WHERE id=?', (metadata, 'active-id'))
                self.check_blocked('project_metadata_mismatch')

    def test_missing_user_blocks_without_data_loss(self):
        for table, column in (('translator_project_access', 'user_id'),
                              ('translator_user_project_roles', 'user_id')):
            with self.subTest(table=table, column=column):
                conn = sqlite3.connect(self.path)
                try:
                    conn.execute('UPDATE ' + table + ' SET ' + column + '=98989')
                    conn.commit()
                finally:
                    conn.close()
                self.check_blocked('missing_acl_user')

    def test_historically_deleted_grant_author_remains_provenance_without_new_fk(self):
        with connect(self.path) as conn:
            conn.execute('UPDATE translator_project_access SET granted_by=98989')
            self.assertTrue(access_preflight(conn)['ready'])
        migrate(self.path, migrations=MIGRATIONS[:26])
        with connect(self.path) as conn:
            self.assertEqual({row['granted_by'] for row in conn.execute('SELECT granted_by FROM translator_project_access')}, {98989})
            self.assertNotIn('granted_by', {row['from'] for row in conn.execute('PRAGMA foreign_key_list(translator_project_access)')})

    def test_new_constraints_reject_orphans_duplicates_bad_roles_and_project_delete(self):
        migrate(self.path, migrations=MIGRATIONS[:26])
        with connect(self.path) as conn:
            for sql in (
                "INSERT INTO translator_project_access(user_id,project_id,granted_by) VALUES (2,'active-id',1)",
                "INSERT INTO translator_project_access(user_id,project_id,granted_by) VALUES (1,'missing-id',1)",
                "INSERT INTO translator_project_access(user_id,project_id,granted_by) VALUES (999,'active-id',1)",
                "INSERT INTO translator_project_access(user_id,project_id,granted_by) VALUES (1,NULL,1)",
                "INSERT INTO translator_user_project_roles VALUES (2,'active-id','editor')",
                "INSERT INTO translator_user_project_roles VALUES (1,'missing-id','translator')",
                "INSERT INTO translator_user_project_roles VALUES (999,'active-id','translator')",
                "INSERT INTO translator_user_project_roles VALUES (1,'active-id','invalid')",
                "DELETE FROM projects WHERE id='retired-id'",
            ):
                with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(sql)
            conn.execute('DELETE FROM translator_users WHERE id=2')
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM translator_project_access').fetchone()[0], 0)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM translator_user_project_roles').fetchone()[0], 0)

    def test_extensions_are_rejected_and_preserved_instead_of_cloned_or_dropped(self):
        extensions = (
            "CREATE TRIGGER synthetic_acl_audit AFTER INSERT ON translator_project_access BEGIN SELECT NEW.project_folder; END",
            "CREATE INDEX synthetic_acl_index ON translator_project_access(granted_by)",
            "CREATE VIEW synthetic_acl_view AS SELECT * FROM translator_project_access",
            "CREATE TABLE synthetic_acl_reference(id INTEGER PRIMARY KEY,grant_id REFERENCES translator_project_access(id))",
        )
        for sql in extensions:
            with self.subTest(sql=sql):
                with connect(self.path) as conn:
                    conn.execute(sql)
                self.check_blocked('unsupported_acl_extensions' if 'TRIGGER' in sql or 'INDEX' in sql else 'unsupported_acl_dependents')

    def test_unsupported_schema_changes_do_not_disappear(self):
        with connect(self.path) as conn:
            conn.execute('ALTER TABLE translator_project_access ADD COLUMN synthetic_extension TEXT')
        self.check_blocked('unsupported_acl_schema')

    def test_preflight_is_readonly_and_deterministic(self):
        original = self.snapshot()
        with connect(self.path) as conn:
            conn.execute('PRAGMA query_only=ON')
            conn.execute('BEGIN')
            first = access_preflight(conn)
            second = access_preflight(conn)
            self.assertEqual(first, second)
            self.assertTrue(first['ready'])
        self.assertEqual(self.snapshot(), original)

    def test_failure_midway_and_after_apply_roll_back_then_restart_once(self):
        original = self.snapshot()
        real_execute = sqlite3.Connection.execute

        def fail_create(conn, sql, *args):
            if sql.startswith('CREATE TABLE translator_user_project_roles_v26'):
                raise RuntimeError('synthetic interruption after copying access')
            return real_execute(conn, sql, *args)

        with patch('scriptneko.adapters.persistence.sqlite.Connection.execute', fail_create):
            with self.assertRaisesRegex(RuntimeError, 'synthetic interruption'):
                migrate(self.path, migrations=MIGRATIONS[:26])
        self.assertEqual(self.snapshot(), original)

        def fail_after_apply(conn, path):
            MIGRATIONS[25].apply(conn, path)
            raise KeyboardInterrupt('synthetic interruption before ledger commit')

        with self.assertRaises(KeyboardInterrupt):
            migrate(self.path, migrations=(*MIGRATIONS[:25], replace(MIGRATIONS[25], apply=fail_after_apply)))
        self.assertEqual(self.snapshot(), original)
        self.assertEqual(migrate(self.path, migrations=MIGRATIONS[:26]), 1)
        self.assertEqual(migrate(self.path, migrations=MIGRATIONS[:26]), 0)

    def test_process_death_before_commit_restores_old_schema_and_sequence(self):
        original = self.snapshot()
        code = '''
from dataclasses import replace
import os,sys
from scriptneko.adapters.persistence.migrations import MIGRATIONS,migrate
def crash(conn,path):
    MIGRATIONS[25].apply(conn,path)
    os._exit(27)
migrate(sys.argv[1],migrations=(*MIGRATIONS[:25],replace(MIGRATIONS[25],apply=crash)))
'''
        result = subprocess.run([sys.executable, '-c', code, str(self.path)], check=False, capture_output=True)
        self.assertEqual(result.returncode, 27, result.stderr.decode())
        self.assertEqual(self.snapshot(), original)
        self.assertEqual(migrate(self.path, migrations=MIGRATIONS[:26]), 1)
        self.assertEqual(migrate(self.path, migrations=MIGRATIONS[:26]), 0)

    def test_partial_unknown_or_newer_ledger_preserves_everything(self):
        for sql in ("DELETE FROM schema_migrations WHERE version=17", "UPDATE schema_migrations SET name='unexpected' WHERE version=25",
                    "INSERT INTO schema_migrations(version,name) VALUES (27,'future')"):
            with self.subTest(sql=sql):
                with connect(self.path) as conn:
                    conn.execute(sql)
                original = self.snapshot()
                with self.assertRaises(MigrationError):
                    migrate(self.path, migrations=MIGRATIONS[:26])
                self.assertEqual(self.snapshot(), original)

    def test_unrelated_orphan_history_does_not_get_silently_migrated_by_acl(self):
        with connect(self.path) as conn:
            conn.execute("INSERT INTO translator_comments(file_key,unit_id,comment_text) VALUES ('unresolved','unit','synthetic historical evidence')")
        migrate(self.path, migrations=MIGRATIONS[:26])
        with connect(self.path) as conn:
            self.assertEqual(tuple(conn.execute('SELECT file_key,unit_id,comment_text FROM translator_comments').fetchone()),
                             ('unresolved', 'unit', 'synthetic historical evidence'))


class IdentityPreflightTests(unittest.TestCase):
    setUp = ProjectIdentityMigrationTests.setUp
    snapshot = ProjectIdentityMigrationTests.snapshot

    def insert(self, table, **values):
        with connect(self.path) as conn:
            return conn.execute('INSERT INTO ' + table + '(' + ','.join(values) + ') VALUES (' + ','.join('?' for _ in values) + ')',
                                tuple(values.values())).lastrowid

    def mutate(self, sql, params=(), *, unsafe=False):
        connection = sqlite3.connect(self.path) if unsafe else connect(self.path)
        try:
            connection.execute(sql, params)
            connection.commit()
        finally:
            connection.close()

    def report(self):
        with connect(self.path) as conn:
            conn.execute('PRAGMA query_only=ON')
            conn.execute('BEGIN')
            return identity_preflight(conn)

    def codes(self, report=None, *, observations=False):
        return {issue['code'] for issue in (report or self.report())['observations' if observations else 'blockers']}

    def add_entry(self, folder='ExactFolder', key='nested/file.json', unit='unit'):
        return self.insert('translator_editor_entries', project_folder=folder, file_key=key, unit_id=unit,
                           source_text='synthetic-private-source', target_text='synthetic-private-target')

    def add_job(self, identity='job-one', project='active-id', folder='ExactFolder', key='nested/file.json'):
        self.insert('translation_jobs', id=identity, project_id=project, folder=folder, file_key=key,
                    actor_id=1, provider='synthetic-provider', source_hash='b'*64, snapshot='{}', state='paused', created_at=1, updated_at=1)

    def test_v25_report_is_readonly_complete_deterministic_and_opaque(self):
        original = self.snapshot()
        first, second = self.report(), self.report()
        self.assertEqual(first, second)
        self.assertTrue(first['ready'], first['blockers'])
        self.assertEqual(first['checks'], {'integrity': 'ok', 'foreign_keys': 'ok'})
        self.assertEqual(first['source_schema'], 25)
        self.assertEqual(len(first['invariants']['tables']), 69)
        self.assertEqual(first['invariants']['projects']['retired_count'], 1)
        self.assertEqual(first['invariants']['documents']['count'], 1)
        for private in ('synthetic-secret', 'ExactFolder', 'active-id', 'nested/file.json', 'operation-fixture'):
            self.assertNotIn(private, json.dumps(first))
        self.assertEqual(self.snapshot(), original)

    def test_v26_report_preserves_catalog_history_and_receipt_manifests(self):
        before = self.report()
        migrate(self.path, migrations=MIGRATIONS[:26])
        after = self.report()
        self.assertTrue(after['ready'], after['blockers'])
        self.assertEqual(after['source_schema'], 26)
        self.assertEqual(after['access']['invariants']['access_sequence'], 900)
        for table in ('projects', 'documents', 'edit_operations', 'queue_pause_operations', 'queue_start_operations', 'queue_start_items'):
            self.assertEqual(before['invariants']['tables'][table], after['invariants']['tables'][table])
        self.assertEqual(before['invariants']['projects'], after['invariants']['projects'])
        self.assertEqual(before['invariants']['documents'], after['invariants']['documents'])
        self.assertNotEqual(before['invariants']['snapshot_hash'], after['invariants']['snapshot_hash'])

    def test_unresolved_history_blocks_overall_report_but_not_acl_migration(self):
        self.insert('translator_comments', file_key='unresolved', unit_id='unit', comment_text='synthetic-secret')
        self.assertIn('unresolved_history_key', self.codes())
        self.assertTrue(self.report()['access']['ready'])
        migrate(self.path, migrations=MIGRATIONS[:26])
        report = self.report()
        self.assertFalse(report['ready'])
        self.assertTrue(report['access']['ready'])
        self.assertEqual(report['invariants']['tables']['translator_comments']['count'], 1)

    def test_retired_catalog_document_without_entries_and_evidence_are_preserved(self):
        self.insert('documents', id='retired-doc', project_id='retired-id', file_key='missing/on/disk.txt')
        self.insert('translator_editor_file_status', project_folder='RetiredFolder', file_key='missing/on/disk.txt')
        self.insert('translator_file_assignments', project_folder='RetiredFolder', file_key='missing/on/disk.txt', user_id=2)
        self.insert('legacy_translation_memory_v3', project_folder='RetiredFolder', source_text='synthetic-private-source',
                    target_text='synthetic-private-target', usage_count=72)
        self.insert('document_baselines', document_id='retired-doc', source_hash='a'*64, recipe_hash='b'*64, snapshot='{}')
        report = self.report()
        self.assertTrue(report['ready'], report['blockers'])
        self.assertEqual(report['invariants']['documents']['count'], 2)
        self.assertEqual(report['invariants']['tables']['translator_editor_entries']['count'], 0)
        original = self.snapshot()
        self.report()
        self.assertEqual(original, self.snapshot())

    def test_exact_unknown_project_and_metadata_storage_mismatches_are_blockers(self):
        self.insert('translator_editor_file_status', project_folder='exactfolder', file_key='nested/file.json')
        self.mutate("UPDATE projects SET metadata='{}',storage_key='wrong' WHERE id='retired-id'")
        codes = self.codes()
        self.assertTrue({'unmapped_project_folder', 'project_metadata_mismatch', 'project_storage_key_mismatch'} <= codes)

    def test_case_and_unicode_project_collisions_are_reported_without_adoption(self):
        self.insert('projects', id='case-id', folder='EXACTFOLDER', storage_key='deliberately-distinct', metadata=None)
        for identity, folder in (('unicode-a', 'Café'), ('unicode-b', 'Cafe\u0301')):
            self.insert('projects', id=identity, folder=folder, storage_key=folder.casefold(), metadata=None)
        original = self.snapshot()
        report = self.report()
        collision = next(item for item in report['blockers'] if item['code'] == 'project_folder_collision')
        self.assertEqual(collision['count'], 4)
        self.assertEqual(original, self.snapshot())

    def test_case_and_unicode_document_collisions_are_reported(self):
        for identity, key in (('case-doc', 'Nested/File.json'), ('unicode-a', 'Café.txt'), ('unicode-b', 'Cafe\u0301.txt')):
            self.insert('documents', id=identity, project_id='active-id', file_key=key)
        self.assertIn('document_file_collision', self.codes())

    def test_status_assignment_and_group_references_require_catalog_document(self):
        self.insert('translator_editor_file_status', project_folder='ExactFolder', file_key='status-only.txt')
        self.insert('translator_file_assignments', project_folder='ExactFolder', file_key='assignment-only.txt', user_id=2)
        self.insert('translator_editor_file_groups', project_folder='ExactFolder', group_name='fixture', file_keys='["group-only.txt"]')
        report = self.report()
        tables = {item['table'] for item in report['blockers'] if item['code'] == 'missing_document_identity'}
        self.assertEqual(tables, {'translator_editor_file_status', 'translator_file_assignments', 'translator_editor_file_groups'})

    def test_portable_file_keys_are_not_normalized_or_guessed(self):
        for key in ('../escape.txt', 'a\\b.txt', 'CON.txt', 'trailing./a.txt', '/absolute.txt', 'empty//part', 'drive:c.txt'):
            with self.subTest(key=key):
                self.mutate('DELETE FROM translation_baselines')
                self.insert('translation_baselines', project_id='active-id', file_key=key, payload='{}')
                self.assertIn('invalid_file_key', self.codes())

    def test_task_and_attachment_existing_entry_must_match_project_file_and_unit(self):
        entry = self.add_entry()
        self.insert('translator_tasks', project_folder='RetiredFolder', title='fixture', entry_id=entry)
        self.insert('translator_editor_attachments', project_folder='ExactFolder', entry_id=entry, file_key='different.txt', filename='fixture.png')
        self.insert('translator_tasks', project_folder='ExactFolder', title='fixture', entry_id=entry, unit_id='wrong-unit')
        report = self.report()
        self.assertIn('entry_destination_mismatch', self.codes(report))
        self.assertTrue(report['access']['ready'])

    def test_historical_notification_missing_targets_are_observed_but_cross_project_is_blocked(self):
        self.insert('translator_editor_notifications', user_id=2, project_folder='ExactFolder', entry_id=999, task_id=999,
                    file_key='deleted.txt', message='synthetic-secret')
        report = self.report()
        self.assertTrue(report['ready'], report['blockers'])
        self.assertIn('historical_target_missing', self.codes(report, observations=True))
        task = self.insert('translator_tasks', project_folder='RetiredFolder', title='fixture')
        self.insert('translator_editor_notifications', user_id=2, project_folder='ExactFolder', task_id=task, message='fixture')
        self.assertIn('task_destination_mismatch', self.codes())

    def test_historical_task_missing_target_is_preserved_for_v29_detach(self):
        self.insert('translator_tasks', project_folder='ExactFolder', title='historical',
                    entry_id=999, file_key='deleted.txt', unit_id='original-label')
        before = self.snapshot()
        report = self.report()
        self.assertTrue(report['ready'], report['blockers'])
        self.assertIn('historical_target_missing', self.codes(report, observations=True))
        self.assertEqual(self.snapshot(), before)

    def test_cleanup_and_completed_attachment_tombstones_do_not_recreate_targets(self):
        self.insert('attachment_cleanup', project_folder='RetiredFolder', entry_id=999, filename='fixture.png')
        self.insert('attachment_operations', actor_key='user:2', operation_id='completed', fingerprint='unchanged',
                    project_id='retired-id', entry_id=999, project_folder='RetiredFolder', file_key='deleted.txt', filename='fixture.png',
                    kind='upload', state='complete', result='{}', created_at=1)
        original = self.snapshot()
        report = self.report()
        self.assertTrue(report['ready'], report['blockers'])
        self.assertIn('historical_target_missing', self.codes(report, observations=True))
        self.assertEqual(original, self.snapshot())
        self.mutate("UPDATE attachment_operations SET state='pending'")
        self.assertIn('missing_entry_identity', self.codes())

    def test_malformed_cleanup_and_attachment_filenames_block(self):
        self.insert('attachment_cleanup', project_folder='ExactFolder', entry_id=0, filename='../secret')
        self.insert('attachment_operations', actor_key='user:2', operation_id='fixture', fingerprint='unchanged',
                    project_id='active-id', entry_id=999, project_folder='ExactFolder', file_key='nested/file.json', filename='nested/file.png',
                    kind='upload', state='complete', result='{}', created_at=1)
        self.assertTrue({'invalid_cleanup_provenance', 'invalid_attachment_location'} <= self.codes())

    def test_encoded_history_and_editor_comment_sentinel_are_checked_separately(self):
        entry = self.add_entry()
        self.insert('translator_comments', file_key='__editor__', unit_id=str(entry), comment_text='fixture')
        self.insert('translator_edit_history', file_key='ExactFolder/nested/file.json', unit_id='historic-unit', new_text='fixture')
        self.assertTrue(self.report()['ready'])
        self.insert('translator_comments', file_key='__editor__', unit_id='999', comment_text='fixture')
        self.insert('translator_edit_history', file_key='UnknownFolder/nested/file.json', unit_id='unit', new_text='fixture')
        self.assertTrue({'unresolved_editor_comment', 'unmapped_project_folder'} <= self.codes())

    def test_malformed_json_and_unhashable_nested_id_are_safe_blockers(self):
        self.mutate("UPDATE edit_operations SET result='{synthetic-secret'")
        self.insert('edit_outbox', id='event-fixture', project_id='active-id', payload=json.dumps({
            'project_id': ['synthetic-secret'], 'entry': {'document_id': {}, 'file_key': ['bad']}}))
        original = self.snapshot()
        report = self.report()
        self.assertTrue({'invalid_relation_json', 'missing_project_identity', 'missing_nested_document'} <= self.codes(report))
        self.assertNotIn('synthetic-secret', json.dumps(report))
        self.assertEqual(original, self.snapshot())

    def test_outbox_nested_destinations_and_receipt_existing_targets_must_match(self):
        entry = self.add_entry()
        self.insert('edit_outbox', id='event-fixture', project_id='active-id', payload=json.dumps({
            'project_id': 'active-id', 'entry': {'project_folder': 'RetiredFolder', 'entry_id': entry, 'file_key': 'nested/file.json'}}))
        self.assertTrue({'nested_project_mismatch', 'nested_target_mismatch'} <= self.codes())

    def test_document_plan_payload_must_match_its_document_fk(self):
        self.insert('document_import_plans', id='plan-one', actor_key='user:2', document_id='document-id', payload=json.dumps({
            'project_id': 'retired-id', 'document_id': 'document-id', 'file_key': 'different.txt'}))
        self.assertTrue({'nested_project_mismatch', 'nested_document_mismatch'} <= self.codes())

    def test_queue_manifest_shapes_and_hashes_block_without_regeneration(self):
        with connect(self.path) as conn:
            scope = json.loads(conn.execute('SELECT scope FROM queue_start_items').fetchone()[0])
        for changed in (dict(scope, source_hash='invalid'), dict(scope, action='resume', revision=0), {key: value for key, value in scope.items() if key != 'metadata_revision'}):
            with self.subTest(scope=changed):
                self.mutate('UPDATE queue_start_items SET scope=?', (json.dumps(changed),))
                original = self.snapshot()
                self.assertIn('invalid_queue_manifest', self.codes())
                self.assertEqual(original, self.snapshot())

    def test_queue_predecessor_destination_and_started_job_must_match_existing_identity(self):
        self.insert('documents', id='retired-doc', project_id='retired-id', file_key='retired.txt')
        self.add_job(project='retired-id', folder='RetiredFolder', key='retired.txt')
        with connect(self.path) as conn:
            scope = json.loads(conn.execute('SELECT scope FROM queue_start_items').fetchone()[0])
        scope.update(action='resume', job_id='job-one', revision=0)
        self.mutate("UPDATE queue_start_items SET scope=?,job_id='nonexistent'", (json.dumps(scope),))
        self.assertTrue({'queue_predecessor_mismatch', 'missing_job_identity'} <= self.codes())

    def test_batch_request_destination_and_retention_removed_request_are_distinct(self):
        self.add_job()
        self.insert('translation_batches', id='batch-one', job_id='job-one', position=0, snapshot=json.dumps({
            'request': {'project_id': 'retired-id', 'file_key': 'nested/file.json'}}), state='applied', operation_id='batch-op', unit_count=0)
        self.assertIn('batch_request_destination_mismatch', self.codes())
        self.mutate("UPDATE translation_batches SET snapshot='{}'")
        report = self.report()
        self.assertTrue(report['ready'], report['blockers'])
        self.assertEqual(report['invariants']['tables']['translation_batches']['count'], 1)

    def test_preimport_baseline_does_not_need_artificial_document(self):
        self.insert('translation_baselines', project_id='active-id', file_key='not-imported.txt', payload='{}')
        original = self.snapshot()
        self.assertTrue(self.report()['ready'])
        self.assertEqual(original, self.snapshot())

    def test_deleted_receipt_actors_and_targets_are_observed_without_new_fk(self):
        self.mutate("UPDATE edit_operations SET actor_key='user:999'")
        self.mutate('UPDATE queue_pause_operations SET actor_id=999')
        self.insert('comment_operations', actor_key='guest:synthetic-namespace', operation_id='old-comment', fingerprint='unchanged', comment_id=999)
        report = self.report()
        self.assertTrue(report['ready'], report['blockers'])
        self.assertTrue({'historical_actor_missing', 'historical_target_missing'} <= self.codes(report, observations=True))
        self.mutate("UPDATE edit_operations SET actor_key='unowned-actor'")
        self.assertIn('invalid_actor_identity', self.codes())

    def test_v26_foreign_key_corruption_blocks_overall_and_access_scope(self):
        migrate(self.path, migrations=MIGRATIONS[:26])
        self.mutate("UPDATE translator_project_access SET user_id=999,project_id='missing-id' WHERE id=7", unsafe=True)
        report = self.report()
        self.assertFalse(report['ready'])
        self.assertFalse(report['access']['ready'])
        self.assertEqual(report['checks']['foreign_keys'], 'failed')
        self.assertTrue({'missing_acl_user', 'missing_project_identity', 'foreign_key_violation'} <= self.codes(report))

    def test_partial_newer_ledgers_and_changed_schema_return_safe_reports(self):
        self.mutate("CREATE TABLE synthetic_secret_extension(private TEXT)")
        self.mutate("ALTER TABLE projects RENAME COLUMN metadata TO private_metadata")
        self.mutate('DELETE FROM schema_migrations WHERE version=17')
        original = self.snapshot()
        report = self.report()
        self.assertTrue({'unsupported_extension_table', 'unsupported_host_columns', 'unsupported_ledger'} <= self.codes(report))
        self.assertNotIn('synthetic_secret_extension', json.dumps(report))
        self.assertNotIn('private_metadata', json.dumps(report))
        self.assertEqual(original, self.snapshot())
        self.mutate('DROP TABLE translator_comments')
        self.assertIn('missing_host_table', self.codes())

    def test_snapshot_transaction_remains_stable_while_another_connection_writes(self):
        with connect(self.path) as reader:
            reader.execute('PRAGMA query_only=ON')
            reader.execute('BEGIN')
            before = identity_preflight(reader)
            self.insert('translator_comments', file_key='unresolved', unit_id='unit', comment_text='fixture')
            self.assertEqual(before, identity_preflight(reader))
        self.assertNotEqual(before['invariants']['snapshot_hash'], self.report()['invariants']['snapshot_hash'])

    def test_large_conflict_counts_are_complete_while_hash_samples_are_bounded(self):
        with connect(self.path) as conn:
            conn.executemany("INSERT INTO translator_comments(file_key,unit_id,comment_text) VALUES ('unresolved',?,?)",
                             [(str(index), 'synthetic-secret-' + str(index)) for index in range(150)])
        report = self.report()
        issue = next(item for item in report['blockers'] if item['code'] == 'unresolved_history_key')
        self.assertEqual(issue['count'], 150)
        self.assertEqual(len(issue['row_hashes']), 100)
        self.assertEqual(report['invariants']['tables']['translator_comments']['count'], 150)

    def test_membership_order_and_nonrelation_values_change_hash_without_changing_ids(self):
        self.insert('documents', id='second-doc', project_id='active-id', file_key='second.txt')
        self.insert('translator_editor_file_groups', project_folder='ExactFolder', group_name='fixture', file_keys='["nested/file.json","second.txt"]')
        before = self.report()
        self.mutate("UPDATE translator_editor_file_groups SET file_keys='[\"second.txt\",\"nested/file.json\"]'")
        after = self.report()
        self.assertTrue(after['ready'])
        old, new = before['invariants']['tables']['translator_editor_file_groups'], after['invariants']['tables']['translator_editor_file_groups']
        self.assertEqual(old['count'], new['count'])
        self.assertEqual(old['ids_hash'], new['ids_hash'])
        self.assertNotEqual(old['rows_hash'], new['rows_hash'])


if __name__ == '__main__':
    unittest.main()
