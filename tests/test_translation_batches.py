"""Real durable batch identities and bounded views, entirely offline."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from fixture_data import fixture_source, FixtureData, seed_job
from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate
from scriptneko.adapters.persistence.translation_batches import TranslationBatchesRepository, PAYLOAD_BYTES
from scriptneko.domain.translation import build_request, freeze_dialogue_rows
from scriptneko.sdk import TranslationResponse


class TranslationBatchTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.client = self.runtime.app.test_client()
        fixture.authenticate(self.client)
        self.project = fixture.project_id()
        self.path = self.runtime.paths.projects / 'Fixture/a.json'
        self.path.write_text(json.dumps({'entries': [
            {'id':'1','text':'  Hello\nworld :: literal  '}, {'id':'2','text':'Bye'}]}), encoding='utf-8')
        self.job = self.runtime.jobs.create_file(*fixture_source(self.runtime, self.path),
                                                {'BATCH_SIZE':10}, 'fixture', 1)
        self.feed = f'/api/v1/projects/{self.project}/translation-batches'
        with self.runtime.edit_work() as work:
            self.batch = work.connection.execute('SELECT id FROM translation_batches WHERE job_id=?',
                                                  (self.job['id'],)).fetchone()[0]
        self.detail = f'/api/v1/jobs/{self.job["id"]}/batches/{self.batch}'

    def checked(self, response, schema, document='jobs'):
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        from jsonschema import Draft202012Validator
        spec = json.loads((fixture.ROOT/f'schemas/{document}.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator({'$ref':'#/components/schemas/'+schema,
                             'components':spec['components']}).validate(response.json)
        return response.json

    def page(self, **query):
        return self.checked(self.client.get(self.feed, query_string=query), 'BatchPage', 'translation-diagnostics')

    def add_attempt(self, state='received', number=1, batch=None, error=None):
        identity = uuid4().hex
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('''INSERT INTO translation_attempts
                (id,batch_id,number,state,started_at,finished_at,error_code) VALUES (?,?,?,?,?,?,?)''',
                (identity,batch or self.batch,number,state,number,number+0.5,error))
            work.commit()
        return identity

    def batch_state(self, state, result=None):
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE translation_batches SET state=?,result=? WHERE id=?',
                                    (state,json.dumps(result) if result is not None else None,self.batch))
            work.commit()

    def test_one_batch_many_retries_latest_filter_and_applied_success(self):
        self.assertEqual(self.page()['total'], 0)
        self.add_attempt('failed')
        self.assertEqual((self.page()['total'], self.page()['items'][0]['state']), (1,'error'))
        self.add_attempt('dispatched',2)
        self.assertEqual(self.page()['items'][0]['state'],'sent')
        self.assertEqual(self.page(filter='error')['total'],0)
        self.add_attempt('received',3)
        self.batch_state('received', {'2':'B','1':'A'})
        self.assertEqual(self.page()['items'][0]['state'],'saving')
        self.assertEqual(self.page(filter='success')['total'],0)
        self.batch_state('applied', {'2':'B','1':'A'})
        page = self.page(filter='success')
        self.assertEqual((page['total'],page['items'][0]['attempts_total']), (1,3))
        self.assertEqual(page['items'][0]['state'],'translated')

    def test_uncertain_and_failed_application_are_errors_not_translated(self):
        self.add_attempt('uncertain',error='timeout')
        self.assertEqual(self.page(filter='error')['items'][0]['state'],'uncertain')
        self.add_attempt('received',2,error='conflict')
        self.batch_state('received', {'1':'A','2':'B'})
        self.assertEqual(self.page(filter='error')['items'][0]['state'],'error')

    def test_metadata_feed_does_not_decode_private_snapshots_or_response_payloads(self):
        self.add_attempt()
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE translation_batches SET snapshot='invalid-private-json',result='private-result'")
            work.connection.execute("UPDATE translation_attempts SET response_text='private-raw'")
            work.commit()
        page = self.page()
        self.assertEqual(page['total'],1)
        self.assertNotIn('private', json.dumps(page))

    def test_detail_joins_exact_sent_source_and_parsed_targets_by_unit_identity(self):
        self.add_attempt()
        self.batch_state('applied', {'2':'SECOND','1':'FIRST'})
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE translator_editor_entries SET source_text='Live changed',target_text='Live changed'")
            work.commit()
        detail = self.checked(self.client.get(self.detail), 'TranslationBatchDetail')
        self.assertEqual([(r['unit_id'],r['source'],r['target']) for r in detail['rows']],
                         [('1','Hello world :: literal','FIRST'),('2','Bye','SECOND')])
        self.assertEqual(detail['rows'][0]['character_name'],None)
        self.assertNotIn('Live changed',json.dumps(detail))
        self.assertEqual(detail['latest_attempt']['id'],detail['attempts'][0]['id'])

    def test_attempts_are_paged_without_truncating_rows_or_changing_latest_header(self):
        with self.runtime.edit_work(write=True) as work:
            work.connection.executemany('''INSERT INTO translation_attempts
                (id,batch_id,number,state,started_at) VALUES (?, ?,?,'received',?)''',
                [(f'attempt-{i}',self.batch,i,i) for i in range(1,131)])
            work.commit()
        self.batch_state('applied', {'1':'A','2':'B'})
        first = self.checked(self.client.get(self.detail),'TranslationBatchDetail')
        second = self.checked(self.client.get(self.detail+'?page=2'),'TranslationBatchDetail')
        self.assertEqual((first['attempts_total'],len(first['attempts']),len(second['attempts'])),(130,100,30))
        self.assertEqual(first['latest_attempt']['number'],130)
        self.assertEqual(second['latest_attempt']['number'],130)
        self.assertEqual(second['attempts'][0]['number'],30)
        self.assertEqual(first['rows'],second['rows'])
        self.assertEqual(self.page()['total'],1)

    def test_new_jobs_freeze_display_names_in_addition_to_source_speaker(self):
        self.runtime.jobs.control(self.job['id'],1,'cancel')
        current = self.runtime.project_configuration.read(1,self.project)
        self.runtime.project_configuration.update(1,self.project, {
            'revision':current['revision'],'characters':[dict(id=uuid4().hex,name='Rinne',speakers=['rin'],aliases=[],
                gender='F',desc='Quiet.',external_refs=[])]})
        template = self.runtime.templates.get_template('fixture')
        source = self.path.with_name('speakers.json')
        source.write_text(json.dumps({'entries':[{'id':'1','text':'Hello'},{'id':'2','text':'Bye'}]}),encoding='utf-8')
        with patch.object(self.runtime.templates,'get_template',return_value=template), \
                patch.object(template,'extract_texts',return_value=[('1','N','Hello','ＲＩＮ'),('2','N','Bye',None)]):
            fresh = self.runtime.jobs.create_file(*fixture_source(self.runtime,source),{'BATCH_SIZE':10},'fixture',1,fresh=True)
        with patch.object(self.runtime.plugins,'generate',return_value=TranslationResponse('2::B\n1::A')):
            self.runtime.jobs.run_once(fresh['id'])
        new_batch = self.page()['items'][0]
        url = f'/api/v1/jobs/{fresh["id"]}/batches/{new_batch["batch_id"]}'
        detail = self.checked(self.client.get(url),'TranslationBatchDetail')
        self.assertEqual((detail['rows'][0]['speaker'],detail['rows'][0]['character_name']),('ＲＩＮ','Rinne'))
        current = self.runtime.project_configuration.read(1,self.project)
        self.runtime.project_configuration.update(1,self.project,{'revision':current['revision'],'characters':[]})
        self.assertEqual(self.client.get(url).json['rows'][0]['character_name'],'Rinne')

    def test_renamed_and_detached_documents_preserve_original_job_batch_history(self):
        with self.runtime.edit_work(write=True) as work:
            seed_job(work.connection,'''INSERT INTO translation_jobs
                (id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,state,created_at,updated_at)
                VALUES ('detached-history','Fixture','detached.json',?,1,'deepseek','hash','{}','completed',1,1)''',
                (self.project,))
            document = work.connection.execute("SELECT document_id FROM translation_jobs WHERE id='detached-history'").fetchone()[0]
            work.connection.execute('''INSERT INTO translation_batches
                (id,job_id,position,snapshot,state,operation_id,unit_count)
                VALUES ('detached-batch','detached-history',0,'{}','applied','detached-operation',1)''')
            work.commit()
        self.add_attempt(batch='detached-batch')
        detail = '/api/v1/jobs/detached-history/batches/detached-batch'
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE documents SET file_key='renamed.json' WHERE id=?",(document,))
            work.commit()
        self.assertEqual(self.page(file_key='detached.json')['total'],0)
        self.assertEqual(self.page(file_key='renamed.json')['total'],1)
        self.assertEqual(self.client.get(detail).json['file_key'],'renamed.json')
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('DELETE FROM documents WHERE id=?',(document,))
            work.commit()
        self.assertEqual(self.page(file_key='detached.json')['total'],1)
        FixtureData(self.runtime.paths.database).document('Fixture','detached.json')
        self.assertEqual(self.page()['total'],1)
        self.assertEqual(self.page(file_key='detached.json')['total'],0)
        self.assertEqual(self.client.get(detail).json['file_key'],'detached.json')

    def test_payload_bytes_and_row_count_are_bounded_before_decode(self):
        self.add_attempt()
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE translation_batches SET result=?',
                                    (json.dumps({'1':'ą'*PAYLOAD_BYTES},ensure_ascii=False),))
            work.commit()
        response = self.client.get(self.detail)
        self.assertEqual((response.status_code,response.json['code']),(413,'too_large'))
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE translation_batches SET result=NULL,snapshot=?',
                                    (json.dumps({'units':[['1','N','source',None]]*1001}),))
            work.commit()
        self.assertEqual(self.client.get(self.detail).status_code,413)

    def test_compaction_removes_table_texts_without_changing_number_or_metadata(self):
        self.add_attempt()
        self.batch_state('applied',{'1':'A','2':'B'})
        before = self.client.get(self.detail).json
        with self.runtime.edit_work(write=True) as work:
            from scriptneko.adapters.persistence.job_retention import JobRetentionRepository
            JobRetentionRepository(work.connection).compact(self.job['id'],12345)
            work.commit()
        after = self.checked(self.client.get(self.detail),'TranslationBatchDetail')
        self.assertEqual((after['rows'],after['compacted_at']),(None,12345))
        self.assertEqual(after['batch_number'],before['batch_number'])
        self.assertEqual(after['attempts'],before['attempts'])

    def test_v38_backfill_and_allocator_are_stable_and_do_not_reuse_published_numbers(self):
        with tempfile.TemporaryDirectory() as temporary:
            database = Path(temporary)/'v37.sqlite'
            # Create the actual historical schema. Removing one ledger row from
            # a current database would counterfeit V37 and leave a ledger gap.
            migrate(database, migrations=MIGRATIONS[:37])
            with self.runtime.edit_work() as work, closing(sqlite3.connect(database)) as old:
                old.execute('PRAGMA foreign_keys=ON')
                with old:
                    for table in ('translator_users','projects','documents','translation_jobs','translation_batches'):
                        columns = [row[1] for row in old.execute(f'PRAGMA table_info({table})')]
                        names = ','.join(columns)
                        rows = work.connection.execute(f'SELECT {names} FROM {table} ORDER BY rowid').fetchall()
                        old.executemany(f'INSERT INTO {table} ({names}) VALUES ({",".join("?" for _ in columns)})', rows)
                self.assertEqual(old.execute('SELECT MAX(version),COUNT(*) FROM schema_migrations').fetchone(), (37,37))
                self.assertIsNone(old.execute("SELECT name FROM sqlite_master WHERE name='translation_batch_numbers'").fetchone())
                self.assertEqual(old.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.assertEqual(migrate(database,migrations=MIGRATIONS[:38]),1)
            self.assertEqual(migrate(database,migrations=MIGRATIONS[:38]),0)
            with closing(sqlite3.connect(database)) as upgraded:
                self.assertEqual(upgraded.execute('SELECT number,batch_id FROM translation_batch_numbers').fetchall(),[(1,self.batch)])
                upgraded.execute('PRAGMA foreign_keys=ON')
                with upgraded:
                    original = upgraded.execute('SELECT job_id,position,snapshot,unit_count FROM translation_batches WHERE id=?',
                                                (self.batch,)).fetchone()
                    upgraded.execute('DELETE FROM translation_batches WHERE id=?',(self.batch,))
                    upgraded.execute('''INSERT INTO translation_batches
                        (id,job_id,position,snapshot,state,operation_id,unit_count) VALUES (?,?,?,?,'pending',?,?)''',
                        ('replacement-batch',*original[:3],'replacement-operation',original[3]))
                self.assertEqual(upgraded.execute('SELECT number FROM translation_batch_numbers').fetchone()[0],2)
                upgraded.execute('VACUUM')
                self.assertEqual(upgraded.execute('SELECT number FROM translation_batch_numbers').fetchone()[0],2)
            self.assertEqual(migrate(database),len(MIGRATIONS)-38)
            self.assertEqual(migrate(database),0)
            with closing(sqlite3.connect(database)) as upgraded:
                self.assertEqual(upgraded.execute('SELECT version,name FROM schema_migrations ORDER BY version').fetchall(),
                                 [(item.version,item.name) for item in MIGRATIONS])
                self.assertEqual(upgraded.execute('SELECT number FROM translation_batch_numbers').fetchone()[0],2)
                self.assertEqual(upgraded.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_feed_paginates_distinct_real_batches_with_one_latest_attempt_each(self):
        self.runtime.jobs.control(self.job['id'],1,'cancel')
        path = self.path.with_name('many.json')
        path.write_text(json.dumps({'entries':[{'id':str(i),'text':f'Source {i}'}
                                                     for i in range(22)]}),encoding='utf-8')
        fresh=self.runtime.jobs.create_file(*fixture_source(self.runtime,path),{'BATCH_SIZE':1},'fixture',1,fresh=True)
        with self.runtime.edit_work(write=True) as work:
            batches=work.connection.execute('SELECT id FROM translation_batches WHERE job_id=? ORDER BY position',
                                             (fresh['id'],)).fetchall()
            work.connection.executemany('''INSERT INTO translation_attempts
                (id,batch_id,number,state,started_at) VALUES (?, ?,1,'dispatched',?)''',
                [(f'feed-{i}',batch['id'],i) for i,batch in enumerate(batches)])
            work.commit()
        ids=[]
        numbers=[]
        for page in range(1,9):
            result=self.page(page=page,per_page=3)
            self.assertEqual(result['total'],22)
            ids.extend(item['batch_id'] for item in result['items'])
            numbers.extend(item['batch_number'] for item in result['items'])
        self.assertEqual(len(ids),len(set(ids)))
        self.assertEqual(len(ids),22)
        self.assertEqual(numbers,sorted(numbers,reverse=True))

    def test_roles_query_validation_and_cross_job_batch_isolation(self):
        self.add_attempt()
        for suffix in ('?other=1','?page=0','?page=1&page=2','?per_page=101'):
            for url in (self.feed,self.detail):
                self.assertEqual(self.client.get(url+suffix).status_code,400)
        self.assertEqual(self.client.get(self.feed+'?filter=bad').status_code,400)
        self.assertEqual(self.client.get(self.feed+'?file_key=../a.json').status_code,400)
        self.assertEqual(self.client.get(self.detail.replace(self.job['id'],'different-job')).status_code,404)
        for admin,expected in ((None,401),(False,403)):
            client = self.runtime.app.test_client()
            if admin is not None:
                fixture.authenticate(client,admin=admin)
            for url in (self.feed,self.detail):
                self.assertEqual(client.get(url).status_code,expected)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE projects SET metadata=NULL WHERE id=?',(self.project,))
            work.commit()
        self.assertEqual(self.client.get(self.feed).status_code,404)
        self.assertEqual(self.client.get(self.detail).status_code,404)

    def test_history_query_plans_start_at_project_documents_and_indexed_children(self):
        self.add_attempt()
        class Recorder:
            def __init__(self, connection):
                self.connection,self.queries=connection,[]
            def execute(self,sql,args=()):
                self.queries.append((sql,args))
                return self.connection.execute(sql,args)
        with self.runtime.edit_work() as work:
            for key in (None,'a.json','missing.json'):
                recorder=Recorder(work.connection)
                TranslationBatchesRepository(recorder).batch_page(self.project,key,1,20,'all')
                for sql,args in recorder.queries:
                    if not sql.startswith('WITH scoped_jobs'):
                        continue
                    plan=[row['detail'] for row in work.connection.execute('EXPLAIN QUERY PLAN '+sql,args)]
                    self.assertFalse(any(p.startswith(('SCAN a','SCAN b')) for p in plan),plan)
                    self.assertTrue(any(p.startswith('SEARCH b USING ') and 'job_id=?' in p for p in plan),plan)
                    self.assertTrue(any(p.startswith('SEARCH a USING ') and 'batch_id=?' in p for p in plan),plan)


class FrozenRowsTests(unittest.TestCase):
    def test_unique_normalized_binding_ambiguity_narrator_and_literal_segments(self):
        def character(identity,name,speakers):
            return dict(id=identity,name=name,speakers=speakers,aliases=[],gender='N',desc='')
        context=dict(characters=[character('a','Rinne',['ＲＩＮ']),character('b','One',['dup']),
                                 character('c','Two',['DUP'])],story_context='',glossary=[],
                     prompt='',prompt_mode='default',source_locale='en',target_locale='pl')
        units=[('1','N','  Hello\nworld :: literal  ','rin'),('2','N','Bye','dup'),('3','N','Narrator',None)]
        request=build_request(units,{},'a.json','batch',context,project_id='project')
        rows=freeze_dialogue_rows(units,request,context)
        self.assertEqual(rows[0]['character_name'],'Rinne')
        self.assertEqual(rows[0]['source'],'Hello world :: literal')
        self.assertIsNone(rows[1]['character_name'])
        self.assertIsNone(rows[2]['speaker'])
        self.assertIsNone(rows[2]['character_name'])
