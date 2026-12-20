"""External author installs a complete plugin using public imports only."""
from fixture_data import fixture_project_id
from fixture_data import fixture_source, seed_job

from plugin_admin_helpers import post_settings
from contextlib import ExitStack
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from scriptneko.sdk import Invocation, PluginError, TranslationRequest, TranslationResponse, FormatError
from scriptneko.sdk.testing import exercise


class SDKServicesTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        shutil.copytree(fixture.ROOT / 'examples/plugins', root / 'plugins')
        self.app = self.stack.enter_context(fixture.application_fixture(plugin_root=root / 'plugins'))
        self.runtime = self.app.extensions['scriptneko']
        self.manager = self.runtime.plugins
        self.runtime.config.update({'PLUGINS': {'workbench': {'enabled': True, 'settings': {'old_prefix': 'TEST: '}}}})
        self.context = self.manager.load('workbench')
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        with fixture.data().connection() as conn:
            from fixture_data import insert_entry
            insert_entry(conn, 'Fixture', 'a.json', id=1, unit_id='a', source_text='Hello', target_text='Cześć')
        with self.runtime.edit_work() as work:
            self.entry = work.edits.entry(1)

    def call(self, action, payload=None, project='Fixture'):
        return self.client.post(f'/api/v1/projects/{fixture.project_id(project)}/plugins/workbench/actions/' + action, json={'payload': payload or {}})

    def save(self, text='New', revision=0, operation=None):
        return self.call('save', {'document_id': self.entry['document_id'], 'entry_id': 1,
            'expected_revision': revision, 'text': text, 'operation_id': operation or uuid4().hex})

    def test_author_provider_format_panel_and_migrations(self):
        settings = self.manager.settings('workbench')
        self.assertEqual(settings['prefix'], 'TEST: ')
        self.assertEqual(self.runtime.config.get('PLUGINS')['workbench']['settings_version'], 1)
        raw = b'{"dialogues":[{"key":"a","source":"Hello","target":""}],"keep":42}'
        request = TranslationRequest('', 'a::NEUTRAL_CONTEXT::Hello', self.entry['project_id'], 'a.json', 'batch')
        result = exercise(self.context, request=request, settings=settings,
                          formats=[('workbench:dialogue', raw, {}, {'a': 'Cześć'})])
        self.assertEqual(result[0].text, 'a::TEST: Hello')
        registry = self.runtime.templates.registry
        document = registry.parse('workbench:dialogue', raw, {})
        self.assertEqual(json.loads(registry.render(document, {'a': 'New'}, {}))['keep'], 42)
        with self.client.get('/plugins/assets/workbench/panel.js') as response:
            self.assertEqual(response.status_code, 200)
        self.assertIn('workbench', self.client.get('/editor/Fixture/').text)
        self.runtime.config.update({'PLUGINS': {'workbench': {'enabled': False}}})
        with self.assertRaises(FormatError):
            registry.parse('workbench:dialogue', raw, {})

    def test_document_changes_use_revision_receipt_and_validator(self):
        docs = self.call('documents').json['result']['items']
        self.assertEqual(docs[0]['id'], self.entry['document_id'])
        rows = self.call('entries', {'document_id': docs[0]['id']}).json['result']['items']
        self.assertNotIn('last_edited_ip', rows[0])
        operation = uuid4().hex
        first = self.save(operation=operation)
        self.assertEqual(first.status_code, 200, first.json)
        self.assertNotIn('project_folder', first.json['result']['entries'][0])
        self.assertEqual(self.save(operation=operation).json, first.json)
        stale = self.save(text='Stale')
        self.assertEqual(stale.json['code'], 'conflict')
        self.assertNotIn('project_folder', stale.json['current'])
        self.assertEqual(stale.json['current']['target_text'], 'New')
        post_settings(self.client, '/api/v1/settings/plugins/workbench', json={'settings': {'max_characters': 2}})
        rejected = self.save(text='Too long', revision=1)
        self.assertEqual(rejected.json['code'], 'invalid')
        self.assertEqual(fixture.stored_entry(1)['target_text'], 'New')

    def test_membership_revocation_and_scope_cannot_be_bypassed_by_payload(self):
        fixture.authenticate(self.client, admin=False)
        self.assertEqual(self.call('documents').status_code, 403)
        self.runtime.projects.assign(1, self.entry['project_id'], 2)
        self.assertEqual(self.call('documents').status_code, 200)
        self.assertEqual(self.call('jobs').status_code, 403)
        foreign = self.runtime.projects.create(1, {'name': 'Other', 'folder': 'Other'})
        self.runtime.projects.assign(1, foreign['id'], 2)
        response = self.call('entries', {'document_id': self.entry['document_id'], 'user_id': 1}, project='Other')
        self.assertEqual(response.json['code'], 'not_found')
        self.runtime.projects.assign(1, self.entry['project_id'], 2, remove=True)
        # Direct service call after HTTP admission still rechecks current membership.
        with self.manager.operation('workbench', invocation=Invocation(project_id=self.entry['project_id'], actor_id=2, surface='action')):
            with self.assertRaises(PluginError):
                self.context.host.documents.list()

    def test_storage_is_per_project_atomic_and_not_available_outside_callback(self):
        self.assertEqual(self.call('preferences').json['result']['visits'], 1)
        self.assertEqual(self.call('preferences').json['result']['visits'], 2)
        self.runtime.projects.create(1, {'name': 'Other', 'folder': 'Other'})
        self.assertEqual(self.call('preferences', project='Other').json['result']['visits'], 1)
        with self.assertRaises(PluginError):
            self.context.host.storage.read()
        with self.manager.operation('workbench', invocation=Invocation(project_id=self.entry['project_id'], actor_id=1, surface='editor.before_save')):
            with self.assertRaises(PluginError):
                self.context.host.storage.update(lambda value: {})
            with self.assertRaises(PluginError):
                self.context.host.documents.apply([], uuid4().hex)
        with self.manager.operation('workbench', invocation=Invocation(project_id=self.entry['project_id'], actor_id=1, surface='action', readonly=False)):
            with self.assertRaises(ValueError):
                self.context.host.storage.update(lambda value: {'bad': float('nan')})
            self.assertEqual(self.context.host.storage.read()['visits'], 2)

    def test_job_control_delegates_and_requires_explicit_retry(self):
        path = self.runtime.paths.projects / 'Fixture/job.json'
        path.write_text('{"entries":[{"id":"one","text":"Hello"}]}', encoding='utf-8')
        project = self.runtime.projects.get(1, fixture_project_id(self.runtime, 'Fixture'))
        current = self.runtime.project_configuration.read(1, project['id'])
        self.runtime.project_configuration.update(1, project['id'], {'revision':current['revision'], 'engine':'workbench'})
        job = self.runtime.jobs.create_file(*fixture_source(self.runtime, path), self.runtime.config.get_all() | {'BATCH_SIZE': 10}, 'fixture', 1)
        public_job = self.call('jobs').json['result'][0]
        self.assertEqual(public_job['id'], job['id'])
        self.assertEqual(public_job['project_id'], project['id'])
        self.assertNotIn('folder', public_job)
        paused = self.call('job_control', {'job_id': job['id'], 'action': 'pause'})
        self.assertEqual(paused.status_code, 200, paused.json)
        self.assertEqual(self.runtime.jobs.get(job['id'])['state'], 'paused')
        with patch.object(self.runtime.jobs, 'control', side_effect=PluginError('Cost confirmation required', code='confirmation')):
            self.assertEqual(self.call('job_control', {'job_id': job['id'], 'action': 'resume'}).json['code'], 'confirmation')

    def test_provider_context_actor_request_and_cancellation(self):
        seen = []
        original = self.context.provider
        def provider(request, settings):
            scope = self.context.host.invocation
            seen.append((scope.actor_id, scope.project_id, scope.request_id))
            return original(request, settings)
        self.context.provider = provider
        self.manager.generate('workbench', TranslationRequest('', 'a::N::Hello', self.entry['project_id'], 'a.json', 'known', actor_id=1))
        self.assertEqual(seen, [(1, self.entry['project_id'], 'known')])
        with self.manager.operation('workbench', invocation=Invocation(project_id=self.entry['project_id'], actor_id=1)):
            self.manager.shutdown('workbench')
            with self.assertRaises(PluginError) as error:
                self.context.host.invocation.cancellation.check()
            self.assertEqual(error.exception.code, 'cancelled')

    def test_jobs_keep_real_owner_after_folder_reuse(self):
        path = self.runtime.paths.projects / 'Fixture/job.json'
        path.write_text('{"entries":[{"id":"one","text":"Hello"}]}', encoding='utf-8')
        original = self.entry['project_id']
        configuration = self.runtime.project_configuration.read(1, original)
        self.runtime.project_configuration.update(1, original, {'revision':configuration['revision'], 'engine':'workbench'})
        job = self.runtime.jobs.create_file(original, 'job.json', self.runtime.config.get_all(), 'fixture', 1)
        with self.runtime.project_work(write=True) as work:
            project = work.projects.get(original)
            work.connection.execute('UPDATE projects SET folder=?,storage_key=?,metadata=? WHERE id=?',
                ('MovedFixture','movedfixture',json.dumps(project.metadata | {'folder':'MovedFixture'}),original))
            replacement = work.projects.create({'folder':'Fixture','templates':['fixture']})
            work.commit()
        with self.manager.operation('workbench', invocation=Invocation(project_id=original, actor_id=1, surface='action')):
            public = self.context.host.jobs.get(job['id'])
            self.assertEqual(public['project_id'], original)
            self.assertEqual(public['document_id'], job['document_id'])
            self.assertEqual([row['id'] for row in self.context.host.jobs.list()], [job['id']])
        with self.manager.operation('workbench', invocation=Invocation(project_id=replacement.id, actor_id=1, surface='action', readonly=False)):
            self.assertEqual(self.context.host.jobs.list(), [])
            with patch.object(self.runtime.jobs, 'control') as control:
                for action in (lambda: self.context.host.jobs.get(job['id']),
                               lambda: self.context.host.jobs.control(job['id'], 'pause')):
                    with self.assertRaises(PluginError) as caught:
                        action()
                    self.assertEqual(caught.exception.code, 'not_found')
                control.assert_not_called()

    def test_scoped_job_read_does_not_materialize_other_projects_history(self):
        from scriptneko.adapters.persistence import jobs
        own = self.entry['project_id']
        other = self.runtime.projects.create(1, {'name': 'Other', 'folder': 'Other'})
        with self.runtime.edit_work(write=True) as work:
            for index in range(62):
                project, folder = (own, 'Fixture') if index < 2 else (other['id'], 'Other')
                seed_job(work.connection, '''INSERT INTO translation_jobs
                    (id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,state,created_at,updated_at)
                    VALUES (?,?,?,?,1,'workbench','hash','{}','cancelled',1,1)''',
                    (f'scoped-{index}', folder, f'scoped-{index}.json', project))
            work.connection.execute("DELETE FROM documents WHERE project_id=? AND file_key='scoped-0.json'", (own,))
            work.commit()
        with patch.object(jobs, 'summarize', wraps=jobs.summarize) as projection:
            response = self.call('jobs')
        self.assertEqual(response.status_code, 200)
        self.assertEqual({row['id'] for row in response.json['result']}, {'scoped-0', 'scoped-1'})
        detached = next(row for row in response.json['result'] if row['id'] == 'scoped-0')
        self.assertIsNone(detached['document_id'])
        self.assertEqual(projection.call_count, 2, 'SDK materialized another projects jobs')

    def test_hooks_and_host_scope_use_id_without_folder_aliases(self):
        observed=[]
        def callback(payload, settings):
            observed.append((payload,self.context.host.invocation))
        self.context.hooks['editor.before_save']=[callback]
        self.context.hooks['editor.after_save']=[callback]
        self.assertEqual(self.save().status_code,200)
        self.assertEqual(len(observed),2)
        for event,scope in observed:
            self.assertEqual(event['project_id'],self.entry['project_id'])
            self.assertEqual(scope.project_id,self.entry['project_id'])
            self.assertNotIn('project',event)
            self.assertNotIn('project_folder',event.get('entry',{}))
            self.assertFalse(hasattr(scope,'project'))
        with self.manager.operation('workbench', invocation=Invocation(project_id='Fixture',actor_id=1)):
            with self.assertRaises(PluginError):
                self.context.host.documents.list()

    def test_queue_cancellation_reaches_provider_without_cancelling_other_calls(self):
        path = self.runtime.paths.projects / 'Fixture/job.json'
        path.write_text('{"entries":[{"id":"one","text":"Hello"}]}', encoding='utf-8')
        project = self.runtime.projects.get(1, fixture_project_id(self.runtime, 'Fixture'))
        current = self.runtime.project_configuration.read(1, project['id'])
        self.runtime.project_configuration.update(1, project['id'], {'revision':current['revision'], 'engine':'workbench'})
        job = self.runtime.jobs.create_file(*fixture_source(self.runtime, path), self.runtime.config.get_all() | {'BATCH_SIZE': 10}, 'fixture', 1)
        observed = []
        def provider(request, settings):
            self.assertEqual(request.project_id, project['id'])
            self.assertEqual(request.file_key, 'job.json')
            self.assertFalse(hasattr(request, 'project'))
            cancellation = self.context.host.invocation.cancellation
            observed.append(cancellation.requested)
            self.runtime.jobs.control(job['id'], 1, 'pause')
            observed.append(cancellation.requested)
            return TranslationResponse('one::Stored result')
        self.context.provider = provider
        self.runtime.jobs.run_once(job['id'])
        self.assertEqual(observed, [False, True])
        with self.manager.operation('workbench'):
            self.assertFalse(self.context.host.invocation.cancellation.requested)

    def test_local_client_post_pairs_and_rejects_newer_protocol(self):
        credential = self.client.post(fixture.device_connection_url(), json={'scope': 'hook'})
        self.assertEqual(credential.status_code, 200)
        self.assertEqual(credential.headers['Cache-Control'], 'no-store')
        client = self.app.test_client()
        headers = {'Authorization': 'Bearer ' + credential.json['token'], 'X-ScriptNeko-Device-API': '2'}
        response = client.post(fixture.hook_translate_url('Fixture'), json={'text': 'Hello'}, headers=headers)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertTrue(response.json['success'])
        headers['X-ScriptNeko-Device-API'] = '3'
        self.assertEqual(client.post(fixture.hook_translate_url('Fixture'), json={'text': 'Hello'}, headers=headers).status_code, 400)
