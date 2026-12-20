from scriptneko.services.guest_entry import guest_grant_key
from fixture_data import insert_entry
from fixture_data import FixtureData
from unittest.mock import patch
import os
import unittest
import test_plugin_app as fixture
import editor_bp
from http_security import session_stamp


class HttpSecurityTests(fixture.AppTestCase):
    def setUp(self):
        self.client = fixture.application.app.test_client()
        fixture.authenticate(self.client)

    def command(self, values=None):
        import uuid
        return dict(operation_id=uuid.uuid4().hex,
                    revision=self.client.get('/api/v1/settings/global').json['revision'],
                    values=values if values is not None else {'BATCH_SIZE': 50})

    def test_central_no_store_preserves_private_scope_and_strips_public_cache(self):
        app = fixture.application.app
        for path, supplied, expected in (
            ('/api/v1/fixture', 'private,public,max-age=3600', 'private,no-store'),
            ('/api/v1/fixture', 'public,max-age=3600', 'no-store'),
            ('/api/v1/fixture', None, 'no-store'),
            ('/appearance/assets/neko/theme.css', 'public,max-age=3600', 'public,max-age=3600'),
        ):
            with self.subTest(path=path, supplied=supplied), app.test_request_context(path):
                response = app.make_response('generated fixture')
                if supplied is not None:
                    response.headers['Cache-Control'] = supplied
                response = app.process_response(response)
                self.assertEqual(response.headers['Cache-Control'], expected)

    def test_current_user_requires_verified_session_and_reuses_request_identity(self):
        from auth import current_user
        from flask import g, session
        runtime = fixture.application._get_current_object()
        with runtime.app.test_request_context():
            session.update(user_id=1, user_role='admin')
            self.assertIsNone(current_user())
            session.update(fixture.seed_session(fixture.credential_user(1)))
            user = current_user()
            self.assertEqual(user['id'], 1)
            g.auth_user = user
            with patch.object(runtime.sessions, 'current', side_effect=AssertionError('Repeated identity read')):
                self.assertIs(current_user(), user)
            session.clear()
            self.assertIsNone(current_user())

    def test_read_responses_do_not_reissue_previous_identity_cookie(self):
        for permanent in (False, True):
            with self.client.session_transaction() as stored:
                stored.permanent = permanent
            response = self.client.get('/api/v1/account')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers.getlist('Set-Cookie'), [])
            user = fixture.credential_user(1)
            with patch('scriptneko.adapters.persistence.self_account.CredentialsRepository.get', return_value={**user, 'role': 'translator'}):
                denied = self.client.get('/api/v1/settings/global')
                self.assertEqual(denied.status_code, 403)
                self.assertEqual(denied.headers.getlist('Set-Cookie'), [])

    def test_csrf_origin_and_authorized_browser_request(self):
        self.assertEqual(self.client.patch('/api/v1/settings/global', json=self.command(), headers={'X-CSRF-Token': ''}).status_code, 403)
        self.assertEqual(self.client.patch('/api/v1/settings/global', json=self.command(), headers={'Origin': 'https://outside.invalid'}).status_code, 403)
        self.assertEqual(self.client.patch('/api/v1/settings/global', json=self.command(), headers={'Sec-Fetch-Site': 'cross-site'}).status_code, 403)
        self.assertEqual(self.client.patch('/api/v1/settings/global', json=self.command()).status_code, 200)
        self.assertEqual(self.client.get('/logout').status_code, 404)

    def test_real_login_form_csrf_and_local_redirect(self):
        from flask.testing import FlaskClient
        client = FlaskClient(fixture.application.app)
        response = client.get('/login')
        self.assertIn('name="csrf-token"', response.get_data(as_text=True))
        with client.session_transaction() as session:
            token = session['csrf_token']
        form = {'username': 'fixture-admin', 'password': 'fixture-only-password', 'next': '/\\outside.invalid', 'challenges':{}}
        self.assertEqual(client.post('/api/v1/session/login', json=form).status_code, 403)
        response = client.post('/api/v1/session/login', json=form, headers={'X-CSRF-Token':token})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['redirect'], '/')
        self.assertEqual(client.get('/api/v1/account').json['username'], 'fixture-admin')

    def test_browser_storage_scope_is_rendered_from_this_installation(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('name="scriptneko-installation-id" content="' + fixture.application.server_id + '"', html)
        self.assertIn('name="scriptneko-user-id" content="1"', html)

    def test_guest_storage_identity_is_stable_per_session_and_distinct_between_visitors(self):
        import re
        from hashlib import sha256
        from flask.testing import FlaskClient
        fixture.set_guest_policy('Fixture', allow_guest_edit=True)
        first, second = FlaskClient(fixture.application.app), FlaskClient(fixture.application.app)

        def guest_id(client):
            html = client.get('/editor/Fixture/').get_data(as_text=True)
            return re.search(r'name="scriptneko-guest-id" content="([a-f0-9]{64})"', html).group(1)

        identity = guest_id(first)
        self.assertEqual(guest_id(first), identity)
        self.assertNotEqual(guest_id(second), identity)
        with first.session_transaction() as session:
            self.assertEqual(identity, sha256(session['csrf_token'].encode()).hexdigest())

    def test_config_allowlist_hides_unknown_and_legacy_secrets(self):
        fixture.application.config.update({
            'MYSQL_PASSWORD': 'fixture-private', 'UNKNOWN_FUTURE_SECRET': 'fixture-private'})
        values = self.client.get('/api/v1/settings/global').json['values']
        self.assertNotIn('MYSQL_PASSWORD', values)
        self.assertNotIn('UNKNOWN_FUTURE_SECRET', values)
        self.assertNotIn('fixture-private', str(values))
        for data in ({'SECRET_KEY': 'replace'}, {'ADMIN_PASSWORD': 'replace'}, {'max_parallel': -1}, {'BATCH_SIZE': float('nan')}):
            self.assertEqual(self.client.patch('/api/v1/settings/global', json=self.command(data)).status_code, 400)

    def test_trusted_loopback_proxy_preserves_https_post_but_not_device_access(self):
        headers = {'Origin': 'https://localhost', 'X-Forwarded-Proto': 'https', 'CF-Connecting-IP': '203.0.113.1'}
        self.assertEqual(self.client.patch('/api/v1/settings/global', json=self.command(), headers=headers).status_code, 200)
        self.assertEqual(self.client.patch('/api/v1/settings/global', json=self.command(), headers=headers, environ_overrides={'REMOTE_ADDR': '192.0.2.4'}).status_code, 403)
        self.assertEqual(self.client.post(fixture.device_connection_url(), json={'scope': 'hook'}, headers=headers).status_code, 403)

    def test_startup_never_resets_existing_admin(self):
        before = fixture.credential_user(1)
        fixture.application.initialize_database()
        self.assertEqual(fixture.credential_user(1), before)

    def test_shutdown_rejects_requests_at_factory_boundary(self):
        runtime = fixture.application._get_current_object()
        before = runtime.active_requests
        runtime.closing.set()
        try:
            response = self.client.get('/login')
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json['error'], 'Server is stopping')
            self.assertEqual(runtime.active_requests, before)
        finally:
            runtime.closing.clear()

    def test_role_and_active_state_are_not_trusted_from_cookie(self):
        user = fixture.credential_user(1)
        with patch('scriptneko.adapters.persistence.self_account.CredentialsRepository.get', return_value={**user, 'role': 'translator'}):
            self.assertEqual(self.client.get('/api/v1/settings/global').status_code, 403)
        with patch('scriptneko.adapters.persistence.sessions.SessionsRepository.user', return_value={**user, 'is_active': 0}):
            self.assertEqual(self.client.get('/api/v1/account').status_code, 401)

    def test_password_change_revokes_cookie(self):
        user = fixture.credential_user(1)
        with patch('scriptneko.adapters.persistence.sessions.SessionsRepository.user', return_value={**user, 'password_hash': 'different-hash'}):
            self.assertEqual(self.client.get('/api/v1/account').status_code, 401)

    def test_admin_path_validation_precedes_read(self):
        for path in ['../probe', 'C:/probe', '/probe']:
            with self.subTest(path=path):
                response = self.client.get('/api/v1/projects/' + fixture.project_id() + '/recipe-sources/content', query_string={'source_key':path})
                self.assertEqual(response.status_code, 400)

    def test_unrelated_query_cannot_select_a_project_for_public_assets(self):
        response = self.client.get('/static/api-client.js', query_string={'folder': '../other'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('Browser HTTP boundary', response.get_data(as_text=True))
        response.close()

    def token(self, scope='hook'):
        response = self.client.post(fixture.device_connection_url(), json={'scope': scope})
        self.assertEqual(response.status_code, 200)
        return response.json['token']

    def test_local_token_scope_project_proxy_and_revocation(self):
        token = self.token()
        anonymous = fixture.application.app.test_client()
        url = '/api/v1/local-device/projects/' + fixture.project_id() + '/hook/handshake'
        auth = {'Authorization':'Bearer ' + token, 'X-ScriptNeko-Device-API':'2'}
        self.assertEqual(anonymous.get(url, headers={'X-ScriptNeko-Device-API':'2'}).status_code, 401)
        self.assertEqual(anonymous.get(url, headers=auth).status_code, 200)
        self.assertEqual(anonymous.get(url.replace(fixture.project_id(), '0'*32), headers=auth).status_code, 401)
        self.assertEqual(anonymous.get(fixture.native_read_url('Fixture'), headers=auth).status_code, 401)
        for headers in ({'CF-Connecting-IP': '203.0.113.1'}, {'X-Forwarded-For': '203.0.113.1'}, {'Host': 'attacker.invalid'}):
            self.assertEqual(anonymous.get(url, headers=headers|auth).status_code, 403)
        self.assertEqual(self.client.delete(fixture.device_connection_url()).status_code, 200)
        self.assertEqual(anonymous.get(url, headers=auth).status_code, 401)

    @unittest.skipUnless(os.name == 'nt', 'Native launch requires Windows')
    def test_native_launch_delivers_token_only_through_child_environment(self):
        with patch('scriptneko.adapters.native_launcher.subprocess.Popen') as spawn:
            response = self.client.post(fixture.device_connection_url(resource='native-launch'), json={'language':'en'})
            self.assertEqual(response.status_code, 200)
            token = spawn.call_args.kwargs['env']['SCRIPTNEKO_DEVICE_TOKEN']
            args = spawn.call_args.args[0]
            self.assertEqual(args[args.index('--base') + 1], 'http://127.0.0.1:20134')
            self.assertNotIn(token, ' '.join(spawn.call_args.args[0]))
            self.assertNotIn(token, response.get_data(as_text=True))

    @unittest.skipIf(os.name == 'nt', 'Unsupported-platform rejection requires a non-Windows host')
    def test_native_launch_rejects_unsupported_platform_before_spawn(self):
        with patch('scriptneko.adapters.native_launcher.subprocess.Popen') as spawn:
            response = self.client.post(fixture.device_connection_url(resource='native-launch'), json={'language':'en'})
            self.assertEqual(response.status_code, 503)
            spawn.assert_not_called()

    def test_native_save_records_authenticated_author_and_rejects_missing_token(self):
        token = self.token('native')
        client = fixture.application.app.test_client()
        with fixture.data().connection() as conn:
            insert_entry(conn, 'Fixture', 'a.json', id=4, unit_id='1', source_text='Hello')
        self.assertEqual(fixture.patch_native(client,'Fixture',{'id':4,'content':'new'}).status_code,401)
        response = fixture.patch_native(client,'Fixture', {'id':4,'content':'new','expected_revision':0,'operation_id':'native-author-operation'}, headers={'Authorization':'Bearer ' + token})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(fixture.stored_entry(4)['last_edited_by'], 1)

    def test_socket_membership_is_rechecked_after_revocation(self):
        fixture.authenticate(self.client, admin=False)
        socket = fixture.application.socketio.test_client(fixture.application.app, flask_test_client=self.client)
        try:
            with patch('scriptneko.adapters.persistence.projects.ProjectsRepository.has_access', return_value=True):
                fixture.application.presence.emit('probe', {'value': 'synthetic'}, project_id=fixture.project_id('Fixture'))
                self.assertTrue(any(m['name'] == 'probe' for m in socket.get_received()))
            with patch('scriptneko.adapters.persistence.projects.ProjectsRepository.has_access', return_value=False):
                fixture.application.presence.emit('probe', {'value': 'synthetic'}, project_id=fixture.project_id('Fixture'))
                self.assertFalse(any(m['name'] == 'probe' for m in socket.get_received()))
                fixture.application.presence.emit_to_user(2, 'private_chat', {'body': 'synthetic'}, project_id=fixture.project_id('Fixture'))
                self.assertFalse(any(m['name'] == 'private_chat' for m in socket.get_received()))
        finally:
            socket.disconnect()

    def test_editor_events_require_subscription_and_current_access(self):
        fixture.authenticate(self.client, admin=False)
        socket = fixture.application.socketio.test_client(fixture.application.app, flask_test_client=self.client)
        try:
            with patch('scriptneko.adapters.persistence.projects.ProjectsRepository.has_access', return_value=True):
                fixture.application.presence.broadcast(fixture.project_id('Fixture'), 'probe', {'value': 'synthetic'})
                self.assertFalse(any(m['name'] == 'probe' for m in socket.get_received()))
                socket.emit('presence.v1.join', {'project_id': fixture.project_id()})
                fixture.application.presence.broadcast(fixture.project_id('Fixture'), 'probe', {'value': 'synthetic'})
                self.assertTrue(any(m['name'] == 'probe' for m in socket.get_received()))
            with patch('scriptneko.adapters.persistence.projects.ProjectsRepository.has_access', return_value=False):
                fixture.application.presence.broadcast(fixture.project_id('Fixture'), 'probe', {'value': 'synthetic'})
                self.assertFalse(any(m['name'] == 'probe' for m in socket.get_received()))
        finally:
            socket.disconnect()

    def test_guest_password_change_invalidates_old_unlock(self):
        guest = fixture.application.app.test_client()
        FixtureData(fixture.application.paths.database).patch_project_metadata('Fixture',{'allow_guest_edit':True,'guest_password_hash':'new-hash'})
        with guest.session_transaction() as session:
            session[guest_grant_key(fixture.project_id('Fixture'))] = 'old-hash'
        with patch.object(editor_bp, '_guest_edit_allowed', return_value=True):
            self.assertEqual(guest.get(fixture.project_info_url('Fixture')).status_code, 401)
            response = guest.get('/editor/Fixture/')
            self.assertEqual(response.status_code, 302)
            self.assertIn('/editor/Fixture/access', response.location)

    def test_disabling_public_stats_is_effective_without_restart(self):
        fixture.set_project_features('Fixture', stats_public=True)
        guest = fixture.application.app.test_client()
        self.assertEqual(guest.get(fixture.statistics_url('Fixture')).status_code, 200)
        fixture.set_project_features('Fixture', stats_public=False)
        self.assertEqual(guest.get(fixture.statistics_url('Fixture')).status_code, 401)

    def test_guest_access_does_not_authorize_launching_native(self):
        fixture.authenticate(self.client, admin=False)
        fixture.set_guest_policy('Fixture', allow_guest_edit=True)
        self.assertFalse(fixture.project_member(2, 'Fixture'))
        self.assertEqual(self.client.get('/editor/Fixture/').status_code, 200)
        with patch('scriptneko.adapters.native_launcher.subprocess.Popen') as spawn:
            self.assertEqual(self.client.post(fixture.device_connection_url(resource='native-launch'), json={'language':'en'}).status_code, 403)
            spawn.assert_not_called()

    def test_revoked_member_cannot_delete_old_comment(self):
        fixture.authenticate(self.client, admin=False)
        runtime = fixture.application._get_current_object()
        from scriptneko.services.edits import Actor
        runtime.editing.import_units(Actor(1), *FixtureData(runtime.paths.database).document('Fixture', 'a.json'), [{'unit_id':'one','source_text':'Hello'}])
        entry = runtime.editing.entries(FixtureData(runtime.paths.database).project_id('Fixture'))[0]
        with fixture.data().connection() as conn:
            identity = conn.execute("INSERT INTO translator_comments(kind,document_id,unit_id,user_id,comment_text) VALUES ('review',?,'one',2,'Historical')", (entry['document_id'],)).lastrowid
            conn.commit()
        url = f"/api/v1/projects/{entry['project_id']}/documents/{entry['document_id']}/entries/{entry['id']}/review/comments/{identity}"
        self.assertEqual(self.client.delete(url).status_code, 403)
        with fixture.data().connection() as conn:
            self.assertIsNotNone(conn.execute('SELECT id FROM translator_comments WHERE id=?',(identity,)).fetchone())

    def test_guest_unlock_has_valid_csrf_and_remains_project_scoped(self):
        guest = fixture.application.app.test_client()
        runtime=fixture.application._get_current_object()
        runtime.projects.create(1,{'folder':'Other','name':'Other'})
        for folder in ('Fixture','Other'):
            FixtureData(runtime.paths.database).patch_project_metadata(folder,{'allow_guest_edit':True,'guest_password_hash':'hash'})
        with patch.object(runtime.guest_entry, 'verify_challenges', return_value=True), patch.object(runtime.guest_entry, 'check_password', return_value=True):
            self.assertTrue(guest.post(fixture.guest_entry_url(), json={'password': 'fixture'}).json['success'])
            self.assertEqual(guest.get(fixture.project_info_url('Fixture')).status_code, 200)
            self.assertEqual(guest.get(fixture.project_info_url('Other')).status_code, 401)


class ExplicitSessionBoundaryTests(unittest.TestCase):
    def test_own_session_service_and_fail_closed_without_runtime_fallback(self):
        from flask import Flask, g
        from unittest.mock import Mock
        import http_security
        clients = []
        services = []
        for name in ('first', 'second'):
            app = Flask(name)
            app.secret_key = name + '-test-only'
            sessions = Mock()
            sessions.current.return_value = {'id': 1, 'username': name, 'role': 'translator'}
            http_security.install(app, sessions=sessions)
            app.add_url_rule('/identity', view_func=lambda: {'name': g.auth_user['username']})
            client = app.test_client()
            with client.session_transaction() as cookie:
                cookie.update(user_id=1, user_role='admin', csrf_token='fixture-token')
            clients.append(client)
            services.append(sessions)
        with clients[1].application.app_context():
            self.assertEqual(clients[0].get('/identity').json, {'name': 'first'})
            self.assertEqual(clients[1].get('/identity').json, {'name': 'second'})
        services[0].current.side_effect = OSError('synthetic storage failure')
        response = clients[0].get('/identity')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json['error'], 'Session unavailable')
        self.assertEqual(response.headers.getlist('Set-Cookie'), [])
        self.assertEqual(clients[1].get('/identity').status_code, 200)
        services[0].current.side_effect = None
        services[0].current.return_value = None
        response = clients[0].get('/identity')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers.getlist('Set-Cookie'), [])
