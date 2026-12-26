"""Busy ports fail before expensive startup; final server binding stays authoritative."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

from scriptneko.bootstrap import cli
from scriptneko.bootstrap.locking import DataDirectoryLock
from scriptneko.bootstrap.server import check_listener, close_server, make_server
from types import SimpleNamespace
from flask import Flask
import waitress


class ListenerPreflightTests(unittest.TestCase):
    def test_available_probe_closes_its_socket_and_cannot_hide_a_later_conflict(self):
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        check_listener('127.0.0.1', port)
        with socket.socket() as occupied:
            occupied.bind(('127.0.0.1', port))
            occupied.listen()
            app = Flask('listener-preflight')
            app.config['MAX_CONTENT_LENGTH'] = 1024
            app.extensions['scriptneko'] = SimpleNamespace(settings=SimpleNamespace(host='127.0.0.1', port=port),
                socketio=SimpleNamespace(server=SimpleNamespace(eio=SimpleNamespace())))
            # Waitress creates workers and a trigger before attempting its
            # own bind. Repeated conflicts must not allocate either of them.
            with patch('waitress.create_server', wraps=waitress.create_server) as create:
                for _ in range(3):
                    with self.assertRaises(OSError):
                        server = make_server(app, threads=1)
                        close_server(server)
                create.assert_not_called()
        server = make_server(app, threads=1)
        close_server(server)

    def test_failed_server_setup_releases_prebound_sockets(self):
        app = Flask('listener-cleanup')
        app.config['MAX_CONTENT_LENGTH'] = 1024
        app.extensions['scriptneko'] = SimpleNamespace(settings=SimpleNamespace(host='127.0.0.1', port=0),
            socketio=SimpleNamespace(server=SimpleNamespace(eio=SimpleNamespace())))
        with patch('waitress.create_server', side_effect=RuntimeError('synthetic failure')) as create:
            with self.assertRaisesRegex(RuntimeError, 'synthetic failure'):
                make_server(app, threads=1)
            listeners = create.call_args.kwargs['sockets']
            self.assertTrue(listeners)
            self.assertTrue(all(sock.fileno() == -1 for sock in listeners))

    def test_busy_cli_does_not_discover_plugins_or_initialize_database_and_releases_lease(self):
        with tempfile.TemporaryDirectory() as temporary, socket.socket() as occupied:
            occupied.bind(('127.0.0.1', 0))
            occupied.listen()
            output, errors = StringIO(), StringIO()
            with patch('plugin_manager.PluginManager', side_effect=AssertionError('Plugin discovery must not run')) as plugins, \
                    redirect_stdout(output), redirect_stderr(errors):
                with self.assertRaises(SystemExit) as exit_status:
                    cli.main(['--data-dir', temporary, '--host', '127.0.0.1', '--port', str(occupied.getsockname()[1])])
            self.assertEqual(exit_status.exception.code, 1)
            self.assertIn('port occupied', errors.getvalue())
            plugins.assert_not_called()
            self.assertFalse((Path(temporary) / 'translator.db').exists())
            with DataDirectoryLock(temporary):
                pass

    def test_failed_probe_closes_every_socket_before_retry(self):
        with socket.socket() as occupied:
            occupied.bind(('127.0.0.1', 0))
            occupied.listen()
            port = occupied.getsockname()[1]
            with self.assertRaises(OSError):
                check_listener('127.0.0.1', port)
        check_listener('127.0.0.1', port)
        check_listener('127.0.0.1', port)


if __name__ == '__main__':
    unittest.main()
