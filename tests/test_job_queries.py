"""Administrative job reads on disposable local/team data, no provider calls."""
from fixture_data import fixture_source, seed_job


import json
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from scriptneko.adapters.persistence.job_queries import JobQueriesRepository, RESULT_BYTES
from scriptneko.services.accounts import AccountError


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.project = fixture.project_id()
        self.path = self.runtime.paths.projects/'Fixture/a.json'
        self.path.write_text(json.dumps({'entries':[{'id':'1','text':'Private source'}]}))
        self.job = self.runtime.jobs.create_file(*fixture_source(self.runtime, self.path), {}, 'fixture', 1)
        self.url = '/api/v1/jobs/' + self.job['id']

    def schema(self, response, name):
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        from jsonschema import Draft202012Validator
        schema = json.loads((fixture.ROOT/'schemas/jobs.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':schema['components']}).validate(response.json)
        return response.json

    def batches(self, count=3):
        with self.runtime.edit_work(write=True) as work:
            first = work.connection.execute('SELECT id FROM translation_batches WHERE job_id=?',(self.job['id'],)).fetchone()[0]
            work.connection.execute('UPDATE translation_batches SET state=\'received\', result=? WHERE id=?',
                                    (json.dumps({'1':'Private result 0'}),first))
            for i in range(1,count):
                work.connection.execute('''INSERT INTO translation_batches
                    (id,job_id,position,snapshot,state,result,operation_id,unit_count) VALUES (?,?,?,'{}','received',?,?,1)''',
                    ('batch-'+str(i),self.job['id'],i,json.dumps({'1':'Private result '+str(i)}),uuid4().hex))
            for i in range(count):
                work.connection.execute('''INSERT INTO translation_attempts
                    (id,batch_id,number,state,started_at) VALUES (?, ?,?,'received',1)''',
                    ('attempt-'+str(i),first,i+1))
            work.commit()

    def seed_jobs(self, count):
        with self.runtime.edit_work(write=True) as work:
            for i in range(count):
                seed_job(work.connection, '''INSERT INTO translation_jobs
                    (id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,state,created_at,updated_at)
                    VALUES (?,'Fixture',?,?,1,'fixture','hash','{}','completed',1,1)''',
                    ('extra-'+str(i),'extra-'+str(i)+'.json',self.project))
            work.commit()

    def test_bounded_latest_list_filters_and_pagination(self):
        self.seed_jobs(102)
        default = self.schema(self.client.get('/api/v1/jobs'),'JobList')
        self.assertEqual((len(default['items']),default['total'],default['page'],default['per_page']),(50,103,1,50))
        pages = [self.schema(self.client.get('/api/v1/jobs',query_string={'page':i,'per_page':100}),'JobList') for i in (1,2,3)]
        ids = [j['id'] for page in pages for j in page['items']]
        self.assertEqual(len(ids),len(set(ids)))
        self.assertEqual(len(ids),103)
        self.assertEqual(ids[:2],['extra-101','extra-100'])
        filtered = self.client.get('/api/v1/jobs',query_string={'project_id':self.project,'state':'queued'}).json
        self.assertEqual([j['id'] for j in filtered['items']],[self.job['id']])
        self.runtime.jobs.control(self.job['id'],1,'cancel')
        newer = self.runtime.jobs.create_file(*fixture_source(self.runtime, self.path),{},'fixture',1,fresh=True)
        latest = self.client.get('/api/v1/jobs').json
        self.assertEqual(latest['total'],103)
        self.assertEqual(latest['items'][0]['id'],newer['id'])
        self.assertEqual(self.client.get(self.url).json['state'],'cancelled')

    def test_default_detail_never_decodes_batch_payloads_and_reads_do_not_write(self):
        self.batches()
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE translation_batches SET snapshot='not-json',result='not-json'")
            work.commit()
        with self.runtime.edit_work() as work:
            before = '\n'.join(work.connection.iterdump())
        with patch.object(self.runtime.jobs,'execute',side_effect=AssertionError('No provider')):
            result = self.schema(self.client.get(self.url),'JobDetail')
            self.schema(self.client.get('/api/v1/jobs'),'JobList')
        self.assertNotIn('results',result)
        self.assertNotIn('Private',json.dumps(result))
        self.assertIsNone(result['compacted_at'])
        with self.runtime.edit_work() as work:
            self.assertEqual('\n'.join(work.connection.iterdump()),before)

    def test_attempt_and_result_pages_are_independent_and_explicit(self):
        self.batches()
        result = self.schema(self.client.get(self.url+'?page=2&per_page=1&include_result=true&results_page=3'),'JobDetail')
        self.assertEqual((result['attempts_total'],result['results_total']),(3,3))
        self.assertEqual(result['attempts'][0]['number'],2)
        self.assertEqual(result['results'][0]['result'],{'1':'Private result 2'})
        empty = self.schema(self.client.get(self.url+'?page=9&per_page=1&include_result=true&results_page=9'),'JobDetail')
        self.assertEqual((empty['attempts'],empty['results']),([],[]))

    def test_result_byte_budget_checked_before_decoding_and_counts_utf8(self):
        self.batches(2)
        # Each batch fits; combined page exceeds 2 MiB despite fewer characters.
        value = json.dumps({'1':'ą'*(RESULT_BYTES//3)},ensure_ascii=False)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE translation_batches SET result=?',(value,))
            work.commit()
        result = self.client.get(self.url+'?include_result=true')
        self.assertEqual((result.status_code,result.json['code']),(413,'too_large'))
        self.assertNotIn('ą',result.get_data(as_text=True))
        single = self.schema(self.client.get(self.url+'?include_result=true&per_page=1'),'JobDetail')
        self.assertEqual(len(single['results']),1)
        self.assertEqual(self.client.get(self.url).status_code,200)

    def test_one_snapshot_survives_concurrent_job_result_and_role_change(self):
        self.batches(1)
        original = JobQueriesRepository.summaries
        def change(repo, **kwargs):
            with self.runtime.edit_work(write=True) as work:
                work.connection.execute("UPDATE translation_jobs SET state='cancelled'")
                work.connection.execute("UPDATE translation_batches SET result=NULL")
                work.connection.execute("UPDATE translator_users SET role='translator' WHERE id=1")
                work.commit()
            return original(repo, **kwargs)
        with patch.object(JobQueriesRepository,'summaries',change):
            result = self.schema(self.client.get(self.url+'?include_result=true'),'JobDetail')
        self.assertEqual(result['state'],'queued')
        self.assertEqual(result['results'][0]['result'],{'1':'Private result 0'})
        self.assertIn(self.client.get(self.url).status_code,(401,403))

    def test_revocation_between_transport_and_service_denies_contents(self):
        detail = self.runtime.job_queries.detail
        def revoke(*args):
            with self.runtime.edit_work(write=True) as work:
                work.connection.execute('UPDATE browser_sessions SET revoked=1 WHERE user_id=1')
                work.commit()
            return detail(*args)
        with patch.object(self.runtime.job_queries,'detail',side_effect=revoke):
            response = self.client.get(self.url+'?include_result=true')
        self.assertEqual(response.status_code,401)
        self.assertNotIn('results',response.json)
        with self.assertRaises(AccountError):
            self.runtime.job_queries.list(1,None,None,{})

    def test_retired_projects_and_missing_jobs_are_not_readable(self):
        self.assertEqual(self.client.get('/api/v1/jobs/missing').status_code,404)
        self.assertEqual(self.client.get('/api/v1/jobs?project_id=missing').status_code,404)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE projects SET metadata=NULL WHERE id=?',(self.project,))
            work.commit()
        self.assertEqual(self.client.get('/api/v1/jobs').json['total'],0)
        self.assertEqual(self.client.get(self.url+'?include_result=true').status_code,404)

    def test_validation_and_roles(self):
        for suffix in ['?page=0','?page=100001','?page=1&page=2','?per_page=101',
                       '?per_page=true','?page=1e2','?other=1']:
            for url in ['/api/v1/jobs',self.url]:
                self.assertEqual(self.client.get(url+suffix).status_code,400,suffix)
        for suffix in ['?include_result=True','?include_result=1','?results_page=1',
                       '?include_result=true&results_page=0','?include_result=true&include_result=false']:
            self.assertEqual(self.client.get(self.url+suffix).status_code,400,suffix)
        self.assertEqual(self.client.get('/api/v1/jobs?state=wrong').status_code,400)
        self.assertEqual(self.client.get('/api/v1/jobs/'+('a'*129)).status_code,400)
        for admin, status in [(None,401),(False,403)]:
            client = self.app.test_client()
            if admin is not None: fixture.authenticate(client,admin=admin)
            for url in ['/api/v1/jobs',self.url+'?include_result=true']:
                self.assertEqual(client.get(url).status_code,status)

    def test_retention_removes_payloads_but_reads_preserve_counts_and_attempts(self):
        self.batches(2)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE translation_jobs SET state='cancelled',updated_at=1")
            work.commit()
        self.runtime.job_retention.clock = lambda: 1000000
        scope = self.client.get('/api/v1/jobs/retention-scope?days=7').json
        command = {k:scope[k] for k in ('days','cutoff','revision')} | {'operation_id':uuid4().hex}
        self.assertEqual(self.client.post('/api/v1/jobs/retention',json=command).status_code,200)
        result = self.schema(self.client.get(self.url+'?include_result=true'),'JobDetail')
        self.assertEqual((result['total_units'],result['attempts_total'],result['compacted_at']),(2,2,1000000))
        self.assertTrue(all(b['result'] is None for b in result['results']))

    def test_unexpected_failure_returns_safe_503(self):
        with patch.object(JobQueriesRepository,'detail',side_effect=RuntimeError('PRIVATE source and key')):
            response = self.client.get(self.url+'?include_result=true')
        self.assertEqual((response.status_code,response.json['code']),(503,'unavailable'))
        self.assertNotIn('PRIVATE',response.get_data(as_text=True))


class LocalJobQueriesTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamJobQueriesTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
