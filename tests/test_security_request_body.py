"""Request bodies are decoded only after their applicable security boundary."""

import json
import time
from unittest.mock import patch

from itsdangerous.timed import TimestampSigner

import test_plugin_app as fixture


class Scenarios:
    def setUp(self):
        # Parser ordering tests require a stable signed test identity; cookie
        # expiry remains covered by the independent session lifecycle suite.
        self.enterContext(patch.object(TimestampSigner, 'get_timestamp', return_value=int(time.time())))
        self.app = fixture.application.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin, self.member, self.anonymous = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.assertEqual(self.admin.get('/api/v1/account').status_code, 200)
        self.assertEqual(self.member.get('/api/v1/account').status_code, 200)
        self.anonymous.get('/login')
        self.payload = json.dumps({'padding': 'a' * (1024 * 1024)})

    def post_without_decode(self, client, path, expected, *, headers=None, method='POST'):
        original = self.app.json.loads
        lengths = []

        def loads(value, *args, **kwargs):
            lengths.append(len(value))
            return original(value, *args, **kwargs)

        with patch.object(self.app.json, 'loads', side_effect=loads):
            response = client.open(path, method=method, data=self.payload,
                                   content_type='application/json', headers=headers or {})
        self.assertEqual(response.status_code, expected, response.get_data(as_text=True)[:200])
        # Cookie JSON can still be decoded. Only the untrusted request body is
        # forbidden before the rejected authority/CSRF boundary.
        self.assertNotIn(len(self.payload), lengths)

    def test_bad_origin_and_csrf_do_not_decode_json_for_any_identity(self):
        for client in (self.admin, self.member, self.anonymous):
            for headers in ({'X-CSRF-Token': ''}, {'X-CSRF-Token': 'wrong'},
                            {'Origin': 'https://attacker.invalid'}, {'Sec-Fetch-Site': 'cross-site'}):
                with self.subTest(identity=client is self.anonymous, headers=headers):
                    self.post_without_decode(client, '/api/v1/projects', 403, headers=headers)

    def test_anonymous_valid_nonce_does_not_decode_private_api_json(self):
        for path in ('/api/v1/projects', '/api/v1/recipes/preview', '/api/v1/recipes'):
            self.post_without_decode(self.anonymous, path, 401)

    def test_private_project_command_does_not_decode_without_current_access(self):
        path = '/api/v1/projects/' + fixture.project_id() + '/documents/' + '0' * 32 + '/entries/1'
        self.post_without_decode(self.anonymous, path, 401, method='PATCH')
        self.post_without_decode(self.member, path, 403, method='PATCH')
        missing = path.replace(fixture.project_id(), '0' * 32)
        self.post_without_decode(self.anonymous, missing, 404, method='PATCH')

    def test_explicit_open_guest_project_still_validates_command_shape(self):
        fixture.set_guest_policy('Fixture', allow_guest_edit=True)
        path = '/api/v1/projects/' + fixture.project_id() + '/documents/' + '0' * 32 + '/entries/1'
        self.assertEqual(self.anonymous.patch(path, data='[]', content_type='application/json').status_code, 400)
        fixture.set_guest_policy('Fixture', allow_guest_edit=False)
        self.post_without_decode(self.anonymous, path, 401, method='PATCH')

    def test_deep_json_with_valid_csrf_is_a_validation_error_for_account_and_open_guest(self):
        fixture.set_guest_policy('Fixture', allow_guest_edit=True)
        path = '/api/v1/projects/' + fixture.project_id() + '/documents/' + '0' * 32 + '/entries/1'
        for depth in (1200, 2500):
            body = '{"padding":' + '[' * depth + '0' + ']' * depth + '}'
            for client, url, method in ((self.admin, '/api/v1/projects', 'POST'),
                                        (self.anonymous, path, 'PATCH')):
                self.assertEqual(client.open(url, method=method, data=body,
                                              content_type='application/json').status_code, 400)

    def test_accepted_json_is_decoded_once_even_when_resource_reads_cached_command(self):
        body = '{"unexpected":"synthetic-padding-unique"}'
        original = self.app.json.loads
        lengths = []

        def loads(value, *args, **kwargs):
            lengths.append(len(value))
            return original(value, *args, **kwargs)

        path = '/api/v1/projects/' + fixture.project_id() + '/documents/' + '0' * 32 + '/entries/1'
        with patch.object(self.app.json, 'loads', side_effect=loads):
            response = self.admin.patch(path, data=body, content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(lengths.count(len(body)), 1)

    def test_nonadmin_cannot_decode_large_admin_recipe_samples(self):
        for path in ('/api/v1/recipes/preview', '/api/v1/recipes/samples/inspect',
                     '/api/v1/recipes/samples/decode', '/api/v1/recipes'):
            self.post_without_decode(self.member, path, 403)

    def test_missing_device_capability_is_rejected_before_json_parse(self):
        path = '/api/v1/local-device/projects/' + fixture.project_id() + '/documents/' + '0' * 32 + '/entries/1'
        self.post_without_decode(self.anonymous, path, 403 if self.profile == 'team' else 401,
                                 headers={'X-ScriptNeko-Device-API': '2'}, method='PATCH')

    def test_authorized_json_still_has_object_shape_validation(self):
        for value in ('[]', 'null', '1', '"text"'):
            response = self.admin.post('/api/v1/projects', data=value, content_type='application/json')
            self.assertEqual(response.status_code, 400)
        callbacks = [function.__module__ + '.' + function.__name__
                     for function in self.app.before_request_funcs[None]]
        self.assertLess(callbacks.index('access_policy.guard'), callbacks.index('http_security.validate_body'))


class LocalRequestBodySecurityTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamRequestBodySecurityTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
