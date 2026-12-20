"""V27 upgrade/crash/retry evidence on isolated synthetic V26 databases."""
from dataclasses import replace
from hashlib import sha256
import json
from itertools import permutations
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scriptneko.adapters.editing import Editing
from scriptneko.adapters.persistence.document_identity_schema import document_identity_preflight
from scriptneko.adapters.persistence.edits import EditUnitOfWork
from scriptneko.adapters.persistence.legacy_schema import SCHEMA
from scriptneko.adapters.persistence.migrations import MIGRATIONS, MigrationError, migrate, statements
from scriptneko.adapters.persistence.module_access_schema import module_access
from scriptneko.adapters.persistence.project_identity_migration import identity_preflight
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.services.edits import Actor, Edit, EditService


V27_MIGRATIONS = MIGRATIONS[:27]


class DocumentIdentityMigrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'synthetic.db'
        self.assertEqual(migrate(self.path, migrations=MIGRATIONS[:26]), 26)
        self.operation = 'historical-edit-operation'
        self.edit = Edit('active-id', 'document-id', 7, 2, {'target_text': 'historical translation'})
        self.fingerprint = sha256(json.dumps({'surface': 'editor', 'edits': [self.edit.__dict__]},
                                            sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        with connect(self.path) as conn:
            conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'synthetic-admin','fixture','admin')")
            conn.executemany('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',
                             [('active-id', 'ExactFolder', 'exactfolder', json.dumps({'folder': 'ExactFolder'})),
                              ('retired-id', 'RetiredFolder', 'retiredfolder', None)])
            conn.executemany('INSERT INTO documents(id,project_id,file_key) VALUES (?,?,?)',
                             [('document-id', 'active-id', 'nested/file.json'),
                              ('retired-document', 'retired-id', 'old/file.json'),
                              ('no-current-entry', 'active-id', 'history.json')])
            conn.execute("""INSERT INTO translator_editor_entries(id,project_folder,file_key,unit_id,source_text,target_text,speaker,
                unit_order,last_edited_by,last_modified,is_locked,last_edited_ip,lock_note,entry_status,revision)
                VALUES (7,'ExactFolder','nested/file.json','external-key','synthetic source','current translation','speaker',
                5,1,'2001-02-03 04:05:06',0,'synthetic-ip',NULL,'edited',7),
                (9,'RetiredFolder','old/file.json','retired-unit',NULL,NULL,NULL,2,NULL,NULL,1,NULL,'locked','approved',12),
                (900,'ExactFolder','nested/file.json','deleted',NULL,NULL,NULL,0,NULL,NULL,0,NULL,NULL,'untranslated',0)""")
            conn.execute('DELETE FROM translator_editor_entries WHERE id=900')
            conn.execute("""INSERT INTO translator_editor_history(id,entry_id,user_id,old_text,new_text,edited_at,ip_address,
                revision,operation_id,changes,old_source_text,new_source_text) VALUES
                (22,7,1,'old text','current translation','2000-01-01','synthetic-ip',7,'historical-operation','{"target_text":"current translation"}',NULL,'synthetic source')""")
            conn.execute("INSERT INTO translator_editor_attachments(id,entry_id,project_folder,file_key,filename,user_id,created_at) VALUES (23,7,'ExactFolder','nested/file.json','synthetic.png',1,'2000-01-01')")
            conn.execute("""INSERT INTO translator_comments(id,file_key,unit_id,user_id,comment_text,created_at) VALUES
                (31,'__editor__','7',1,'editor comment','2000-01-01'),
                (32,'ExactFolder/history.json','missing current unit',NULL,'review comment','2000-01-02'),
                (33,'RetiredFolder/old/file.json','retired-unit',1,'retired comment',NULL),
                (950,'ExactFolder/history.json','deleted',NULL,'deleted comment',NULL)""")
            conn.execute('DELETE FROM translator_comments WHERE id=950')
            conn.execute("INSERT INTO translator_edit_history(id,file_key,unit_id,user_id,old_text,new_text,edited_at,ip_address) VALUES (41,'ExactFolder/history.json','missing current unit',1,NULL,'historical review','2000-01-01','synthetic-ip'),(980,'ExactFolder/history.json','deleted',NULL,NULL,'deleted',NULL,NULL)")
            conn.execute('DELETE FROM translator_edit_history WHERE id=980')
            conn.execute("INSERT INTO comment_operations(actor_key,operation_id,fingerprint,comment_id) VALUES ('user:1','comment-operation','unchanged fingerprint',31)")
            self.snapshot_entry = dict(conn.execute('SELECT * FROM translator_editor_entries WHERE id=7').fetchone())
            self.snapshot_entry.update(target_text='historical translation', revision=3, last_modified='1999-01-01',
                                       project_id='active-id', document_id='document-id')
            result = {'success': True, 'entries': [self.snapshot_entry], 'operation_id': self.operation}
            conn.execute('INSERT INTO edit_operations(actor_key,operation_id,fingerprint,result) VALUES (?,?,?,?)',
                         ('user:1', self.operation, self.fingerprint, json.dumps(result)))
            event = {'event_id': 'pending-event', 'project_id': 'active-id', 'document_id': 'document-id', 'entry_id': 7,
                     'source': 'synthetic source', 'text': 'historical translation', 'changes': {'target_text': 'historical translation'},
                     'user_id': 1, 'surface': 'editor', 'operation_id': self.operation, 'revision': 3, 'entry': self.snapshot_entry,
                     'source_locale': 'en', 'target_locale': 'pl'}
            conn.execute('INSERT INTO edit_outbox(id,project_id,payload,attempts) VALUES (?,?,?,?)',
                         ('pending-event', 'active-id', json.dumps(event), 4))
            event['event_id'] = 'delivered-event'
            conn.execute('INSERT INTO edit_outbox(id,project_id,payload,delivered_at,attempts) VALUES (?,?,?,?,?)',
                         ('delivered-event', 'active-id', json.dumps(event), '2001-01-01', 2))
            conn.execute("INSERT INTO event_deliveries(event_id,receiver,delivered_at,attempts,next_run,error_code) VALUES ('pending-event','export',NULL,4,900,'synthetic-error'),('pending-event','plugin','2000-01-01',2,0,NULL),('delivered-event','export','2001-01-01',2,0,NULL)")

    def snapshot(self):
        with connect(self.path) as conn:
            return list(conn.iterdump())

    def rows(self, conn, table):
        return [dict(row) for row in conn.execute('SELECT * FROM ' + table)]

    def block(self, code):
        original = self.snapshot()
        with connect(self.path) as conn:
            report = document_identity_preflight(conn)
        self.assertFalse(report['ready'])
        self.assertIn(code, {issue['code'] for issue in report['blockers']})
        self.assertNotIn('synthetic source', json.dumps(report))
        with self.assertRaises(MigrationError) as error:
            migrate(self.path, migrations=V27_MIGRATIONS)
        self.assertIn('reconcile', str(error.exception))
        self.assertEqual(self.snapshot(), original)

    def test_fresh_schema_fk_check_variants_and_no_identity_trigger(self):
        path = self.path.with_name('fresh.db')
        self.assertEqual(migrate(path, migrations=V27_MIGRATIONS), 27)
        self.assertEqual(migrate(path, migrations=V27_MIGRATIONS), 0)
        with connect(path) as conn:
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.assertIsNone(conn.execute("SELECT 1 FROM sqlite_master WHERE name='editor_document_identity'").fetchone())
            columns = {row['name']: row for row in conn.execute('PRAGMA table_info(translator_editor_entries)')}
            self.assertNotIn('project_folder', columns)
            self.assertNotIn('file_key', columns)
            self.assertEqual(columns['document_id']['notnull'], 1)

    def test_ids_original_values_children_sequences_clock_and_retired_catalog_survive(self):
        unchanged = ('projects', 'documents', 'translator_editor_history', 'translator_editor_attachments',
                     'comment_operations', 'event_deliveries', 'dialogue_query_clock', 'attachment_cleanup')
        with connect(self.path) as conn:
            before = {table: self.rows(conn, table) for table in unchanged}
            original = self.rows(conn, 'translator_editor_entries')
            report = document_identity_preflight(conn)
            self.assertTrue(report['ready'], report)
        self.assertEqual(migrate(self.path, migrations=V27_MIGRATIONS), 1)
        with connect(self.path) as conn:
            for table in unchanged:
                self.assertEqual(self.rows(conn, table), before[table], table)
            entries = self.rows(conn, 'translator_editor_entries')
            for old, current in zip(original, entries, strict=True):
                expected = {key: value for key, value in old.items() if key not in ('project_folder', 'file_key')}
                expected['document_id'] = 'document-id' if old['id'] == 7 else 'retired-document'
                self.assertEqual(current, expected)
            comments = self.rows(conn, 'translator_comments')
            self.assertEqual((comments[0]['kind'], comments[0]['entry_id'], comments[0]['document_id'], comments[0]['unit_id']), ('editor', 7, None, None))
            self.assertEqual((comments[1]['kind'], comments[1]['entry_id'], comments[1]['document_id'], comments[1]['unit_id']), ('review', None, 'no-current-entry', 'missing current unit'))
            for table, high in (('translator_editor_entries', 900), ('translator_comments', 950), ('translator_edit_history', 980)):
                self.assertEqual(conn.execute('SELECT seq FROM sqlite_sequence WHERE name=?', (table,)).fetchone()[0], high)
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        upgraded = self.snapshot()
        self.assertEqual(migrate(self.path, migrations=V27_MIGRATIONS), 0)
        self.assertEqual(self.snapshot(), upgraded)

    def test_lost_ack_retry_returns_original_snapshot_without_reapplying(self):
        migrate(self.path, migrations=V27_MIGRATIONS)
        before = self.snapshot()
        # Receipt replay uses today's service, whose policy reads need V64
        # lookup tables. They are empty compatibility aids, never an upgrade
        # of this V27 fixture, and the complete historical dump must survive.
        with connect(self.path) as conn:
            module_access(conn, None)
        service = EditService(lambda **kwargs: EditUnitOfWork(self.path, **kwargs))
        try:
            result = service.apply(Actor(1), [self.edit], self.operation, surface='editor')
        finally:
            with connect(self.path) as conn:
                for table in ('module_access_operations', 'project_module_access', 'account_module_access'):
                    conn.execute('DROP TABLE ' + table)
        expected = dict(self.snapshot_entry)
        expected.pop('project_folder')
        self.assertEqual(result, {'success': True, 'entries': [expected], 'operation_id': self.operation})
        self.assertEqual(result['entries'][0]['revision'], 3)
        self.assertEqual(result['entries'][0]['target_text'], 'historical translation')
        self.assertEqual(self.snapshot(), before)

    def test_outbox_original_snapshot_and_pending_delivery_state_survive(self):
        with connect(self.path) as conn:
            before = {row['id']: row for row in self.rows(conn, 'edit_outbox')}
            deliveries = self.rows(conn, 'event_deliveries')
        migrate(self.path, migrations=V27_MIGRATIONS)
        with connect(self.path) as conn:
            for row in self.rows(conn, 'edit_outbox'):
                old = before[row['id']]
                self.assertEqual({k: v for k, v in row.items() if k != 'payload'}, {k: v for k, v in old.items() if k != 'payload'})
                event = json.loads(row['payload'])
                snapshot = event['entry']
                self.assertNotIn('project_folder', snapshot)
                self.assertEqual(snapshot['folder'], 'ExactFolder')
                self.assertEqual(snapshot['revision'], 3)
                self.assertEqual(snapshot['target_text'], 'historical translation')
                self.assertEqual(event['event_id'], row['id'])
            self.assertEqual(self.rows(conn, 'event_deliveries'), deliveries)

    def test_constraints_reject_bad_comment_variants_orphan_and_catalog_deletion(self):
        migrate(self.path, migrations=V27_MIGRATIONS)
        with connect(self.path) as conn:
            for sql in (
                "INSERT INTO translator_editor_entries(document_id,unit_id) VALUES ('missing','u')",
                "INSERT INTO translator_editor_entries(document_id,unit_id) VALUES ('document-id','external-key')",
                "INSERT INTO translator_comments(kind,entry_id,comment_text) VALUES ('review',7,'bad')",
                "INSERT INTO translator_comments(kind,document_id,unit_id,comment_text) VALUES ('editor','document-id','u','bad')",
                "INSERT INTO translator_comments(kind,entry_id,comment_text) VALUES ('editor',999,'bad')",
                "INSERT INTO translator_comments(kind,document_id,unit_id,comment_text) VALUES ('review','missing','u','bad')",
                "DELETE FROM translator_editor_entries WHERE id=7",
                "DELETE FROM documents WHERE id='retired-document'",
                "DELETE FROM documents WHERE id='no-current-entry'",
            ):
                with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(sql)
            conn.execute('DELETE FROM translator_users WHERE id=1')
            self.assertTrue(all(row['user_id'] is None for row in self.rows(conn, 'translator_comments')))

    def test_readonly_report_is_deterministic(self):
        before = self.snapshot()
        with connect(self.path) as conn:
            conn.execute('PRAGMA query_only=ON')
            conn.execute('BEGIN')
            first = document_identity_preflight(conn)
            self.assertEqual(first, document_identity_preflight(conn))
            self.assertTrue(first['ready'])
        self.assertEqual(self.snapshot(), before)

    def test_missing_document_and_exact_case_mismatch_block(self):
        for key in ('missing.json', 'nested/File.json'):
            with self.subTest(key=key):
                with connect(self.path) as conn:
                    conn.execute('UPDATE translator_editor_entries SET file_key=? WHERE id=7', (key,))
                self.block('missing_document_identity')

    def test_unknown_folder_never_creates_or_revives_project(self):
        with connect(self.path) as conn:
            conn.execute("UPDATE translator_editor_entries SET project_folder='exactfolder' WHERE id=7")
        self.block('unmapped_project_folder')

    def test_case_and_unicode_document_collision_block(self):
        with connect(self.path) as conn:
            conn.execute("INSERT INTO documents VALUES ('colliding','active-id','nested/File.json')")
        self.block('document_file_collision')
        with connect(self.path) as conn:
            conn.execute("DELETE FROM documents WHERE id='colliding'")
            conn.executemany('INSERT INTO documents VALUES (?,?,?)',
                             [('unicode-one', 'active-id', 'café.json'), ('unicode-two', 'active-id', 'cafe\u0301.json')])
        self.block('document_file_collision')

    def test_orphan_editor_sentinel_and_malformed_review_block(self):
        for key, unit, expected in (('__editor__', '999', 'unresolved_editor_comment'),
                                    ('__editor__', '07', 'unresolved_editor_comment'),
                                    ('missing-encoded-folder', 'unit', 'unresolved_history_key')):
            with self.subTest(key=key, unit=unit):
                with connect(self.path) as conn:
                    conn.execute('UPDATE translator_comments SET file_key=?,unit_id=? WHERE id=31', (key, unit))
                self.block(expected)

    def test_unknown_schema_trigger_index_view_and_inbound_fk_block_preserving_data(self):
        extensions = (
            ('ALTER TABLE translator_editor_entries ADD COLUMN unknown TEXT', 'unsupported_document_schema'),
            ('CREATE TRIGGER custom_entry AFTER UPDATE ON translator_editor_entries BEGIN SELECT NEW.target_text; END', 'unsupported_document_extensions'),
            ('CREATE INDEX custom_entry_index ON translator_editor_entries(target_text)', 'unsupported_document_extensions'),
            ('CREATE VIEW custom_entry_view AS SELECT * FROM translator_editor_entries', 'unsupported_document_dependents'),
            ('CREATE TABLE custom_reference(id INTEGER PRIMARY KEY,entry_id REFERENCES translator_editor_entries(id))', 'unsupported_document_dependents'),
        )
        for sql, code in extensions:
            with self.subTest(sql=sql):
                backup = self.path.with_name('fixture-backup.db')
                with connect(self.path) as conn, connect(backup) as target:
                    conn.backup(target)
                with connect(self.path) as conn:
                    conn.execute(sql)
                self.block(code)
                with connect(backup) as source, connect(self.path) as target:
                    source.backup(target)

    def test_changed_known_trigger_is_not_silently_replaced(self):
        with connect(self.path) as conn:
            conn.execute('DROP TRIGGER query_clock_translator_editor_entries_update')
            conn.execute('CREATE TRIGGER query_clock_translator_editor_entries_update AFTER UPDATE ON translator_editor_entries BEGIN SELECT 1; END')
        self.block('unsupported_document_schema')

    def test_snapshot_identity_mismatch_unknown_fields_and_invalid_json_block(self):
        for mutation, code in (({'document_id': 'retired-document'}, 'snapshot_identity_mismatch'),
                               ({'unknown': 'data'}, 'unsupported_entry_snapshot')):
            with self.subTest(mutation=mutation):
                value = {'success': True, 'entries': [dict(self.snapshot_entry, **mutation)], 'operation_id': self.operation}
                with connect(self.path) as conn:
                    conn.execute('UPDATE edit_operations SET result=?', (json.dumps(value),))
                self.block(code)
        with connect(self.path) as conn:
            conn.execute("UPDATE edit_operations SET result='{' ")
        self.block('unsupported_edit_receipt')

    def test_snapshot_deleted_current_entry_maps_known_document_without_replacement(self):
        value = dict(self.snapshot_entry, id=55, unit_id='deleted historical unit', revision=1, target_text='deleted historical text')
        result = {'success': True, 'entries': [value], 'operation_id': self.operation}
        with connect(self.path) as conn:
            conn.execute('UPDATE edit_operations SET result=?', (json.dumps(result),))
        migrate(self.path, migrations=V27_MIGRATIONS)
        with connect(self.path) as conn:
            receipt = json.loads(conn.execute('SELECT result FROM edit_operations').fetchone()[0])
            self.assertEqual(receipt['entries'][0]['id'], 55)
            self.assertEqual(receipt['entries'][0]['target_text'], 'deleted historical text')
            self.assertEqual(receipt['entries'][0]['document_id'], 'document-id')

    def test_failure_after_copy_and_after_parent_drop_rollback_restart(self):
        before = self.snapshot()
        real_execute = sqlite3.Connection.execute
        for trigger_sql in ('DROP TABLE translator_editor_entries', 'ALTER TABLE translator_editor_entries_v27 RENAME'):
            def fail(conn, sql, *args):
                if sql.startswith(trigger_sql):
                    raise RuntimeError('synthetic interruption')
                return real_execute(conn, sql, *args)
            with self.subTest(trigger=trigger_sql), patch('scriptneko.adapters.persistence.sqlite.Connection.execute', fail):
                with self.assertRaisesRegex(RuntimeError, 'synthetic interruption'):
                    migrate(self.path, migrations=V27_MIGRATIONS)
            self.assertEqual(self.snapshot(), before)
        self.assertEqual(migrate(self.path, migrations=V27_MIGRATIONS), 1)
        self.assertEqual(migrate(self.path, migrations=V27_MIGRATIONS), 0)

    def test_failure_before_commit_rolls_back_receipts_children_and_ledger(self):
        before = self.snapshot()
        def fail_after(conn, path):
            MIGRATIONS[26].apply(conn, path)
            raise KeyboardInterrupt('synthetic interruption before commit')
        registry = (*MIGRATIONS[:26], replace(MIGRATIONS[26], apply=fail_after))
        with self.assertRaises(KeyboardInterrupt):
            migrate(self.path, migrations=registry)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(migrate(self.path, migrations=V27_MIGRATIONS), 1)

    def test_actual_process_death_rolls_back_and_restart_migrates_once(self):
        before = self.snapshot()
        code = '''
from dataclasses import replace
import os,sys
from scriptneko.adapters.persistence.migrations import MIGRATIONS,migrate
def crash(conn,path):
    MIGRATIONS[26].apply(conn,path)
    os._exit(27)
migrate(sys.argv[1],migrations=(*MIGRATIONS[:26],replace(MIGRATIONS[26],apply=crash)))
'''
        result = subprocess.run([sys.executable, '-c', code, str(self.path)], check=False, capture_output=True)
        self.assertEqual(result.returncode, 27, result.stderr.decode())
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(migrate(self.path, migrations=V27_MIGRATIONS), 1)
        self.assertEqual(migrate(self.path, migrations=V27_MIGRATIONS), 0)

    def test_v26_backup_keeps_independent_schema_and_original_receipts(self):
        backup = self.path.with_name('before-v27.db')
        before = self.snapshot()
        with connect(self.path) as source, connect(backup) as target:
            source.backup(target)
        migrate(self.path, migrations=V27_MIGRATIONS)
        with connect(backup) as conn:
            self.assertEqual(list(conn.iterdump()), before)
            self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0], 26)
            self.assertEqual(json.loads(conn.execute('SELECT result FROM edit_operations').fetchone()[0])['entries'][0], self.snapshot_entry)

    def test_sequence_highwater_after_all_rows_deleted(self):
        with connect(self.path) as conn:
            conn.execute('DELETE FROM translator_comments')
            conn.execute('DELETE FROM translator_edit_history')
            conn.execute('DELETE FROM translator_editor_entries')
        migrate(self.path, migrations=V27_MIGRATIONS)
        with connect(self.path) as conn:
            self.assertGreater(conn.execute("INSERT INTO translator_editor_entries(document_id,unit_id) VALUES ('document-id','new')").lastrowid, 900)
            self.assertGreater(conn.execute("INSERT INTO translator_comments(kind,document_id,unit_id,comment_text) VALUES ('review','document-id','new','new')").lastrowid, 950)
            self.assertGreater(conn.execute("INSERT INTO translator_edit_history(document_id,unit_id,new_text) VALUES ('document-id','new','new')").lastrowid, 980)

    def test_v27_complete_preflight_is_readonly_and_uses_canonical_documents(self):
        migrate(self.path, migrations=V27_MIGRATIONS)
        before = self.snapshot()
        with connect(self.path) as conn:
            conn.execute('PRAGMA query_only=ON')
            conn.execute('BEGIN')
            report = identity_preflight(conn)
            self.assertEqual(report, identity_preflight(conn))
            self.assertTrue(report['ready'], report['blockers'])
            self.assertEqual(report['source_schema'], 27)
            self.assertEqual(report['invariants']['tables']['translator_editor_entries']['count'], 2)
            self.assertEqual(report['invariants']['projects']['retired_count'], 1)
        self.assertEqual(self.snapshot(), before)

    def test_complete_preflight_retains_v25_v26_offline_inspection(self):
        for version in (25, 26):
            with self.subTest(version=version):
                path = self.path.with_name('historical-v' + str(version) + '.db')
                migrate(path, migrations=MIGRATIONS[:version])
                with connect(path) as conn:
                    report = identity_preflight(conn)
                    self.assertTrue(report['ready'], report['blockers'])
                    self.assertEqual(report['source_schema'], version)

    def test_v27_preflight_flags_stale_snapshot_alias_and_id_mismatch(self):
        migrate(self.path, migrations=V27_MIGRATIONS)
        with connect(self.path) as conn:
            receipt = json.loads(conn.execute('SELECT result FROM edit_operations').fetchone()[0])
            receipt['entries'][0]['project_folder'] = 'ExactFolder'
            receipt['entries'][0]['document_id'] = 'retired-document'
            conn.execute('UPDATE edit_operations SET result=?', (json.dumps(receipt),))
            report = identity_preflight(conn)
            codes = {issue['code'] for issue in report['blockers']}
            self.assertIn('unsupported_entry_snapshot', codes)
            self.assertIn('nested_document_mismatch', codes)

    def test_v27_preflight_checks_editor_variant_without_encoded_sentinel(self):
        migrate(self.path, migrations=V27_MIGRATIONS)
        with connect(self.path) as conn:
            conn.execute('PRAGMA ignore_check_constraints=ON')
            conn.execute("UPDATE translator_comments SET document_id='document-id' WHERE kind='editor'")
            report = identity_preflight(conn)
            self.assertIn('unresolved_editor_comment', {issue['code'] for issue in report['blockers']})

    def test_v27_preflight_checks_attachment_entry_destination_from_document_fk(self):
        migrate(self.path, migrations=V27_MIGRATIONS)
        with connect(self.path) as conn:
            conn.execute("UPDATE translator_editor_attachments SET project_folder='RetiredFolder',file_key='old/file.json' WHERE id=23")
            report = identity_preflight(conn)
            self.assertIn('entry_destination_mismatch', {issue['code'] for issue in report['blockers']})

    def test_malformed_historical_snapshot_values_and_event_envelope_block(self):
        receipt = {'success': True, 'entries': [dict(self.snapshot_entry, source_text={'unexpected': 'structure'})], 'operation_id': self.operation}
        with connect(self.path) as conn:
            conn.execute('UPDATE edit_operations SET result=?', (json.dumps(receipt),))
        self.block('invalid_entry_snapshot')
        with connect(self.path) as conn:
            receipt['entries'][0] = self.snapshot_entry
            conn.execute('UPDATE edit_operations SET result=?', (json.dumps(receipt),))
            event = json.loads(conn.execute("SELECT payload FROM edit_outbox WHERE id='pending-event'").fetchone()[0])
            event['entry']['project_id'] = 'retired-id'
            conn.execute("UPDATE edit_outbox SET payload=? WHERE id='pending-event'", (json.dumps(event),))
        self.block('snapshot_identity_mismatch')

    def test_pending_event_delivers_original_snapshot_once_after_migration(self):
        migrate(self.path, migrations=V27_MIGRATIONS)
        observed = []
        adapter = Editing(lambda **kwargs: EditUnitOfWork(self.path, **kwargs), None, observed.append)
        adapter.receivers = lambda: {'export': observed.append, 'plugin': observed.append}
        adapter.deliver(force=True)
        self.assertEqual(len(observed), 1)
        self.assertEqual(observed[0]['event_id'], 'pending-event')
        self.assertEqual(observed[0]['entry']['target_text'], 'historical translation')
        self.assertEqual(observed[0]['entry']['revision'], 3)
        self.assertEqual(observed[0]['entry']['folder'], 'ExactFolder')
        adapter.deliver(force=True)
        self.assertEqual(len(observed), 1)
        with connect(self.path) as conn:
            event = conn.execute("SELECT attempts,delivered_at FROM edit_outbox WHERE id='pending-event'").fetchone()
            self.assertEqual(event['attempts'], 5)
            self.assertIsNotNone(event['delivered_at'])

    def test_receipt_update_extension_trigger_is_rejected_before_write(self):
        with connect(self.path) as conn:
            conn.execute("CREATE TRIGGER custom_receipt_update AFTER UPDATE ON edit_operations BEGIN UPDATE edit_operations SET fingerprint='changed' WHERE operation_id=NEW.operation_id; END")
        self.block('unsupported_document_extensions')

    def test_invalid_partial_and_newer_ledger_block_preflight(self):
        with connect(self.path) as conn:
            conn.execute('DELETE FROM schema_migrations WHERE version=26')
            self.assertIn('unsupported_ledger', {issue['code'] for issue in document_identity_preflight(conn)['blockers']})
            conn.execute('INSERT INTO schema_migrations(version,name) VALUES (26,?)', (MIGRATIONS[25].name,))
            conn.execute("INSERT INTO schema_migrations(version,name) VALUES (27,'unknown-newer-schema')")
            self.assertIn('unsupported_ledger', {issue['code'] for issue in document_identity_preflight(conn)['blockers']})

    def test_project_case_and_unicode_collisions_block(self):
        with connect(self.path) as conn:
            conn.execute("INSERT INTO projects(id,folder,storage_key) VALUES ('colliding-project','EXACTFOLDER','distinct synthetic key')")
        self.block('project_folder_collision')

    def legacy_fixture(self, name, additions):
        path = self.path.with_name(name + '.db')
        with connect(path) as conn:
            statements(conn, SCHEMA)
            for definition in additions:
                conn.execute('ALTER TABLE translator_editor_entries ADD COLUMN ' + definition)
            conn.execute("""INSERT INTO translator_editor_entries(id,project_folder,file_key,unit_id,source_text,target_text)
                VALUES (42,'HistoricalFolder','file.json','historical-unit','source','existing translation')""")
        return path

    def test_pre_v1_explicit_status_upgrades_to_v27_without_backfill(self):
        path = self.legacy_fixture('explicit-status', ["entry_status TEXT DEFAULT 'untranslated'"])
        self.assertEqual(migrate(path, migrations=V27_MIGRATIONS), 27)
        with connect(path) as conn:
            entry = dict(conn.execute('SELECT * FROM translator_editor_entries').fetchone())
            self.assertEqual(entry['id'], 42)
            self.assertEqual(entry['entry_status'], 'untranslated')
            self.assertEqual(entry['target_text'], 'existing translation')
            self.assertEqual(entry['revision'], 0)
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        self.assertEqual(migrate(path, migrations=V27_MIGRATIONS), 0)

    def test_known_pre_v1_host_addition_orders_pass_readonly_preflight_and_preserve_values(self):
        definitions = ('last_edited_ip TEXT', 'lock_note TEXT', "entry_status TEXT DEFAULT 'untranslated'")
        for index, order in enumerate(permutations(definitions)):
            with self.subTest(order=order):
                path = self.legacy_fixture('host-order-' + str(index), order)
                with connect(path) as conn:
                    conn.execute("UPDATE translator_editor_entries SET last_edited_ip='historical-ip',lock_note='historical lock',entry_status='edited'")
                migrate(path, migrations=MIGRATIONS[:26])
                with connect(path) as conn:
                    conn.execute('PRAGMA query_only=ON')
                    conn.execute('BEGIN')
                    report = document_identity_preflight(conn)
                    self.assertTrue(report['ready'], report['blockers'])
                self.assertEqual(migrate(path, migrations=V27_MIGRATIONS), 1)
                with connect(path) as conn:
                    row = conn.execute('SELECT last_edited_ip,lock_note,entry_status FROM translator_editor_entries').fetchone()
                    self.assertEqual(tuple(row), ('historical-ip', 'historical lock', 'edited'))

    def test_known_host_column_reordering_never_accepts_changed_defaults_types_or_constraints(self):
        for index, definition in enumerate(("entry_status TEXT DEFAULT 'translated'",
                                            "entry_status INTEGER DEFAULT 'untranslated'",
                                            "entry_status TEXT DEFAULT 'untranslated' CHECK(entry_status='untranslated')")):
            with self.subTest(definition=definition):
                path = self.legacy_fixture('unsupported-host-column-' + str(index), [definition])
                migrate(path, migrations=MIGRATIONS[:26])
                with connect(path) as conn:
                    before = list(conn.iterdump())
                    report = document_identity_preflight(conn)
                    self.assertFalse(report['ready'])
                    self.assertIn('unsupported_document_schema', {issue['code'] for issue in report['blockers']})
                with self.assertRaises(MigrationError):
                    migrate(path, migrations=V27_MIGRATIONS)
                with connect(path) as conn:
                    self.assertEqual(list(conn.iterdump()), before)
        with connect(self.path) as conn:
            conn.execute("DELETE FROM projects WHERE id='colliding-project'")
            conn.executemany('INSERT INTO projects(id,folder,storage_key) VALUES (?,?,?)',
                             [('unicode-one', 'Café', 'café'), ('unicode-two', 'Cafe\u0301', 'cafe\u0301')])
        self.block('project_folder_collision')


if __name__ == '__main__':
    unittest.main()
