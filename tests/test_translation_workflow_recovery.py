"""Multi-file local/team acceptance with an actual offline plugin and process death."""
from fixture_data import FixtureData
from collections import Counter
from contextlib import ExitStack
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from scriptneko import create_app
import test_plugin_app as fixture


PROVIDER = '''
import json
import os
from pathlib import Path
from scriptneko.sdk import TranslationResponse

def generate(request, settings):
    # Test-only audit file: outside host data, no network or credentials.
    with Path(__file__).with_name('invocations.jsonl').open('a', encoding='utf-8') as log:
        log.write(json.dumps({'batch': request.batch_id, 'file': request.file_key}) + '\\n')
        log.flush()
        os.fsync(log.fileno())
    rows = [line.split('::', 2) for line in request.user.splitlines()]
    return TranslationResponse('\\n'.join(key + '::Translated ' + text
                                         for key, context, text in rows))

def setup(context):
    context.register_provider(generate)
'''

CRASH_AFTER_RESPONSE = '''
import os, sys
from scriptneko import create_app
app = create_app(sys.argv[1], environ={}, testing=True, plugin_root=sys.argv[2])
r = app.extensions['scriptneko']
r.app.config['SCRIPTNEKO_PROFILE'] = sys.argv[4]
r.jobs.clock = lambda: 1000.0
original = r.jobs.validate
calls = 0
def validate(*args):
    global calls
    calls += 1
    if calls == 2:
        os._exit(28)
    return original(*args)
r.jobs.validate = validate
with r.context():
    r.jobs.run_once(sys.argv[3])
raise AssertionError('Expected interruption after durable provider response')
'''


