"""MCP-origin and existing tunnel-action authority; no Cloudflare process/network."""
from copy import deepcopy
from uuid import uuid4
from unittest.mock import Mock, patch

import test_plugin_app as fixture
from plugin_admin_helpers import post_settings
from scriptneko.services.mcp_configuration import public_https
from scriptneko.services.projects import ProjectError

BASE = '/api/v1/plugins/cloudflare_quick_tunnel/actions/'
SETTINGS = '/api/v1/settings/global'
ORIGIN = 'https://fixture-tunnel.trycloudflare.com'


class McpTunnelAuthorityTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.client = self.runtime.app.test_client()
        fixture.authenticate(self.client)

    def test_existing_actions_recheck_admin_session_and_current_plugin(self):
        context = self.runtime.plugins.load('cloudflare_quick_tunnel')
        callback = context.actions['start'] = Mock(return_value={'status': 'starting', 'url': None, 'error': None})
        self.assertEqual(self.client.post(BASE + 'start', json={'payload': {}}).status_code, 200)
        member = self.runtime.app.test_client()
        fixture.authenticate(member, admin=False)
        for action in ('start', 'status'):
            self.assertEqual(member.post(BASE + action, json={'payload': {}}).status_code, 403)
            self.assertEqual(self.runtime.app.test_client().post(BASE + action, json={'payload': {}}).status_code, 401)
        self.assertEqual(post_settings(self.client, '/api/v1/settings/plugins/cloudflare_quick_tunnel', json={'enabled': False}).status_code, 200)
        self.assertEqual(self.client.post(BASE + 'start', json={'payload': {}}).status_code, 404)
        callback.assert_called_once()

    def test_public_origin_changes_only_on_conditional_explicit_save_and_invalidates_old_issuer(self):
        before = self.client.get(SETTINGS).json
        values = deepcopy(before['values']['MCP'])
        values['public_url'] = ORIGIN
        values['enabled'] = False
        command = dict(operation_id=uuid4().hex, revision=before['revision'], values={'MCP': values})
        epoch = self.runtime.config.get('MCP_EPOCH')
        with patch.object(self.runtime.mcp_server, 'invalidate') as invalidate:
            saved = self.client.patch(SETTINGS, json=command)
            self.assertEqual(saved.status_code, 200, saved.json)
            self.assertNotEqual(self.runtime.config.get('MCP_EPOCH'), epoch)
            invalidate.assert_called_once()
            replay = self.client.patch(SETTINGS, json=command)
            self.assertEqual(replay.status_code, 200, replay.json)
            self.assertTrue(replay.json['replayed'])
            invalidate.assert_called_once()
        self.assertEqual(saved.json['values']['MCP']['public_url'], ORIGIN)
        self.assertFalse(saved.json['values']['MCP']['enabled'])
        self.assertEqual(saved.json['runtime']['mcp_endpoint'], '')
        stale = deepcopy(command)
        stale['operation_id'] = uuid4().hex
        stale['values']['MCP']['public_url'] = 'https://changed.trycloudflare.com'
        self.assertEqual(self.client.patch(SETTINGS, json=stale).status_code, 409)
        self.assertEqual(self.runtime.config.get('MCP')['public_url'], ORIGIN)

    def test_cloudflare_is_a_valid_origin_but_paths_userinfo_and_private_hosts_are_not(self):
        self.assertEqual(public_https(ORIGIN, origin=True), ORIGIN)
        for value in (ORIGIN + '/mcp', ORIGIN + '/', ORIGIN + '?x=1', ORIGIN + '#x',
                      'https://a:secret@fixture.trycloudflare.com', 'http://fixture.trycloudflare.com',
                      'https://127.0.0.1', 'https://fixture.trycloudflare.com:443'):
            with self.subTest(value=value), self.assertRaises(ProjectError):
                public_https(value, origin=True)
