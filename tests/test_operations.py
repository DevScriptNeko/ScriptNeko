"""Deployment profile, real polling connections, redacted diagnostics and build."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import requests
import socketio
import test_plugin_app as fixture
from scriptneko.adapters.diagnostics import report
from scriptneko.bootstrap.server import make_server, close_server, validate_profile

from scriptneko.resources import application_root

# These tests can run from a separate QA directory in a compact installation.
ROOT = application_root()


class OperationsTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app

    def test_support_rechecks_credentials_and_role_before_reading_report(self):
        client = self.app.test_client()
        fixture.authenticate(client, admin=False)
        with patch('scriptneko.adapters.http.operations.report') as diagnostic:
            self.assertEqual(client.get('/api/v1/operations/support').status_code,403)
            diagnostic.assert_not_called()
        fixture.authenticate(client)
        authorize = self.runtime.self_account.authorize_credentials
        def revoke(*args):
            with self.runtime.edit_work(write=True) as work:
                work.connection.execute('UPDATE browser_sessions SET revoked=1 WHERE user_id=1')
                work.commit()
            return authorize(*args)
        with patch.object(self.runtime.self_account,'authorize_credentials',side_effect=revoke), \
                patch('scriptneko.adapters.http.operations.report') as diagnostic:
            self.assertEqual(client.get('/api/v1/operations/support').status_code,401)
            diagnostic.assert_not_called()

    def test_support_allowlist_excludes_secrets_text_names_and_paths(self):
        marker = 'NEVER-SHARE-SUPPORT-MARKER'
        self.runtime.config.update({'default_project_prompt': marker, 'SECRET_KEY': marker})
        self.runtime.paths.api_log.write_text(marker, encoding='utf-8')
        result = report(self.runtime.paths.root, self.runtime)
        self.assertEqual(result['database']['status'], 'readable')
        self.assertEqual(result['runner']['status'], 'not_started')
        self.assertNotIn(marker, json.dumps(result))
        self.assertNotIn(str(self.runtime.paths.root), json.dumps(result))
        client = self.app.test_client()
        self.assertEqual(client.get('/api/v1/operations/support').status_code, 401)
        fixture.authenticate(client)
        response = client.get('/api/v1/operations/support')
        self.assertEqual(response.status_code, 200)
        self.assertIn('providers', response.json)
        self.assertNotIn('Content-Disposition', response.headers)
        self.assertNotIn(marker, response.text)

    def test_health_and_runner_report_a_stalled_supervisor(self):
        client = self.app.test_client()
        self.assertEqual(client.get('/healthz').status_code, 503)
        self.runtime.start()
        deadline = time.monotonic() + 5
        while self.runtime.supervisor_success is None and time.monotonic() < deadline:
            time.sleep(.02)
        self.assertEqual(client.get('/healthz').json, {'status': 'ready'})
        self.runtime.supervisor_success = time.monotonic() - 30
        self.assertEqual(client.get('/healthz').status_code, 503)

    def test_team_closes_direct_system_entrypoints_and_keeps_admin_ui(self):
        self.app.config['SCRIPTNEKO_PROFILE'] = 'team'
        client = self.app.test_client()
        fixture.authenticate(client)
        result = client.get(fixture.native_read_url('Fixture','handshake'), base_url='http://127.0.0.1')
        self.assertEqual(result.status_code, 403)
        self.assertEqual(client.get('/editor/Fixture/').status_code, 200)
        self.assertEqual(client.get('/api/v1/operations/support').status_code, 200)
        for host in ('127.0.0.1', '::1', 'localhost'):
            validate_profile(host, 'local')
        with self.assertRaises(ValueError):
            validate_profile('0.0.0.0', 'local')
        validate_profile('0.0.0.0', 'team')

    def test_waitress_two_authenticated_polling_clients_and_forwarded_local_denial(self):
        with socket.socket() as candidate:
            candidate.bind(('127.0.0.1', 0))
            port = candidate.getsockname()[1]
        self.runtime.settings = replace(self.runtime.settings, port=port)
        server = make_server(self.app, threads=8)
        self.runtime.start()
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        clients = []
        try:
            base = f'http://127.0.0.1:{port}'
            browser = self.app.test_client()
            fixture.authenticate(browser)
            cookie = browser.get_cookie('session').value
            for _ in range(2):
                # A browser sends its cookie on every poll and POST. A headers
                # argument authenticates only the Python client's initial GET.
                transport = requests.Session()
                transport.cookies.set('session', cookie, domain='127.0.0.1', path='/')
                client = socketio.Client(http_session=transport, reconnection=False, request_timeout=3)
                clients.append(client)
                client.connect(base, transports=['polling'])
                self.assertTrue(client.connected)
            response = requests.get(base + fixture.native_read_url('Fixture','handshake'),
                                    headers={'X-Forwarded-For': '203.0.113.20'}, timeout=3)
            self.assertEqual(response.status_code, 403)
            self.assertEqual(requests.get(base + '/healthz', timeout=3).status_code, 200)
        finally:
            for client in clients:
                client.disconnect()
            self.runtime.close()
            close_server(server)
            thread.join(5)
        self.assertFalse(thread.is_alive())

    def test_disconnected_socket_event_does_not_register_stale_presence(self):
        browser=self.app.test_client();fixture.authenticate(browser)
        client=self.runtime.socketio.test_client(self.app,flask_test_client=browser)
        try:
            with patch.object(self.runtime.presence, 'connected', return_value=False):
                result=client.emit('account.v1.subscribe',{},callback=True)
                self.assertEqual(result['code'],'disconnected')
                result=client.emit('presence.v1.join',{'project_id':fixture.project_id()},callback=True)
                self.assertEqual(result['code'],'disconnected')
            self.assertTrue(all(not c.online and not c.projects for c in self.runtime.presence.sessions.values()))
            with patch.object(self.runtime.presence.policy,'project',side_effect=RuntimeError('private path')):
                result=client.emit('presence.v1.join',{'project_id':fixture.project_id()},callback=True)
                self.assertEqual(result['code'],'unavailable');self.assertNotIn('private path',str(result))
        finally:
            client.disconnect()


class ReleaseTests(unittest.TestCase):
    @staticmethod
    def listener(port=0, host='127.0.0.1'):
        from flask import Flask
        app = Flask(__name__)
        app.config['MAX_CONTENT_LENGTH'] = 1024
        app.extensions['scriptneko'] = SimpleNamespace(
            settings=SimpleNamespace(host=host, port=port),
            socketio=SimpleNamespace(server=SimpleNamespace(eio=SimpleNamespace())))
        return make_server(app, threads=1)

    def test_two_servers_cannot_listen_on_same_port_and_close_releases_it(self):
        first = self.listener()
        port = int(first.effective_port)
        thread = threading.Thread(target=first.run, daemon=True)
        thread.start()
        try:
            with requests.Session() as client:
                client.trust_env = False
                self.assertEqual(client.get(f'http://127.0.0.1:{port}/', timeout=5).status_code, 404)
            with self.assertRaises(OSError):
                second = self.listener(port)
                close_server(second)
        finally:
            close_server(first)
            thread.join(5)
        self.assertFalse(thread.is_alive())
        replacement = self.listener(port)
        close_server(replacement)

    @unittest.skipUnless(socket.has_ipv6, 'IPv6 unavailable')
    def test_ipv6_and_localhost_listeners_preserve_exclusive_binding(self):
        for host in ('::1', 'localhost'):
            with self.subTest(host=host), socket.socket() as candidate:
                candidate.bind(('127.0.0.1', 0))
                port = candidate.getsockname()[1]
                candidate.close()
                server = self.listener(port, host)
                try:
                    with self.assertRaises(OSError):
                        second = self.listener(port, host)
                        close_server(second)
                finally:
                    close_server(server)
                replacement = self.listener(port, host)
                close_server(replacement)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows exclusive socket semantics')
    def test_windows_listener_refuses_reuseaddr_and_cleans_failed_creation(self):
        first = self.listener()
        port = int(first.effective_port)
        try:
            with socket.socket() as other:
                other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                with self.assertRaises(OSError):
                    other.bind(('127.0.0.1', port))
        finally:
            close_server(first)
        with patch('waitress.create_server', side_effect=RuntimeError('synthetic startup failure')):
            with self.assertRaises(RuntimeError):
                self.listener(port)
        replacement = self.listener(port)
        close_server(replacement)

    def test_cli_refuses_port_of_another_real_server_without_hanging(self):
        server = self.listener()
        try:
            with tempfile.TemporaryDirectory() as directory:
                result = subprocess.run([sys.executable, str(ROOT / 'app.py'), '--data-dir', directory,
                    '--port', str(server.effective_port)], capture_output=True, timeout=20)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b'port occupied', result.stderr)
                self.assertNotIn(b'Traceback', result.stderr)
                from scriptneko.bootstrap.locking import DataDirectoryLock
                with DataDirectoryLock(directory):
                    pass
        finally:
            close_server(server)

    def test_reproducible_archive_ignores_mtime_and_excludes_installation_data(self):
        sys.path.insert(0, str(ROOT / 'tools'))
        self.addCleanup(lambda: sys.path.remove(str(ROOT / 'tools')))
        from build_release import build
        import zipfile
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'pyproject.toml').write_text('[project]\nversion="1.0"\n', encoding='utf-8')
            (root / 'source-manifest.json').write_text(json.dumps({'files': ['pyproject.toml'], 'trees': {}}))
            (root / 'config.json').write_text('{"secret":"private"}')
            one, two = root / 'one.zip', root / 'two.zip'
            build(one, root, layout='source')
            import os
            os.utime(root / 'pyproject.toml', (12345678, 12345678))
            build(two, root, layout='source')
            self.assertEqual(hashlib.sha256(one.read_bytes()).digest(), hashlib.sha256(two.read_bytes()).digest())
            with zipfile.ZipFile(one) as archive:
                self.assertEqual(set(archive.namelist()), {'pyproject.toml', 'RELEASE.json'})

    def test_occupied_port_is_clear_and_releases_installation_lease(self):
        from scriptneko.bootstrap.locking import DataDirectoryLock
        with tempfile.TemporaryDirectory() as directory, socket.socket() as occupied:
            occupied.bind(('127.0.0.1', 0))
            occupied.listen()
            result = subprocess.run([sys.executable, str(ROOT / 'app.py'), '--data-dir', directory,
                                     '--port', str(occupied.getsockname()[1])], capture_output=True, timeout=20)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b'port occupied', result.stderr)
            self.assertNotIn(b'Traceback', result.stderr)
            with DataDirectoryLock(directory):
                pass


if __name__ == '__main__':
    unittest.main()
