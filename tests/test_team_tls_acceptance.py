"""Cleanup probe waits for real listeners; it must never pass a live server."""
from pathlib import Path
import socket
import sys
import threading
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from verify_team_tls import seed, validated_idle, wait_port_released


class TeamTLSAcceptanceTests(unittest.TestCase):
    def test_idle_duration_is_bounded_before_deployment(self):
        for value in (True, 29, 3601, 30.0, '30', None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validated_idle(value)
        self.assertEqual(validated_idle(30), 30)
        self.assertEqual(validated_idle(3600), 3600)

    def test_fixture_uses_canonical_projects_and_documents(self):
        from scriptneko import create_app
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory) / 'synthetic'
            fixture = seed(data, 'synthetic-test-password')
            app = create_app(data, environ={}, testing=True)
            runtime = app.extensions['scriptneko']
            try:
                entry = runtime.editing.entries(fixture['project_id'])[0]
                self.assertEqual(entry['id'], fixture['entry']['id'])
                self.assertEqual(entry['document_id'], fixture['entry']['document_id'])
                self.assertEqual(entry['source_text'], 'Synthetic TLS dialogue')
                project = runtime.projects.get(fixture['admin_id'], fixture['project_id'])
                self.assertEqual(project['templates'], ['tls'])
                self.assertNotIn('template', project)
            finally:
                runtime.close()

    def test_live_listener_fails_even_with_reuseaddr(self):
        with socket.socket() as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            with self.assertRaises(OSError):
                wait_port_released(listener.getsockname()[1], timeout=.1)

    def test_waits_until_listener_actually_closes(self):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            port = listener.getsockname()[1]
            close = threading.Timer(.15, listener.close)
            close.start()
            try:
                wait_port_released(port, timeout=3)
            finally:
                close.join()
