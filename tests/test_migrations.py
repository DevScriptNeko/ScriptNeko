"""Synthetic pre-versioning databases only. Never opens an installation DB."""
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from scriptneko.adapters.persistence.legacy_schema import SCHEMA
from scriptneko.adapters.persistence.migrations import MIGRATIONS, MigrationError, migrate, verify_legacy_config
from scriptneko.adapters.persistence.sqlite import connect, UnitOfWork


class MigrationTests(unittest.TestCase):
    def test_graphic_pages_only_apply_to_empty_databases(self):
        with tempfile.TemporaryDirectory() as directory:
            for initial in (None, 4096, 8192):
                path = Path(directory) / f'{initial}.sqlite'
                if initial:
                    with connect(path) as db:
                        db.execute(f'PRAGMA page_size={initial}')
                        db.executescript(SCHEMA)
                        db.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (17,'owner','hash','admin')")
                migrate(path)
                self.assertEqual(migrate(path), 0)
                with connect(path) as db:
                    self.assertEqual(db.execute('PRAGMA page_size').fetchone()[0], initial or 32768)
                    self.assertEqual(db.execute('PRAGMA journal_mode').fetchone()[0], 'wal')
                    if initial:
                        self.assertEqual(db.execute('SELECT id FROM translator_users').fetchone()[0], 17)

    def test_v45_notification_feed_index_preserves_all_data_and_avoids_history_sort(self):
        with connect(self.path) as conn:
            conn.execute("INSERT INTO translator_editor_notifications(id,user_id,project_folder,message,created_at) VALUES (93,2,'Island','Kept notification','2026-01-01')")
        self.upgrade(migrations=MIGRATIONS[:44])
        def data(conn):
            tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name!='schema_migrations' ORDER BY name")]
            return {table: [tuple(row) for row in conn.execute('SELECT * FROM "' + table + '"')] for table in tables}
        with connect(self.path) as conn:
            before = data(conn)
        self.assertEqual(self.upgrade(migrations=MIGRATIONS[:45]), 1)
        with connect(self.path) as conn:
            self.assertEqual(data(conn), before)
            indexes = [row['name'] for row in conn.execute('PRAGMA index_list(translator_editor_notifications)')]
            self.assertIn('notifications_feed', indexes)
            plan = ' '.join(row['detail'] for row in conn.execute(
                "EXPLAIN QUERY PLAN SELECT id FROM translator_editor_notifications WHERE user_id=? AND id<=? AND (created_at<? OR (created_at=? AND id<?)) ORDER BY created_at DESC,id DESC LIMIT 11",
                (2, 93, '2026-01-01', '2026-01-01', 93)))
            self.assertIn('notifications_feed', plan)
            self.assertNotIn('TEMP B-TREE', plan)
            snapshot = list(conn.iterdump())
        self.assertEqual(self.upgrade(migrations=MIGRATIONS[:45]), 0)
        with connect(self.path) as conn:
            self.assertEqual(list(conn.iterdump()), snapshot)

    def test_v21_preserves_recipe_priority_metadata_history_and_import_evidence(self):
        self.upgrade(migrations=MIGRATIONS[:20])
        original = self.projects.read_bytes()
        cases = [
            ({'template': ' First '}, ['First']),
            ({'templates': [' Second ', 'First', 'Second', '', 'TBD'], 'template': 'Ignored'}, ['Second', 'First']),
            ({'templates': [], 'template': 'Ignored'}, []),
            ({'templates': None, 'template': 'Ignored'}, []),
            ({'templates': 'First'}, ['First']),
            ({'template': 'TBD'}, []),
            ({}, []),
        ]
        with connect(self.path) as conn:
            for index, (values, _) in enumerate(cases):
                metadata = {'folder': f'Case{index}', 'keep': {'receipt': 'unchanged'}} | values
                conn.execute('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',
                             (f'case{index}', metadata['folder'], f'case{index}', json.dumps(metadata)))
            conn.execute("INSERT INTO projects(id,folder,storage_key) VALUES ('retired','Retired','retired')")
            documents = [tuple(row) for row in conn.execute('SELECT * FROM documents')]
            history = [tuple(row) for row in conn.execute('SELECT * FROM translator_editor_history')]
            membership = [tuple(row) for row in conn.execute(
                '''SELECT a.id,a.user_id,p.id,a.granted_at,a.granted_by
                   FROM translator_project_access a JOIN projects p ON p.folder=a.project_folder
                   ORDER BY a.id''')]
        self.assertEqual(self.upgrade(), len(MIGRATIONS) - 20)
        with connect(self.path) as conn:
            for index, (_, names) in enumerate(cases):
                metadata = json.loads(conn.execute('SELECT metadata FROM projects WHERE id=?', (f'case{index}',)).fetchone()[0])
                self.assertEqual(metadata, {'folder': f'Case{index}', 'keep': {'receipt': 'unchanged'}, 'templates': names, 'prompt_mode': 'default'})
            self.assertIsNone(conn.execute("SELECT metadata FROM projects WHERE id='retired'").fetchone()[0])
            self.assertEqual([tuple(row) for row in conn.execute('SELECT * FROM documents')], documents)
            self.assertEqual([tuple(row) for row in conn.execute('SELECT * FROM translator_editor_history')], history)
            self.assertEqual([tuple(row) for row in conn.execute(
                '''SELECT id,user_id,project_id,granted_at,granted_by
                   FROM translator_project_access ORDER BY id''')], membership)
            snapshot = list(conn.iterdump())
        self.assertEqual(self.upgrade(), 0)
        with connect(self.path) as conn:
            self.assertEqual(list(conn.iterdump()), snapshot)
        self.assertEqual(self.projects.read_bytes(), original)
        verify_legacy_config(self.path, self.projects)

    def test_v21_bad_assignments_roll_back_all_rows_and_ledger(self):
        self.upgrade(migrations=MIGRATIONS[:20])
        with connect(self.path) as conn:
            conn.execute('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',
                         ('000-first', 'First', 'first', '{"folder":"First","template":"Valid"}'))
            conn.execute('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',
                         ('zzz-invalid', 'Invalid', 'invalid', '{"folder":"Invalid","templates":["Valid",42]}'))
            before = list(conn.iterdump())
        with self.assertRaisesRegex(MigrationError, 'zzz-invalid'):
            self.upgrade()
        with connect(self.path) as conn:
            self.assertEqual(list(conn.iterdump()), before)
            conn.execute('UPDATE projects SET metadata=? WHERE id=?', ('{"folder":"Invalid","template":"Fixed"}', 'zzz-invalid'))
        self.assertEqual(self.upgrade(), len(MIGRATIONS) - 20)

    def test_v20_plugin_inputs_upgrade_atomically_without_replaying_work(self):
        self.upgrade(migrations=MIGRATIONS[:19])
        with connect(self.path) as conn:
            project = conn.execute("SELECT id FROM projects WHERE folder='Island'").fetchone()[0]
            snapshot = json.dumps({'request': {'project': 'Island', 'system': 'Keep prompt',
                'file_key': 'Island/dialogue.json', 'batch_id': 'batch'}, 'units': [['a', 'N', 'Hello', '']]})
            payload = json.dumps({'project': 'Island', 'project_id': project, 'event_id': 'event',
                'entry': {'project_folder': 'Island'}, 'text': 'Retained target'})
            conn.execute('''INSERT INTO translation_jobs(id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,state,created_at,updated_at)
                VALUES ('job','Island','dialogue.json',?,1,'deepseek','hash','{}','uncertain',1,1)''', (project,))
            conn.execute('''INSERT INTO translation_batches(id,job_id,position,snapshot,state,operation_id,unit_count)
                VALUES ('batch','job',0,?,'dispatching','operation',1)''', (snapshot,))
            conn.execute('''INSERT INTO translation_batches(id,job_id,position,snapshot,state,operation_id,unit_count,result)
                VALUES ('received','job',1,?,'received','received-operation',1,'{"a":"Saved answer"}')''', (snapshot,))
            conn.execute('''INSERT INTO translation_batches(id,job_id,position,snapshot,state,operation_id,unit_count)
                VALUES ('compacted','job',2,'{"unit_count":1}','applied','compacted-operation',1)''')
            conn.execute("INSERT INTO translation_attempts(id,batch_id,number,state,started_at) VALUES ('attempt','batch',1,'uncertain',1)")
            conn.execute("INSERT INTO edit_outbox(id,project_id,payload) VALUES ('event',?,?)", (project,payload))
            conn.execute("INSERT INTO event_deliveries(event_id,receiver,attempts,next_run) VALUES ('event','plugin:fixture:editor.after_save',3,10)")
        def fail(conn, path):
            MIGRATIONS[19].apply(conn, path)
            raise RuntimeError('Interrupted V20')
        with self.assertRaises(RuntimeError):
            self.upgrade(migrations=(*MIGRATIONS[:19],replace(MIGRATIONS[19],apply=fail)))
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT snapshot FROM translation_batches').fetchone()[0], snapshot)
            self.assertEqual(conn.execute('SELECT payload FROM edit_outbox').fetchone()[0], payload)
            self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],19)
        self.assertEqual(self.upgrade(migrations=MIGRATIONS[:20]), 1)
        self.assertEqual(self.upgrade(migrations=MIGRATIONS[:20]), 0)
        with connect(self.path) as conn:
            request=json.loads(conn.execute('SELECT snapshot FROM translation_batches').fetchone()[0])['request']
            self.assertEqual(request, {'project_id':project,'file_key':'dialogue.json','batch_id':'batch','system':'Keep prompt'})
            event=json.loads(conn.execute('SELECT payload FROM edit_outbox').fetchone()[0])
            self.assertNotIn('project',event)
            self.assertEqual(event['project_id'],project)
            self.assertEqual(event['text'],'Retained target')
            self.assertEqual(conn.execute('SELECT state FROM translation_jobs').fetchone()[0],'uncertain')
            self.assertEqual(conn.execute('SELECT state FROM translation_attempts').fetchone()[0],'uncertain')
            self.assertEqual(json.loads(conn.execute("SELECT snapshot FROM translation_batches WHERE id='received'").fetchone()[0])['request'],request)
            self.assertEqual(conn.execute("SELECT result FROM translation_batches WHERE id='received'").fetchone()[0],'{"a":"Saved answer"}')
            self.assertEqual(conn.execute("SELECT snapshot FROM translation_batches WHERE id='compacted'").fetchone()[0],'{"unit_count":1}')
            self.assertEqual(tuple(conn.execute('SELECT attempts,next_run FROM event_deliveries').fetchone()),(3,10))
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')

    def test_v19_task_reads_rollback_preserve_tasks_and_reapply(self):
        self.upgrade(migrations=MIGRATIONS[:18])
        with connect(self.path) as conn:
            identity = conn.execute("INSERT INTO translator_tasks(project_folder,title,body) VALUES ('Island','Retained','Body')").lastrowid
            before = dict(conn.execute('SELECT * FROM translator_tasks WHERE id=?', (identity,)).fetchone())
        def fail(conn, path):
            MIGRATIONS[18].apply(conn, path)
            raise RuntimeError('Interrupted V19')
        with self.assertRaises(RuntimeError):
            self.upgrade(migrations=(*MIGRATIONS[:18], replace(MIGRATIONS[18], apply=fail)))
        with connect(self.path) as conn:
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='task_reads'").fetchone())
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='idx_tasks_page'").fetchone())
            self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0], 18)
        self.assertEqual(self.upgrade(), len(MIGRATIONS)-18)
        self.assertEqual(self.upgrade(), 0)
        with connect(self.path) as conn:
            after = dict(conn.execute('SELECT * FROM translator_tasks WHERE id=?', (identity,)).fetchone())
            self.assertEqual(after['project_id'], conn.execute("SELECT id FROM projects WHERE folder='Island'").fetchone()[0])
            self.assertEqual({key:after[key] for key in before if key not in {'project_folder','file_key','unit_id'}},
                             {key:value for key,value in before.items() if key not in {'project_folder','file_key','unit_id'}})
            conn.execute('INSERT INTO task_reads(actor_key,task_id) VALUES (?,?)', ('user:1', identity))
            conn.execute('DELETE FROM translator_tasks WHERE id=?', (identity,))
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM task_reads').fetchone()[0], 0)
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        with self.assertRaises(MigrationError):
            self.upgrade(migrations=MIGRATIONS[:18])

    def test_v18_retention_receipts_rollback_preserve_manifests_and_reapply(self):
        self.upgrade(migrations=MIGRATIONS[:17])
        with connect(self.path) as conn:
            conn.execute("INSERT INTO queue_start_operations(operation_id,actor_id,state) VALUES ('retained',1,'pending')")
            project = conn.execute("SELECT id FROM projects WHERE folder='Island'").fetchone()[0]
            scope = dict(project_id=project,folder='Island',file_key='dialogue.json',metadata_revision='a'*64,
                         job_id=None,revision=None,action='create',source_hash='b'*64,error=None)
            conn.execute("INSERT INTO queue_start_items(operation_id,position,scope) VALUES ('retained',0,?)", (json.dumps(scope),))
        def fail(conn,path):
            MIGRATIONS[17].apply(conn,path)
            raise RuntimeError('Interrupted V18')
        with self.assertRaises(RuntimeError):
            self.upgrade(migrations=(*MIGRATIONS[:17],replace(MIGRATIONS[17],apply=fail)))
        with connect(self.path) as conn:
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='job_retention_operations'").fetchone())
            self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],17)
        self.assertEqual(self.upgrade(),len(MIGRATIONS)-17)
        self.assertEqual(self.upgrade(),0)
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT state FROM queue_start_operations').fetchone()[0],'pending')
            document_id = conn.execute('SELECT id FROM documents WHERE project_id=? AND file_key=?', (project,'dialogue.json')).fetchone()[0]
            self.assertEqual(json.loads(conn.execute('SELECT scope FROM queue_start_items').fetchone()[0]), scope | {'document_id':document_id})
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(conn.execute('SELECT target_text FROM translator_editor_entries').fetchone()[0],'Gorąco')
        with self.assertRaises(MigrationError):self.upgrade(migrations=MIGRATIONS[:17])

    def test_v17_start_manifests_rollback_preserve_receipts_and_reapply(self):
        self.upgrade(migrations=MIGRATIONS[:16])
        with connect(self.path) as conn:
            conn.execute('INSERT INTO queue_pause_operations(operation_id,actor_id,revision,result) VALUES (?,?,?,?)',('fixture',1,'hash','{}'))
        def fail(conn, path):
            MIGRATIONS[16].apply(conn, path)
            raise RuntimeError('Interrupted V17')
        with self.assertRaises(RuntimeError):
            self.upgrade(migrations=(*MIGRATIONS[:16], replace(MIGRATIONS[16], apply=fail)))
        with connect(self.path) as conn:
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='queue_start_operations'").fetchone())
            self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],16)
        self.assertEqual(self.upgrade(),len(MIGRATIONS)-16)
        self.assertEqual(self.upgrade(),0)
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT result FROM queue_pause_operations').fetchone()[0],'{}')
            self.assertEqual(conn.execute('SELECT revision FROM queue_start_fence').fetchone()[0],0)
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(conn.execute('SELECT target_text FROM translator_editor_entries').fetchone()[0],'Gorąco')
        with self.assertRaises(MigrationError):self.upgrade(migrations=MIGRATIONS[:16])

    def test_v16_queue_receipts_rollback_preserve_v15_and_reapply(self):
        self.upgrade(migrations=MIGRATIONS[:15])
        with connect(self.path) as conn:
            before = [dict(row) for row in conn.execute('SELECT * FROM projects')]
        def fail(conn, path):
            MIGRATIONS[15].apply(conn, path)
            raise RuntimeError('Interrupted V16')
        with self.assertRaises(RuntimeError):
            self.upgrade(migrations=(*MIGRATIONS[:15], replace(MIGRATIONS[15], apply=fail)))
        with connect(self.path) as conn:
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='queue_pause_operations'").fetchone())
            self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],15)
        self.assertEqual(self.upgrade(migrations=MIGRATIONS[:16]), 1)
        self.assertEqual(self.upgrade(migrations=MIGRATIONS[:16]), 0)
        with connect(self.path) as conn:
            self.assertEqual([dict(row) for row in conn.execute('SELECT * FROM projects')], before)
        # Later migrations intentionally convert prompt metadata. Validate V16's
        # exact preservation above, then exercise the remaining registry.
        self.assertEqual(self.upgrade(), len(MIGRATIONS)-16)
        self.assertEqual(self.upgrade(), 0)
        with connect(self.path) as conn:
            conn.execute('INSERT INTO queue_pause_operations(operation_id,actor_id,revision,result) VALUES (?,?,?,?)',('fixture',1,'hash','{}'))
            self.assertEqual(conn.execute('SELECT result FROM queue_pause_operations').fetchone()[0],'{}')
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        with self.assertRaises(MigrationError): self.upgrade(migrations=MIGRATIONS[:15])

    def test_v15_submission_receipts_rollback_preserve_v14_and_reapply(self):
        self.upgrade(migrations=MIGRATIONS[:14])
        with connect(self.path) as conn:
            before = [dict(row) for row in conn.execute('SELECT * FROM projects')]
        def fail(conn, path):
            MIGRATIONS[14].apply(conn, path)
            raise RuntimeError('Interrupted V15')
        with self.assertRaises(RuntimeError):
            self.upgrade(migrations=(*MIGRATIONS[:14], replace(MIGRATIONS[14], apply=fail)))
        with connect(self.path) as conn:
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='job_submission_operations'").fetchone())
            self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],14)
        self.assertEqual(self.upgrade(migrations=MIGRATIONS[:15]), 1)
        self.assertEqual(self.upgrade(migrations=MIGRATIONS[:15]), 0)
        with connect(self.path) as conn:
            self.assertEqual([dict(row) for row in conn.execute('SELECT * FROM projects')], before)
        self.assertEqual(self.upgrade(), len(MIGRATIONS)-15)
        self.assertEqual(self.upgrade(), 0)
        with connect(self.path) as conn:
            project=before[0]['id']
            conn.execute('INSERT INTO job_submission_operations(operation_id,actor_id,project_id,request_hash,result) VALUES (?,?,?,?,?)',('fixture',1,project,'hash','{}'))
            self.assertEqual(conn.execute('SELECT result FROM job_submission_operations').fetchone()[0],'{}')
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        with self.assertRaises(MigrationError): self.upgrade(migrations=MIGRATIONS[:14])

    def test_v14_job_controls_rollback_and_preserve_existing_payloads(self):
        self.upgrade(migrations=MIGRATIONS[:13])
        with connect(self.path) as conn:
            project=conn.execute("SELECT id FROM projects WHERE folder='Island'").fetchone()[0]
            conn.execute("INSERT INTO translation_jobs(id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,state,created_at,updated_at) VALUES ('job','Island','dialogue.json',?,1,'fixture','hash','{}','queued',1,1)",(project,))
            before=dict(conn.execute("SELECT * FROM translation_jobs WHERE id='job'").fetchone())
        def fail(conn,path):
            MIGRATIONS[13].apply(conn,path)
            raise RuntimeError('Interrupted V14')
        with self.assertRaises(RuntimeError):
            self.upgrade(migrations=(*MIGRATIONS[:13],replace(MIGRATIONS[13],apply=fail)))
        with connect(self.path) as conn:
            self.assertEqual(dict(conn.execute("SELECT * FROM translation_jobs WHERE id='job'").fetchone()),before)
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='job_control_operations'").fetchone())
        self.assertEqual(self.upgrade(),len(MIGRATIONS)-13)
        self.assertEqual(self.upgrade(),0)
        with connect(self.path) as conn:
            after=dict(conn.execute("SELECT * FROM translation_jobs WHERE id='job'").fetchone())
            self.assertEqual(after.pop('control_revision'),0)
            document_id = after.pop('document_id')
            self.assertEqual(json.loads(after.pop('source_context')), {'version':1,'document_id':document_id})
            self.assertEqual(conn.execute('SELECT project_id,file_key FROM documents WHERE id=?', (document_id,)).fetchone()['project_id'], project)
            self.assertEqual(after,before)
            conn.execute("UPDATE translation_jobs SET state='paused' WHERE id='job'")
            conn.execute("UPDATE translation_jobs SET state='queued' WHERE id='job'")
            self.assertEqual(conn.execute("SELECT control_revision FROM translation_jobs WHERE id='job'").fetchone()[0],2)
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        with self.assertRaises(MigrationError):self.upgrade(migrations=MIGRATIONS[:13])

    def test_v13_session_registry_preserves_accounts_and_rolls_back_ddl(self):
        self.upgrade(migrations=MIGRATIONS[:12])
        with connect(self.path) as conn:
            before=[dict(row) for row in conn.execute('SELECT * FROM translator_users')]
        def fail(conn,path):
            MIGRATIONS[12].apply(conn,path)
            raise RuntimeError('Interrupted V13')
        with self.assertRaises(RuntimeError):
            self.upgrade(migrations=(*MIGRATIONS[:12],replace(MIGRATIONS[12],apply=fail)))
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],12)
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='browser_sessions'").fetchone())
        self.assertEqual(self.upgrade(),len(MIGRATIONS)-12)
        self.assertEqual(self.upgrade(),0)
        with connect(self.path) as conn:
            self.assertEqual([dict(row) for row in conn.execute('SELECT * FROM translator_users')],before)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM browser_sessions').fetchone()[0],0)
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        with self.assertRaises(MigrationError):self.upgrade(migrations=MIGRATIONS[:12])

    def test_v12_chat_preserves_history_and_rolls_back_partial_schema(self):
        self.upgrade(migrations=MIGRATIONS[:11])
        tables=['translator_chat_messages','translator_chat_groups','translator_chat_group_members','translator_chat_group_messages','translator_chat_group_reads']
        with connect(self.path) as conn:
            conn.execute("INSERT INTO translator_chat_messages(id,from_user_id,to_user_id,body,is_read) VALUES (21,1,2,'Historical DM',1)")
            conn.execute("INSERT INTO translator_chat_groups(id,project_folder,name,created_by) VALUES (31,'Island','Historical group',1)")
            conn.execute('INSERT INTO translator_chat_group_members(group_id,user_id) VALUES (31,1),(31,2)')
            conn.execute("INSERT INTO translator_chat_group_messages(id,group_id,from_user_id,body) VALUES (41,31,1,'Historical group message')")
            conn.execute('INSERT INTO translator_chat_group_reads(group_id,user_id,last_read_id) VALUES (31,2,41)')
            before={table:[dict(row) for row in conn.execute(f'SELECT * FROM {table}')] for table in tables}
        backup=self.root/'before-v12.db'
        with connect(self.path) as source,connect(backup) as target:source.backup(target)
        def fail(conn,path):
            MIGRATIONS[11].apply(conn,path)
            raise RuntimeError('Interrupted V12')
        with self.assertRaises(RuntimeError):
            self.upgrade(migrations=(*MIGRATIONS[:11],replace(MIGRATIONS[11],apply=fail)))
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],11)
            self.assertNotIn('revision',[row['name'] for row in conn.execute('PRAGMA table_info(translator_chat_groups)')])
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='chat_operations'").fetchone())
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='chat_outbox'").fetchone())
        self.assertEqual(self.upgrade(),len(MIGRATIONS)-11)
        self.assertEqual(self.upgrade(),0)
        with connect(self.path) as conn:
            for table in tables:
                after=[dict(row) for row in conn.execute(f'SELECT * FROM {table}')]
                if table=='translator_chat_groups':
                    for row in after:
                        self.assertEqual(row.pop('revision'),0)
                        row['project_folder'] = conn.execute('SELECT folder FROM projects WHERE id=?', (row.pop('project_id'),)).fetchone()[0]
                self.assertEqual(after,before[table])
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        with self.assertRaises(MigrationError):self.upgrade(migrations=MIGRATIONS[:11])
        self.assertEqual(migrate(backup,projects_file=self.projects,migrations=MIGRATIONS[:11]),0)

    def test_v11_attachments_preserve_history_and_rollback_partial_ddl(self):
        self.upgrade(migrations=MIGRATIONS[:10])
        with connect(self.path) as conn:
            conn.execute("INSERT INTO translator_editor_attachments(id,entry_id,project_folder,file_key,filename,user_id) VALUES (91,8,'Island','dialogue.json','keep.png',2)")
            before = tuple(conn.execute('SELECT * FROM translator_editor_attachments').fetchone())
        backup = self.root / 'before-v11.db'
        with connect(self.path) as source, connect(backup) as target:
            source.backup(target)
        def fail(conn, path):
            MIGRATIONS[10].apply(conn, path)
            raise RuntimeError('Interrupted V11')
        with self.assertRaises(RuntimeError):
            self.upgrade(migrations=(*MIGRATIONS[:10], replace(MIGRATIONS[10], apply=fail)))
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],10)
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='attachment_operations'").fetchone())
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='attachment_file_cleanup'").fetchone())
        self.assertEqual(self.upgrade(), len(MIGRATIONS)-10)
        self.assertEqual(self.upgrade(),0)
        with connect(self.path) as conn:
            self.assertEqual(tuple(conn.execute('''SELECT a.id,a.entry_id,p.folder,d.file_key,a.filename,a.user_id,a.created_at
                FROM translator_editor_attachments a JOIN documents d ON d.id=a.document_id JOIN projects p ON p.id=d.project_id''').fetchone()),before)
            conn.execute('DELETE FROM translator_editor_entries WHERE id=8')
            self.assertEqual(tuple(conn.execute('SELECT storage_folder,entry_id,filename FROM attachment_cleanup').fetchone()),('Island',8,'keep.png'))
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        with self.assertRaises(MigrationError):
            self.upgrade(migrations=MIGRATIONS[:10])
        self.assertEqual(migrate(backup, projects_file=self.projects,migrations=MIGRATIONS[:10]),0)

    def test_v10_clock_upgrade_is_atomic_and_preserves_v9_data(self):
        self.upgrade(migrations=MIGRATIONS[:9])
        with connect(self.path) as conn:
            fields = [row['name'] for row in conn.execute('PRAGMA table_info(translator_editor_entries)')]
            before = [dict(row) for row in conn.execute('SELECT * FROM translator_editor_entries')]
            documents = [tuple(row) for row in conn.execute('SELECT * FROM documents')]
        backup=self.root/'before-v10.db'
        with connect(self.path) as source,connect(backup) as target: source.backup(target)
        def fail(conn,path):
            MIGRATIONS[9].apply(conn,path)
            self.assertEqual(conn.execute('SELECT revision FROM dialogue_query_clock').fetchone()[0],0)
            raise RuntimeError('Interrupted V10')
        with self.assertRaises(RuntimeError):
            self.upgrade(migrations=(*MIGRATIONS[:9],replace(MIGRATIONS[9],apply=fail)))
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],9)
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='dialogue_query_clock'").fetchone())
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='trigger' AND name LIKE 'query_clock_%'").fetchone()[0],0)
        self.assertEqual(self.upgrade(),len(MIGRATIONS)-9)
        with connect(self.path) as conn:
            after = [dict(row) for row in conn.execute('''SELECT e.*,p.folder AS project_folder,d.file_key
                FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id
                JOIN projects p ON p.id=d.project_id''')]
            self.assertEqual([{field: row[field] for field in fields} for row in after], before)
            self.assertEqual([tuple(row) for row in conn.execute('SELECT * FROM documents')],documents)
            # Later repairs may invalidate existing pages during upgrade (V31).
            revision = conn.execute('SELECT revision FROM dialogue_query_clock').fetchone()[0]
            self.assertGreaterEqual(revision,0)
            conn.execute("UPDATE translator_editor_entries SET target_text='new' WHERE id=8")
            self.assertGreater(conn.execute('SELECT revision FROM dialogue_query_clock').fetchone()[0],revision)
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        with self.assertRaises(MigrationError):self.upgrade(migrations=MIGRATIONS[:9])
        self.assertEqual(migrate(backup,projects_file=self.projects,migrations=MIGRATIONS[:9]),0)

    def test_v9_workflow_upgrade_keeps_metadata_and_rolls_back_partial_schema(self):
        self.upgrade(migrations=MIGRATIONS[:8])
        with connect(self.path) as conn:
            conn.execute("INSERT INTO translator_editor_file_status(project_folder,file_key,status,pipeline_status,updated_by) VALUES ('Island','dialogue.json','complete','approved',2)")
            conn.execute("INSERT INTO translator_file_assignments(project_folder,file_key,user_id,assigned_by) VALUES ('Island','dialogue.json',2,1)")
            before=tuple(conn.execute('SELECT id,project_id,file_key FROM documents WHERE file_key=\'dialogue.json\'').fetchone())
        backup=self.root/'before-v9.db'
        with connect(self.path) as source,connect(backup) as target:source.backup(target)
        def fail(conn,path):
            MIGRATIONS[8].apply(conn,path)
            raise RuntimeError('Interrupted V9')
        with self.assertRaises(RuntimeError):
            self.upgrade(migrations=(*MIGRATIONS[:8],replace(MIGRATIONS[8],apply=fail)))
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],8)
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='document_workflow_revisions'").fetchone())
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='file_workflow_operations'").fetchone())
        self.assertEqual(self.upgrade(),len(MIGRATIONS)-8)
        self.assertEqual(self.upgrade(),0)
        with connect(self.path) as conn:
            self.assertEqual(tuple(conn.execute('SELECT id,project_id,file_key FROM documents WHERE file_key=\'dialogue.json\'').fetchone()),before)
            self.assertEqual(tuple(conn.execute('SELECT status,pipeline_status,updated_by FROM translator_editor_file_status').fetchone()),('complete','approved',2))
            self.assertEqual(tuple(conn.execute('SELECT user_id,assigned_by FROM translator_file_assignments').fetchone()),(2,1))
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        self.assertEqual(migrate(backup,projects_file=self.projects,migrations=MIGRATIONS[:8]),0)
        with self.assertRaises(MigrationError):self.upgrade(migrations=MIGRATIONS[:8])

    def test_v8_file_group_upgrade_preserves_identity_and_rolls_back_ddl(self):
        self.upgrade(migrations=MIGRATIONS[:7])
        with connect(self.path) as conn:
            from scriptneko.adapters.persistence.projects import DocumentsRepository
            project_id = conn.execute("SELECT id FROM projects WHERE folder='Island'").fetchone()[0]
            missing_id = DocumentsRepository(conn).ensure(project_id, 'missing.json')
            conn.execute("INSERT INTO translator_editor_file_groups(id,project_folder,group_name,file_keys,sort_order) VALUES (99,'Island','Keep group','[\"missing.json\"]',7)")
        backup = self.root / 'before-v8.db'
        with connect(self.path) as source, connect(backup) as target:
            source.backup(target)
        def fail(conn, path):
            MIGRATIONS[7].apply(conn, path)
            raise RuntimeError('Interrupted V8')
        with self.assertRaises(RuntimeError):
            self.upgrade(migrations=(*MIGRATIONS[:7], replace(MIGRATIONS[7], apply=fail)))
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],7)
            self.assertNotIn('revision',[r['name'] for r in conn.execute('PRAGMA table_info(translator_editor_file_groups)')])
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='file_group_operations'").fetchone())
        self.assertEqual(self.upgrade(),len(MIGRATIONS)-7)
        self.assertEqual(self.upgrade(),0)
        with connect(self.path) as conn:
            self.assertEqual(tuple(conn.execute('SELECT id,project_id,group_name,sort_order,revision FROM translator_editor_file_groups').fetchone()),(99,project_id,'Keep group',7,0))
            self.assertEqual([tuple(row) for row in conn.execute('''SELECT m.position,m.document_id,d.file_key
                FROM translator_editor_file_group_members m JOIN documents d ON d.id=m.document_id
                WHERE m.group_id=99 ORDER BY m.position''')], [(0,missing_id,'missing.json')])
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        self.assertEqual(migrate(backup,projects_file=self.projects,migrations=MIGRATIONS[:7]),0)
        with self.assertRaises(MigrationError):
            self.upgrade(migrations=MIGRATIONS[:7])

    def test_v7_task_upgrade_preserves_rows_and_rolls_back_partial_ddl(self):
        self.upgrade(migrations=MIGRATIONS[:6])
        with connect(self.path) as conn:
            conn.execute("INSERT INTO translator_tasks(id,project_folder,title,body,category,created_by) VALUES (91,'Island','Keep task','Body','story',2)")
            conn.execute("INSERT INTO translator_task_comments(id,task_id,user_id,body) VALUES (92,91,2,'Keep reply')")
            conn.execute("INSERT INTO translator_editor_notifications(id,user_id,project_folder,message) VALUES (93,2,'Island','Old notification')")
        backup = self.root / 'before-v7.db'
        with connect(self.path) as source, connect(backup) as target:
            source.backup(target)
        def fail(conn, path):
            MIGRATIONS[6].apply(conn, path)
            raise RuntimeError('Interrupted V7')
        with self.assertRaises(RuntimeError):
            self.upgrade(migrations=(*MIGRATIONS[:6], replace(MIGRATIONS[6], apply=fail)))
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],6)
            self.assertNotIn('revision',[r['name'] for r in conn.execute('PRAGMA table_info(translator_tasks)')])
            self.assertNotIn('task_id',[r['name'] for r in conn.execute('PRAGMA table_info(translator_editor_notifications)')])
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='task_operations'").fetchone())
        self.assertEqual(self.upgrade(),len(MIGRATIONS)-6)
        self.assertEqual(self.upgrade(),0)
        with connect(self.path) as conn:
            row=conn.execute('SELECT id,title,body,category,revision FROM translator_tasks').fetchone()
            self.assertEqual(tuple(row),(91,'Keep task','Body','story',0))
            self.assertEqual(tuple(conn.execute('SELECT id,task_id,body FROM translator_task_comments').fetchone()),(92,91,'Keep reply'))
            self.assertEqual(tuple(conn.execute('SELECT id,message,task_id FROM translator_editor_notifications').fetchone()),(93,'Old notification',None))
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        self.assertEqual(migrate(backup,projects_file=self.projects,migrations=MIGRATIONS[:6]),0)

    def test_v6_receipts_upgrade_is_atomic_and_backup_remains_v5(self):
        self.upgrade(migrations=MIGRATIONS[:5])
        with connect(self.path) as conn:
            conn.execute("INSERT INTO translator_comments(id,file_key,unit_id,user_id,comment_text) VALUES (81,'__editor__','8',2,'Keep old comment')")
        backup = self.root / 'before-v6.db'
        with connect(self.path) as source, connect(backup) as target:
            source.backup(target)
        def fail(conn, path):
            MIGRATIONS[5].apply(conn, path)
            raise RuntimeError('Interrupted V6')
        with self.assertRaises(RuntimeError):
            self.upgrade(migrations=(*MIGRATIONS[:5], replace(MIGRATIONS[5], apply=fail)))
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],5)
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='comment_operations'").fetchone())
        self.assertEqual(self.upgrade(),len(MIGRATIONS)-5)
        self.assertEqual(self.upgrade(),0)
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT comment_text FROM translator_comments WHERE id=81').fetchone()[0], 'Keep old comment')
        with self.assertRaises(MigrationError):
            self.upgrade(migrations=MIGRATIONS[:5])
        self.assertEqual(migrate(backup,projects_file=self.projects,migrations=MIGRATIONS[:5]),0)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / 'old.db'
        self.projects = self.root / 'projects.json'
        self.projects.write_text(json.dumps({'projects': [{'folder': 'Island', 'name': 'Fixture', 'status': 'paused', 'templates': [],
            'guest_password_hash': 'synthetic-hash', 'custom_plugin_setting': {'nested': True}}]}), encoding='utf-8')
        with connect(self.path) as conn:
            conn.executescript(SCHEMA)
            conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'owner','hash','admin'),(2,'member','hash','translator')")
            conn.execute("INSERT INTO translator_project_access(user_id,project_folder,granted_by) VALUES (2,'Island',1)")
            conn.execute("INSERT INTO translator_editor_entries(id,project_folder,file_key,unit_id,source_text,target_text,is_locked) VALUES (8,'Island','dialogue.json','54.660','Hot outside','Gorąco',1)")
            conn.execute("INSERT INTO translator_editor_history(entry_id,user_id,old_text,new_text) VALUES (8,2,'old','Gorąco')")
            conn.execute("INSERT INTO translator_dialogues(project_folder,dialogue_key,target_content) VALUES ('Island','54.660','Historical separate version')")

    def upgrade(self, **kwargs):
        return migrate(self.path, projects_file=self.projects, **kwargs)

    def test_adopts_legacy_preserving_keys_contents_access_and_ids(self):
        original = self.projects.read_bytes()
        self.assertEqual(self.upgrade(), len(MIGRATIONS))
        with connect(self.path) as conn:
            row = dict(conn.execute('SELECT * FROM translator_editor_entries').fetchone())
            self.assertEqual((row['id'], row['unit_id'], row['target_text'], row['is_locked'], row['entry_status']), (8, '54.660', 'Gorąco', 1, 'translated'))
            self.assertEqual(conn.execute('SELECT new_text FROM translator_editor_history').fetchone()[0], 'Gorąco')
            self.assertEqual(conn.execute('SELECT target_content FROM translator_dialogues').fetchone()[0], 'Historical separate version')
            self.assertEqual(conn.execute('SELECT user_id FROM translator_project_access').fetchone()[0], 2)
            identity = tuple(conn.execute('SELECT id,project_id,file_key FROM documents').fetchone())
            data = json.loads(conn.execute('SELECT metadata FROM projects').fetchone()[0])
            self.assertEqual(data['custom_plugin_setting'], {'nested': True})
            conn.execute("UPDATE translator_editor_entries SET entry_status='untranslated'")
        self.assertEqual(self.upgrade(), 0)
        with connect(self.path) as conn:
            self.assertEqual(tuple(conn.execute('SELECT id,project_id,file_key FROM documents').fetchone()), identity)
            self.assertEqual(conn.execute('SELECT entry_status FROM translator_editor_entries').fetchone()[0], 'untranslated')
        self.assertEqual(self.projects.read_bytes(), original)
        verify_legacy_config(self.path, self.projects)

    def test_existing_explicit_status_is_not_backfilled_even_once(self):
        with connect(self.path) as conn:
            conn.execute("ALTER TABLE translator_editor_entries ADD COLUMN entry_status TEXT DEFAULT 'untranslated'")
        self.upgrade()
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT entry_status FROM translator_editor_entries').fetchone()[0], 'untranslated')

    def test_v4_preserves_memory_glossary_authors_and_rolls_back_interrupted_upgrade(self):
        self.upgrade(migrations=MIGRATIONS[:3])
        with connect(self.path) as conn:
            conn.execute("INSERT INTO translator_translation_memory(id,project_folder,source_text,target_text,usage_count,created_by) VALUES (12,'Island','Source','Target',4,2)")
            conn.execute("INSERT INTO translator_glossary(id,project_folder,term,translation,notes,created_by) VALUES (9,'Island','Term','Translation','Preserve note',2)")
        def fail(conn, path):
            MIGRATIONS[3].apply(conn, path)
            raise RuntimeError('Interrupted V4')
        with self.assertRaises(RuntimeError):
            self.upgrade(migrations=(*MIGRATIONS[:3], replace(MIGRATIONS[3],apply=fail)))
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM schema_migrations').fetchone()[0], 3)
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='legacy_translation_memory_v3'").fetchone())
            self.assertEqual(conn.execute('SELECT usage_count FROM translator_translation_memory').fetchone()[0], 4)
        self.assertEqual(self.upgrade(), len(MIGRATIONS) - 3)
        self.assertEqual(self.upgrade(), 0)
        with connect(self.path) as conn:
            row = dict(conn.execute('SELECT * FROM translator_translation_memory').fetchone())
            self.assertEqual((row['id'],row['usage_count'],row['created_by'],row['source_locale'],row['target_locale']), (12,4,2,'en','pl'))
            self.assertEqual(conn.execute('SELECT notes FROM translator_glossary').fetchone()[0], 'Preserve note')
            self.assertEqual(conn.execute('SELECT target_text FROM legacy_translation_memory_v3').fetchone()[0], 'Target')
            self.assertEqual(conn.execute('SELECT id FROM legacy_glossary_v3').fetchone()[0], 9)

    def test_interruption_rolls_back_ddl_data_and_ledger_then_retry_succeeds(self):
        def fail(conn, path):
            MIGRATIONS[1].apply(conn, path)
            raise KeyboardInterrupt('synthetic power loss before commit')
        with self.assertRaises(KeyboardInterrupt):
            self.upgrade(migrations=(MIGRATIONS[0], replace(MIGRATIONS[1], apply=fail)))
        with connect(self.path) as conn:
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='schema_migrations'").fetchone())
            self.assertNotIn('entry_status', [r['name'] for r in conn.execute('PRAGMA table_info(translator_editor_entries)')])
            self.assertEqual(conn.execute('SELECT target_text FROM translator_editor_entries').fetchone()[0], 'Gorąco')
        self.assertEqual(self.upgrade(), len(MIGRATIONS))

    def test_newer_and_inconsistent_ledgers_fail_without_mutations(self):
        self.upgrade()
        for version, name in ((len(MIGRATIONS) + 1, 'future'), (len(MIGRATIONS) + 2, 'gap')):
            with connect(self.path) as conn:
                conn.execute('INSERT INTO schema_migrations(version,name) VALUES (?,?)', (version, name))
            with self.assertRaises(MigrationError):
                self.upgrade()
            with connect(self.path) as conn:
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM schema_migrations').fetchone()[0], len(MIGRATIONS) + 1)
                conn.execute('DELETE FROM schema_migrations WHERE version=?', (version,))

    def test_process_death_before_commit_recovers_on_next_connection(self):
        import subprocess
        import sys
        code = '''
from dataclasses import replace
import os, sys
from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate
def fail(conn, path):
    MIGRATIONS[1].apply(conn, path)
    os._exit(27)
migrate(sys.argv[1], projects_file=sys.argv[2], migrations=(MIGRATIONS[0], replace(MIGRATIONS[1], apply=fail)))
'''
        result = subprocess.run([sys.executable, '-c', code, str(self.path), str(self.projects)], capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 27, result.stderr)
        with connect(self.path) as conn:
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='projects'").fetchone())
            self.assertEqual(conn.execute('SELECT target_text FROM translator_editor_entries').fetchone()[0], 'Gorąco')
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        self.assertEqual(self.upgrade(), len(MIGRATIONS))

    def test_invalid_import_rolls_back_and_preserves_json(self):
        self.projects.write_text('{broken')
        with self.assertRaises(MigrationError):
            self.upgrade()
        self.assertEqual(self.projects.read_text(), '{broken')
        with connect(self.path) as conn:
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='projects'").fetchone())

    def test_retained_json_cannot_become_an_unnoticed_second_writer(self):
        self.upgrade()
        self.projects.write_text('{"projects": []}')
        with self.assertRaisesRegex(MigrationError, 'changed after'):
            verify_legacy_config(self.path, self.projects)

    def test_backup_can_be_restored_and_upgraded_independently(self):
        backup = self.root / 'backup.db'
        with connect(self.path) as source, connect(backup) as destination:
            source.backup(destination)
        self.upgrade()
        self.assertEqual(migrate(backup, projects_file=self.projects), len(MIGRATIONS))
        with connect(backup) as conn:
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(conn.execute('SELECT unit_id FROM translator_editor_entries').fetchone()[0], '54.660')

    def test_uow_rolls_back_uncommitted_work_and_closes_on_all_paths(self):
        self.upgrade()
        for failure in (False, True):
            try:
                with UnitOfWork(self.path, write=True) as work:
                    work.connection.execute("UPDATE translator_editor_entries SET target_text='lost'")
                    if failure:
                        raise ValueError('fixture')
            except ValueError:
                pass
            with self.assertRaises(sqlite3.ProgrammingError):
                work.connection.execute('SELECT 1')
            with connect(self.path) as conn:
                self.assertEqual(conn.execute('SELECT target_text FROM translator_editor_entries').fetchone()[0], 'Gorąco')

    def test_v5_failure_keeps_v4_usable_and_retry_creates_empty_queue(self):
        self.upgrade(migrations=MIGRATIONS[:4])
        def fail(conn, projects):
            MIGRATIONS[4].apply(conn, projects)
            raise RuntimeError('Interrupted queue migration')
        with self.assertRaises(RuntimeError):
            self.upgrade(migrations=(*MIGRATIONS[:4], replace(MIGRATIONS[4], apply=fail)))
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM schema_migrations').fetchone()[0], 4)
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='translation_jobs'").fetchone())
        self.assertEqual(self.upgrade(), len(MIGRATIONS) - 4)
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM translation_jobs').fetchone()[0], 0)
            self.assertEqual(conn.execute('SELECT target_text FROM translator_editor_entries').fetchone()[0], 'Gorąco')


if __name__ == '__main__':
    unittest.main()
