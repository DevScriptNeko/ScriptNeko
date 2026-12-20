"""Post-commit translation hints on disposable local/team installations."""

import json
from unittest.mock import patch
from uuid import uuid4

from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from fixture_data import fixture_source
from scriptneko.adapters.persistence.jobs import JobRepository
from scriptneko.adapters.persistence.sqlite import UnitOfWork
from scriptneko.sdk import PluginError, TranslationResponse
from scriptneko.services.jobs import JobError


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.project = fixture.project_id()
        self.path = self.runtime.paths.projects / 'Fixture/a.json'
        self.path.write_text(json.dumps({'entries': [
            {'id': '1', 'text': 'PRIVATE SOURCE'}, {'id': '2', 'text': 'Bye'}]}), encoding='utf-8')
        self.now = 1000.0
        self.runtime.jobs.clock = lambda: self.now
        self.hints = []
        for name in ('jobs', 'job_controls', 'job_submissions', 'queue_controls',
                     'queue_starts', 'job_retention'):
            service = getattr(self.runtime, name)
            self.enterContext(patch.object(service, 'changed', self.observe))

    def observe(self, project_id, job_id, *, batch_id=None, area='workspace'):
        # A separate connection must already see the transition at delivery.
        with self.runtime.edit_work() as work:
            row = work.connection.execute('SELECT state,project_id FROM translation_jobs WHERE id=?',
                                          (job_id,)).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row['project_id'], project_id)
            batch = work.connection.execute('SELECT state FROM translation_batches WHERE id=?',
                                            (batch_id,)).fetchone() if batch_id else None
        self.hints.append(dict(project_id=project_id, job_id=job_id, batch_id=batch_id,
                               area=area, state=row['state'], batch_state=batch['state'] if batch else None))

    def create(self, path=None):
        return self.runtime.jobs.create_file(*fixture_source(self.runtime, path or self.path),
                                             {'BATCH_SIZE': 10}, 'fixture', 1)

    def submission(self):
        return dict(file_key='a.json', action='create', previous_job_id=None, revision=None,
                    confirm_retry=False, operation_id=uuid4().hex)

    def post(self, url, command, status=200):
        response = self.client.post(url, json=command)
        self.assertEqual(response.status_code, status, response.json)
        return response.json

    def socket(self, browser=None):
        socket = self.runtime.socketio.test_client(self.app, flask_test_client=browser or self.client)
        self.addCleanup(lambda: socket.disconnect() if socket.is_connected() else None)
        return socket

    def join(self, socket, project=None):
        result = socket.emit('presence.v1.join', {'project_id': project or self.project}, callback=True)
        self.assertTrue(result['success'], result)

    @staticmethod
    def received(socket):
        return [row['args'][0] for row in socket.get_received() if row['name'] == 'translation_changed']

    def test_hint_only_reaches_joined_current_admins_and_matches_schema(self):
        admin, unjoined = self.socket(), self.socket()
        other = self.runtime.projects.create(1, {'folder': 'Other', 'name': 'Other'})
        elsewhere = self.socket()
        self.join(admin)
        self.join(elsewhere, other['id'])
        fixture.data().grant(2, 'Fixture', 1)
        member_browser = self.app.test_client()
        fixture.authenticate(member_browser, admin=False)
        member = self.socket(member_browser)
        self.join(member)
        fixture.set_guest_policy('Fixture', allow_guest_edit=True)
        guest_browser = self.app.test_client()
        guest_browser.get('/editor/Fixture/')
        guest = self.socket(guest_browser)
        self.join(guest)
        link_url = f'/api/v1/projects/{self.project}/guest-link'
        revision = self.client.get(link_url).json['revision']
        capability = self.post(link_url, {'revision': revision, 'expires_in_days': 7})
        link_browser = self.app.test_client()
        self.assertEqual(link_browser.post(fixture.guest_entry_url(), json={'token': capability['token']}).status_code, 200)
        link_guest = self.socket(link_browser)
        self.join(link_guest)
        for socket in (admin, unjoined, elsewhere, member, guest, link_guest):
            socket.get_received()
        jid, bid = uuid4().hex, uuid4().hex
        self.runtime.presence.translation_changed(self.project, jid, batch_id=bid, area='logs')
        payload = dict(project_id=self.project, job_id=jid, batch_id=bid, area='logs')
        self.assertEqual(self.received(admin), [payload])
        for socket in (unjoined, elsewhere, member, guest, link_guest):
            self.assertEqual(self.received(socket), [])
        schema = json.loads((fixture.ROOT / 'schemas/presence.events.schema.json').read_text(encoding='utf-8'))
        Draft202012Validator(schema).validate({'event': 'translation_changed', 'data': payload})
        Draft202012Validator(schema).validate({'event': 'translation_changed',
                                               'data': payload | {'batch_id': None, 'area': 'workspace'}})
        with self.assertRaises(ValueError):
            self.runtime.presence.translation_changed(self.project, jid, area='PRIVATE RESPONSE')
        with self.assertRaises(TypeError):
            self.runtime.presence.translation_changed(self.project, jid, response='PRIVATE RESPONSE')

    def test_role_and_account_session_revocation_block_subsequent_delivery(self):
        socket = self.socket()
        self.join(socket)
        socket.get_received()
        fixture.data().grant(1, 'Fixture', 1)
        with self.runtime.project_work(write=True) as work:
            work.connection.execute("UPDATE translator_users SET role='translator' WHERE id=1")
            work.commit()
        self.runtime.presence.translation_changed(self.project, uuid4().hex)
        self.assertEqual(self.received(socket), [])
        with self.runtime.project_work(write=True) as work:
            work.connection.execute("UPDATE translator_users SET role='admin' WHERE id=1")
            work.connection.execute('UPDATE browser_sessions SET revoked=1 WHERE user_id=1')
            work.commit()
        self.runtime.presence.translation_changed(self.project, uuid4().hex)
        self.assertEqual(self.received(socket), [])

    def test_worker_hints_follow_committed_phases_without_raw_content_event(self):
        job = self.create()
        self.hints.clear()
        with patch.object(self.runtime.plugins, 'generate', return_value=TranslationResponse('1::A\n2::B', 12)) as provider:
            result = self.runtime.jobs.run_once(job['id'])
        self.assertEqual(result['state'], 'queued')
        provider.assert_called_once()
        self.assertEqual([(h['area'], h['state'], h['batch_state']) for h in self.hints], [
            ('workspace', 'running', None), ('logs', 'running', 'dispatching'),
            ('logs', 'running', 'received'), ('workspace', 'queued', 'applied')])
        self.assertNotIn('PRIVATE SOURCE', json.dumps(self.hints))
        self.hints.clear()
        self.assertEqual(self.runtime.jobs.run_once(job['id'])['state'], 'completed')
        self.assertEqual([h['state'] for h in self.hints], ['running', 'completed'])
        self.hints.clear()
        self.assertIsNone(self.runtime.jobs.run_once(job['id']))
        self.assertEqual(self.hints, [])

    def test_transport_failure_never_changes_saved_output_or_triggers_provider_retry(self):
        job = self.create()
        with patch.object(self.runtime.jobs, 'changed', side_effect=RuntimeError('PRIVATE KEY')):
            with patch.object(self.runtime.plugins, 'generate', return_value=TranslationResponse('1::A\n2::B')) as provider:
                self.assertEqual(self.runtime.jobs.run_once(job['id'])['state'], 'queued')
                self.assertEqual(self.runtime.jobs.run_once(job['id'])['state'], 'completed')
                self.assertIsNone(self.runtime.jobs.run_once(job['id']))
        provider.assert_called_once()
        with self.runtime.edit_work() as work:
            attempts = work.connection.execute('SELECT state,error_code FROM translation_attempts').fetchall()
        self.assertEqual([tuple(row) for row in attempts], [('received', None)])

    def test_sdk_create_control_reuse_and_rollback(self):
        job = self.create()
        self.assertEqual([h['state'] for h in self.hints], ['queued'])
        self.hints.clear()
        self.assertEqual(self.create()['id'], job['id'])
        self.assertEqual(self.hints, [])
        self.runtime.jobs.control(job['id'], 1, 'pause')
        self.assertEqual([h['state'] for h in self.hints], ['paused'])
        self.hints.clear()
        with self.assertRaises(JobError):
            self.runtime.jobs.control(job['id'], 1, 'invalid')
        self.assertEqual(self.hints, [])
        with patch.object(UnitOfWork, 'commit', side_effect=RuntimeError('Commit failed')):
            with self.assertRaises(RuntimeError):
                self.runtime.jobs.control(job['id'], 1, 'resume')
        self.assertEqual(self.hints, [])
        self.assertEqual(self.runtime.jobs.get(job['id'])['state'], 'paused')

    def test_submission_commit_receipt_replay_and_failed_commit(self):
        url = f'/api/v1/projects/{self.project}/translation-jobs'
        command = self.submission()
        with patch.object(UnitOfWork, 'commit', side_effect=RuntimeError('Commit failed')):
            self.post(url, command, status=503)
        self.assertEqual(self.hints, [])
        self.assertEqual(self.runtime.jobs.list(), [])
        first = self.post(url, command)
        self.assertEqual(len(self.hints), 1)
        self.assertEqual(self.hints[0]['job_id'], first['job']['id'])
        self.hints.clear()
        self.assertTrue(self.post(url, command)['replayed'])
        self.assertEqual(self.hints, [])
    def test_http_control_commit_and_receipt_replay(self):
        job = self.create()
        self.hints.clear()
        command = dict(operation_id=uuid4().hex, revision=job['revision'], confirm_retry=False)
        url = '/api/v1/jobs/' + job['id'] + '/pause'
        self.post(url, command)
        self.assertEqual([h['state'] for h in self.hints], ['paused'])
        self.hints.clear()
        self.assertTrue(self.post(url, command)['replayed'])
        self.assertEqual(self.hints, [])
        command = dict(operation_id=uuid4().hex, revision=self.runtime.jobs.get(job['id'])['revision'],
                       confirm_retry=False)
        with patch.object(self.runtime.job_controls, 'changed', side_effect=RuntimeError('PRIVATE KEY')):
            saved = self.post('/api/v1/jobs/' + job['id'] + '/resume', command)
            replay = self.post('/api/v1/jobs/' + job['id'] + '/resume', command)
        self.assertEqual(saved['job']['state'], 'queued')
        self.assertEqual(replay, saved | {'replayed': True})

    def test_queue_start_only_publishes_started_items_and_not_manifest_or_replay(self):
        command = dict(operation_id=uuid4().hex, project_id=self.project)
        url = '/api/v1/job-queue/start'
        result = self.post(url, command)
        self.assertEqual(result['state'], 'pending')
        self.assertEqual(self.hints, [])
        result = self.post(url, command)
        self.assertEqual(len(self.hints), 1)
        self.assertEqual(self.hints[0]['state'], 'queued')
        self.hints.clear()
        while result['state'] == 'pending':
            result = self.post(url, command)
        self.post(url, command)
        self.assertEqual(self.hints, [])

    def test_bulk_queue_pause_coalesces_projects_and_replay_emits_nothing(self):
        first = self.create()
        path = self.path.with_name('b.json')
        path.write_text(self.path.read_text(encoding='utf-8'), encoding='utf-8')
        self.create(path)
        other = self.runtime.projects.create(1, {'folder': 'Other', 'name': 'Other',
                                                'engine': 'deepseek', 'templates': ['fixture']})
        other_path = self.runtime.paths.projects / 'Other/a.json'
        other_path.write_text(self.path.read_text(encoding='utf-8'), encoding='utf-8')
        self.create(other_path)
        self.hints.clear()
        scope = self.client.get('/api/v1/job-queue/pause-scope').json
        command = dict(operation_id=uuid4().hex, revision=scope['revision'])
        result = self.post('/api/v1/job-queue/pause', command)
        self.assertEqual(result['affected'], 3)
        self.assertEqual({h['project_id'] for h in self.hints}, {self.project, other['id']})
        self.assertEqual(len(self.hints), 2)
        self.assertEqual(self.runtime.jobs.get(first['id'])['state'], 'paused')
        self.hints.clear()
        self.assertTrue(self.post('/api/v1/job-queue/pause', command)['replayed'])
        self.assertEqual(self.hints, [])

    def test_bulk_pause_rollback_has_no_hint(self):
        job = self.create()
        self.hints.clear()
        scope = self.client.get('/api/v1/job-queue/pause-scope').json
        command = dict(operation_id=uuid4().hex, revision=scope['revision'])
        with patch.object(UnitOfWork, 'commit', side_effect=RuntimeError('Commit failed')):
            self.post('/api/v1/job-queue/pause', command, status=503)
        self.assertEqual(self.hints, [])
        self.assertEqual(self.runtime.jobs.get(job['id'])['state'], 'queued')

    def test_recovery_notifies_even_when_no_job_can_be_claimed(self):
        job = self.create()
        with self.runtime.edit_work(write=True) as work:
            repo = JobRepository(work.connection)
            row = repo.claim('dead-worker', self.now, 10, job['id'])
            batch = repo.batches(row['id'])[0]
            work.connection.execute("UPDATE translation_batches SET state='dispatching' WHERE id=?", (batch['id'],))
            work.connection.execute("INSERT INTO translation_attempts(id,batch_id,number,state,started_at) VALUES (?,?,1,'dispatched',?)",
                                    (uuid4().hex, batch['id'], self.now))
            work.commit()
        self.now += 11
        self.hints.clear()
        with patch.object(self.runtime.jobs, 'execute', side_effect=AssertionError('No retry')) as provider:
            self.assertIsNone(self.runtime.jobs.run_once(job['id']))
        provider.assert_not_called()
        self.assertEqual([h['state'] for h in self.hints], ['uncertain'])

    def test_failed_dispatch_rolls_back_before_error_hint_and_no_sent_hint(self):
        job = self.create()
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute("CREATE TRIGGER fail_dispatch BEFORE INSERT ON translation_attempts BEGIN SELECT RAISE(ABORT,'fixture'); END")
            work.commit()
        self.hints.clear()
        with patch.object(self.runtime.jobs, 'execute', side_effect=AssertionError('No dispatch')) as provider:
            self.assertEqual(self.runtime.jobs.run_once(job['id'])['state'], 'failed')
        provider.assert_not_called()
        self.assertEqual([(h['area'], h['state']) for h in self.hints],
                         [('workspace', 'running'), ('workspace', 'failed')])
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translation_attempts').fetchone()[0], 0)

    def test_provider_failure_updates_workspace_after_attempt_commit(self):
        job = self.create()
        self.hints.clear()
        with patch.object(self.runtime.jobs, 'execute', side_effect=PluginError('PRIVATE', code='invalid')):
            self.assertEqual(self.runtime.jobs.run_once(job['id'])['state'], 'failed')
        self.assertEqual([(h['area'], h['state'], h['batch_state']) for h in self.hints], [
            ('workspace', 'running', None), ('logs', 'running', 'dispatching'),
            ('workspace', 'failed', 'dispatching')])
        self.assertNotIn('PRIVATE', json.dumps(self.hints))

    def test_retention_compaction_hint_and_durable_replay(self):
        job = self.create()
        self.runtime.jobs.control(job['id'], 1, 'cancel')
        self.runtime.job_retention.clock = lambda: 2000000000
        scope = self.client.get('/api/v1/jobs/retention-scope').json
        command = {key: scope[key] for key in ('days', 'cutoff', 'revision')} | {'operation_id': uuid4().hex}
        self.hints.clear()
        self.post('/api/v1/jobs/retention', command)
        self.assertEqual(len(self.hints), 1)
        with self.runtime.edit_work() as work:
            self.assertIsNotNone(json.loads(work.connection.execute('SELECT snapshot FROM translation_jobs WHERE id=?',
                                                                    (job['id'],)).fetchone()[0]).get('compacted_at'))
        self.hints.clear()
        self.assertTrue(self.post('/api/v1/jobs/retention', command)['replayed'])
        self.assertEqual(self.hints, [])


class LocalTranslationEventsTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTranslationEventsTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
