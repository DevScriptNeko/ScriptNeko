"""Private browser seeds retain real identities, receipts and HTTP security."""
import json
import unittest
from uuid import uuid4
from flask.testing import FlaskClient

import test_plugin_app as fixture
from edit_preview import install_translator_helpers
from fixture_data import FixtureData


class TranslatorFixtureTests(unittest.TestCase):
    def setUp(self):
        self.app = self.enterContext(fixture.application_fixture())
        self.runtime = self.app.extensions['scriptneko']
        install_translator_helpers(self.app, self.runtime)
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.project = self.runtime.projects.create(1, {
            'folder': 'WorkspaceTranslator-' + uuid4().hex,
            'name': 'Disposable translator test', 'templates': ['fixture']})
        self.directory = self.runtime.paths.projects / self.project['folder']
        (self.directory / 'dialogue.json').write_text(json.dumps({'entries': [{'id': 'one', 'text': 'Synthetic source'}]}),
                                                      encoding='utf-8')

    def command(self, name, **body):
        return self.client.post('/__fixture_translator_' + name, json={'project_id': self.project['id'], **body})

    def create_job(self, file_key='dialogue.json'):
        FixtureData(self.runtime.paths.database).document(self.project['folder'], file_key)
        return self.runtime.jobs.create_file(self.project['id'], file_key, {}, 'fixture', 1)

    def test_sources_are_bounded_files_only_then_use_the_real_document_sync(self):
        response = self.command('sources', count=21)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['files'], [f'scene-{index:02}.json' for index in range(21)])
        with self.runtime.project_work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM documents WHERE project_id=?',
                                                     (self.project['id'],)).fetchone()[0], 0)
        result = self.client.post('/api/v1/projects/' + self.project['id'] + '/document-sync',
                                  json={'sources': [{'source_key': key} for key in response.json['files']]})
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(len(result.json['results']), 21)
        self.assertTrue(all(row['status'] == 'synchronized' for row in result.json['results']))
        self.assertEqual(self.command('sources', count=21).status_code, 409)
        self.assertEqual(json.loads((self.directory / 'scene-00.json').read_text())['entries'][0]['text'],
                         'Synthetic translator source 0')

    def test_worker_boundaries_preserve_pause_revision_and_durable_receipt(self):
        job = self.create_job()
        running = self.command('job_state', state='running')
        self.assertEqual(running.status_code, 200, running.json)
        self.assertGreater(running.json['revision'], job['revision'])
        scope = self.client.get('/api/v1/job-queue/pause-scope', query_string={'project_id': self.project['id']}).json
        body = {'project_id': self.project['id'], 'revision': scope['revision'], 'operation_id': uuid4().hex}
        receipt = self.client.post('/api/v1/job-queue/pause', json=body)
        self.assertEqual(receipt.status_code, 200, receipt.json)
        self.assertEqual((receipt.json['paused'], receipt.json['pause_requested']), (0, 1))
        current = self.runtime.jobs.latest(self.project['id'], 'dialogue.json')
        self.assertEqual((current['state'], current['cancel_requested']), ('running', True))
        replay = self.client.post('/api/v1/job-queue/pause', json=body)
        self.assertEqual(replay.json, receipt.json | {'replayed': True})
        stopped = self.command('job_state', state='paused')
        self.assertEqual(stopped.status_code, 200, stopped.json)
        self.assertGreater(stopped.json['revision'], running.json['revision'])
        self.assertEqual(self.runtime.jobs.latest(self.project['id'], 'dialogue.json')['state'], 'paused')

    def test_history_uses_actual_job_batch_and_canonical_pagination_and_filters(self):
        job = self.create_job()
        seeded = self.command('attempts', file_key='dialogue.json', count=25)
        self.assertEqual(seeded.status_code, 200, seeded.json)
        path = '/api/v1/projects/' + self.project['id'] + '/translation-attempts'
        page = self.client.get(path, query_string={'file_key': 'dialogue.json', 'per_page': 20}).json
        self.assertEqual(page['total'], 25)
        self.assertEqual([row['id'] for row in page['items']], [row['id'] for row in reversed(seeded.json['records'])][:20])
        self.assertTrue(all(row['job_id'] == job['id'] for row in page['items']))
        self.assertEqual(len(self.client.get(path, query_string={'file_key': 'dialogue.json', 'page': 2}).json['items']), 5)
        errors = self.client.get(path, query_string={'file_key': 'dialogue.json', 'filter': 'error'}).json
        successes = self.client.get(path, query_string={'file_key': 'dialogue.json', 'filter': 'success'}).json
        self.assertEqual((errors['total'], successes['total']), (12, 6))
        self.assertIn('rate_limit', [row['error_code'] for row in errors['items']])
        self.assertEqual(self.runtime.jobs.latest(self.project['id'], 'dialogue.json')['state'], 'queued')

    def test_helpers_reject_non_synthetic_projects_malformed_scopes_and_unbounded_counts(self):
        base = fixture.project_id('Fixture')
        for name, body in [('sources', {'count': 1}), ('job_state', {'state': 'running'}),
                           ('attempts', {'file_key': 'dialogue.json', 'count': 1})]:
            self.assertEqual(self.client.post('/__fixture_translator_' + name,
                                             json={'project_id': base, **body}).status_code, 400)
        for count in [0, 101, True, '21']:
            self.assertEqual(self.command('sources', count=count).status_code, 400)
        self.assertEqual(self.command('sources', count=1, folder=self.project['folder']).status_code, 400)
        self.assertEqual(self.command('job_state', state='cancelled').status_code, 400)
        self.assertEqual(self.command('job_state', state='paused').status_code, 409)
        self.assertEqual(self.command('attempts', file_key='../outside.json', count=1).status_code, 400)
        self.assertEqual(self.command('attempts', file_key='dialogue.json', count=1).status_code, 409)

    def test_helpers_keep_admin_and_csrf_guards(self):
        path = '/__fixture_translator_sources'
        body = {'project_id': self.project['id'], 'count': 1}
        guest = self.app.test_client()
        self.assertEqual(guest.post(path, json=body).status_code, 401)
        member = self.app.test_client()
        fixture.authenticate(member, admin=False)
        self.assertEqual(member.post(path, json=body).status_code, 403)
        # The raw test client does not inject BrowserClient's CSRF header.
        raw = FlaskClient(self.app)
        fixture.authenticate(raw)
        self.assertEqual(raw.post(path, json=body).status_code, 403)
        self.assertEqual(list(self.directory.glob('scene-*.json')), [])


if __name__ == '__main__':
    unittest.main()
