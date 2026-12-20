"""Whole registered surface and diagnostic payloads, without a live installation."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

from flask import Flask
from jsonschema import Draft202012Validator

import test_plugin_app as fixture

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from check_http_surface import audit


def view(**kwargs):
    return 'fixture'


class SurfaceGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.schemas = Path(self.temp.name)
        self.app = Flask(__name__, static_folder=None)

    def schema(self, paths):
        (self.schemas / 'fixture.openapi.json').write_text(json.dumps({'paths': paths}))

    def test_new_unversioned_write_is_not_hidden_by_a_declared_schema(self):
        self.app.add_url_rule('/old/save', view_func=view, methods=['POST'])
        self.schema({'/old/save': {'post': {}}})
        result = audit(self.app, self.schemas)
        self.assertTrue(any('Unreviewed non-v1' in e for e in result['errors']))

    def test_removed_host_route_cannot_return_as_a_documented_exception(self):
        self.app.add_url_rule('/plugins/api/settings', view_func=view)
        self.schema({'/plugins/api/settings': {'get': {}}})
        self.assertTrue(any('Unreviewed non-v1' in e for e in audit(self.app, self.schemas)['errors']))

    def test_missing_and_obsolete_methods_and_duplicate_dispatch_are_reported(self):
        self.app.add_url_rule('/api/v1/example', endpoint='first', view_func=view, methods=['GET', 'POST'])
        self.app.add_url_rule('/api/v1/example', endpoint='shadow', view_func=view)
        self.schema({'/api/v1/example': {'get': {}, 'delete': {}}})
        errors = audit(self.app, self.schemas)['errors']
        self.assertTrue(any('Missing OpenAPI' in e and 'POST' in e for e in errors))
        self.assertTrue(any('has no handler' in e and 'DELETE' in e for e in errors))
        self.assertTrue(any('Duplicate operation' in e for e in errors))

    def test_chat_dispatch_requires_both_documented_variants(self):
        self.app.add_url_rule('/api/v1/projects/<project_id>/chat/<conversation_kind>/<int:target>/messages', view_func=view)
        paths = {f'/api/v1/projects/{{project_id}}/chat/{kind}/{{target}}/messages': {'get': {}}
                 for kind in ('users', 'groups')}
        self.schema(paths)
        self.assertEqual(audit(self.app, self.schemas)['errors'], [])
        paths.pop('/api/v1/projects/{project_id}/chat/groups/{target}/messages')
        self.schema(paths)
        self.assertTrue(any('/groups/' in e for e in audit(self.app, self.schemas)['errors']))


class CurrentSurfaceTests(fixture.AppTestCase):
    def validate(self, document, component, payload):
        schema = json.loads((ROOT / 'schemas' / document).read_text(encoding='utf-8'))
        Draft202012Validator({'$ref': '#/components/schemas/' + component,
                              'components': schema['components']}).validate(payload)

    def test_current_surface_and_newly_documented_responses(self):
        app = fixture.application.app
        result = audit(app)
        self.assertEqual(result['errors'], [])
        client = app.test_client()
        self.validate('diagnostics.openapi.json', 'Health', client.get('/healthz').json)
        self.assertEqual(client.get('/api/v1/translation-providers').status_code, 401)
        self.assertEqual(client.get('/api/v1/operations/support').status_code, 401)
        fixture.authenticate(client, admin=False)
        response = client.get('/api/v1/translation-providers')
        self.assertEqual(response.status_code, 200)
        self.validate('frontend.openapi.json', 'ProviderCatalog', response.json)
        self.assertEqual(client.get('/api/v1/operations/support').status_code, 403)
        fixture.authenticate(client)
        response = client.get('/api/v1/operations/support')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.validate('support-diagnostics.openapi.json', 'Options', response.json)
