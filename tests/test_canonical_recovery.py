"""V30 backup/copy preserve every row and ID, including retired/evidence data."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile

import test_plugin_app as fixture
from fixture_data import insert_entry, insert_task, seed_job
from scriptneko.bootstrap.migration import migrate_data
from scriptneko.bootstrap.recovery import create_backup, restore_backup


def snapshot(path):
    with closing(sqlite3.connect(path)) as conn:
        if conn.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise AssertionError('Invalid synthetic database')
        if conn.execute('PRAGMA foreign_key_check').fetchall():
            raise AssertionError('Broken synthetic relation')
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        return {table: sorted(conn.execute('SELECT * FROM "' + table + '"').fetchall(), key=repr) for table in tables}


class CanonicalRecoveryTests(fixture.AppTestCase):
    def test_copy_and_restore_keep_active_retired_and_historical_identifiers(self):
        runtime = fixture.application._get_current_object()
        project_id = fixture.project_id()
        active = runtime.projects.create(1, {'folder':'Active', 'name':'Active', 'templates':['fixture']})
        with runtime.project_work(write=True) as work:
            conn = work.connection
            entry = insert_entry(conn, 'Fixture', 'history.json', unit_id='one', source_text='Source',
                                 target_text='Target', revision=12, last_edited_by=1).lastrowid
            document = conn.execute('SELECT document_id FROM translator_editor_entries WHERE id=?', (entry,)).fetchone()[0]
            insert_task(conn, project_id, document_id=document, entry_id=entry, title='Retained task', revision=7)
            conn.execute("INSERT INTO translator_comments(kind,entry_id,user_id,comment_text) VALUES ('editor',?,1,'Retained comment')", (entry,))
            conn.execute("INSERT INTO translator_edit_history(document_id,unit_id,user_id,old_text,new_text) VALUES (?,'one',1,'Before','Target')", (document,))
            seed_job(conn, '''INSERT INTO translation_jobs
                (id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,state,created_at,updated_at)
                VALUES ('retained-job','Fixture','history.json',?,1,'fixture','hash','{}','completed',1,2)''', (project_id,))
            conn.execute("INSERT INTO translation_batches(id,job_id,position,snapshot,state,operation_id,unit_count) VALUES ('retained-batch','retained-job',0,'{}','applied','retained-operation',1)")
            conn.execute("INSERT INTO translation_attempts(id,batch_id,number,state,started_at) VALUES ('retained-attempt','retained-batch',1,'received',1)")
            insert_entry(conn, 'Active', 'current.json', unit_id='one', source_text='Active source')
            conn.execute("INSERT INTO translator_glossary(project_folder,term,translation) VALUES ('Fixture','Historical term','Historical target')")
            conn.execute("INSERT INTO translator_dialogue_files(project_folder,filename) VALUES ('Fixture','old.json')")
            work.commit()
        runtime.projects.retire(1, project_id, delete_folder=False)
        runtime.close()
        original = snapshot(runtime.paths.database)
        with closing(sqlite3.connect(runtime.paths.database)) as conn:
            self.assertIsNone(conn.execute('SELECT metadata FROM projects WHERE id=?', (project_id,)).fetchone()[0])
        self.assertTrue(any(row[0] == active['id'] for row in original['projects']))
        with tempfile.TemporaryDirectory(prefix='scriptneko-canonical-recovery-') as directory:
            root = Path(directory)
            code_root = Path(__file__).resolve().parents[1]
            code = {name:code_root / name for name in ('app.py', 'pyproject.toml', 'uv.lock', 'source-manifest.json')}
            archive = root / 'backup.zip'
            create_backup(runtime.paths.root, archive, code_files=code, version='canonical-fixture')
            restore_backup(archive, root / 'restored')
            migrate_data(runtime.paths.root, root / 'copied')
            for copy in (root / 'restored/data', root / 'copied'):
                self.assertEqual(snapshot(copy / 'translator.db'), original)
                self.assertEqual((copy / 'installation-id').read_bytes(), (runtime.paths.root / 'installation-id').read_bytes())
            self.assertEqual(snapshot(runtime.paths.database), original)