class WorkflowScenarios:
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        root = Path(self.stack.enter_context(tempfile.TemporaryDirectory(prefix='neko workflow ')))
        self.plugins = root / 'plugins'
        plugin = self.plugins / 'offline'
        plugin.mkdir(parents=True)
        (plugin / 'plugin.json').write_text(json.dumps({
            'id': 'offline', 'name': 'Offline acceptance', 'api_version': 2,
            'version': '1.0.0', 'enabled_by_default': True,
            'capabilities': ['translation'], 'settings': {},
        }), encoding='utf-8')
        (plugin / 'plugin.py').write_text(PROVIDER, encoding='utf-8')
        self.ledger = plugin / 'invocations.jsonl'
        app = self.stack.enter_context(fixture.application_fixture(plugin_root=self.plugins))
        self.attach(app)
        self.data_dir = self.runtime.paths.root
        fixture.data().patch_project_metadata('Fixture', {'engine': 'offline'})
        self.project = fixture.project_id()
        self.runtime.config.update({'BATCH_SIZE': 105, 'BATCH_DELAY': 0})

    def attach(self, app):
        app.test_client_class = fixture.BrowserClient
        app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.runtime = app.extensions['scriptneko']
        self.stack.callback(self.runtime.close)
        self.stack.enter_context(self.runtime.context())
        self.client = app.test_client()
        fixture.authenticate(self.client)
        self.now = 2000.0
        self.runtime.jobs.clock = lambda: self.now

    def reopen(self):
        self.runtime.close()
        self.attach(create_app(self.data_dir, environ={}, testing=True, plugin_root=self.plugins))

    def calls(self):
        return [json.loads(line) for line in self.ledger.read_text(encoding='utf-8').splitlines()]

    def post(self, url, body, status=200):
        response = self.client.post(url, json=body)
        self.assertEqual(response.status_code, status, response.json)
        return response.json

    def archive(self, kind):
        with self.client.get(f'/api/v1/projects/{self.project}/exports/{kind}') as response:
            self.assertEqual(response.status_code, 200, response.get_data()[:300])
            with ZipFile(BytesIO(response.data)) as archive:
                return {name: json.loads(archive.read(name)) for name in archive.namelist()}

    def test_import_translate_interrupt_resume_edit_and_export_survive_reopen(self):
        jobs, originals = [], {}
        for number in range(3):
            key = f'chapter-{number}.json'
            source = {'entries': [{'id': f'{number}.{i:03}',
                                   'text': f'Dialogue {number}/{i} — 日本語'} for i in range(210)],
                      'metadata': {'chapter': number, 'unchanged': True}}
            path = self.runtime.paths.projects / 'Fixture' / key
            path.write_text(json.dumps(source, ensure_ascii=False), encoding='utf-8')
            originals[key] = path.read_bytes()
            plan = self.post(fixture.document_import_url('Fixture'), {
                'source_key': key, 'recipe_name': 'fixture'})['plan']
            self.post(fixture.document_import_url('Fixture', plan['id']), {
                'choices': {change['key']: 'import' for change in plan['changes']}})
            result = self.post(f'/api/v1/projects/{self.project}/translation-jobs', {
                'file_key': key, 'action': 'create', 'previous_job_id': None,
                'revision': None, 'operation_id': f'workflow-create-chapter-{number}',
                'confirm_retry': False})
            jobs.append(result['job']['id'])

        # Commit two batches while the outbox worker is unavailable.
        with patch.object(self.runtime.edits, 'deliver'):
            for _ in range(2):
                self.assertEqual(self.runtime.jobs.run_once(jobs[0])['state'], 'queued')
        self.assertEqual(self.runtime.editing.pending_exports(*FixtureData(self.runtime.paths.database).document('Fixture', 'chapter-0.json')), 210)
        self.assertEqual(len(self.calls()), 2)
        self.runtime.close()
        child = subprocess.run([sys.executable, '-c', CRASH_AFTER_RESPONSE,
            str(self.data_dir), str(self.plugins), jobs[1], self.profile],
            capture_output=True, timeout=40)
        self.assertEqual(child.returncode, 28, child.stderr.decode(errors='replace'))
        self.reopen()
        with self.runtime.edit_work() as work:
            states = [row[0] for row in work.connection.execute(
                'SELECT state FROM translation_batches WHERE job_id=? ORDER BY position', (jobs[1],))]
        self.assertEqual(states, ['received', 'pending'])
        self.assertEqual(len(self.calls()), 3)
        for _ in range(30):
            for identity in jobs:
                self.runtime.jobs.run_once(identity)
            self.now += 10
            if all(self.runtime.jobs.get(identity)['state'] == 'completed' for identity in jobs):
                break
        else:
            self.fail(str([self.runtime.jobs.get(identity) for identity in jobs]))
        calls = self.calls()
        self.assertEqual(len(calls), 6)
        self.assertEqual(set(Counter(row['batch'] for row in calls).values()), {1})
        self.assertEqual(Counter(row['file'] for row in calls),
                     {f'chapter-{i}.json': 2 for i in range(3)})
        self.runtime.editing.deliver()
        entries = self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id('Fixture'))
        self.assertEqual(len(entries), 630)
        self.assertTrue(all(e['target_text'] == 'Translated ' + e['source_text'] for e in entries))
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute(
                'SELECT COUNT(*) FROM translator_editor_history').fetchone()[0], 630)
            self.assertEqual(work.connection.execute(
                'SELECT COUNT(*) FROM edit_outbox WHERE delivered_at IS NULL').fetchone()[0], 0)

        for entry, text in ((entries[0], ''), (entries[-1], 'Manual translation — poprawka')):
            response = fixture.patch_entry(self.client, 'Fixture', {
                'id': entry['id'], 'content': text, 'expected_revision': entry['revision'],
                'operation_id': 'workflow-manual-' + str(entry['id'])})
            self.assertEqual(response.status_code, 200, response.json)
        expected = {key: json.loads(raw) for key, raw in originals.items()}
        for value in expected.values():
            for row in value['entries']:
                row['text'] = 'Translated ' + row['text']
        expected[entries[0]['file_key']]['entries'][0]['text'] = ''
        expected[entries[-1]['file_key']]['entries'][-1]['text'] = 'Manual translation — poprawka'
        for kind in ('edited', 'output'):
            self.assertEqual(self.archive(kind), expected)
        self.reopen()
        for identity in jobs:
            self.assertIsNone(self.runtime.jobs.run_once(identity))
        self.runtime.editing.deliver()
        self.assertEqual(self.calls(), calls)
        for kind in ('edited', 'output'):
            self.assertEqual(self.archive(kind), expected)
        for key, raw in originals.items():
            self.assertEqual((self.runtime.paths.projects / 'Fixture' / key).read_bytes(), raw)
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute(
                'SELECT COUNT(*) FROM translator_editor_history').fetchone()[0], 632)


class LocalTests(WorkflowScenarios, unittest.TestCase):
    profile = 'local'


class TeamTests(WorkflowScenarios, unittest.TestCase):
    profile = 'team'
