"""Native application behavior without Tk; real HTTP boundary covered below."""
from fixture_data import fixture_project_id
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from scriptneko.desktop.controller import OverlayController
from scriptneko.desktop.drafts import DraftStore
from scriptneko.desktop.preferences import Preferences
from scriptneko.desktop.transport import NativeTransport


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.view = Mock()
        self.view.text.return_value = 'local'
        self.controller = OverlayController(self.view, Mock(), DraftStore(self.path / 'drafts.json'), Mock())
        self.controller.entry = {'id': 1, 'revision': 0, 'target_text': 'old', 'project_id':'p', 'document_id':'d'}

    def test_transient_read_failure_recovers_without_a_stale_disconnected_message(self):
        controller = self.controller
        failure = {'success': False, 'code': 'transport_unavailable'}
        controller.apply_state(failure)
        self.view.status.assert_not_called()
        controller.apply_state(failure)
        self.view.status.assert_called_with(controller.tr('native.serverUnreachable'))
        controller.apply_state({'success': True, 'index': 0, 'live_index': -1, 'total': 1,
                                'entry': {'id': 1, 'revision': 0, 'target_text': 'old'}})
        self.view.status.assert_called_with('')
        self.assertEqual(controller.read_failures, 0)

    def test_recovered_read_does_not_clear_a_newer_editing_status(self):
        controller = self.controller
        failure = {'success': False, 'code': 'transport_unavailable'}
        controller.apply_state(failure)
        controller.apply_state(failure)
        controller.text_modified()
        self.view.status.assert_called_with(controller.tr('native.editing'))
        self.view.status.reset_mock()
        controller.apply_state({'success': True, 'index': 0, 'live_index': -1, 'total': 1,
                                'entry': {'id': 1, 'revision': 0, 'target_text': 'old'}})
        self.view.status.assert_not_called()

    def test_invalid_response_is_not_reported_as_a_network_failure(self):
        from types import SimpleNamespace
        controller = self.controller
        controller.transport.request.side_effect = ValueError('invalid synthetic response')
        controller.dispatch = lambda callback: callback()
        with patch('scriptneko.desktop.controller.threading.Thread',
                   side_effect=lambda target, daemon: SimpleNamespace(start=target)):
            controller.poll()
        self.view.status.assert_called_with(controller.tr('native.readFailed'))

    def test_autosave_late_receipt_cannot_clear_new_text_or_other_entry(self):
        controller = self.controller
        controller.text_modified()
        self.assertEqual(controller.drafts.get(1)['content'], 'local')
        self.assertEqual(controller.scheduler.after.call_args.args[0], 650)
        request = controller.drafts.begin(controller.entry, 'local')
        controller.pending.add(1)
        self.view.text.return_value = 'newer'
        controller.text_modified()
        controller.save_finished(1, request['content'], {'success': True,
            'entries': [{'id': 1, 'revision': 1, 'target_text': 'local'}]})
        self.assertTrue(controller.dirty)
        self.assertEqual(controller.drafts.get(1)['content'], 'newer')
        controller.entry = {'id': 2, 'revision': 0, 'target_text': 'second'}
        controller.save_finished(1, 'newer', {'success': True,
            'entries': [{'id': 1, 'revision': 2, 'target_text': 'newer'}]})
        self.assertEqual(controller.entry['id'], 2)
        self.assertTrue(controller.dirty)

    def test_navigation_discards_pending_old_poll_then_loads_selected_entry(self):
        controller = self.controller
        controller.polling, controller.index, controller.total = True, 0, 2
        controller.navigate(1)
        controller.apply_state({'success': True, 'entry': {'id': 1}, 'index': 0, 'total': 2})
        self.assertEqual(controller.index, 1)
        self.view.present.assert_not_called()
        controller.apply_state({'success': True, 'entry': {'id': 2, 'revision': 0, 'target_text': 'next'}, 'index': 1, 'total': 2})
        self.assertEqual(controller.entry['id'], 2)
        self.view.replace_text.assert_called_with('next', reset_undo=True)

    def test_empty_state_clears_view_and_late_callbacks_after_close_are_ignored(self):
        controller = self.controller
        controller.apply_state({'success': True, 'entry': None})
        self.assertIsNone(controller.entry)
        self.view.present.assert_called_with({}, -1, 0)
        controller.close()
        callback = Mock()
        controller.dispatch(callback)
        controller._drain()
        callback.assert_not_called()
        self.view.destroy.assert_called_once()

    def test_response_older_than_acknowledged_save_cannot_replace_text(self):
        self.controller.entry['revision'] = 5
        self.controller.show_entry({'id': 1, 'revision': 4, 'target_text': 'stale'})
        self.view.replace_text.assert_not_called()

    def test_server_project_actor_identity_and_explicit_legacy_recovery(self):
        identity = dict(server_id=str(uuid4()), project_id=str(uuid4()), actor_id=1)
        preferences = Preferences(identity, root=self.path)
        legacy = self.path / 'old.json'
        legacy.write_text(json.dumps({'geometry': '500x300+1+2', 'text_opacity': 82}))
        legacy.with_suffix('.drafts.json').write_text(json.dumps({'1': {'content': 'Recovered', 'revision': 0}}))
        preferences.import_legacy(legacy)
        self.assertEqual(preferences.load({})['text_opacity'], 82)
        for changed in ({'server_id': str(uuid4())}, {'project_id': str(uuid4())}, {'actor_id': 2}):
            self.assertNotEqual(Preferences(identity | changed, root=self.path).path, preferences.path)
        self.assertEqual(Preferences(identity | {'project_name':'Renamed'}, root=self.path).path, preferences.path)
        controller = self.controller
        controller.drafts = DraftStore(preferences.path.with_suffix('.drafts.json'))
        controller.entry = None
        incoming = {'id': 1, 'revision': 4, 'target_text': 'Server'}
        controller.show_entry(incoming)
        self.assertEqual(controller.drafts.get(1)['remote'], incoming)
        self.view.text.return_value = 'Recovered'
        self.view.conflict.return_value = None
        controller.save_now()
        controller.transport.request.assert_not_called()
        controller.transport.save.assert_not_called()
        self.assertEqual(controller.drafts.get(1)['content'], 'Recovered')
        self.assertTrue(legacy.exists())

    def test_server_and_headless_client_imports_do_not_load_tk_or_windows(self):
        code = '''import sys
class NoDesktop:
 def find_spec(self, fullname, *args):
  if fullname in ('tkinter', '_tkinter', 'scriptneko.desktop.windows', 'scriptneko.desktop.renderer'):
   raise AssertionError('Desktop imported by server: ' + fullname)
sys.meta_path.insert(0, NoDesktop())
import scriptneko, editor_bp, native_overlay
import scriptneko.desktop.controller, scriptneko.desktop.transport
sys.argv = ['native_overlay.py', '--help']
native_overlay.main()
'''
        result = subprocess.run([sys.executable, '-B', '-c', code], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--project-id', result.stdout)


class TransportTests(unittest.TestCase):
    def test_loopback_opener_skips_tls_setup_and_rejects_redirect_without_sending_credentials(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import os
        import ssl
        redirected = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass
            def do_GET(self):
                if self.path == '/redirected':
                    redirected.append(self.headers.get('Authorization'))
                    self.send_response(200)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                self.send_response(302)
                self.send_header('Location', '/redirected')
                self.send_header('Content-Length', '0')
                self.end_headers()
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.object(ssl, 'create_default_context', side_effect=AssertionError('Unused TLS initialized')), \
                 patch.dict(os.environ, {'HTTP_PROXY':'http://127.0.0.1:1', 'http_proxy':'http://127.0.0.1:1',
                                         'NO_PROXY':'', 'no_proxy':''}):
                transport = NativeTransport(f'http://127.0.0.1:{server.server_port}', 'a' * 32, 'synthetic')
                with self.assertRaises(ValueError):
                    transport.handshake()
                self.assertIsNone(transport.identity)
                self.assertEqual(redirected, [])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(3)

    def test_handshake_cannot_switch_to_another_valid_project_id(self):
        transport = NativeTransport('http://127.0.0.1:1', 'a'*32, 'synthetic')
        transport._request = Mock(return_value=dict(success=True, api_version=2,
            server_id=uuid4().hex, project_id='b'*32, actor_id=1, project_name='Other'))
        with self.assertRaises(ValueError):
            transport.handshake()
        self.assertIsNone(transport.identity)
        with self.assertRaises(ValueError):
            transport.request('/state')

    def test_rejects_non_loopback_and_credentials_in_urls(self):
        for url in ('http://localhost:20133', 'https://127.0.0.1:2', 'http://u:p@127.0.0.1:2', 'http://example.com:3'):
            with self.assertRaises(ValueError):
                NativeTransport(url, 'b' * 32, 'token')

    def test_uncertain_server_error_cannot_acknowledge_a_write(self):
        from io import BytesIO
        response = BytesIO(b'{"success":true,"code":"error"}')
        response.status = 503
        transport = NativeTransport('http://127.0.0.1:1', 'b' * 32, 'synthetic')
        transport.opener = Mock(open=Mock(return_value=response))
        transport.identity={'project_id':'p'}
        self.assertEqual(transport.save({'id':1,'project_id':'p','document_id':str(uuid4()),'content':'x','expected_revision':0,'operation_id':uuid4().hex})['uncertain'], True)


import test_plugin_app as fixture


class HandshakeTests(fixture.AppTestCase):
    def test_real_transport_handshake_auth_revocation_and_version(self):
        from werkzeug.serving import make_server
        runtime = fixture.application._get_current_object()
        app = runtime.app
        token = fixture.application.device_credentials.issue(1, fixture.project_id('Fixture'), 'native')
        server = make_server('127.0.0.1', 0, app, threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = NativeTransport(f'http://127.0.0.1:{server.server_port}', fixture.project_id('Fixture'), token)
            result = client.handshake()
            self.assertEqual(result['server_id'], runtime.server_id)
            self.assertEqual(result['project_id'], runtime.projects.get(1, fixture_project_id(runtime, 'Fixture'))['id'])
            self.assertEqual(result['actor_id'], 1)
            client.headers['X-ScriptNeko-Device-API'] = '999'
            with self.assertRaises(ValueError): client.handshake()
            client.headers['X-ScriptNeko-Device-API'] = '2'
            fixture.application.device_credentials.revoke(1, fixture.project_id('Fixture'))
            with self.assertRaises(ValueError): client.handshake()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(3)

    def test_handshake_rejects_browser_cookie_forwarded_requests_and_other_project(self):
        app = fixture.application.app
        client = app.test_client()
        fixture.authenticate(client)
        path = fixture.native_read_url('Fixture', 'handshake')
        self.assertEqual(client.get(path, headers={'X-ScriptNeko-Device-API':'2'}).status_code, 401)
        fixture.application.projects.create(1, {'folder':'Other', 'name':'Other', 'templates':[]})
        token = fixture.application.device_credentials.issue(1, fixture.project_id('Other'), 'native')
        self.assertEqual(client.get(path, headers={'X-ScriptNeko-Device-API':'2', 'Authorization': 'Bearer ' + token}).status_code, 401)
        token = fixture.application.device_credentials.issue(1, fixture.project_id('Fixture'), 'native')
        self.assertEqual(client.get(path, headers={'X-ScriptNeko-Device-API':'2', 'Authorization': 'Bearer ' + token,
            'X-Forwarded-For': '127.0.0.1'}).status_code, 403)

    def test_server_id_is_stable_without_binding_to_port_or_secret(self):
        from scriptneko.adapters.installation_identity import installation_id
        runtime = fixture.application._get_current_object()
        self.assertEqual(installation_id(runtime.paths.root), runtime.server_id)
        with tempfile.TemporaryDirectory() as directory:
            self.assertNotEqual(installation_id(Path(directory)), runtime.server_id)
