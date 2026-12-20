"""V29 preservation, target deletion and crash recovery on synthetic V28 data."""
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scriptneko.adapters.persistence.collaboration_identity_schema import (
    TABLES, collaboration_identity_preflight,
)
from scriptneko.adapters.persistence.migrations import MIGRATIONS, MigrationError, migrate
from scriptneko.adapters.persistence.project_identity_migration import identity_preflight
from scriptneko.adapters.persistence.sqlite import connect

V29_MIGRATIONS = MIGRATIONS[:29]


class CollaborationIdentityMigrationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / 'synthetic.db'
        migrate(self.path, migrations=MIGRATIONS[:28])
        with connect(self.path) as conn:
            conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'admin','synthetic','admin'),(2,'member','synthetic','translator')")
            conn.executemany('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',
                             [('project-a', 'ExactFolder', 'exactfolder', '{"folder":"ExactFolder","secret":"private-secret"}'),
                              ('project-b', 'OtherFolder', 'otherfolder', '{"folder":"OtherFolder"}'),
                              ('retired', 'RetiredFolder', 'retiredfolder', None)])
            conn.executemany('INSERT INTO documents(id,project_id,file_key) VALUES (?,?,?)',
                             [('doc-a', 'project-a', 'nested/file.json'), ('doc-b', 'project-b', 'other.json'),
                              ('empty-doc', 'project-a', 'empty.json'), ('retired-doc', 'retired', 'old.json')])
            conn.execute("INSERT INTO translator_editor_entries(id,document_id,unit_id,source_text,revision) VALUES (7,'doc-a','unit','private-source',8),(8,'doc-b','foreign-unit','other',2)")
            conn.executemany('''INSERT INTO translator_tasks
                (id,project_folder,title,body,file_key,entry_id,unit_id,assigned_to,created_by,revision,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,2,1,12,'1991-01-01','1992-02-02')''',
                [(11, 'ExactFolder', 'live', 'private-body', 'nested/file.json', 7, 'unit'),
                 (12, 'ExactFolder', 'missing entry', 'private-body', 'missing.json', 999, 'original-unit'),
                 (13, 'ExactFolder', 'file only', 'private-body', 'empty.json', None, None),
                 (14, 'RetiredFolder', 'retired', 'private-body', 'old.json', None, None)])
            conn.execute("INSERT INTO translator_tasks(id,project_folder,title) VALUES (900,'ExactFolder','deleted')")
            conn.execute('DELETE FROM translator_tasks WHERE id=900')
            conn.execute("INSERT INTO translator_task_comments(id,task_id,user_id,body,created_at) VALUES (33,11,2,'private-comment','1987-01-01')")
            conn.execute("INSERT INTO task_reads(actor_key,task_id) VALUES ('user:2',11)")
            conn.executemany('''INSERT INTO translator_editor_notifications
                (id,user_id,project_folder,file_key,entry_id,unit_id,task_id,message,is_read,created_at)
                VALUES (?,2,'ExactFolder',?,?,?,?, 'private-message',1,'1988-01-01')''',
                [(21, None, None, None, 11), (22, 'nested/file.json', 7, 'unit', 900),
                 (23, 'nested/file.json', 7, 'unit', None), (24, None, None, 'chat', None)])
            conn.execute("INSERT INTO translator_chat_groups(id,project_folder,name,created_by,revision,created_at) VALUES (41,'ExactFolder','private-group',1,9,'1986-01-01')")
            conn.execute("INSERT INTO translator_chat_group_members(group_id,user_id) VALUES (41,2)")
            conn.execute("INSERT INTO translator_chat_group_messages(id,group_id,from_user_id,body,created_at) VALUES (51,41,2,'private-chat','1985-01-01')")
            conn.execute("INSERT INTO chat_outbox(id,project_id,recipient_id,event,payload,attempts,next_attempt) VALUES (61,'project-a',999,'chat_group_removed','{ \"id\": 900 }',4,123)")
            conn.execute("INSERT INTO translator_editor_attachments(id,entry_id,project_folder,file_key,filename,user_id,created_at) VALUES (71,7,'ExactFolder','nested/file.json','image.png',2,'1984-01-01')")
            conn.executemany('''INSERT INTO attachment_operations
                (actor_key,operation_id,fingerprint,project_id,entry_id,project_folder,file_key,filename,kind,state,result,created_at,event_pending,next_attempt,attempts)
                VALUES ('user:1',?,'private-fingerprint','project-a',?,'ExactFolder',?,'saved.png','upload',?, ?,5,1,133,3)''',
                [('pending', 7, 'nested/file.json', 'pending', None),
                 ('complete', 999, 'missing.json', 'complete', '{ "success": true, "attachment_id": 990 }'),
                 ('expired', 998, 'absent.json', 'expired', None)])
            conn.execute("INSERT INTO attachment_cleanup(project_folder,entry_id,filename,next_attempt,attempts) VALUES ('ExactFolder',997,'old.png',144,5)")
            conn.execute("INSERT INTO task_operations(actor_key,operation_id,fingerprint,result) VALUES ('user:1','old-create','opaque-create-hash','{ \"success\": true, \"task_id\": 900 }')")
            for identity in (41, 900):
                result = {'success': True, 'group_id': identity, 'group': {'id': identity, 'project_folder': 'ExactFolder',
                           'name': 'private-old-group', 'created_by': 1, 'created_at': '1981-01-01', 'revision': 7}}
                conn.execute('INSERT INTO chat_operations(actor_key,operation_id,fingerprint,result) VALUES (?,?,?,?)',
                             ('user:1', f'group-{identity}', f'opaque-group-{identity}', json.dumps(result)))

    def dump(self):
        with connect(self.path) as conn:
            return list(conn.iterdump())

    def clone(self, name):
        target = self.path.with_name(name + '.db')
        with connect(self.path) as source, connect(target) as destination:
            source.backup(destination)
        return target

    @staticmethod
    def rows(conn, table):
        return [dict(row) for row in conn.execute('SELECT * FROM ' + table)]

    def test_full_preservation_receipts_missing_targets_retired_and_highwater(self):
        with connect(self.path) as conn:
            preserved = {name: self.rows(conn, name) for name in ('projects', 'documents', 'translator_editor_entries',
                         'translator_task_comments', 'task_reads', 'task_operations', 'translator_chat_group_members',
                         'translator_chat_group_messages', 'translator_chat_group_reads', 'chat_outbox')}
            original = {name: self.rows(conn, name) for name in TABLES}
            receipts = self.rows(conn, 'chat_operations')
            sequences = {row['name']: row['seq'] for row in conn.execute('SELECT * FROM sqlite_sequence')}
        self.assertEqual(migrate(self.path, migrations=V29_MIGRATIONS), 1)
        with connect(self.path) as conn:
            for name, rows in preserved.items():
                self.assertEqual(self.rows(conn, name), rows, name)
            tasks = {row['id']: row for row in self.rows(conn, 'translator_tasks')}
            self.assertEqual((tasks[11]['project_id'], tasks[11]['document_id'], tasks[11]['entry_id']), ('project-a', 'doc-a', 7))
            self.assertEqual((tasks[12]['document_id'], tasks[12]['entry_id']), (None, None))
            self.assertEqual((tasks[13]['document_id'], tasks[13]['entry_id']), ('empty-doc', None))
            self.assertEqual(tasks[14]['project_id'], 'retired')
            for before in original['translator_tasks']:
                after = tasks[before['id']]
                for field in ('title', 'body', 'revision', 'status', 'created_at', 'updated_at', 'assigned_to', 'created_by'):
                    self.assertEqual(after[field], before[field], field)
                snapshot = json.loads(after['context_snapshot'])
                for field in ('file_key', 'entry_id', 'unit_id'):
                    self.assertEqual(snapshot[field], before[field], field)
                self.assertEqual(snapshot['folder'], before['project_folder'])
            notes = {row['id']: row for row in self.rows(conn, 'translator_editor_notifications')}
            self.assertEqual((notes[21]['task_id'], notes[21]['document_id'], notes[21]['entry_id']), (11, None, None))
            self.assertEqual((notes[22]['task_id'], notes[22]['document_id'], notes[22]['entry_id']), (None, None, None))
            self.assertEqual(json.loads(notes[22]['context_snapshot'])['task_id'], 900)
            self.assertEqual(json.loads(notes[22]['context_snapshot'])['entry_id'], 7)
            self.assertEqual(notes[23]['target_kind'], 'entry')
            self.assertEqual(notes[24]['target_kind'], 'chat')
            operations = {row['operation_id']: row for row in self.rows(conn, 'attachment_operations')}
            self.assertEqual(operations['pending']['target_document_id'], 'doc-a')
            self.assertIsNone(operations['complete']['target_document_id'])
            for before in original['attachment_operations']:
                after = operations[before['operation_id']]
                self.assertEqual(after, dict({k: v for k, v in before.items() if k != 'project_folder'},
                                            storage_folder=before['project_folder'],
                                            target_document_id='doc-a' if before['operation_id'] == 'pending' else None))
            for before, after in zip(receipts, self.rows(conn, 'chat_operations')):
                expected = json.loads(before['result'])
                expected['group']['project_id'] = 'project-a'
                del expected['group']['project_folder']
                self.assertEqual(json.loads(after['result']), expected)
                self.assertEqual(after['fingerprint'], before['fingerprint'])
            self.assertEqual({row['name']: row['seq'] for row in conn.execute('SELECT * FROM sqlite_sequence')}, sequences)
            self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')), [])
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        before = self.dump()
        self.assertEqual(migrate(self.path, migrations=V29_MIGRATIONS), 0)
        self.assertEqual(self.dump(), before)

    def test_readonly_complete_and_dedicated_preflight_v28_v29(self):
        for version in (28, 29):
            if version == 29:
                migrate(self.path, migrations=V29_MIGRATIONS)
            before = self.dump()
            with connect(self.path) as conn:
                conn.execute('PRAGMA query_only=ON')
                conn.execute('BEGIN')
                for report in (collaboration_identity_preflight(conn, canonical=version == 29), identity_preflight(conn)):
                    self.assertTrue(report['ready'], report['blockers'])
                    self.assertEqual(report['source_schema'], version)
                    for secret in ('ExactFolder', 'private-body', 'private-secret', 'private-fingerprint', 'private-old-group'):
                        self.assertNotIn(secret, json.dumps(report))
            self.assertEqual(self.dump(), before)

    def test_unknown_schema_and_ambiguous_scope_block_without_source_changes(self):
        for name, sql, code in (
            ('unknown', 'CREATE INDEX author_index ON translator_tasks(title)', 'unsupported_collaboration_dependents'),
            ('inbound', 'CREATE TABLE author_rows(task_id INTEGER REFERENCES translator_tasks(id))', 'unsupported_collaboration_dependents'),
            ('scope', "UPDATE translator_tasks SET project_folder='OtherFolder' WHERE id=11", 'collaboration_target_mismatch'),
            ('attachment', "UPDATE translator_editor_attachments SET project_folder='OtherFolder' WHERE id=71", 'collaboration_target_mismatch'),
            ('pending', "UPDATE attachment_operations SET entry_id=8 WHERE operation_id='pending'", 'pending_attachment_target_mismatch'),
            ('folder', "UPDATE translator_chat_groups SET project_folder='unregistered' WHERE id=41", 'missing_project_identity'),
        ):
            with self.subTest(name=name):
                target = self.clone(name)
                with connect(target) as conn:
                    conn.execute(sql)
                    before = list(conn.iterdump())
                    report = collaboration_identity_preflight(conn)
                    self.assertFalse(report['ready'])
                    self.assertIn(code, {row['code'] for row in report['blockers']})
                with self.assertRaisesRegex(MigrationError, 'reconcile'):
                    migrate(target, migrations=V29_MIGRATIONS)
                with connect(target) as conn:
                    self.assertEqual(list(conn.iterdump()), before)

    def test_fk_delete_detaches_history_and_pending_reservations_guard_targets(self):
        migrate(self.path, migrations=V29_MIGRATIONS)
        with connect(self.path) as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute('DELETE FROM translator_editor_entries WHERE id=7')
            conn.execute("UPDATE attachment_operations SET state='expired' WHERE operation_id='pending'")
            before = dict(conn.execute('SELECT * FROM translator_tasks WHERE id=11').fetchone())
            note = dict(conn.execute('SELECT * FROM translator_editor_notifications WHERE id=23').fetchone())
            conn.execute('DELETE FROM translator_editor_entries WHERE id=7')
            self.assertEqual(dict(conn.execute('SELECT * FROM translator_tasks WHERE id=11').fetchone()), dict(before, entry_id=None))
            self.assertEqual(dict(conn.execute('SELECT * FROM translator_editor_notifications WHERE id=23').fetchone()), dict(note, entry_id=None))
            cleanup = dict(conn.execute("SELECT * FROM attachment_cleanup WHERE filename='image.png'").fetchone())
            self.assertEqual((cleanup['project_id'], cleanup['storage_folder'], cleanup['entry_id']), ('project-a', 'ExactFolder', 7))
            conn.execute("DELETE FROM documents WHERE id='doc-a'")
            self.assertIsNone(conn.execute('SELECT document_id FROM translator_tasks WHERE id=11').fetchone()[0])
            conn.execute('DELETE FROM translator_tasks WHERE id=11')
            row = dict(conn.execute('SELECT * FROM translator_editor_notifications WHERE id=21').fetchone())
            self.assertEqual((row['task_id'], row['document_id'], row['entry_id']), (None, None, None))
            self.assertEqual(json.loads(row['context_snapshot'])['task_id'], 11)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM task_reads').fetchone()[0], 0)
            self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')), [])
            self.assertTrue(collaboration_identity_preflight(conn, canonical=True)['ready'])

    def test_snapshot_scope_and_path_identity_are_immutable(self):
        migrate(self.path, migrations=V29_MIGRATIONS)
        with connect(self.path) as conn:
            for sql in (
                "UPDATE translator_tasks SET project_id='project-b' WHERE id=11",
                "UPDATE translator_tasks SET entry_id=8,document_id='doc-b' WHERE id=11",
                "UPDATE translator_tasks SET context_snapshot=json_set(context_snapshot,'$.unit_id','changed') WHERE id=11",
                "UPDATE translator_editor_notifications SET entry_id=7,document_id='doc-a' WHERE id=21",
                "UPDATE documents SET project_id='project-b' WHERE id='doc-a'",
                "UPDATE translator_editor_entries SET document_id='doc-b' WHERE id=7",
                "UPDATE attachment_operations SET storage_folder='OtherFolder' WHERE operation_id='complete'",
                "UPDATE attachment_operations SET state='pending' WHERE operation_id='complete'",
                "UPDATE attachment_operations SET result='{}' WHERE operation_id='complete'",
                "UPDATE attachment_cleanup SET storage_folder='OtherFolder' WHERE entry_id=997",
            ):
                with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(sql)

    def test_new_rows_reject_malformed_or_ambiguous_snapshot_fields(self):
        migrate(self.path, migrations=V29_MIGRATIONS)
        with connect(self.path) as conn:
            original = json.loads(conn.execute('SELECT context_snapshot FROM translator_tasks WHERE id=11').fetchone()[0])
            invalid = [dict(original, version=True), dict(original, entry_id=True), dict(original, file_key=[]),
                       dict(original, document_id=9), dict(original, unknown='x'),
                       {key: value for key, value in original.items() if key != 'unit_id'}]
            snapshots = [json.dumps(value) for value in invalid]
            snapshots.append(json.dumps(original)[:-1] + ',"unit_id":"unit"}')
            for snapshot in snapshots:
                with self.subTest(snapshot=snapshot), self.assertRaises(sqlite3.IntegrityError):
                    conn.execute("INSERT INTO translator_tasks(project_id,title,document_id,entry_id,context_snapshot) VALUES ('project-a','invalid','doc-a',7,?)", (snapshot,))

    def test_before_after_backups_are_independent_and_preserve_original_evidence(self):
        before_path = self.clone('before-v29')
        before = self.dump()
        migrate(self.path, migrations=V29_MIGRATIONS)
        after_path = self.clone('after-v29')
        after = self.dump()
        with connect(self.path) as conn:
            conn.execute("UPDATE translator_tasks SET title='changed runtime' WHERE id=11")
        for path, dump, version in ((before_path, before, 28), (after_path, after, 29)):
            with connect(path) as conn:
                self.assertEqual(list(conn.iterdump()), dump)
                self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0], version)

    def test_statement_and_before_commit_failures_rollback_then_upgrade(self):
        before = self.dump()
        for boundary in ('CREATE TABLE translator_tasks_v29', 'ALTER TABLE translator_editor_notifications_v29 RENAME',
                         'CREATE TRIGGER collaboration_task_insert'):
            with self.subTest(boundary=boundary):
                original = sqlite3.Connection.execute

                def execute(conn, sql, *args):
                    if sql.startswith(boundary):
                        raise sqlite3.OperationalError('synthetic crash boundary')
                    return original(conn, sql, *args)

                from scriptneko.adapters.persistence.sqlite import Connection
                with patch.object(Connection, 'execute', execute), self.assertRaises(sqlite3.OperationalError):
                    migrate(self.path, migrations=V29_MIGRATIONS)
                self.assertEqual(self.dump(), before)

        def fail(conn, projects_file):
            MIGRATIONS[28].apply(conn, projects_file)
            raise RuntimeError('synthetic before commit')

        with self.assertRaises(RuntimeError):
            migrate(self.path, migrations=(*MIGRATIONS[:28], replace(MIGRATIONS[28], apply=fail)))
        self.assertEqual(self.dump(), before)
        self.assertEqual(migrate(self.path, migrations=V29_MIGRATIONS), 1)

    def test_process_exit_mid_rebuild_rolls_back_and_retry_completes(self):
        before = self.dump()
        code = '''import os,sys,sqlite3
from scriptneko.adapters.persistence.sqlite import Connection
from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate
original=sqlite3.Connection.execute
def execute(conn,sql,*args):
    if sql.startswith('ALTER TABLE translator_editor_notifications_v29 RENAME'):
        os._exit(29)
    return original(conn,sql,*args)
Connection.execute=execute
migrate(sys.argv[1], migrations=MIGRATIONS[:29])
'''
        result = subprocess.run([sys.executable, '-c', code, str(self.path)], capture_output=True, check=False)
        self.assertEqual(result.returncode, 29, result.stderr.decode())
        self.assertEqual(self.dump(), before)
        self.assertEqual(migrate(self.path, migrations=V29_MIGRATIONS), 1)
        self.assertEqual(migrate(self.path, migrations=V29_MIGRATIONS), 0)


if __name__ == '__main__':
    unittest.main()
