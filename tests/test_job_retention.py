"""Exact-scope retention on disposable local/team fixtures, never live data."""
from fixture_data import seed_job, seed_jobs


from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import json
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from scriptneko.adapters.persistence.job_retention import JobRetentionRepository, JobRetentionWork
from scriptneko.services.job_retention import JobRetention


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.client = self.app.test_client(); fixture.authenticate(self.client)
        self.project = fixture.project_id()
        self.now = 2000000000
        self.runtime.job_retention.clock = lambda:self.now
        self.runtime.jobs.clock = lambda:1
        path = self.runtime.paths.projects/'Fixture/a.json'
        path.write_text(json.dumps({'entries':[{'id':'1','text':'Private source'}]}))
        self.submission = dict(file_key='a.json',action='create',previous_job_id=None,revision=None,
                               confirm_retry=False,operation_id=uuid4().hex)
        self.submit_url = '/api/v1/projects/'+self.project+'/translation-jobs'
        result = self.client.post(self.submit_url,json=self.submission)
        self.assertEqual(result.status_code,200,result.json)
        self.job = result.json['job']
        self.url = '/api/v1/jobs/retention'

    def schema(self,response,name):
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(response.headers['Cache-Control'],'no-store')
        from jsonschema import Draft202012Validator
        schema = json.loads((fixture.ROOT/'schemas/jobs.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':schema['components']}).validate(response.json)
        return response.json

    def scope(self,days=90):
        return self.schema(self.client.get(self.url+'-scope',query_string={'days':days}),'RetentionScope')

    def command(self,scope=None):
        scope = self.scope() if scope is None else scope
        return {key:scope[key] for key in ('days','cutoff','revision')} | {'operation_id':uuid4().hex}

    def apply(self,command):
        return self.schema(self.client.post(self.url,json=command),'RetentionReceipt')

    def terminal(self):
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE translation_jobs SET state='cancelled',updated_at=1 WHERE id=?",(self.job['id'],))
            work.connection.execute('UPDATE translation_batches SET result=? WHERE job_id=?',(json.dumps({'1':'Private result'}),self.job['id']))
            work.commit()

    def extra(self,identity='extra',state='completed',updated=1):
        with self.runtime.edit_work(write=True) as work:
            seed_job(work.connection, '''INSERT INTO translation_jobs
                (id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,state,created_at,updated_at)
                VALUES (?,'Fixture',?,?,1,'fixture','hash','{"private":"payload"}',?,1,?)''',
                (identity,identity+'.json',self.project,state,updated))
            work.commit()

    def payloads(self):
        with self.runtime.edit_work() as work:
            return [tuple(r) for r in work.connection.execute('SELECT id,snapshot FROM translation_jobs ORDER BY id')], [tuple(r) for r in work.connection.execute('SELECT id,snapshot,result FROM translation_batches ORDER BY id')]

    def test_preview_is_readonly_and_committed_receipt_survives_recreation(self):
        self.terminal(); before = self.payloads()
        scope = self.scope()
        self.assertEqual([j['id'] for j in scope['jobs']],[self.job['id']])
        self.assertEqual(self.payloads(),before)
        command = self.command(scope)
        with patch.object(self.runtime.jobs,'execute',side_effect=AssertionError('No provider')):
            result = self.apply(command)
        self.assertEqual(result['job_ids'],[self.job['id']])
        self.assertEqual(self.scope()['count'],0)
        self.runtime.job_retention = JobRetention(lambda **kw:JobRetentionWork(self.runtime.paths.database,**kw),
                                                 self.runtime.self_account,lambda:self.now)
        self.extra()
        self.assertEqual(self.apply(command),result|{'replayed':True})
        self.assertEqual([j['id'] for j in self.scope()['jobs']],['extra'])

    def test_elapsed_time_never_expands_original_cutoff(self):
        self.terminal(); command = self.command()
        self.extra(updated=command['cutoff']+1)
        self.now += 86400
        self.assertEqual(self.apply(command)['job_ids'],[self.job['id']])
        self.assertEqual([j['id'] for j in self.scope()['jobs']],['extra'])

    def test_added_old_job_conflicts_before_any_compaction(self):
        self.terminal(); command = self.command(); self.extra()
        before = self.payloads()
        self.assertEqual(self.client.post(self.url,json=command).status_code,409)
        self.assertEqual(self.payloads(),before)

    def test_aba_revision_and_another_compaction_conflict(self):
        self.terminal(); command = self.command()
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE translation_jobs SET state='paused'")
            work.connection.execute("UPDATE translation_jobs SET state='cancelled'")
            work.commit()
        self.assertEqual(self.client.post(self.url,json=command).status_code,409)
        first = self.command(); second = first|{'operation_id':uuid4().hex}
        self.apply(first)
        self.assertEqual(self.client.post(self.url,json=second).status_code,409)

    def test_second_job_failure_rolls_back_first_and_has_no_receipt(self):
        self.terminal(); self.extra(); command=self.command(); before=self.payloads()
        original = JobRetentionRepository.compact
        calls = []
        def fail(repo,identity,now):
            calls.append(identity)
            original(repo,identity,now)
            if len(calls)==2: raise RuntimeError('private source and key')
        with patch.object(JobRetentionRepository,'compact',fail):
            response = self.client.post(self.url,json=command)
        self.assertEqual(response.status_code,503)
        self.assertNotIn('private',response.get_data(as_text=True))
        self.assertEqual(self.payloads(),before)
        self.assertEqual(self.apply(command)['count'],2)

    def test_receipt_failure_rolls_back_payloads(self):
        self.terminal(); command=self.command(); before=self.payloads()
        with patch.object(JobRetentionRepository,'save',side_effect=RuntimeError('private')):
            self.assertEqual(self.client.post(self.url,json=command).status_code,503)
        self.assertEqual(self.payloads(),before)
        self.assertFalse(self.apply(command)['replayed'])

    def test_concurrent_same_command_compacts_once(self):
        self.terminal(); command=self.command(); barrier=Barrier(2)
        with self.client.session_transaction() as session:
            credentials=tuple(session.get(k) for k in ('user_id','auth_stamp','auth_session'))
        service=self.runtime.job_retention
        def apply():
            barrier.wait(timeout=10)
            return service.apply(*credentials,command)
        with ThreadPoolExecutor(2) as pool:
            results=list(pool.map(lambda _:apply(),range(2)))
        self.assertEqual(sorted(r['replayed'] for r in results),[False,True])
        self.assertEqual(results[0]['compacted_at'],results[1]['compacted_at'])

    def test_nonterminal_and_recent_jobs_never_qualify(self):
        for state in ('queued','running','paused','failed','uncertain','export_pending'):
            self.extra(identity=state,state=state)
        self.extra(identity='recent',updated=self.now)
        self.assertEqual(self.scope()['count'],0)
        before=self.payloads(); result=self.apply(self.command())
        self.assertEqual(result['count'],0);self.assertEqual(self.payloads(),before)

    def test_bounded_batches_have_stable_order_and_leave_remainder(self):
        with self.runtime.edit_work(write=True) as work:
            seed_jobs(work.connection, '''INSERT INTO translation_jobs
                (id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,state,created_at,updated_at)
                VALUES (?,'Fixture',?,?,1,'fixture','hash','{}','cancelled',1,1)''',
                [(f'bulk-{i:04d}',f'bulk-{i}.json',self.project) for i in range(1002)])
            work.commit()
        scope=self.scope();self.assertEqual((scope['count'],scope['has_more']),(1000,True))
        self.assertEqual(scope['jobs'][0]['id'],'bulk-0000')
        self.apply(self.command(scope))
        remaining=self.scope();self.assertEqual((remaining['count'],remaining['has_more']),(2,False))
        self.assertEqual([j['id'] for j in remaining['jobs']],['bulk-1000','bulk-1001'])

    def test_retired_project_payloads_remain_eligible(self):
        self.terminal()
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE projects SET metadata=NULL WHERE id=?',(self.project,));work.commit()
        self.assertEqual(self.apply(self.command())['count'],1)

    def test_receipts_manifests_history_tm_and_export_survive_compaction(self):
        # Real state-changing receipts, including a pending, completed and interrupted start.
        start={'operation_id':uuid4().hex}
        self.assertEqual(self.client.post('/api/v1/job-queue/start',json=start).json['state'],'completed')
        pause_scope=self.client.get('/api/v1/job-queue/pause-scope').json
        pause={'operation_id':uuid4().hex,'revision':pause_scope['revision']}
        self.assertEqual(self.client.post('/api/v1/job-queue/pause',json=pause).status_code,200)
        job=self.runtime.jobs.get(self.job['id'])
        resume={'operation_id':uuid4().hex,'revision':job['revision'],'confirm_retry':False}
        control_url='/api/v1/jobs/'+job['id']+'/resume'
        self.assertEqual(self.client.post(control_url,json=resume).status_code,200)
        with patch.object(self.runtime.jobs,'execute',return_value={'1':'Saved target'}):
            for _ in range(10):
                result=self.runtime.jobs.run_once(job['id'])
                if result and result['state']=='completed':break
        self.assertEqual(self.runtime.jobs.get(job['id'])['state'],'completed')
        with self.runtime.edit_work(write=True) as work:
            for state in ('pending','interrupted'):
                op='retention-fixture-'+state
                work.connection.execute('INSERT INTO queue_start_operations(operation_id,actor_id,state) VALUES (?,1,?)',(op,state))
                work.connection.execute('INSERT INTO queue_start_items(operation_id,position,scope) VALUES (?,0,?)',(op,json.dumps({'job_id':job['id']})))
            work.commit()
        # Every table except payload-bearing jobs/batches and the new receipt is protected.
        def protected():
            with self.runtime.edit_work() as work:
                names=[r[0] for r in work.connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
                       if r[0] not in {'translation_jobs','translation_batches','job_retention_operations'}]
                return {name:[tuple(r) for r in work.connection.execute('SELECT * FROM "'+name+'"')] for name in names}
        before=protected(); self.apply(self.command()); self.assertEqual(protected(),before)
        self.assertTrue(self.client.post(self.submit_url,json=self.submission).json['replayed'])
        self.assertTrue(self.client.post(control_url,json=resume).json['replayed'])
        self.assertTrue(self.client.post('/api/v1/job-queue/pause',json=pause).json['replayed'])
        self.assertEqual(self.client.post('/api/v1/job-queue/start',json=start).json['state'],'completed')
        self.assertEqual(self.runtime.jobs.get(job['id'])['state'],'completed')
        self.assertEqual(self.runtime.jobs.get(job['id'])['completed_units'],1)

    def test_replay_requires_same_actor_payload_and_active_credentials(self):
        self.terminal(); command=self.command();self.apply(command)
        self.assertEqual(self.client.post(self.url,json=command|{'days':7}).status_code,409)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE translator_users SET role='admin' WHERE id=2");work.commit()
        other=self.app.test_client();fixture.authenticate(other,admin=False)
        self.assertEqual(other.post(self.url,json=command).status_code,409)
        apply=self.runtime.job_retention.apply
        def revoke(*args):
            with self.runtime.edit_work(write=True) as work:
                work.connection.execute('UPDATE browser_sessions SET revoked=1 WHERE user_id=1');work.commit()
            return apply(*args)
        with patch.object(self.runtime.job_retention,'apply',side_effect=revoke):
            self.assertEqual(self.client.post(self.url,json=command).status_code,401)

    def test_validation_old_body_rejected_csrf_roles_and_future_cutoff(self):
        self.terminal(); command=self.command(); before=self.payloads()
        for body in [{},{'days':90,'apply':True},command|{'days':True},command|{'days':6},
                     command|{'cutoff':self.now},command|{'cutoff':True},command|{'revision':'bad'},
                     command|{'operation_id':'short'},command|{'extra':1}]:
            self.assertEqual(self.client.post(self.url,json=body).status_code,400,body)
        for suffix in ('?days=6','?days=3651','?days=90&days=7','?other=1','?days=1e2'):
            self.assertEqual(self.client.get(self.url+'-scope'+suffix).status_code,400)
        self.assertEqual(self.client.post(self.url+'?days=90',json=command).status_code,400)
        self.assertEqual(self.client.post(self.url,data='x'*2049,content_type='application/json').status_code,413)
        self.assertEqual(self.client.post(self.url,json=command,headers={'X-CSRF-Token':'wrong'}).status_code,403)
        for admin,status in [(None,401),(False,403)]:
            client=self.app.test_client()
            if admin is not None:fixture.authenticate(client,admin=admin)
            self.assertEqual(client.get(self.url+'-scope').status_code,status)
            self.assertEqual(client.post(self.url,json=command).status_code,status)
        self.assertEqual(self.payloads(),before)


class LocalJobRetentionTests(Scenarios,fixture.AppTestCase):
    profile='local'


class TeamJobRetentionTests(Scenarios,fixture.AppTestCase):
    profile='team'
