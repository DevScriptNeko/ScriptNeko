"""Project queue controls use disposable local/team fixtures, never providers."""
from concurrent.futures import ThreadPoolExecutor
import json
import time
from threading import Barrier
from unittest.mock import patch
from itsdangerous.timed import TimestampSigner

import test_plugin_app as fixture
from fixture_data import seed_job
from test_queue_starts import Scenarios as StartScenarios
from scriptneko.adapters.persistence.queue_controls import QueueControlsRepository
from scriptneko.services.projects import ProjectError


class Scenarios:
    def setUp(self):
        # These queue boundary/rollback cases do not exercise cookie age.
        # Original audit SignatureExpired events proved future fixture cookies;
        # keep only their signer fixed, never session/control/expiry clocks.
        self.enterContext(patch.object(TimestampSigner, 'get_timestamp', return_value=int(time.time())))
        StartScenarios.setUp(self)
    source = StartScenarios.source
    command = StartScenarios.command
    run_command = StartScenarios.run_command
    finish = StartScenarios.finish
    count = StartScenarios.count

    def other(self):
        project = self.runtime.projects.create(1, dict(folder='Other',name='Other',engine='deepseek',templates=['fixture']))
        path = self.runtime.paths.projects / 'Other' / 'other.json'
        path.write_text(json.dumps({'entries':[{'id':'one','text':'Another project'}]}), encoding='utf-8')
        return project['id']

    def start(self, project):
        return self.command() | {'project_id':project}

    def pause_command(self, project):
        scope = self.client.get('/api/v1/job-queue/pause-scope',query_string={'project_id':project})
        self.assertEqual(scope.status_code,200,scope.json)
        self.assertEqual(scope.json['project_id'],project)
        return self.command() | {'project_id':project,'revision':scope.json['revision']}

    def pause(self, command):
        response = self.client.post('/api/v1/job-queue/pause',json=command)
        self.assertEqual(response.status_code,200,response.json)
        return response.json

    def concurrent_pause(self, project):
        # Separate HTTP requests require independent Flask request contexts.
        def pause():
            client=self.app.test_client();fixture.authenticate(client)
            scope=client.get('/api/v1/job-queue/pause-scope',query_string={'project_id':project})
            self.assertEqual(scope.status_code,200,scope.json)
            response=client.post('/api/v1/job-queue/pause',json=self.start(project)|{'revision':scope.json['revision']})
            self.assertEqual(response.status_code,200,response.json)
        with ThreadPoolExecutor(1) as pool:
            pool.submit(pause).result(timeout=20)

    def test_start_and_preview_visit_only_the_selected_active_project(self):
        other = self.other()
        original = self.runtime.queue_starts.sources.scan
        def scan(project):
            self.assertEqual(project['id'],self.project)
            return original(project)
        with patch.object(self.runtime.queue_starts.sources,'scan',side_effect=scan), patch.object(self.runtime.jobs,'execute',side_effect=AssertionError('No dispatch')):
            preview = self.client.post('/api/v1/job-queue/preview',json={'project_id':self.project})
            self.assertEqual(preview.status_code,200,preview.json)
            self.assertEqual((preview.json['project_id'],preview.json['total'],self.count('queue_start_operations')),(self.project,2,0))
            self.assertTrue(all(row['project_id']==self.project for row in preview.json['files']))
            result = self.finish(self.start(self.project))
        self.assertEqual((result['project_id'],result['started']),(self.project,2))
        self.assertTrue(all(job['project_id']!=other for job in self.runtime.jobs.list()))

    def test_operation_destination_cannot_change_before_or_after_completion(self):
        other = self.other()
        for selected in (None,self.project):
            if selected is not None:
                self.pause(self.pause_command(selected))
            command = self.command() | ({} if selected is None else {'project_id':selected})
            self.run_command(command)
            for replacement in (None,self.project,other):
                if replacement==selected:continue
                changed = {'operation_id':command['operation_id']} | ({} if replacement is None else {'project_id':replacement})
                self.assertEqual(self.client.post(self.url,json=changed).status_code,409)
                self.assertEqual(self.count('translation_jobs'),0 if selected is None else 3)
            final = self.finish(command)
            changed = command | {'project_id':other}
            self.assertEqual(self.client.post(self.url,json=changed).status_code,409)
            self.assertEqual(self.run_command(command),final)

    def test_invalid_missing_and_inactive_project_scopes_fail_without_a_manifest(self):
        for value in (None,'Fixture','A'*32,'a'*31,1):
            body = self.command() | {'project_id':value}
            self.assertEqual(self.client.post(self.url,json=body).status_code,400)
            self.assertEqual(self.client.post('/api/v1/job-queue/preview',json={'project_id':value}).status_code,400)
        missing = 'f'*32
        self.assertEqual(self.client.post(self.url,json=self.start(missing)).status_code,404)
        self.assertEqual(self.client.get('/api/v1/job-queue/pause-scope?project_id='+missing).status_code,404)
        self.runtime.projects.set_status(1,self.project,'paused')
        self.assertEqual(self.client.post(self.url,json=self.start(self.project)).status_code,409)
        self.assertEqual(self.client.post('/api/v1/job-queue/preview',json={'project_id':self.project}).status_code,409)
        self.assertEqual(self.count('queue_start_operations'),0)

    def test_other_project_metadata_and_pause_do_not_invalidate_selected_discovery(self):
        other = self.other()
        original = self.runtime.queue_starts.sources.scan
        def scan(project):
            result = original(project)
            self.concurrent_pause(other)
            self.runtime.projects.set_status(1,other,'paused')
            return result
        with patch.object(self.runtime.queue_starts.sources,'scan',side_effect=scan):
            result = self.run_command(self.start(self.project))
        self.assertEqual((result['project_id'],result['pending']),(self.project,2))

    def test_project_pause_during_discovery_blocks_late_selected_and_global_starts(self):
        self.other()
        original = self.runtime.queue_starts.sources.scan
        for command in (self.start(self.project),self.command()):
            def scan(project):
                result = original(project)
                self.concurrent_pause(self.project)
                return result
            with patch.object(self.runtime.queue_starts.sources,'scan',side_effect=scan):
                response = self.client.post(self.url,json=command)
            self.assertEqual(response.status_code,409,response.json)
        self.assertEqual(self.count('queue_start_operations'),0)

    def test_scoped_pause_interrupts_project_manifest_and_only_its_global_items(self):
        other = self.other()
        global_command = self.command()
        selected = self.start(self.project)
        self.run_command(global_command)
        self.run_command(selected)
        result = self.pause(self.pause_command(self.project))
        self.assertEqual((result['project_id'],result['affected'],result['interrupted_starts']),(self.project,0,2))
        interrupted = self.run_command(selected)
        self.assertEqual((interrupted['state'],interrupted['pending']),( 'interrupted',2))
        global_result = self.finish(global_command)
        self.assertEqual((global_result['state'],global_result['started'],global_result['rejected']),('completed',1,2))
        self.assertTrue(all(row['project_id']==self.project and row['code']=='changed' for row in global_result['errors']))
        self.assertEqual([job['project_id'] for job in self.runtime.jobs.list()],[other])

    def test_scoped_pause_keeps_other_jobs_and_replay_does_not_stop_new_jobs(self):
        other = self.other()
        self.finish(self.command())
        command = self.pause_command(self.project)
        first = self.pause(command)
        self.assertEqual((first['affected'],first['paused']),(2,2))
        jobs = self.runtime.jobs.list()
        self.assertTrue(all(j['state']==('paused' if j['project_id']==self.project else 'queued') for j in jobs))
        self.finish(self.start(self.project))
        self.assertEqual(self.pause(command),first|{'replayed':True})
        self.assertTrue(all(j['state']=='queued' for j in self.runtime.jobs.list()))
        for replacement in (None,other):
            changed = {key:value for key,value in command.items() if key!='project_id'} | ({} if replacement is None else {'project_id':replacement})
            self.assertEqual(self.client.post('/api/v1/job-queue/pause',json=changed).status_code,409)

    def test_scoped_pause_requests_running_call_stop_without_touching_other_project(self):
        other=self.other()
        with self.runtime.edit_work(write=True) as work:
            for identity,folder,project in (('running-selected','Fixture',self.project),('running-other','Other',other)):
                seed_job(work.connection, '''INSERT INTO translation_jobs
                    (id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,state,created_at,updated_at)
                    VALUES (?,?,?, ?,1,'fixture','hash','{}','running',1,1)''', (identity,folder,identity+'.json',project))
            work.commit()
        result=self.pause(self.pause_command(self.project))
        self.assertEqual((result['affected'],result['paused'],result['pause_requested']),(1,0,1))
        selected=self.runtime.jobs.get('running-selected');untouched=self.runtime.jobs.get('running-other')
        self.assertEqual((selected['state'],selected['cancel_requested']),('running',True))
        self.assertEqual((untouched['state'],untouched['cancel_requested']),('running',False))
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute("SELECT cancel_requested FROM translation_jobs WHERE id='running-selected'").fetchone()[0],2)

    def test_scoped_pause_receipt_failure_rolls_back_items_fences_and_jobs(self):
        self.other()
        global_command = self.command();self.run_command(global_command)
        selected = self.start(self.project);self.run_command(selected)
        command = self.pause_command(self.project)
        before = self.client.get('/api/v1/job-queue/pause-scope?project_id='+self.project).json
        with patch.object(QueueControlsRepository,'save_queue_receipt',side_effect=RuntimeError('private')):
            self.assertEqual(self.client.post('/api/v1/job-queue/pause',json=command).status_code,503)
        self.assertEqual(self.client.get('/api/v1/job-queue/pause-scope?project_id='+self.project).json,before)
        self.assertEqual(self.finish(selected)['started'],2)
        # A newer competing job makes its global item reject, not duplicate it.
        self.assertEqual(self.finish(global_command)['started'],1)

    def test_concurrent_same_operation_with_different_destinations_has_one_manifest(self):
        other = self.other();identity=self.command()['operation_id']
        original = self.runtime.queue_starts.sources.scan;barrier=Barrier(2)
        def scan(project):
            result = original(project);barrier.wait(timeout=20);return result
        with self.client.session_transaction() as session:
            credentials=(session['user_id'],session['auth_stamp'],session['auth_session'])
        def run(project):
            with self.app.app_context():
                try:return self.runtime.queue_starts.run(*credentials,{'operation_id':identity,'project_id':project})
                except ProjectError as error:return error.code
        with patch.object(self.runtime.queue_starts.sources,'scan',side_effect=scan),ThreadPoolExecutor(2) as pool:
            results=list(pool.map(run,(self.project,other)))
        self.assertEqual(sum(isinstance(r,dict) for r in results),1)
        self.assertIn('conflict',results)
        self.assertEqual(self.count('queue_start_operations'),1)
        self.assertEqual(self.count('translation_jobs'),0)


class LocalProjectQueueScopes(Scenarios,fixture.AppTestCase):
    profile='local'


class TeamProjectQueueScopes(Scenarios,fixture.AppTestCase):
    profile='team'
