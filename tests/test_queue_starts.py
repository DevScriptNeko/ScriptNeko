"""Global starts and previews on disposable local/team fixtures, no live providers."""
from fixture_data import fixture_source

from fixture_data import FixtureData
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4
import json

import test_plugin_app as fixture
from scriptneko.adapters.persistence.queue_starts import QueueStartsRepository, QueueStartsWork
from scriptneko.services.queue_starts import QueueStarts


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.client = self.app.test_client(); fixture.authenticate(self.client)
        self.project = fixture.project_id()
        self.url = '/api/v1/job-queue/start'
        self.root = self.runtime.paths.projects/'Fixture'
        self.source('a.json'); self.source('b.json')

    def source(self, key, text='Hello', empty=False):
        path = self.root/key; path.parent.mkdir(exist_ok=True,parents=True)
        path.write_text(json.dumps({'entries':[] if empty else [{'id':'one','text':text}]}),encoding='utf-8')
        return path

    def command(self):
        return {'operation_id':uuid4().hex}

    def run_command(self, command):
        response = self.client.post(self.url,json=command)
        self.assertEqual(response.status_code,200,response.json)
        from jsonschema import Draft202012Validator
        schema = json.loads((fixture.ROOT/'schemas/jobs.openapi.json').read_text(encoding='utf-8'))
        for name,value in [('QueueStartCommand',command),('QueueStartResult',response.json)]:
            Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':schema['components']}).validate(value)
        self.assertIn('no-store',response.headers['Cache-Control'])
        return response.json

    def finish(self, command):
        for _ in range(30):
            result = self.run_command(command)
            if result['state']!='pending': return result
        self.fail('Start did not finish')

    def count(self, table):
        with self.runtime.edit_work() as work:
            return work.connection.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]

    def stop(self):
        scope = self.client.get('/api/v1/job-queue/pause-scope').json
        response = self.client.post('/api/v1/job-queue/pause',json={'revision':scope['revision'],**self.command()})
        self.assertEqual(response.status_code,200,response.json)
        return response.json

    def concurrent_stop(self):
        app = self.app
        def stop():
            client = app.test_client();fixture.authenticate(client)
            scope = client.get('/api/v1/job-queue/pause-scope').json
            response = client.post('/api/v1/job-queue/pause',json={'revision':scope['revision'],'operation_id':uuid4().hex})
            self.assertEqual(response.status_code,200,response.json)
        with ThreadPoolExecutor(1) as pool:
            pool.submit(stop).result(timeout=20)

    def test_freezes_files_publishes_once_and_replays_after_service_recreation(self):
        command = self.command()
        first = self.run_command(command)
        self.assertEqual((first['pending'],self.count('translation_jobs')),(2,0))
        self.source('later.json')
        with patch.object(self.runtime.jobs,'execute',side_effect=AssertionError('No dispatch')):
            result = self.finish(command)
        self.assertEqual((result['started'],result['total']),(2,2))
        self.source('a.json','Changed')
        old = self.runtime.queue_starts
        self.runtime.queue_starts = QueueStarts(lambda **kw:QueueStartsWork(self.runtime.paths.database,**kw),
                                               self.runtime.self_account,old.sources,old.preparation)
        self.assertEqual(self.run_command(command),result)
        self.assertEqual(self.count('translation_jobs'),2)

    def test_partial_commit_recovers_without_duplicate_import_or_job(self):
        command = self.command(); self.run_command(command)
        first = self.run_command(command)
        self.assertEqual((first['started'],first['pending']),(1,1))
        self.assertEqual(self.count('translation_jobs'),1)
        final = self.finish(command)
        self.assertEqual(final['started'],2)
        self.assertEqual(self.count('translator_editor_entries'),2)

    def test_post_migration_markers_cannot_hide_files_or_override_jobs(self):
        first = self.root / 'a.json'
        marker = first.with_name(first.name + '.done')
        marker.write_text('historical marker', encoding='utf-8')
        self.source('done.json').with_suffix('.json.done').write_text('historical marker')
        job = self.runtime.jobs.create_file(*fixture_source(self.runtime, first), {}, 'fixture', 1)
        self.runtime.jobs.control(job['id'], 1, 'pause')
        self.runtime.jobs.run_once(job['id'])
        self.assertEqual(self.runtime.jobs.get(job['id'])['state'], 'paused')
        with patch.object(self.runtime.jobs, 'execute', side_effect=AssertionError('No dispatch')):
            result = self.finish(self.command())
        self.assertEqual((result['total'], result['started']), (3, 3))
        self.assertEqual(self.count('translation_jobs'), 3)
        self.assertEqual(self.runtime.jobs.get(job['id'])['state'], 'queued')
        self.assertEqual(marker.read_text(encoding='utf-8'), 'historical marker')

    def test_item_receipt_failure_rolls_back_import_and_job(self):
        command = self.command(); self.run_command(command)
        with patch.object(QueueStartsRepository,'finish_item',side_effect=RuntimeError('private')):
            response = self.client.post(self.url,json=command)
        self.assertEqual(response.status_code,503)
        self.assertNotIn('private',response.get_data(as_text=True))
        self.assertEqual(self.count('translation_jobs'),0)
        self.assertEqual(self.count('translator_editor_entries'),0)
        self.assertEqual(self.finish(command)['started'],2)

    def test_stop_interrupts_remaining_scope_and_terminal_retry_does_not_resume(self):
        command = self.command(); self.run_command(command); self.run_command(command)
        self.assertTrue(self.client.get('/api/v1/dashboard').json['is_processing'])
        receipt = self.stop()
        self.assertEqual(receipt['interrupted_starts'],1)
        result = self.run_command(command)
        self.assertEqual((result['state'],result['pending']),('interrupted',1))
        self.assertEqual(self.count('translation_jobs'),1)
        self.assertEqual(self.runtime.jobs.list()[0]['state'],'paused')
        self.assertFalse(self.client.get('/api/v1/dashboard').json['is_processing'])
        self.assertEqual(self.finish(self.command())['started'],2)

    def test_stop_during_discovery_blocks_late_start_even_on_an_empty_queue(self):
        original = self.runtime.queue_starts.sources.scan
        def scan(project):
            result = original(project); self.concurrent_stop(); return result
        with patch.object(self.runtime.queue_starts.sources,'scan',side_effect=scan):
            response = self.client.post(self.url,json=self.command())
        self.assertEqual(response.status_code,409,response.json)
        self.assertEqual(self.count('queue_start_operations'),0)
        self.assertEqual(self.count('translation_jobs'),0)

    def test_stop_during_preparation_prevents_import_and_publication(self):
        command = self.command(); self.run_command(command)
        original = self.runtime.queue_starts.preparation.prepare
        def prepare(*args):
            result = original(*args); self.concurrent_stop(); return result
        with patch.object(self.runtime.queue_starts.preparation,'prepare',side_effect=prepare):
            result = self.run_command(command)
        self.assertEqual(result['state'],'interrupted')
        self.assertEqual(self.count('translation_jobs'),0)
        self.assertEqual(self.count('translator_editor_entries'),0)

    def test_changed_source_or_newer_job_is_rejected_without_replacement(self):
        command = self.command(); self.run_command(command)
        self.source('a.json','Changed')
        other = self.runtime.jobs.create_file(*fixture_source(self.runtime, self.root/'b.json'),{},'fixture',1)
        result = self.finish(command)
        self.assertEqual((result['rejected'],result['started']),(2,0))
        self.assertEqual({e['code'] for e in result['errors']},{'changed'})
        self.assertEqual(self.runtime.jobs.get(other['id'])['state'],'queued')

    def test_project_change_and_revocation_cannot_publish(self):
        command = self.command(); self.run_command(command)
        with self.runtime.edit_work(write=True) as work:
            metadata = json.loads(work.connection.execute('SELECT metadata FROM projects WHERE id=?',(self.project,)).fetchone()[0])
            metadata['status']='paused'
            work.connection.execute('UPDATE projects SET metadata=? WHERE id=?',(json.dumps(metadata),self.project));work.commit()
        self.assertEqual(self.finish(command)['rejected'],2)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE browser_sessions SET revoked=1 WHERE user_id=1');work.commit()
        self.assertEqual(self.client.post(self.url,json=command).status_code,401)
        self.assertEqual(self.count('translation_jobs'),0)

    def test_replaced_document_between_manifest_and_step_is_rejected(self):
        from fixture_data import FixtureData
        data = FixtureData(self.runtime.paths.database)
        _, document = data.document('Fixture', 'a.json')
        command = self.command()
        self.run_command(command)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('DELETE FROM documents WHERE id=?', (document,))
            work.commit()
        _, replacement = data.document('Fixture', 'a.json')
        self.assertNotEqual(document, replacement)
        with patch.object(self.runtime.jobs, 'execute') as provider:
            result = self.finish(command)
            provider.assert_not_called()
        self.assertEqual((result['rejected'], result['started']), (1, 1))
        self.assertEqual(result['errors'][0]['file_key'], 'a.json')
        self.assertEqual(result['errors'][0]['code'], 'changed')

    def test_concurrent_same_step_creates_one_job_and_advances_one_item(self):
        command = self.command(); self.run_command(command)
        service = self.runtime.queue_starts; original = service.preparation.prepare; barrier = Barrier(2)
        def prepare(*args):
            result = original(*args);barrier.wait(timeout=20);return result
        with self.client.session_transaction() as session:
            credentials = (session['user_id'],session['auth_stamp'],session['auth_session'])
        app = self.app
        def run(_):
            with app.app_context():return service.run(*credentials,command)
        with patch.object(service.preparation,'prepare',side_effect=prepare),ThreadPoolExecutor(2) as pool:
            results = list(pool.map(run,range(2)))
        self.assertTrue(all(r['started']==1 for r in results))
        self.assertEqual(self.count('translation_jobs'),1)

    def test_canonical_sources_skip_output_metadata_and_terminal_jobs(self):
        self.source('output/x.json');self.source('output2/x.json');self.source('empty.json',empty=True)
        self.source('done.json').with_suffix('.json.done').write_text('done')
        job = self.runtime.jobs.create_file(*fixture_source(self.runtime, self.root/'a.json'),{},'fixture',1)
        self.runtime.jobs.control(job['id'],1,'cancel')
        result = self.finish(self.command())
        # The JSON matcher deliberately refuses a structure with no matching
        # records. It must be reported, never translated with a guessed recipe.
        self.assertEqual((result['total'],result['started'],result['rejected']),(3,2,1))
        self.assertEqual(self.runtime.jobs.get(job['id'])['state'],'cancelled')

    def test_dry_run_parses_with_no_provider_or_writes_and_ignores_paused_projects(self):
        self.source('empty.json',empty=True)
        with patch.object(self.runtime.jobs,'prepare_file',side_effect=AssertionError('No provider preparation')),patch.object(self.runtime.jobs,'execute',side_effect=AssertionError('No dispatch')):
            response = self.client.post('/api/v1/job-queue/preview',json={})
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual((response.json['total'],response.json['units']),(3,2))
        from jsonschema import Draft202012Validator
        schema = json.loads((fixture.ROOT/'schemas/jobs.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator({'$ref':'#/components/schemas/QueuePreview','components':schema['components']}).validate(response.json)
        for table in ('queue_start_operations','translation_jobs','translator_editor_entries','translator_editor_history'):
            self.assertEqual(self.count(table),0)
        with self.runtime.edit_work(write=True) as work:
            metadata=json.loads(work.connection.execute('SELECT metadata FROM projects WHERE id=?',(self.project,)).fetchone()[0]);metadata['status']='paused'
            work.connection.execute('UPDATE projects SET metadata=? WHERE id=?',(json.dumps(metadata),self.project));work.commit()
        self.assertEqual(self.client.post('/api/v1/job-queue/preview',json={}).json['total'],0)

    def test_http_validation_authority_removed_route_and_operation_ownership(self):
        command = self.command();self.run_command(command)
        for body in ({},[],command|{'extra':True},{'operation_id':'short'}):
            self.assertEqual(self.client.post(self.url,json=body).status_code,400)
        self.assertEqual(self.client.post(self.url+'?x=1',json=command).status_code,400)
        self.assertEqual(self.client.post(self.url,data='x'*1025,content_type='application/json').status_code,413)
        self.assertEqual(self.client.post(self.url,json=command,headers={'X-CSRF-Token':'wrong'}).status_code,403)
        for admin,status in ((False,403),(None,401)):
            other = self.app.test_client()
            if admin is not None:fixture.authenticate(other,admin=admin)
            for url,body in ((self.url,command),('/api/v1/job-queue/preview',{})):
                self.assertEqual(other.post(url,json=body).status_code,status)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE translator_users SET role='admin' WHERE id=2");work.commit()
        other=self.app.test_client();fixture.authenticate(other,admin=False)
        self.assertEqual(other.post(self.url,json=command).status_code,409)
        self.assertEqual(self.client.post('/start',json={}).status_code,404)

    def test_source_import_conflict_rolls_back_new_entries_but_reports_the_item(self):
        from scriptneko.services.edits import Actor
        self.runtime.editing.import_units(Actor(1),*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'),[{'unit_id':'one','source_text':'Older','order':0}])
        (self.root/'a.json').write_text(json.dumps({'entries':[{'id':'new','text':'More'},{'id':'one','text':'Hello'}]}))
        result = self.finish(self.command())
        self.assertEqual((result['started'],result['rejected']),(1,1))
        self.assertEqual([r['unit_id'] for r in self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'))],['one'])

    def test_stop_receipt_failure_rolls_back_manifest_interruption_and_fence(self):
        from scriptneko.adapters.persistence.queue_controls import QueueControlsRepository
        command = self.command();self.run_command(command)
        scope = self.client.get('/api/v1/job-queue/pause-scope').json
        with patch.object(QueueControlsRepository,'save_queue_receipt',side_effect=RuntimeError('private')):
            response = self.client.post('/api/v1/job-queue/pause',json={'revision':scope['revision'],**self.command()})
        self.assertEqual(response.status_code,503)
        self.assertEqual(self.client.get('/api/v1/job-queue/pause-scope').json,scope)
        self.assertEqual(self.finish(command)['started'],2)

    def test_v16_pause_receipt_can_still_be_replayed_after_upgrade(self):
        command = {'operation_id':uuid4().hex,'revision':'a'*64}
        old = dict(success=True,**command,affected=0,paused=0,pause_requested=0,replayed=False)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('INSERT INTO queue_pause_operations(operation_id,actor_id,revision,result) VALUES (?,1,?,?)',
                                    (command['operation_id'],command['revision'],json.dumps(old)));work.commit()
        response = self.client.post('/api/v1/job-queue/pause',json=command)
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(response.json,old|{'interrupted_starts':0,'project_id':None,'replayed':True})


class LocalQueueStartTests(Scenarios,fixture.AppTestCase):
    profile='local'


class TeamQueueStartTests(Scenarios,fixture.AppTestCase):
    profile='team'
