"""Global pause contract against disposable SQLite, in both deployment profiles."""
from fixture_data import seed_job


from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from scriptneko.adapters.persistence.queue_controls import QueueControlsRepository, QueueControlsWork
from scriptneko.services.queue_controls import QueueControls


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.project = fixture.project_id()
        self.url = '/api/v1/job-queue/pause'

    def job(self, identity, state='queued', cancel=0, key=None):
        with self.runtime.edit_work(write=True) as work:
            seed_job(work.connection, '''INSERT INTO translation_jobs
                (id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,state,
                 created_at,updated_at,cancel_requested) VALUES (?, 'Fixture', ?, ?, 1,
                'fixture','hash','{}',?,1,1,?)''', (identity, key or identity+'.json', self.project, state, cancel))
            work.commit()

    def validate(self, name, value):
        from jsonschema import Draft202012Validator
        schema = json.loads((fixture.ROOT/'schemas/jobs.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':schema['components']}).validate(value)

    def command(self):
        response = self.client.get(self.url+'-scope')
        self.assertEqual(response.status_code,200,response.json)
        self.validate('QueuePauseScope',response.json)
        self.assertIn('no-store',response.headers['Cache-Control'])
        return dict(operation_id=uuid4().hex, revision=response.json['revision'])

    def pause(self, command):
        self.validate('QueuePauseCommand',command)
        response = self.client.post(self.url,json=command)
        self.assertEqual(response.status_code,200,response.json)
        self.validate('QueuePauseReceipt',response.json)
        self.assertIn('no-store',response.headers['Cache-Control'])
        return response.json

    def states(self):
        with self.runtime.edit_work() as work:
            return [tuple(row) for row in work.connection.execute(
                'SELECT id,state,cancel_requested,control_revision FROM translation_jobs ORDER BY id')]

    def test_all_active_jobs_including_older_and_retired_are_paused_without_dispatch(self):
        self.job('a')
        self.job('b','running',key='same.json')
        self.job('newer','completed',key='same.json')
        self.job('c','running',cancel=1)
        self.job('d','running',cancel=2)
        for state in ('paused','uncertain','failed','export_pending','completed','cancelled'):
            self.job(state,state)
        command = self.command()
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE projects SET metadata=NULL WHERE id=?',(self.project,))
            work.commit()
        with patch.object(self.runtime.jobs,'execute',side_effect=AssertionError('No dispatch')):
            result = self.pause(command)
        self.assertEqual((result['affected'],result['paused'],result['pause_requested']),(2,1,1))
        self.assertEqual(self.states()[:4],[('a','paused',0,1),('b','running',2,1),('c','running',1,0),('cancelled','cancelled',0,0)])
        self.assertEqual(self.runtime.jobs.get('d')['state'],'running')

    def test_replay_after_recreation_does_not_stop_resumed_or_new_jobs(self):
        self.job('a')
        command = self.command()
        first = self.pause(command)
        self.runtime.jobs.control('a',1,'resume')
        self.job('b')
        self.runtime.queue_controls = QueueControls(lambda **kw: QueueControlsWork(self.runtime.paths.database,**kw),self.runtime.self_account)
        self.assertEqual(self.pause(command),first | {'replayed':True})
        self.assertTrue(all(row[1]=='queued' for row in self.states()))

    def test_new_removed_and_aba_jobs_conflict_without_partial_changes(self):
        self.job('a')
        command = self.command()
        self.job('b')
        self.assertEqual(self.client.post(self.url,json=command).status_code,409)
        command = self.command()
        self.runtime.jobs.control('b',1,'pause')
        self.runtime.jobs.control('b',1,'resume')
        before = self.states()
        self.assertEqual(self.client.post(self.url,json=command).status_code,409)
        self.assertEqual(self.states(),before)
        command = self.command()
        self.runtime.jobs.control('b',1,'cancel')
        self.assertEqual(self.client.post(self.url,json=command).status_code,409)
        self.assertEqual(self.runtime.jobs.get('a')['state'],'queued')

    def test_failure_on_second_job_rolls_back_first_and_can_retry_same_command(self):
        self.job('a'); self.job('b')
        command = self.command(); before = self.states()
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("CREATE TRIGGER fail_pause BEFORE UPDATE OF state ON translation_jobs WHEN NEW.id='b' BEGIN SELECT RAISE(ABORT,'private'); END")
            work.commit()
        response = self.client.post(self.url,json=command)
        self.assertEqual(response.status_code,503)
        self.assertNotIn('private',response.get_data(as_text=True))
        self.assertEqual(self.states(),before)
        with self.runtime.edit_work(write=True) as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM queue_pause_operations').fetchone()[0],0)
            work.connection.execute('DROP TRIGGER fail_pause'); work.commit()
        self.assertEqual(self.pause(command)['affected'],2)

    def test_receipt_failure_rolls_back_entire_scope(self):
        self.job('a'); self.job('b','running')
        command = self.command(); before = self.states()
        with patch.object(QueueControlsRepository,'save_queue_receipt',side_effect=RuntimeError('private')):
            response = self.client.post(self.url,json=command)
        self.assertEqual(response.status_code,503)
        self.assertEqual(self.states(),before)
        self.assertEqual(self.pause(command)['affected'],2)

    def test_concurrent_same_operation_has_one_commit_and_one_replay(self):
        self.job('a'); command = self.command(); barrier = Barrier(2)
        with self.client.session_transaction() as session:
            credentials = (session['user_id'],session['auth_stamp'],session['auth_session'])
        # Capture the concrete service, not the request-context proxy, for workers.
        service = self.runtime.queue_controls
        def run(_):
            barrier.wait(timeout=20)
            return service.pause(*credentials,command)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(run,range(2)))
        self.assertEqual(sum(result['replayed'] for result in results),1)
        self.assertEqual(self.states(),[('a','paused',0,1)])

    def test_revoked_session_cannot_read_or_replay(self):
        self.job('a'); command = self.command(); self.pause(command)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE browser_sessions SET revoked=1 WHERE user_id=1'); work.commit()
        self.assertEqual(self.client.get(self.url+'-scope').status_code,401)
        self.assertEqual(self.client.post(self.url,json=command).status_code,401)

    def test_operation_identity_cannot_be_rebound_or_used_by_another_admin(self):
        self.job('a'); command = self.command(); self.pause(command)
        self.assertEqual(self.client.post(self.url,json=command | {'revision':'0'*64}).status_code,409)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE translator_users SET role='admin' WHERE id=2"); work.commit()
        other = self.app.test_client(); fixture.authenticate(other,admin=False)
        self.assertEqual(other.post(self.url,json=command).status_code,409)

    def test_empty_scope_is_durable_and_cannot_capture_future_work(self):
        command = self.command(); result = self.pause(command)
        self.assertEqual(result['affected'],0)
        self.job('a'); self.assertEqual(self.pause(command),result | {'replayed':True})
        self.assertEqual(self.runtime.jobs.get('a')['state'],'queued')

    def test_http_bounds_csrf_permissions_and_removed_route(self):
        command = self.command()
        for body in ([],{},command | {'extra':1},command | {'revision':[]},command | {'operation_id':'short'}):
            self.assertEqual(self.client.post(self.url,json=body).status_code,400)
        for url in (self.url,self.url+'-scope'):
            self.assertEqual(self.client.open(url+'?extra=1',method='POST' if url==self.url else 'GET',json=command).status_code,400)
        self.assertEqual(self.client.post(self.url,data='x'*1025,content_type='application/json').status_code,413)
        self.assertEqual(self.client.post(self.url,json=command,headers={'X-CSRF-Token':'wrong'}).status_code,403)
        for admin,status in ((False,403),(None,401)):
            other = self.app.test_client()
            if admin is not None: fixture.authenticate(other,admin=admin)
            self.assertEqual(other.get(self.url+'-scope').status_code,status)
            self.assertEqual(other.post(self.url,json=command).status_code,status)
        self.assertEqual(self.client.post('/stop',json={}).status_code,404)


class LocalQueueControlTests(Scenarios,fixture.AppTestCase):
    profile = 'local'


class TeamQueueControlTests(Scenarios,fixture.AppTestCase):
    profile = 'team'
