"""Synthetic history/files only. No production log content or paid providers."""
from fixture_data import seed_job

from concurrent.futures import ThreadPoolExecutor
from logging.handlers import RotatingFileHandler
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest
import uuid
import test_plugin_app as fixture
from scriptneko.adapters.diagnostic_files import ActiveDiagnosticFiles
from scriptneko.adapters.persistence.translation_diagnostics import AttemptsRepository
from scriptneko.services.projects import ProjectError

BASE='/api/v1/operations/diagnostic-files'


class Scenarios:
    def setUp(self):
        self.runtime=fixture.application._get_current_object()
        self.app=self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE']=self.profile
        self.client=self.app.test_client();fixture.authenticate(self.client)
        self.project=fixture.project_id()
        self.url=f'/api/v1/projects/{self.project}/translation-attempts'
        self.handlers={name:RotatingFileHandler(self.runtime.paths.root/f'fixture-{name}.log',maxBytes=1000,backupCount=1,encoding='utf-8') for name in ('api','errors')}
        for handler in self.handlers.values():
            self.addCleanup(handler.close)
            handler.stream.write('synthetic-original\n');handler.flush()
        self.files=ActiveDiagnosticFiles(lambda:self.handlers,lambda:False)
        self.runtime.translation_diagnostics.files=self.files
        with self.runtime.edit_work(write=True) as work:
            seed_job(work.connection, '''INSERT INTO translation_jobs
                (id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,state,error_message,created_at,updated_at)
                VALUES ('diagnostic-job','Fixture','a.json',?,1,'PRIVATE_PROVIDER','hash','{}','completed','PRIVATE_ERROR',1,1)''',(self.project,))
            work.connection.execute("INSERT INTO translation_batches (id,job_id,position,snapshot,state,operation_id,unit_count) VALUES ('diagnostic-batch','diagnostic-job',0,'{}','applied','diagnostic-operation',1)")
            work.connection.executemany('''INSERT INTO translation_attempts
                (id,batch_id,number,state,started_at,finished_at,error_code) VALUES (?,'diagnostic-batch',?,?,100,101,'PRIVATE_ERROR_CODE')''',
                [(f'attempt-{i:04}',i+1,('received','failed','uncertain','dispatched')[i%4]) for i in range(124)])
            work.commit()

    def command(self):
        return dict(revision=self.client.get(BASE).json['revision'],operation_id=uuid.uuid4().hex)

    def add_attempts(self, connection, project_id, file_key, job_id, records):
        folder=connection.execute('SELECT folder FROM projects WHERE id=?',(project_id,)).fetchone()['folder']
        seed_job(connection, '''INSERT INTO translation_jobs
            (id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,state,created_at,updated_at)
            VALUES (?,?,?,?,1,'gemini','hash','{}','completed',1,1)''',
            (job_id,folder,file_key,project_id))
        batch_id=job_id+'-batch'
        connection.execute('''INSERT INTO translation_batches
            (id,job_id,position,snapshot,state,operation_id,unit_count) VALUES (?,?,0,'{}','applied',?,1)''',
            (batch_id,job_id,job_id+'-operation'))
        connection.executemany('''INSERT INTO translation_attempts
            (id,batch_id,number,state,started_at,finished_at,error_code) VALUES (?,?,?,?,?,NULL,NULL)''',
            [(identity,batch_id,index,state,started) for index,(identity,state,started) in enumerate(records,1)])

    def test_project_scope_pagination_filters_and_file_keys(self):
        with self.runtime.edit_work(write=True) as work:
            self.add_attempts(work.connection,self.project,'chapter/b.json','scope-b',
                              [('scope-b-old','received',99),('scope-b-new','failed',102)])
            self.add_attempts(work.connection,self.project,'c.json','scope-c',[('scope-c-new','received',103)])
            work.commit()
        response=self.client.get(self.url,query_string=dict(page=1,per_page=2))
        self.assertEqual(response.status_code,200,response.json)
        page=response.json
        self.assertIsNone(page['file_key'])
        self.assertEqual(page['project_id'],self.project)
        self.assertEqual(page['total'],127)
        self.assertEqual([(item['id'],item['file_key']) for item in page['items']],
                         [('scope-c-new','c.json'),('scope-b-new','chapter/b.json')])
        self.assertNotIn('PRIVATE',response.text)
        self.assertEqual(response.headers['Cache-Control'],'no-store')
        self.assertFalse(response.headers.getlist('Set-Cookie'))
        ids=[]
        for number in range(1,8):
            result=self.client.get(self.url,query_string=dict(page=number,per_page=20)).json
            self.assertIsNone(result['file_key'])
            ids.extend(item['id'] for item in result['items'])
        self.assertEqual(ids,['scope-c-new','scope-b-new',*[f'attempt-{i:04}' for i in reversed(range(124))],'scope-b-old'])
        for status,total in [('error',63),('success',33)]:
            result=self.client.get(self.url,query_string=dict(filter=status,per_page=100)).json
            self.assertEqual(result['total'],total)
            self.assertEqual(len(result['items']),total)
        filtered=self.client.get(self.url,query_string=dict(file_key='chapter/b.json')).json
        self.assertEqual(filtered['file_key'],'chapter/b.json')
        self.assertEqual(filtered['total'],2)
        self.assertEqual({item['file_key'] for item in filtered['items']},{'chapter/b.json'})
        self.assertEqual(self.client.get(self.url,query_string=dict(page=100000)).json['items'],[])

    def test_project_and_file_scopes_do_not_leak_other_project_history(self):
        with self.runtime.project_work(write=True) as work:
            other=work.projects.create({'folder':'Other','name':'Other','templates':[],'status':'active'})
            work.commit()
        with self.runtime.edit_work(write=True) as work:
            self.add_attempts(work.connection,other.id,'a.json','other-project',
                              [('other-project-attempt','received',1000)])
            self.add_attempts(work.connection,self.project,'different.json','other-file',
                              [('other-file-attempt','received',1000)])
            work.commit()
        all_files=self.client.get(self.url,query_string=dict(per_page=100)).json
        self.assertEqual(all_files['total'],125)
        self.assertNotIn('other-project-attempt',{item['id'] for item in all_files['items']})
        one_file=self.client.get(self.url,query_string=dict(file_key='a.json',per_page=100)).json
        self.assertEqual(one_file['total'],124)
        self.assertEqual({item['job_id'] for item in one_file['items']},{'diagnostic-job'})
        other_page=self.client.get(f'/api/v1/projects/{other.id}/translation-attempts').json
        self.assertEqual(other_page['total'],1)
        self.assertEqual(other_page['items'][0]['id'],'other-project-attempt')

    def test_renamed_document_owns_history_at_current_key(self):
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('''UPDATE documents SET file_key='renamed/a.json'
                WHERE id=(SELECT document_id FROM translation_jobs WHERE id='diagnostic-job')''')
            work.commit()
        project=self.client.get(self.url).json
        self.assertEqual(project['total'],124)
        self.assertEqual({item['file_key'] for item in project['items']},{'renamed/a.json'})
        current=self.client.get(self.url,query_string=dict(file_key='renamed/a.json')).json
        self.assertEqual(current['total'],124)
        self.assertEqual({item['file_key'] for item in current['items']},{'renamed/a.json'})
        self.assertEqual(self.client.get(self.url,query_string=dict(file_key='a.json')).json['total'],0)
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute("SELECT file_key FROM translation_jobs WHERE id='diagnostic-job'").fetchone()['file_key'],'a.json')

    def test_deleted_history_survives_but_does_not_attach_to_replacement(self):
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('''DELETE FROM documents
                WHERE id=(SELECT document_id FROM translation_jobs WHERE id='diagnostic-job')''')
            work.commit()
        for query in [{},dict(file_key='a.json')]:
            page=self.client.get(self.url,query_string=query).json
            self.assertEqual(page['total'],124)
            self.assertEqual({item['file_key'] for item in page['items']},{'a.json'})
        with self.runtime.edit_work(write=True) as work:
            self.assertIsNone(work.connection.execute('SELECT id FROM documents WHERE project_id=? AND file_key=?',(self.project,'a.json')).fetchone())
            self.add_attempts(work.connection,self.project,'a.json','replacement',
                              [('replacement-attempt','received',200)])
            work.commit()
        project=self.client.get(self.url).json
        self.assertEqual(project['total'],125)
        self.assertIsNone(project['file_key'])
        replacement=self.client.get(self.url,query_string=dict(file_key='a.json')).json
        self.assertEqual(replacement['total'],1)
        self.assertEqual(replacement['items'][0]['id'],'replacement-attempt')

    def test_project_scope_rechecks_current_administrator_role(self):
        fixture.data().account_role(1,'translator')
        for url in [self.url,self.url+'?file_key=a.json']:
            self.assertEqual(self.client.get(url).status_code,403)

    def test_project_and_file_query_plans_lookup_attempts_by_scoped_batches(self):
        class RecordingConnection:
            def __init__(self,connection):
                self.connection,self.queries=connection,[]

            def execute(self,sql,args=()):
                self.queries.append((sql,args))
                return self.connection.execute(sql,args)

        with self.runtime.edit_work() as work:
            for key in [None,'a.json','missing.json']:
                for status in ['all','error','success']:
                    recorder=RecordingConnection(work.connection)
                    AttemptsRepository(recorder).page(self.project,key,1,20,status)
                    projections=[(sql,args) for sql,args in recorder.queries if sql.startswith('WITH scoped_jobs')]
                    self.assertEqual(len(projections),2)
                    for sql,args in projections:
                        plan=[row['detail'] for row in work.connection.execute('EXPLAIN QUERY PLAN '+sql,args)]
                        self.assertFalse(any(detail.startswith(('SCAN a','SCAN b')) for detail in plan),plan)
                        self.assertTrue(any(detail.startswith('SEARCH a USING ') and 'batch_id=?' in detail for detail in plan),plan)
                        self.assertTrue(any(detail.startswith('SEARCH b USING ') and 'job_id=?' in detail for detail in plan),plan)
                        self.assertTrue(any('translation_job_document_history' in detail for detail in plan),plan)

    def test_all_pages_filters_and_tie_breaker_without_raw_values(self):
        ids=[]
        for page in range(1,8):
            result=self.client.get(self.url,query_string=dict(file_key='a.json',page=page,per_page=20))
            self.assertEqual(result.status_code,200,result.json)
            self.assertEqual(result.json['total'],124)
            self.assertEqual({item['file_key'] for item in result.json['items']},{'a.json'})
            self.assertNotIn('PRIVATE',result.text)
            ids.extend(item['id'] for item in result.json['items'])
            self.assertEqual(result.headers['Cache-Control'],'no-store')
            self.assertFalse(result.headers.getlist('Set-Cookie'))
        self.assertEqual(ids,[f'attempt-{i:04}' for i in reversed(range(124))])
        for status,count in [('error',62),('success',31)]:
            result=self.client.get(self.url,query_string=dict(file_key='a.json',filter=status,per_page=100)).json
            self.assertEqual(result['total'],count)
            self.assertEqual(len(result['items']),count)
        self.assertEqual(self.client.get(self.url,query_string=dict(file_key='other.json')).json['total'],0)

    def test_validation_duplicate_query_unknown_project_and_old_routes(self):
        for query in ['file_key=a.json&page=0','file_key=a.json&per_page=101','file_key=a.json&page=1.5',
                      'file_key=a.json&filter=unknown','file_key=a.json&extra=1','file_key=a.json&page=1&page=2','file_key=../a.json','file_key=',
                      'page=0','per_page=101','page=100001','page=1000000','per_page=-1','filter=unknown',
                      'page=1&page=2','file_key=a.json&file_key=a.json','extra=1',
                      'file_key=a%5Cb.json','file_key=a%3Ab.json','file_key=a%00b.json','file_key=/a.json','file_key=a//b.json']:
            self.assertEqual(self.client.get(self.url+'?'+query).status_code,400,query)
        self.assertEqual(self.client.get('/api/v1/projects/missing/translation-attempts?file_key=a.json').status_code,404)
        self.assertEqual(self.client.get('/api/v1/projects/missing/translation-attempts').status_code,404)
        self.assertEqual(self.client.get('/file_logs/Fixture/a.json').status_code,404)
        self.assertEqual(self.client.post('/logs/clear',json={}).status_code,404)

    def test_unauthenticated_and_member_cannot_read_or_clear(self):
        for admin,status in [(None,401),(False,403)]:
            client=self.app.test_client()
            if admin is not None:fixture.authenticate(client,admin=admin)
            for method,url in [('GET',BASE),('GET',self.url),('GET',self.url+'?file_key=a.json'),('POST',BASE+'/clear')]:
                self.assertEqual(client.open(url,method=method,json={} if method=='POST' else None).status_code,status)

    def test_clear_preserves_rotations_history_and_replays_without_new_clear(self):
        paths=[Path(handler.baseFilename) for handler in self.handlers.values()]
        for path in paths:path.with_suffix('.log.1').write_text('rotated',encoding='utf-8')
        command=self.command();result=self.client.post(BASE+'/clear',json=command)
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(result.json['outcome'],'cleared')
        self.assertNotEqual(result.json['revision'],command['revision'])
        for handler,path in zip(self.handlers.values(),paths):
            self.assertEqual(path.read_text(), '')
            handler.stream.write('new-message');handler.flush()
        replay=self.client.post(BASE+'/clear',json=command)
        self.assertTrue(replay.json['replayed'])
        for path in paths:
            self.assertEqual(path.read_text(),'new-message')
            self.assertEqual(path.with_suffix('.log.1').read_text(),'rotated')
        self.assertEqual(self.client.get(self.url+'?file_key=a.json').json['total'],124)
        self.assertEqual(self.client.post(BASE+'/clear',json={**command,'operation_id':uuid.uuid4().hex}).status_code,409)

    def test_partial_failure_has_receipt_and_no_exception_details(self):
        command=self.command()
        with patch.object(self.handlers['errors'].stream,'truncate',side_effect=OSError('PRIVATE_PATH')):
            response=self.client.post(BASE+'/clear',json=command)
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(response.json['outcome'],'partial')
        self.assertEqual(response.json['files'],[dict(name='api',state='cleared'),dict(name='errors',state='failed')])
        self.assertNotIn('PRIVATE',response.text)
        self.assertTrue(self.client.post(BASE+'/clear',json=command).json['replayed'])
        self.assertIn('synthetic-original',Path(self.handlers['errors'].baseFilename).read_text())

    def test_lost_ack_retains_receipt_and_new_instance_rejects_command(self):
        command=self.command();original=self.files.clear
        def lost(*args):original(*args);raise OSError('PRIVATE')
        with patch.object(self.files,'clear',side_effect=lost):
            result=self.client.post(BASE+'/clear',json=command)
            self.assertEqual(result.status_code,503);self.assertNotIn('PRIVATE',result.text)
        self.assertTrue(self.client.post(BASE+'/clear',json=command).json['replayed'])
        other=ActiveDiagnosticFiles(lambda:self.handlers,lambda:False)
        with patch.object(self.runtime.translation_diagnostics,'files',other):
            self.assertEqual(self.client.post(BASE+'/clear',json=command).status_code,409)

    def test_clear_bounds_csrf_and_unavailable(self):
        command=self.command()
        for bad in [None,{},[],{**command,'revision':'x'},{**command,'operation_id':False},{**command,'extra':1}]:
            self.assertEqual(self.client.post(BASE+'/clear',json=bad).status_code,400)
        for headers in [{'X-CSRF-Token':''},{'Origin':'https://elsewhere.invalid'}]:
            self.assertEqual(self.client.post(BASE+'/clear',json=command,headers=headers).status_code,403)
        self.assertEqual(self.client.post(BASE+'/clear',data='x'*2049,content_type='application/json').status_code,413)
        self.assertEqual(self.client.get(BASE+'?x=1').status_code,400)
        with patch.object(self.files,'handlers',return_value={}):
            self.assertFalse(self.client.get(BASE).json['available'])
            self.assertEqual(self.client.post(BASE+'/clear',json=command).status_code,503)

    def test_revocation_before_side_effect_and_receipt(self):
        original=self.runtime.translation_diagnostics.clear;command=self.command()
        def revoke(*args):
            fixture.data().account_role(1,'translator')
            return original(*args)
        with patch.object(self.runtime.translation_diagnostics,'clear',side_effect=revoke):
            self.assertEqual(self.client.post(BASE+'/clear',json=command).status_code,403)
        for handler in self.handlers.values():self.assertIn('synthetic-original',Path(handler.baseFilename).read_text())

    def test_public_schemas_and_revoked_replay(self):
        import json
        from jsonschema import Draft202012Validator
        spec=json.loads((fixture.ROOT/'schemas/translation-diagnostics.openapi.json').read_text(encoding='utf-8'))
        command=self.command()
        for name,response in [('DiagnosticFiles',self.client.get(BASE)),('AttemptPage',self.client.get(self.url+'?file_key=a.json')),
                              ('AttemptPage',self.client.get(self.url)),
                              ('ClearReceipt',self.client.post(BASE+'/clear',json=command)),('Failure',self.client.post(BASE+'/clear',json={}))]:
            self.assertIn(response.status_code,(200,400))
            Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':spec['components']}).validate(response.json)
        fixture.data().account_role(1,'translator')
        self.assertEqual(self.client.post(BASE+'/clear',json=command).status_code,403)


