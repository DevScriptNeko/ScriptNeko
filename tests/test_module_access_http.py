"""Real session/CSRF transport for module settings on disposable installations."""

import sqlite3
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from jsonschema import Draft202012Validator

import test_plugin_app as fixture
from fixture_data import fixture_project_id


BASE = '/api/v1/settings/module-access'


class ModuleAccessHttpTests(fixture.AppTestCase):
    def setUp(self):
        self.app = fixture.application.app
        self.runtime = fixture.application._get_current_object()
        self.admin = self.app.test_client()
        self.member = self.app.test_client()
        self.guest = self.app.test_client()
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.pid = fixture_project_id(self.runtime, 'Fixture')
        self.url = BASE + '/projects/' + self.pid

    def command(self, **changes):
        current = self.admin.get(self.url).json
        return dict(operation_id=uuid4().hex, revision=current['revision'],
                    modules=current['modules'] | changes)

    def test_admin_get_patch_receipt_conflict_auth_and_csrf(self):
        before = self.admin.get(self.url)
        self.assertEqual(before.status_code, 200, before.json)
        schema = json.loads((Path(__file__).resolve().parents[1] / 'schemas/module-access.openapi.json').read_text())
        Draft202012Validator.check_schema(schema['components']['schemas']['Policy'])
        Draft202012Validator({'$ref': '#/components/schemas/Policy',
                             'components': schema['components']}).validate(before.json)
        self.assertEqual(before.headers['Cache-Control'], 'no-store')
        one, two = self.command(tasks=False), self.command(glossary=False)
        first = self.admin.patch(self.url, json=one)
        self.assertEqual(first.status_code, 200, first.json)
        self.assertFalse(first.json['modules']['tasks'])
        self.assertEqual(self.admin.patch(self.url, json=one).json, first.json)
        conflict = self.admin.patch(self.url, json=two)
        self.assertEqual(conflict.status_code, 409, conflict.json)
        self.assertEqual(conflict.json['current'], first.json)
        for client, code in ((self.member, 403), (self.guest, 401)):
            self.assertEqual(client.get(self.url).status_code, code)
            self.assertEqual(client.patch(self.url, json=one).status_code, code)
        self.assertEqual(self.admin.patch(self.url, json=one,
                                        headers={'X-CSRF-Token': 'wrong'}).status_code, 403)
        account = self.admin.get(BASE + '/accounts/2')
        self.assertEqual(account.status_code, 200, account.json)
        body = dict(operation_id=uuid4().hex, revision=account.json['revision'],
                    modules=account.json['modules'] | dict(chat=False))
        changed = self.admin.patch(BASE + '/accounts/2', json=body)
        self.assertEqual(changed.status_code, 200, changed.json)
        self.assertFalse(changed.json['modules']['chat'])

    def test_scope_body_limit_storage_errors_and_retired_subject(self):
        self.assertEqual(self.admin.get(self.url + '?extra=1').status_code, 400)
        self.assertEqual(self.admin.get(BASE + '/accounts/999999').status_code, 404)
        self.assertEqual(self.admin.get(BASE + '/projects/' + 'f' * 32).status_code, 404)
        self.assertEqual(self.admin.patch(self.url, data='x' * (17 * 1024),
                                        content_type='application/json').status_code, 413)
        # Authentication precedes JSON decoding, even for oversized bodies.
        denied = self.member.patch(self.url, data='x' * (17 * 1024),
                                   content_type='application/json')
        self.assertEqual(denied.status_code, 403, denied.json)
        with patch.object(self.runtime.module_access, 'read',
                          side_effect=sqlite3.OperationalError('private database path')):
            failure = self.admin.get(self.url)
        self.assertEqual(failure.status_code, 503, failure.json)
        self.assertNotIn('private', failure.get_data(as_text=True))
        command = self.command(tasks=False)
        fixture.data().patch_project_metadata('Fixture', {'status': 'draft'})
        self.assertEqual(self.admin.patch(self.url, json=command).status_code, 200)

