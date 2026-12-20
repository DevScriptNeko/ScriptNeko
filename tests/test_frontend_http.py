"""Browser contracts against a fresh application and synthetic entries."""
from fixture_data import insert_entry
import json
from pathlib import Path
import re
from uuid import uuid4

from jsonschema import Draft202012Validator
import test_plugin_app as fixture


class FrontendHttpTests(fixture.AppTestCase):
    def setUp(self):
        self.client = fixture.application.app.test_client()
        fixture.authenticate(self.client)
        self.schema = json.loads((Path(__file__).resolve().parents[1] / 'schemas/frontend.openapi.json').read_text(encoding='utf-8'))
        with fixture.data().connection() as conn:
            insert_entry(conn, 'Fixture', 'a.json', id=1, unit_id='54.660', source_text='Hello', target_text='Cześć')

    def validate(self, name, value):
        Draft202012Validator({'$ref': '#/components/schemas/' + name, 'components': self.schema['components']}).validate(value)

    def test_save_conflict_retry_and_tm_v1(self):
        entries = self.client.get(fixture.dialogue_query_url('Fixture', 'entries', 'a.json')).json
        self.assertEqual(entries['total'], 1)
        self.assertEqual(entries['dialogues'][0]['unit_id'], '54.660')
        body = {'id': 1, 'content': 'Nowy tekst', 'expected_revision': 0, 'operation_id': uuid4().hex}
        self.validate('EditRequest', {'changes':{'target_text':body['content']},'expected_revision':body['expected_revision'],'operation_id':body['operation_id']})
        saved = fixture.patch_entry(self.client, 'Fixture', body, headers={'X-Request-ID': 'browser-request-one'})
        self.validate('EditReceipt', saved.json)
        self.assertEqual(saved.headers['X-Request-ID'], 'browser-request-one')
        retry = fixture.patch_entry(self.client, 'Fixture', body, headers={'X-Request-ID': 'browser-request-two'})
        self.assertEqual(retry.json, saved.json)
        self.assertEqual(retry.headers['X-Request-ID'], 'browser-request-two')
        conflict = fixture.patch_entry(self.client, 'Fixture', {**body, 'operation_id': uuid4().hex, 'content': 'Stale'})
        self.assertEqual(conflict.status_code, 409)
        self.validate('Failure', conflict.json)
        self.assertEqual(conflict.json['current']['revision'], 1)
        project_id = saved.json['entries'][0]['project_id']
        modern = self.client.post(f'/api/v1/projects/{project_id}/translation-memory/suggestions', json={'source': 'Hello'})
        self.validate('TMResponse', modern.json)
        self.assertEqual(modern.json['suggestions'][0]['target_text'], 'Nowy tekst')

    def test_settings_and_declared_routes(self):
        self.validate('PluginSettings', self.client.get('/api/v1/settings/plugins').json)
        self.validate('Appearance', self.client.get('/api/v1/settings/appearance').json)
        actual = {}
        for rule in fixture.application.app.url_map.iter_rules():
            path = re.sub(r'<(?:[^:<>]+:)?([^<>]+)>', r'{\1}', rule.rule)
            actual.setdefault(path, set()).update(method.lower() for method in rule.methods)
        for path, operations in self.schema['paths'].items():
            self.assertTrue(set(operations) <= actual.get(path, set()), path)

    def test_plugin_command_and_receipt_contracts(self):
        settings = self.client.get('/api/v1/settings/plugins').json
        for resource, schema, revision, values in (
            ('/api/v1/settings/plugins/deepseek', 'PluginSettingsCommand',
             next(p['revision'] for p in settings['plugins'] if p['id'] == 'deepseek'),
             {'settings': {'model': 'schema-fixture'}}),
            ('/api/v1/settings/translation-provider', 'DefaultProviderCommand', settings['default_revision'], {'provider': 'deepseek'}),
        ):
            command = dict(revision=revision, operation_id=uuid4().hex, values=values)
            self.validate(schema, command)
            for _ in range(2):
                response = self.client.post(resource, json=command)
                self.assertEqual(response.status_code, 200)
                self.validate('PluginSettingsReceipt', response.json)

    def test_appearance_command_and_receipt_contract(self):
        data = self.client.get('/api/v1/settings/appearance').json
        command = dict(revision=data['revision'], operation_id=uuid4().hex, values={'template': 'neko'})
        self.validate('AppearanceCommand', command)
        for _ in range(2):
            response = self.client.post('/api/v1/settings/appearance', json=command)
            self.assertEqual(response.status_code, 200)
            self.validate('AppearanceReceipt', response.json)

    def test_request_identity_is_bounded_and_returned_on_rejections(self):
        for supplied in ('valid_request-123', 'bad spaces', 'x' * 1000, ''):
            response = fixture.patch_entry(self.client, 'Fixture', {}, headers={'X-Request-ID': supplied, 'X-CSRF-Token': ''})
            self.assertEqual(response.status_code, 403)
            returned = response.headers['X-Request-ID']
            self.assertRegex(returned, r'^[A-Za-z0-9_-]{8,64}$')
            if supplied == 'valid_request-123':
                self.assertEqual(returned, supplied)

    def test_editor_bootstrap_escapes_data_and_has_external_controllers(self):
        response = self.client.get('/editor/Fixture/')
        html = response.get_data(as_text=True)
        bootstrap = re.search(r'id="scriptneko-editor-bootstrap">(.*?)</script>', html, re.S)
        self.assertEqual(json.loads(bootstrap[1])['FOLDER'], 'Fixture')
        self.assertIn('/static/dialogue-editor.js', html)
        self.assertIn('/static/api-client.js', html)
        self.assertNotIn('async function doSave', html)
