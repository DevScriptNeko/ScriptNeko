"""Live Waitress shutdown owns its descriptors and does not hide loop errors."""
import errno
import socket
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.request import urlopen

from flask import Flask

from scriptneko.bootstrap.server import close_server, make_server


class ServerShutdownTests(unittest.TestCase):
    def server(self, host='127.0.0.1', *, cleanup=True):
        app = Flask('shutdown-regression')
        app.config['MAX_CONTENT_LENGTH'] = 1024
        app.extensions['scriptneko'] = SimpleNamespace(
            settings=SimpleNamespace(host=host, port=0),
            socketio=SimpleNamespace(server=SimpleNamespace(eio=SimpleNamespace())))
        server = make_server(app, threads=2)
        if cleanup:
            self.addCleanup(close_server, server)
        return app, server

    def test_concurrent_close_with_pending_request_has_no_socket_or_worker_leaks(self):
        app, server = self.server()
        entered, release = threading.Event(), threading.Event()

        @app.get('/poll')
        def poll():
            entered.set()
            release.wait(3)
            return 'done'

        errors = []
        owner = []

        def run():
            owner.append(threading.get_ident())
            server.run()

        from waitress import wasyncore
        close_threads = []
        original = wasyncore.close_all

        def close_map(mapping):
            close_threads.append(threading.get_ident())
            return original(mapping)

        thread = threading.Thread(target=run, name='regression-http-loop')
        self.addCleanup(release.set)
        port = int(server.effective_port)
        with patch.object(threading, 'excepthook', side_effect=errors.append), \
                patch.object(wasyncore, 'close_all', side_effect=close_map):
            thread.start()
            try:
                with socket.create_connection(('127.0.0.1', port), timeout=3) as pending:
                    pending.sendall(b'GET /poll HTTP/1.1\r\nHost: localhost\r\n\r\n')
                    self.assertTrue(entered.wait(3), 'Live HTTP request never reached the worker')
                    timer = threading.Timer(.1, release.set)
                    timer.start()
                    barrier = threading.Barrier(5)
                    closed = []

                    def close():
                        barrier.wait(3)
                        close_server(server)
                        closed.append(threading.get_ident())

                    closers = [threading.Thread(target=close, name=f'regression-close-{index}') for index in range(4)]
                    for closer in closers:
                        closer.start()
                    try:
                        barrier.wait(3)
                        for closer in closers:
                            closer.join(3)
                        self.assertFalse(any(closer.is_alive() for closer in closers))
                        self.assertEqual(len(closed), 4)
                    finally:
                        timer.join(3)
            finally:
                release.set()
                close_server(server)
                thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(close_threads, owner)
        self.assertEqual(server.task_dispatcher.threads, set())
        self.assertEqual(server._channels(), {})
        with socket.socket() as replacement:
            replacement.bind(('127.0.0.1', port))

    def test_shutdown_error_propagates_after_descriptor_cleanup(self):
        _, server = self.server(cleanup=False)
        shutdown = server.task_dispatcher.shutdown
        self.addCleanup(shutdown)

        def failed_shutdown():
            shutdown()
            raise OSError('synthetic dispatcher shutdown failure')

        with patch.object(server.task_dispatcher, 'shutdown', side_effect=failed_shutdown):
            with self.assertRaisesRegex(OSError, 'synthetic dispatcher shutdown failure'):
                close_server(server)
        self.assertEqual(server.task_dispatcher.threads, set())
        self.assertEqual(server._channels(), {})
        with self.assertRaisesRegex(OSError, 'synthetic dispatcher shutdown failure'):
            close_server(server)

    def test_unexpected_live_loop_oserror_still_propagates(self):
        _, server = self.server()
        with patch.object(server._server.asyncore, 'loop', side_effect=OSError('unexpected live loop failure')):
            with self.assertRaisesRegex(OSError, 'unexpected live loop failure'):
                server.run()
        close_server(server)
        self.assertEqual(server.task_dispatcher.threads, set())
        self.assertEqual(server._channels(), {})

    def test_multiple_localhost_listeners_share_safe_loop_shutdown(self):
        app, server = self.server('localhost')

        @app.get('/ready')
        def ready():
            return 'ready'

        addresses = getattr(server, 'effective_listen', None)
        if addresses is None or len(addresses) < 2:
            self.skipTest('localhost provides only one listener on this system')
        errors = []
        thread = threading.Thread(target=server.run, name='regression-multiple-listeners')
        with patch.object(threading, 'excepthook', side_effect=errors.append):
            thread.start()
            try:
                for host, port in addresses:
                    host = f'[{host}]' if ':' in host else host
                    with urlopen(f'http://{host}:{port}/ready', timeout=3) as response:
                        self.assertEqual(response.read(), b'ready')
                close_server(server)
            finally:
                close_server(server)
                thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(server.task_dispatcher.threads, set())
        self.assertEqual(server._channels(), {})

    def test_never_started_close_is_idempotent_and_prevents_later_run(self):
        _, server = self.server()
        close_server(server)
        close_server(server)
        with patch.object(server._server, 'run') as loop:
            server.run()
            loop.assert_not_called()
        self.assertEqual(server.task_dispatcher.threads, set())
        self.assertEqual(server._channels(), {})

    def test_real_dual_family_listeners_shutdown_when_localhost_dns_is_single_family(self):
        # Exercise actual IPv4/IPv6 descriptors even when this host's localhost
        # resolver advertises only IPv4. No OS resolver or socket is replaced.
        try:
            with socket.socket(socket.AF_INET6) as probe:
                probe.bind(('::1', 0))
        except OSError as error:
            if error.errno in (errno.EAFNOSUPPORT, errno.EADDRNOTAVAIL, errno.EPROTONOSUPPORT):
                self.skipTest(f'IPv6 loopback binding is unavailable: {error.errno}')
            raise

        resolve = socket.getaddrinfo

        def loopbacks(host, port, family=socket.AF_UNSPEC, type=0, proto=0, flags=0):
            if host != 'localhost':
                return resolve(host, port, family, type, proto, flags)
            result = []
            for literal, literal_family in (('127.0.0.1', socket.AF_INET), ('::1', socket.AF_INET6)):
                if family in (socket.AF_UNSPEC, literal_family):
                    result.extend(resolve(literal, port, literal_family, type, proto, flags))
            return result

        with patch.object(socket, 'getaddrinfo', side_effect=loopbacks):
            app, server = self.server('localhost')

        @app.get('/ready')
        def ready():
            return 'ready'

        addresses = server.effective_listen
        self.assertEqual({host for host, _ in addresses}, {'127.0.0.1', '::1'})
        self.assertEqual(len(addresses), 2)
        errors = []
        thread = threading.Thread(target=server.run, name='regression-real-dual-family-listeners')
        with patch.object(threading, 'excepthook', side_effect=errors.append):
            thread.start()
            try:
                for host, port in addresses:
                    with socket.create_connection((host, port), timeout=3) as client:
                        client.sendall(b'GET /ready HTTP/1.1\r\nHost: localhost\r\n\r\n')
                        response = b''
                        while b'\r\n\r\n' not in response:
                            block = client.recv(4096)
                            self.assertTrue(block, response)
                            response += block
                        self.assertTrue(response.startswith(b'HTTP/1.1 200 '), response)
                        headers, _, body = response.partition(b'\r\n\r\n')
                        self.assertIn(b'content-length: 5', headers.lower())
                        while len(body) < 5:
                            block = client.recv(4096)
                            self.assertTrue(block, body)
                            body += block
                        self.assertEqual(body, b'ready')
                close_server(server)
            finally:
                close_server(server)
                thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(server.task_dispatcher.threads, set())
        self.assertEqual(server._channels(), {})
        for host, port in addresses:
            family = socket.AF_INET6 if ':' in host else socket.AF_INET
            with socket.socket(family) as replacement:
                replacement.bind((host, int(port)))


if __name__ == '__main__':
    unittest.main()
