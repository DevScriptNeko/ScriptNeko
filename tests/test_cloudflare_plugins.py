"""Offline Cloudflare tests. Never starts a real process or contacts Cloudflare."""
from plugin_admin_helpers import action_services, post_settings, administration
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, MagicMock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plugin_manager import PluginManager
from scriptneko.sdk import ActionContext, PluginContext, PluginError
from plugins.cloudflare_quick_tunnel import plugin as quick_tunnel
from plugins.cloudflare_turnstile import plugin as turnstile
from plugins.cloudflare_quick_tunnel.tunnel import TunnelManager
from test_plugins import MemoryConfig
from flask import Flask
import plugin_web
import test_plugin_app as fixture


class CloudflareTests(unittest.TestCase):
    def setUp(self):
        self.config = MemoryConfig(SECRET_KEY='fixture-config-key', PLUGINS={'cloudflare_turnstile': {
            'settings': {'site_key': 'fixture-site', 'secret_key': 'private-fixture-secret'}}})
        self.registry = PluginManager(config_getter=lambda: self.config)
        self.app = Flask(__name__)
        self.app.secret_key = 'fixture-session'
        self.app.register_blueprint(plugin_web.create_blueprint(manager=self.registry, administration=administration(self.registry, self.config), actions=action_services(self.registry)))
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session['user_id'] = 1; session['user_role'] = 'admin'

    def test_setup_actions_own_independent_tunnels_and_use_only_host_port(self):
        first, second = Mock(), Mock()
        first.start.return_value = {'status': 'starting'}
        first.get_status.return_value = {'status': 'running', 'url': 'https://fixture.invalid'}
        first.stop.return_value = {'status': 'stopped'}
        a, b = PluginContext('cloudflare_quick_tunnel', Path('fixture-a')), PluginContext('cloudflare_quick_tunnel', Path('fixture-b'))
        with patch.object(quick_tunnel, 'TunnelManager', side_effect=[first, second]) as factory:
            quick_tunnel.setup(a)
            quick_tunnel.setup(b)
        self.assertEqual([call.args[0] for call in factory.call_args_list], [a.data_dir, b.data_dir])
        first.start.assert_not_called()
        second.start.assert_not_called()
        action = ActionContext(None, 1, True, 23456)
        self.assertEqual(a.actions['start'](action, {'port': 9999, 'host': 'elsewhere.invalid'}, {})['status'], 'starting')
        first.start.assert_called_once_with(23456)
        self.assertEqual(a.actions['status'](action, {}, {})['status'], 'running')
        self.assertEqual(a.actions['stop'](action, {}, {})['status'], 'stopped')
        first.stop.assert_called_once()
        second.stop.assert_not_called()
        b.shutdown()
        second.stop.assert_called_once()
        first.stop.assert_called_once()
        a.shutdown()
        self.assertEqual(first.stop.call_count, 2)

    def test_setup_start_rejects_invalid_host_port_before_dispatch(self):
        context = PluginContext('cloudflare_quick_tunnel')
        with patch.object(quick_tunnel, 'TunnelManager') as factory:
            quick_tunnel.setup(context)
        for port in (None, True, 0, 65536, '23456'):
            with self.subTest(port=port), self.assertRaises(PluginError):
                context.actions['start'](ActionContext(None, 1, True, port), {'port': 23456}, {})
        factory.return_value.start.assert_not_called()

    def test_plugin_secrets_and_markup(self):
        settings = self.registry.settings('cloudflare_turnstile')
        self.assertEqual(settings['site_key'], 'fixture-site')
        self.assertEqual(settings['secret_key'], 'private-fixture-secret')
        html = str(self.registry.challenge_html())
        self.assertIn('challenge_cloudflare_turnstile', html)
        self.assertNotIn('private-fixture-secret', html)
        self.assertNotIn('private-fixture-secret', self.client.get('/api/v1/settings/plugins').get_data(as_text=True))

    def test_validation_is_fail_closed(self):
        settings = self.registry.settings('cloudflare_turnstile')
        self.assertFalse(turnstile.verify('', '127.0.0.1', settings))
        self.assertFalse(turnstile.verify('token', '127.0.0.1', {'site_key': 'site'}))
        self.assertTrue(turnstile.verify('', '', {}))
        for value in (False, 'true', None):
            response = MagicMock(status_code=200)
            response.__enter__.return_value = response
            response.json.return_value = {'success': value}
            with patch.object(turnstile.requests, 'post', return_value=response):
                self.assertFalse(turnstile.verify('token', '127.0.0.1', settings))
        with patch.object(turnstile.requests, 'post', side_effect=turnstile.requests.Timeout):
            self.assertFalse(turnstile.verify('token', '127.0.0.1', settings))

    def test_success_and_transport_cleanup(self):
        response = MagicMock(status_code=200)
        response.__enter__.return_value = response
        response.json.return_value = {'success': True}
        with patch.object(turnstile.requests, 'post', return_value=response) as post:
            self.assertTrue(turnstile.verify('token', '127.0.0.1', self.registry.settings('cloudflare_turnstile')))
        self.assertEqual(post.call_args.kwargs['timeout'], 10)
        response.__exit__.assert_called_once()

    def test_broken_security_plugin_does_not_bypass(self):
        with patch.object(self.registry, 'load', side_effect=PluginError('broken')):
            self.assertFalse(self.registry.verify_challenges({}, '127.0.0.1'))
            self.assertIn('unavailable', self.registry.challenge_html())
        self.config['PLUGINS'] = {'cloudflare_turnstile': {'enabled': False}}
        self.assertTrue(self.registry.verify_challenges({}, '127.0.0.1'))

    def test_partial_configuration_rejected_and_explicit_disable(self):
        url = '/api/v1/settings/plugins/cloudflare_turnstile'
        self.assertEqual(post_settings(self.client, url, json={'settings': {'secret_key': ''}}).status_code, 400)
        self.assertEqual(self.registry.settings('cloudflare_turnstile')['secret_key'], 'private-fixture-secret')
        self.assertEqual(post_settings(self.client, url, json={'enabled': False}).status_code, 200)
        self.assertFalse(self.registry.enabled('cloudflare_turnstile'))

    def test_global_action_uses_host_port_and_admin_permission(self):
        context = self.registry.load('cloudflare_quick_tunnel')
        self.registry.server_port = lambda: 23456
        callback = Mock(return_value={'status': 'starting'})
        context.actions['start'] = callback
        url = '/api/v1/plugins/cloudflare_quick_tunnel/actions/start'
        self.assertEqual(self.client.post(url, json={'payload': {'port': 9999}}).status_code, 200)
        self.assertEqual(callback.call_args.args[0].server_port, 23456)
        with self.client.session_transaction() as session: session['user_role'] = 'translator'
        self.assertEqual(self.client.post(url, json={'payload': {}}).status_code, 403)
        callback.assert_called_once()

    def test_disable_stops_loaded_service_and_blocks_new_actions(self):
        context = self.registry.load('cloudflare_quick_tunnel')
        context.shutdown = Mock()
        self.assertEqual(post_settings(self.client, '/api/v1/settings/plugins/cloudflare_quick_tunnel', json={'enabled': False}).status_code, 200)
        context.shutdown.assert_called_once()
        self.assertEqual(self.client.post('/api/v1/plugins/cloudflare_quick_tunnel/actions/start', json={'payload': {}}).status_code, 404)

    def test_repeated_start_and_stop_without_deadlock(self):
        tunnel = TunnelManager()
        proc = Mock()
        # Existing implementation used a non-reentrant lock inside get_status.
        tunnel._proc = proc; tunnel.status = 'running'
        result = []
        worker = threading.Thread(target=lambda: result.append(tunnel.start(20133)), daemon=True)
        worker.start(); worker.join(1)
        self.assertFalse(worker.is_alive())
        self.assertEqual(result[0]['status'], 'running')
        self.assertEqual(tunnel.stop()['status'], 'stopped')
        proc.terminate.assert_called_once()

    def test_start_builds_loopback_command_without_real_process(self):
        with tempfile.TemporaryDirectory() as directory:
            tunnel = TunnelManager(directory)
            with patch.object(tunnel, '_ensure_binary', return_value='fixture-cloudflared'), patch('plugins.cloudflare_quick_tunnel.tunnel.subprocess.Popen') as popen, patch('plugins.cloudflare_quick_tunnel.tunnel.threading.Thread'):
                self.assertEqual(tunnel.start(20133)['status'], 'starting')
                self.assertEqual(popen.call_args.args[0][-1], 'http://127.0.0.1:20133')
                tunnel.stop()