class LocalDiagnosticsTests(Scenarios,fixture.AppTestCase):
    profile='local'


class TeamDiagnosticsTests(Scenarios,fixture.AppTestCase):
    profile='team'


class DiagnosticFilesTests(unittest.TestCase):
    def test_concurrent_replays_clear_once(self):
        with TemporaryDirectory() as directory:
            handlers={name:RotatingFileHandler(Path(directory)/name) for name in ('api','errors')}
            try:
                files=ActiveDiagnosticFiles(lambda:handlers,lambda:False)
                revision=files.read()['revision']
                with patch.object(handlers['api'].stream,'truncate',wraps=handlers['api'].stream.truncate) as truncate:
                    with ThreadPoolExecutor(8) as pool:
                        results=list(pool.map(lambda _:files.clear(revision,'x'*32,1),range(8)))
                    self.assertEqual(truncate.call_count,1)
                    self.assertEqual(sum(not value['replayed'] for value in results),1)
                with self.assertRaises(ProjectError):files.clear(revision,'x'*32,2)
                # Replay belongs to the first command even if a caller mutates its copy.
                results[0]['files'][0]['state']='changed'
                self.assertEqual(files.clear(revision,'x'*32,1)['files'][0]['state'],'cleared')
            finally:
                for handler in handlers.values():handler.close()

    def test_logging_waits_for_clear_and_new_message_survives(self):
        import logging
        import threading
        with TemporaryDirectory() as directory:
            handlers={name:RotatingFileHandler(Path(directory)/name) for name in ('api','errors')}
            entered,release,writing=threading.Event(),threading.Event(),threading.Event()
            files=ActiveDiagnosticFiles(lambda:handlers,lambda:False)
            truncate=handlers['api'].stream.truncate
            def hold():
                entered.set()
                if not release.wait(5):raise TimeoutError('Test synchronization failed')
                return truncate()
            def emit():
                writing.set()
                handlers['api'].handle(logging.LogRecord('fixture',20,'',0,'new-message',(),None))
            try:
                with patch.object(handlers['api'].stream,'truncate',side_effect=hold), ThreadPoolExecutor(2) as pool:
                    clear=pool.submit(files.clear,files.read()['revision'],'x'*32,1)
                    self.assertTrue(entered.wait(5))
                    writer=pool.submit(emit);self.assertTrue(writing.wait(5))
                    self.assertFalse(writer.done())
                    release.set();self.assertEqual(clear.result()['outcome'],'cleared');writer.result()
                self.assertEqual((Path(directory)/'api').read_text().strip(),'new-message')
            finally:
                release.set()
                for handler in handlers.values():handler.close()
