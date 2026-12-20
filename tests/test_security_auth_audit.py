"""Adversarial auth/HTTP checks against disposable applications, never live data."""

from unittest.mock import patch
import re
import time

from itsdangerous.timed import TimestampSigner

import test_plugin_app as fixture


class AuthSecurityAuditTests(fixture.AppTestCase):
    profile = 'local'

    def setUp(self):
        # These cases exercise authorization and transport, not cookie age.
        # VM wall-clock corrections must not discard a synthetic signed cookie.
        self.enterContext(patch.object(TimestampSigner, 'get_timestamp', return_value=int(time.time())))
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.admin = self.app.test_client()
        fixture.authenticate(self.admin)
        self.assertEqual(self.admin.get('/api/v1/account').status_code, 200)

    def test_browser_responses_disallow_framing_without_changing_asset_execution(self):
        for path in ('/', '/login', '/api/v1/account', '/static/api-client.js', '/missing'):
            with self.subTest(path=path):
                response = self.admin.get(path)
                self.assertEqual(response.headers.get('X-Frame-Options'), 'SAMEORIGIN')
                self.assertIn("frame-ancestors 'self'", response.headers.get('Content-Security-Policy', ''))
                self.assertEqual(response.headers.get('X-Content-Type-Options'), 'nosniff')
                self.assertNotIn('Access-Control-Allow-Origin', response.headers)
                response.close()

    def test_malformed_account_unicode_is_rejected_before_hash_or_database_write(self):
        self.app.config['PROPAGATE_EXCEPTIONS'] = False
        before = self.admin.get('/api/v1/users').json
        with patch.object(self.runtime.accounts, 'hash_password', wraps=self.runtime.accounts.hash_password) as hashing:
            for fields in (
                {'username': 'bad\ud800name', 'password': 'synthetic-password'},
                {'username': 'Malformed password', 'password': 'synthetic-long-\ud800'},
            ):
                with self.subTest(field=next(key for key, value in fields.items() if '\ud800' in value)):
                    response = self.admin.post('/api/v1/users', json=fields)
                    self.assertEqual(response.status_code, 400)
            response = self.admin.put('/api/v1/users/2/password', json={'password': 'synthetic-long-\ud800'})
            self.assertEqual(response.status_code, 400)
            hashing.assert_not_called()
        self.assertEqual(self.admin.get('/api/v1/users').json, before)
        self.assertIsNotNone(fixture.verify_credentials('fixture-member', 'fixture-only-member-password'))

    def test_oversized_account_ids_are_validation_errors_not_storage_errors(self):
        self.app.config['PROPAGATE_EXCEPTIONS'] = False
        for identity in (str(2**63), str(10**100)):
            for method, suffix, body in (('GET', '', None), ('PUT', '/password', {'password': 'synthetic-password'}),
                                         ('PUT', '/activation', {'active': False})):
                with self.subTest(method=method, identity_length=len(identity), suffix=suffix):
                    response = self.admin.open('/api/v1/users/' + identity + suffix, method=method, json=body)
                    self.assertEqual(response.status_code, 400)
        self.assertTrue(fixture.credential_user(2)['is_active'])

    def test_login_limit_is_not_bypassed_by_new_cookie_or_forwarded_identity(self):
        with patch.object(self.runtime.sessions, 'verify_password', return_value=False) as verify:
            for index in range(21):
                client = self.app.test_client()
                transport = {'base_url': 'https://localhost',
                             'environ_overrides': {'REMOTE_ADDR': '203.0.113.15'}}
                client.get('/login', **transport)
                response = client.post('/api/v1/session/login', json={
                    'username': 'fixture-member', 'password': 'synthetic-incorrect', 'challenges': {},
                }, headers={'X-Forwarded-For': '198.51.100.' + str(index + 1),
                            'X-Real-IP': '198.51.100.' + str(index + 1)}, **transport)
                self.assertEqual(response.status_code, 401 if index < 20 else 429)
            self.assertEqual(verify.call_count, 20)

    def test_every_browser_mutation_rejects_missing_csrf_before_adapter_work(self):
        routes_checked = 0
        for rule in self.app.url_map.iter_rules():
            view = self.app.view_functions[rule.endpoint]
            if getattr(view, '_access_policy', None) in {'local-device', 'mcp-protocol'}:
                continue  # Scoped bearer endpoints have a separate authentication boundary.
            path = re.sub(r'<(?:([^:>]+):)?([^>]+)>', lambda match: (
                '1' if match[1] == 'int' else
                fixture.project_id() if match[2] == 'project_id' else
                'Fixture' if match[2] == 'folder' else 'synthetic'
            ), rule.rule)
            for method in rule.methods & {'POST', 'PUT', 'PATCH', 'DELETE'}:
                with self.subTest(endpoint=rule.endpoint, method=method):
                    response = self.admin.open(path, method=method, json={}, headers={'X-CSRF-Token': ''})
                    self.assertEqual(response.status_code, 403)
                    routes_checked += 1
        self.assertGreater(routes_checked, 100)

    def test_tampered_cookie_and_inactive_account_cannot_reuse_a_session(self):
        for cookie in ('forged', self.admin.get_cookie('session').value[:-3] + 'xxx'):
            client = self.app.test_client()
            client.set_cookie('session', cookie)
            self.assertEqual(client.get('/api/v1/account').status_code, 401)
            self.assertEqual(client.get('/api/v1/settings/global').status_code, 401)
        member = self.app.test_client()
        fixture.authenticate(member, admin=False)
        fixture.data().active(2, False)
        self.assertEqual(member.get('/api/v1/account').status_code, 401)

    def test_cors_preflight_and_cross_origin_mutations_do_not_grant_credentials(self):
        preflight = self.admin.open('/api/v1/account/password', method='OPTIONS', headers={
            'Origin': 'https://attacker.invalid', 'Access-Control-Request-Method': 'POST',
            'Access-Control-Request-Headers': 'x-csrf-token',
        })
        self.assertNotIn('Access-Control-Allow-Origin', preflight.headers)
        self.assertNotIn('Access-Control-Allow-Credentials', preflight.headers)
        for origin in ('null', 'http://localhost.attacker.invalid', 'http://localhost:9999', 'https://attacker.invalid'):
            response = self.admin.post('/api/v1/account/password', json={
                'current_password': 'fixture-only-password', 'new_password': 'synthetic-new-password',
            }, headers={'Origin': origin})
            self.assertEqual(response.status_code, 403)
        self.assertIsNotNone(fixture.verify_credentials('fixture-admin', 'fixture-only-password'))
    def test_login_sql_payload_and_redirect_controls_do_not_authenticate(self):
        from scriptneko.adapters.http.sessions import safe_next
        for raw in ('//attacker.invalid', '/\\attacker.invalid', '/\r\nLocation: https://attacker.invalid',
                    '/\t/attacker.invalid', 'https://attacker.invalid', '\\attacker.invalid', 'a' * 2049):
            with self.subTest(raw_length=len(raw)):
                self.assertIsNone(safe_next(raw))
        for username in ("fixture-admin' OR '1'='1", "' UNION SELECT 1--", 'fixture-admin; DROP TABLE translator_users;'):
            client = self.app.test_client()
            client.get('/login')
            response = client.post('/api/v1/session/login', json={
                'username': username, 'password': 'synthetic-incorrect', 'challenges': {},
            })
            self.assertEqual(response.status_code, 401)
            self.assertFalse(client.get('/api/v1/session').json['authenticated'])
        self.assertEqual(self.admin.get('/api/v1/users').json['total'], 2)

    def test_credentials_and_login_form_require_tls_or_direct_loopback(self):
        guest_policy = self.admin.get(fixture.guest_access_url('Fixture')).json
        guest_body = {key: guest_policy[key] for key in ('allow_guest_edit', 'download_allow_user',
                                                       'download_allow_guest', 'revision')}
        actions = (
            (self.app.test_client(), 'GET', '/login', None),
            (self.app.test_client(), 'GET', '/editor/Fixture/access', None),
            (self.app.test_client(), 'POST', '/api/v1/session/login', {
                'username': 'fixture-admin', 'password': 'fixture-only-password', 'challenges': {},
            }),
            (self.app.test_client(), 'POST', fixture.guest_entry_url(), {'password': 'synthetic-guest-password'}),
            (self.admin, 'POST', '/api/v1/account/password', {
                'current_password': 'fixture-only-password', 'new_password': 'synthetic-new-password',
            }),
            (self.admin, 'POST', '/api/v1/users', {'username': 'Transport account', 'password': 'synthetic-password'}),
            (self.admin, 'PUT', '/api/v1/users/2/password', {'password': 'synthetic-new-password'}),
            (self.admin, 'PATCH', fixture.guest_access_url('Fixture'), guest_body | {'password': 'synthetic-password'}),
        )
        for options in (
            {'environ_overrides': {'REMOTE_ADDR': '203.0.113.15'}},
            {'environ_overrides': {'REMOTE_ADDR': '203.0.113.15'}, 'headers': {'X-Forwarded-Proto': 'https'}},
            {'headers': {'Host': 'attacker.invalid'}},
        ):
            for client, method, path, body in actions:
                with self.subTest(path=path, method=method, transport=options):
                    if options.get('headers', {}).get('Host') == 'attacker.invalid' and client is self.admin:
                        # Supply the issued identity deliberately: an ordinary
                        # cookie jar omits localhost cookies for another Host.
                        client.set_cookie('session', client.get_cookie('session').value,
                                          domain='attacker.invalid')
                    response = client.open(path, method=method, json=body, **options)
                    self.assertEqual(response.status_code, 403)
                    self.assertEqual(response.json.get('code'), 'secure_transport_required')
                    self.assertNotIn('name="csrf-token"', response.get_data(as_text=True))
                    self.assertNotIn('synthetic-password', response.get_data(as_text=True))
        self.assertEqual(self.admin.get('/api/v1/users').json['total'], 2)
        self.assertEqual(self.admin.get(fixture.guest_access_url('Fixture')).json, guest_policy)
        self.assertIsNotNone(fixture.verify_credentials('fixture-admin', 'fixture-only-password'))
        self.assertIsNotNone(fixture.verify_credentials('fixture-member', 'fixture-only-member-password'))
        for options in (
            {},
            {'base_url': 'https://localhost', 'environ_overrides': {'REMOTE_ADDR': '203.0.113.15'}},
            {'headers': {'X-Forwarded-Proto': 'https'}, 'environ_overrides': {'REMOTE_ADDR': '127.0.0.1'}},
        ):
            client = self.app.test_client()
            self.assertEqual(client.get('/login', **options).status_code, 200)
            response = client.post('/api/v1/session/login', json={
                'username': 'fixture-member', 'password': 'fixture-only-member-password', 'challenges': {},
            }, **options)
            self.assertEqual(response.status_code, 200, response.json)
            cookie = response.headers['Set-Cookie']
            self.assertIn('HttpOnly', cookie)
            self.assertIn('SameSite=Lax', cookie)
            if options:
                self.assertIn('Secure', cookie)

    def test_existing_account_and_guest_grants_require_tls_including_plugin_secrets(self):
        from scriptneko.services.guest_entry import guest_grant_key
        guest = self.app.test_client()
        fixture.set_guest_policy('Fixture', allow_guest_edit=True, password='synthetic-guest-password')
        self.assertEqual(guest.post(fixture.guest_entry_url(), json={'password': 'synthetic-guest-password'}).status_code, 200)
        with guest.session_transaction() as credentials:
            self.assertIn(guest_grant_key(fixture.project_id()), credentials)
        actions = (
            (self.admin, 'GET', '/api/v1/account', None),
            (self.admin, 'GET', '/api/v1/settings/global', None),
            (self.admin, 'GET', '/api/v1/settings/plugins', None),
            (self.admin, 'POST', '/api/v1/settings/plugins/deepseek', {
                'settings': {'api_key': ['synthetic-never-send-over-http']},
            }),
            (guest, 'GET', fixture.file_catalog_url('Fixture'), None),
        )
        for options in (
            {'environ_overrides': {'REMOTE_ADDR': '203.0.113.15'}},
            {'environ_overrides': {'REMOTE_ADDR': '203.0.113.15'}, 'headers': {'X-Forwarded-Proto': 'https'}},
            {'headers': {'Host': 'attacker.invalid'}},
        ):
            for client, method, path, body in actions:
                with self.subTest(path=path, method=method, transport=options):
                    if options.get('headers', {}).get('Host') == 'attacker.invalid':
                        # Intentionally supply an already issued cookie to this
                        # Host: ordinary cookie jars correctly omit localhost cookies.
                        client.set_cookie('session', client.get_cookie('session').value,
                                          domain='attacker.invalid')
                    result = client.open(path, method=method, json=body, **options)
                    self.assertEqual(result.status_code, 403)
                    self.assertEqual(result.json['code'], 'secure_transport_required')
                    self.assertNotIn('synthetic-never-send-over-http', result.get_data(as_text=True))
                    self.assertNotIn('Set-Cookie', result.headers)
        for client, path in ((self.admin, '/api/v1/account'), (guest, fixture.file_catalog_url('Fixture'))):
            self.assertEqual(client.get(path).status_code, 200)
            self.assertEqual(client.get(path, base_url='https://localhost',
                                        environ_overrides={'REMOTE_ADDR': '203.0.113.15'}).status_code, 200)

    def test_duplicate_json_keys_have_one_interpretation_and_cannot_select_authority(self):
        # Flask's one JSON parser normalizes duplicate members before the service
        # validates/re-serializes the command; no second parser sees a raw body.
        client = self.app.test_client()
        client.get('/login')
        response = client.post('/api/v1/session/login', data=(
            '{"username":"fixture-admin","username":"fixture-member",'
            '"password":"fixture-only-member-password","challenges":{}}'
        ), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(client.get('/api/v1/account').json['role'], 'translator')
        self.assertEqual(client.get('/api/v1/account').json['id'], 2)
        response = client.post('/api/v1/users', data=(
            '{"username":"Injected account","password":"synthetic-password",'
            '"role":"translator","role":"admin"}'
        ), content_type='application/json')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.admin.get('/api/v1/users').json['total'], 2)
        self.assertEqual(client.post('/api/v1/account/password', data=(
            '{"current_password":"fixture-only-member-password",'
            '"new_password":"synthetic-password","user_id":2,"user_id":1}'
        ), content_type='application/json').status_code, 400)
        self.assertIsNotNone(fixture.verify_credentials('fixture-member', 'fixture-only-member-password'))
        self.assertIsNotNone(fixture.verify_credentials('fixture-admin', 'fixture-only-password'))


class TeamAuthSecurityAuditTests(AuthSecurityAuditTests):
    profile = 'team'