class CloudflareApplicationTests(fixture.AppTestCase):
    def test_real_actions_and_runtime_shutdown_stop_only_the_owned_process(self):
        runtime = fixture.application._get_current_object()
        client = runtime.app.test_client()
        fixture.authenticate(client)
        context = runtime.plugins.load('cloudflare_quick_tunnel')
        tunnel = context.shutdown.__self__
        url = '/api/v1/plugins/cloudflare_quick_tunnel/actions/'
        process = Mock()
        process.poll.return_value = None
        with patch.object(tunnel, '_ensure_binary', return_value='offline-cloudflared'), \
                patch('subprocess.Popen', return_value=process) as popen, \
                patch('threading.Thread'):
            status = client.post(url + 'status', json={'payload': {}})
            self.assertEqual(status.status_code, 200, status.json)
            self.assertEqual(status.json['result']['status'], 'stopped')
            popen.assert_not_called()
            response = client.post(url + 'start', json={'payload': {'port': 9999}})
            self.assertEqual(response.status_code, 200, response.json)
            self.assertEqual(response.json['result']['status'], 'starting')
            self.assertEqual(popen.call_args.args[0][-1], f'http://127.0.0.1:{runtime.settings.port}')
            self.assertEqual(client.post(url + 'start', json={'payload': {}}).json['result']['status'], 'starting')
            popen.assert_called_once()
            member = runtime.app.test_client()
            fixture.authenticate(member, admin=False)
            self.assertEqual(member.post(url + 'stop', json={'payload': {}}).status_code, 403)
            process.terminate.assert_not_called()
            self.assertEqual(client.post(url + 'stop', json={'payload': {}}).json['result']['status'], 'stopped')
            process.terminate.assert_called_once()
            self.assertEqual(client.post(url + 'start', json={'payload': {}}).status_code, 200)
            runtime.close()
            self.assertEqual(process.terminate.call_count, 2)
            self.assertEqual(tunnel.get_status()['status'], 'stopped')
            runtime.close()
            self.assertEqual(process.terminate.call_count, 2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
