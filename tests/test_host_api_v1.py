"""v1 host boundary, old-route removal and plugin invocation authorization."""
import json
from unittest.mock import Mock
import test_plugin_app as fixture
from scriptneko.sdk import ActionContext, SDK_VERSION

GLOBAL = '/api/v1/plugins/cloudflare_quick_tunnel/actions/'


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.runtime.config.update({'PLUGINS': {'example_quality': {'enabled': True}}})
        self.project = fixture.project_id()
        self.url = f'/api/v1/projects/{self.project}/plugins/example_quality/actions/inspect'

    def test_old_host_endpoints_are_unregistered_and_not_aliases(self):
        before = self.runtime.config.get_all()
        for method, path in [('get','/plugins/api/settings'),('post','/plugins/api/settings/deepseek'),
                             ('post','/plugins/api/default'),('get','/plugins/api/catalog'),
                             ('post','/plugins/api/actions/cloudflare_quick_tunnel/start'),
                             ('get','/appearance/api/settings'),('post','/appearance/api/settings')]:
            for client in (self.client, self.app.test_client()):
                response = getattr(client, method)(path, json={} if method=='post' else None)
                self.assertEqual(response.status_code, 404)
            from werkzeug.exceptions import NotFound
            with self.assertRaises(NotFound):
                self.app.url_map.bind('localhost').match(path, method=method.upper())
        self.assertEqual(before, self.runtime.config.get_all())

    def test_project_identity_is_url_only_and_sdk_has_no_folder_alias(self):
        callback = self.runtime.plugins.load('example_quality').actions['inspect'] = Mock(return_value={'ok': True})
        response = self.client.post(self.url, json={'payload': {'project': 'Untrusted', 'project_id': '0'*32}})
        self.assertEqual(response.status_code, 200)
        context = callback.call_args.args[0]
        self.assertEqual((context.project_id, context.user_id), (self.project, 1))
        self.assertFalse(hasattr(context, 'project'))
        self.assertRegex(SDK_VERSION, r'^2\.[0-9]+\.[0-9]+$')
        with self.assertRaises(TypeError):
            ActionContext(project='Fixture', user_id=1, is_admin=True)
        for body in ({'project': 'Fixture', 'payload': {}}, {'project_id': self.project, 'payload': {}}, {}, {'payload': []}):
            self.assertEqual(self.client.post(self.url, json=body).status_code, 400)
        self.assertEqual(self.client.post(self.url.replace(self.project, 'Fixture'), json={'payload': {}}).status_code, 400)
        callback.assert_called_once()

    def test_global_and_project_scope_cannot_be_interchanged(self):
        global_callback = self.runtime.plugins.load('cloudflare_quick_tunnel').actions['status'] = Mock(return_value={})
        project_callback = self.runtime.plugins.load('example_quality').actions['inspect'] = Mock(return_value={})
        self.assertEqual(self.client.post('/api/v1/plugins/example_quality/actions/inspect', json={'payload': {}}).status_code, 400)
        self.assertEqual(self.client.post(f'/api/v1/projects/{self.project}/plugins/cloudflare_quick_tunnel/actions/status', json={'payload': {}}).status_code, 400)
        project_callback.assert_not_called(); global_callback.assert_not_called()
        self.assertEqual(self.client.post(GLOBAL+'status', json={'payload': {}}).status_code, 200)
        context = global_callback.call_args.args[0]
        self.assertIsNone(context.project_id)
        self.assertEqual(self.client.post(GLOBAL+'status?project='+self.project, json={'payload': {}}).status_code, 400)

    def test_revoked_membership_during_startup_prevents_callback(self):
        fixture.data().grant(2, 'Fixture', 1)
        fixture.authenticate(self.client, admin=False)
        context = self.runtime.plugins.load('example_quality')
        context.startup = lambda: fixture.data().revoke(2, 'Fixture')
        self.runtime.plugins.records['example_quality']['activated'] = False
        callback = context.actions['inspect'] = Mock(return_value={})
        self.assertEqual(self.client.post(self.url, json={'payload': {}}).status_code, 403)
        callback.assert_not_called()

    def test_revoked_session_during_global_startup_prevents_callback(self):
        fixture.data().account_role(2, 'admin')
        context = self.runtime.plugins.load('cloudflare_quick_tunnel')
        context.startup = lambda: fixture.data().active(1, False)
        self.runtime.plugins.records['cloudflare_quick_tunnel']['activated'] = False
        callback = context.actions['status'] = Mock(return_value={})
        self.assertEqual(self.client.post(GLOBAL+'status', json={'payload': {}}).status_code, 401)
        callback.assert_not_called()

    def test_action_limits_and_current_guest_policy(self):
        callback = self.runtime.plugins.load('example_quality').actions['inspect'] = Mock(return_value={})
        self.assertEqual(self.client.post(self.url, json={'payload': {'text': 'x'*(1024*1024)}}).status_code, 413)
        self.assertEqual(self.client.post(self.url, data=' '* (2*1024*1024)+'{}', content_type='application/json').status_code, 413)
        self.assertEqual(self.client.post(self.url, data='{"payload":{"n":NaN}}', content_type='application/json').status_code, 400)
        callback.assert_not_called()
        fixture.set_guest_policy('Fixture', allow_guest_edit=True)
        guest = self.app.test_client()
        self.assertEqual(guest.get('/editor/Fixture/').status_code, 200)
        self.assertEqual(guest.post(self.url, json={'payload': {}}).status_code, 401)

    def test_editor_translator_bootstrap_exposes_only_project_id_and_action_scopes(self):
        import re
        for path in ('/editor/Fixture/', '/translator/Fixture/'):
            html = self.client.get(path).text
            data = json.loads(re.search(r'id="scriptneko-plugin-bootstrap"[^>]*>(.*?)</script>', html, re.S)[1])
            self.assertEqual(data['projectId'], self.project)
            self.assertNotIn('project', data)
            plugin = next(row for row in data['plugins'] if row['id'] == 'example_quality')
            self.assertIn({'id': 'inspect', 'scope': 'project'}, plugin['actions'])


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
