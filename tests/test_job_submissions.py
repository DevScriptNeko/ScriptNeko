"""Creation/reset on disposable local/team data, no provider dispatch."""
from fixture_data import FixtureData
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4
import test_plugin_app as fixture
from scriptneko.adapters.persistence.job_submissions import JobSubmissionsWork
from scriptneko.services.job_submissions import JobSubmissions


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.project = fixture.project_id()
        self.url = f'/api/v1/projects/{self.project}/translation-jobs'
        self.path = self.runtime.paths.projects/'Fixture/a.json'
        self.path.write_text(json.dumps({'entries':[{'id':'new','text':'New source'}]}))

    def command(self, job=None, **changes):
        return dict(file_key='a.json', action='reset' if job else 'create',
                    previous_job_id=job['id'] if job else None,
                    revision=job['revision'] if job else None, confirm_retry=bool(job),
                    operation_id=uuid4().hex) | changes

    def submit(self, command):
        response = self.client.post(self.url, json=command)
        self.assertEqual(response.status_code, 200, response.json)
        from jsonschema import Draft202012Validator
        schema = json.loads((fixture.ROOT/'schemas/jobs.openapi.json').read_text())
        for name, value in [('JobSubmission',command),('JobSubmissionReceipt',response.json)]:
            Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':schema['components']}).validate(value)
        return response.json

    def count(self, table):
        with self.runtime.edit_work() as work:
            return work.connection.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]

    def test_create_replays_after_service_recreation_and_source_removal(self):
        command = self.command()
        with patch.object(self.runtime.jobs, 'execute', side_effect=AssertionError('No dispatch')):
            first = self.submit(command)
            self.path.unlink()
            old = self.runtime.job_submissions
            self.runtime.job_submissions = JobSubmissions(lambda **kw: JobSubmissionsWork(self.runtime.paths.database, **kw), self.runtime.self_account, old.preparation)
            self.assertEqual(self.submit(command), first | {'replayed':True})
        self.assertEqual(self.count('translation_jobs'), 1)
        self.assertEqual(self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'))[0]['source_text'],'New source')

    def test_first_submission_freezes_configuration_after_live_settings_migration(self):
        before = self.runtime.config.get_all()
        self.assertLess(before.get('PLUGINS', {}).get('deepseek', {}).get('settings_version', 0), 1)
        with patch.object(self.runtime.jobs, 'execute', side_effect=AssertionError('No dispatch')):
            receipt = self.submit(self.command())
        after = self.runtime.config.get_all()
        self.assertEqual(after['PLUGINS']['deepseek']['settings_version'], 1)
        self.assertEqual(after['PLUGINS']['deepseek']['settings']['api_key'], before['PLUGINS']['deepseek']['settings']['api_key'])
        self.assertEqual(self.count('translation_jobs'), 1)
        self.assertEqual(receipt['job']['state'], 'queued')

    def test_change_during_file_preparation_is_not_adopted_after_settings_migration(self):
        original = self.runtime.jobs.prepare_file
        def prepare(*args):
            result = original(*args)
            self.runtime.config.update({'BATCH_DELAY': 123})
            return result
        with patch.object(self.runtime.jobs, 'prepare_file', side_effect=prepare), patch.object(self.runtime.jobs, 'execute', side_effect=AssertionError('No dispatch')):
            response = self.client.post(self.url, json=self.command())
        self.assertEqual(response.status_code, 409, response.json)
        self.assertEqual(self.count('translation_jobs'), 0)
        self.assertEqual(self.count('translator_editor_entries'), 0)
        self.assertEqual(self.count('job_submission_operations'), 0)

    def test_reset_replay_never_cancels_or_replaces_newer_job(self):
        first = self.submit(self.command())['job']
        command = self.command(first)
        second = self.submit(command)
        self.assertEqual(self.runtime.jobs.get(first['id'])['state'],'cancelled')
        third = self.submit(self.command(second['job']))['job']
        self.assertEqual(self.submit(command), second | {'replayed':True})
        self.assertEqual(self.runtime.jobs.get(third['id'])['state'],'queued')
        self.assertEqual(self.count('translation_jobs'),3)

    def test_prepare_failure_does_not_cancel_previous_or_import(self):
        first = self.submit(self.command())['job']
        with patch.object(self.runtime.project_configuration,'context',side_effect=RuntimeError('private provider secret')):
            response = self.client.post(self.url,json=self.command(first))
        self.assertEqual(response.status_code,503)
        self.assertNotIn('private',response.get_data(as_text=True))
        self.assertEqual(self.runtime.jobs.get(first['id']),first)
        self.assertEqual(self.count('translation_jobs'),1)

    def test_receipt_failure_rolls_back_import_cancellation_and_new_job(self):
        first = self.submit(self.command())['job']
        self.path.write_text(json.dumps({'entries':[{'id':'new','text':'New source'},{'id':'extra','text':'More'}]}))
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("CREATE TRIGGER fail_submission BEFORE INSERT ON job_submission_operations BEGIN SELECT RAISE(ABORT,'private'); END")
            work.commit()
        self.assertEqual(self.client.post(self.url,json=self.command(first)).status_code,503)
        self.assertEqual(self.runtime.jobs.get(first['id']),first)
        self.assertEqual(len(self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'))),1)
        self.assertEqual(self.count('translation_jobs'),1)

    def test_source_conflict_rolls_back_all_new_units(self):
        first = self.submit(self.command())['job']
        self.path.write_text(json.dumps({'entries':[{'id':'extra','text':'More'},{'id':'new','text':'Changed'}]}))
        response = self.client.post(self.url,json=self.command(first))
        self.assertEqual(response.status_code,409,response.json)
        self.assertEqual(self.runtime.jobs.get(first['id']),first)
        self.assertEqual(len(self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json'))),1)

    def test_cas_newer_job_aba_and_running_reset_are_rejected(self):
        initial = self.command()
        first = self.submit(initial)['job']
        self.assertEqual(self.client.post(self.url,json=self.command()).status_code,409)
        stale = self.command(first)
        self.runtime.jobs.control(first['id'],1,'pause')
        self.runtime.jobs.control(first['id'],1,'resume')
        self.assertEqual(self.client.post(self.url,json=stale).status_code,409)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("UPDATE translation_jobs SET state='running' WHERE id=?",(first['id'],))
            work.commit()
        current = self.runtime.jobs.get(first['id'])
        self.assertEqual(self.client.post(self.url,json=self.command(current)).status_code,409)
        self.assertEqual(self.runtime.jobs.get(first['id']),current)

    def test_same_operation_race_has_one_import_job_and_receipt(self):
        barrier = Barrier(2)
        original = self.runtime.job_submissions.preparation.prepare
        def prepare(*args):
            prepared = original(*args)
            barrier.wait(timeout=20)
            return prepared
        command = self.command()
        with self.client.session_transaction() as session:
            credentials = (session['user_id'],session['auth_stamp'],session['auth_session'])
        def run(_):
            with self.app.app_context():
                return self.runtime.job_submissions.submit(*credentials,self.project,command)
        with patch.object(self.runtime.job_submissions.preparation,'prepare',side_effect=prepare), ThreadPoolExecutor(2) as pool:
            results = list(pool.map(run,range(2)))
        self.assertEqual({r['job']['id'] for r in results},{results[0]['job']['id']})
        self.assertEqual(sum(r['replayed'] for r in results),1)
        self.assertEqual(self.count('translation_jobs'),1)
        self.assertEqual(self.count('job_submission_operations'),1)

    def test_revoke_during_prepare_prevents_all_writes(self):
        original = self.runtime.job_submissions.preparation.prepare
        def prepare(*args):
            result = original(*args)
            with self.runtime.edit_work(write=True) as work:
                work.connection.execute('UPDATE browser_sessions SET revoked=1 WHERE user_id=1')
                work.commit()
            return result
        with patch.object(self.runtime.job_submissions.preparation,'prepare',side_effect=prepare):
            response = self.client.post(self.url,json=self.command())
        self.assertEqual(response.status_code,401,response.json)
        self.assertEqual(self.count('translation_jobs'),0)
        self.assertEqual(self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json')),[])

    def test_changed_source_during_prepare_cannot_publish(self):
        original = self.runtime.job_submissions.preparation.prepare
        def prepare(*args):
            result = original(*args)
            self.path.write_text('{}')
            return result
        with patch.object(self.runtime.job_submissions.preparation,'prepare',side_effect=prepare):
            self.assertEqual(self.client.post(self.url,json=self.command()).status_code,409)
        self.assertEqual(self.count('translation_jobs'),0)
        self.assertEqual(self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json')),[])

    def test_project_context_change_after_preparation_does_not_cancel_old_job(self):
        first = self.submit(self.command())['job']
        original = self.runtime.job_submissions.preparation.prepare
        def prepare(*args):
            result = original(*args)
            context = self.runtime.project_configuration.read(1,self.project,admin=True)
            self.runtime.project_configuration.update(1,self.project,{'revision':context['revision'],'prompt':'Changed prompt','prompt_mode':'custom'})
            return result
        with patch.object(self.runtime.job_submissions.preparation,'prepare',side_effect=prepare):
            response = self.client.post(self.url,json=self.command(first))
        self.assertEqual(response.status_code,409,response.json)
        self.assertEqual(self.runtime.jobs.get(first['id']),first)
        self.assertEqual(self.count('translation_jobs'),1)

    def test_first_import_rolls_back_when_receipt_cannot_be_saved(self):
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("CREATE TRIGGER fail_submission BEFORE INSERT ON job_submission_operations BEGIN SELECT RAISE(ABORT,'private'); END")
            work.commit()
        self.assertEqual(self.client.post(self.url,json=self.command()).status_code,503)
        self.assertEqual(self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document('Fixture', 'a.json')),[])
        self.assertEqual(self.count('translation_jobs'),0)
        self.assertEqual(self.count('job_submission_operations'),0)

    def test_validation_auth_reused_identity_and_removed_routes(self):
        command = self.command()
        first = self.submit(command)['job']
        self.assertEqual(self.client.post(self.url,json=self.command(first,operation_id=command['operation_id'])).status_code,409)
        self.assertEqual(self.client.post(self.url,json=self.command(first,confirm_retry=False)).status_code,409)
        for changes in ({'extra':1},{'file_key':'../outside'},{'action':[]},{'revision':True},{'operation_id':'short'}):
            self.assertEqual(self.client.post(self.url,json=self.command()|changes).status_code,400)
        self.assertEqual(self.client.post(self.url+'?extra=1',json=self.command()).status_code,400)
        self.assertEqual(self.client.post(self.url,json=self.command(),headers={'X-CSRF-Token':'wrong'}).status_code,403)
        self.assertEqual(self.client.post(self.url,data='x'*2049,content_type='application/json').status_code,413)
        for admin, status in ((False,403),(None,401)):
            client = self.app.test_client()
            if admin is not None: fixture.authenticate(client,admin=admin)
            self.assertEqual(client.post(self.url,json=command).status_code,status)
        for url in ('/file/control','/file/translate/Fixture/a.json'):
            self.assertEqual(self.client.post(url,json={}).status_code,404)

    def test_only_exact_catalogued_source_can_create_a_job(self):
        self.submit(self.command())
        output = self.path.parent/'output/generated.json'
        output.parent.mkdir(exist_ok=True)
        output.write_text(self.path.read_text())
        for key in ('A.json','output/generated.json'):
            response = self.client.post(self.url,json=self.command(file_key=key))
            self.assertEqual(response.status_code,404,response.json)
        self.assertEqual(self.count('translation_jobs'),1)


class LocalJobSubmissionTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamJobSubmissionTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
