"""Listener-owned startup callbacks never require an HTTP/browser request."""
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.request import ProxyHandler, build_opener

from flask import Flask

from scriptneko.bootstrap.server import close_server, make_server


class ServerStartupGateTests(unittest.TestCase):
    def server(self):
        app = Flask('startup-callback-regression')
        app.config['MAX_CONTENT_LENGTH'] = 1024
        app.extensions['scriptneko'] = SimpleNamespace(
            settings=SimpleNamespace(host='127.0.0.1', port=0),
            socketio=SimpleNamespace(server=SimpleNamespace(eio=SimpleNamespace())))
        server = make_server(app, threads=2)
        self.addCleanup(close_server, server)
        return server

    def test_ready_runs_once_on_live_loop_owner_without_http(self):
        server = self.server()
        ready, another_pass = threading.Event(), threading.Event()
        calls, stopped, owners, errors = [], [], [], []

        def notify():
            calls.append((threading.get_ident(), server._owner))
            ready.set()

        def run():
            owners.append(threading.get_ident())
            try:
                server.run(on_ready=notify,
                           on_stopped=lambda: stopped.append(threading.get_ident()))
            except BaseException as error:
                errors.append(error)

        thread = threading.Thread(target=run, name='startup-owned-listener')
        thread.start()
        try:
            self.assertTrue(ready.wait(3), 'Readiness must not depend on an HTTP request')
            server._trigger.pull_trigger(another_pass.set)
            self.assertTrue(another_pass.wait(3))
            self.assertEqual(calls, [(owners[0], owners[0])])
        finally:
            close_server(server)
            thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(stopped, owners)
        self.assertEqual(server.task_dispatcher.threads, set())
        self.assertEqual(server._channels(), {})

    def test_close_before_run_never_announces_ready(self):
        server = self.server()
        called = []
        close_server(server)
        with patch.object(server._server, 'run') as underlying:
            server.run(on_ready=lambda: called.append('ready'))
        underlying.assert_not_called()
        self.assertEqual(called, [])

    def test_closing_callback_precedes_pending_http_drain(self):
        server = self.server()
        entered, release, ready, closing, closed = (threading.Event() for _ in range(5))
        errors = []
        app = server._server.application
        @app.get('/held')
        def held():
            entered.set()
            release.wait(3)
            return 'done'
        listener = threading.Thread(target=lambda: server.run(on_ready=ready.set,
                                                              on_closing=closing.set))
        def request():
            try:
                with build_opener(ProxyHandler({})).open(
                        'http://127.0.0.1:' + str(server.effective_port) + '/held', timeout=3) as response:
                    response.read()
            except BaseException as error:
                errors.append(error)
        def close():
            try:
                close_server(server)
                closed.set()
            except BaseException as error:
                errors.append(error)
        request_thread, closer = threading.Thread(target=request), threading.Thread(target=close)
        listener.start()
        try:
            self.assertTrue(ready.wait(3))
            request_thread.start()
            self.assertTrue(entered.wait(3))
            closer.start()
            self.assertTrue(closing.wait(3))
            self.assertFalse(closed.is_set(), 'Closing notification must precede the pending HTTP drain')
        finally:
            release.set()
            for thread in (request_thread, closer, listener):
                if thread.ident is not None:
                    thread.join(3)
            close_server(server)
        self.assertEqual(errors, [])
        self.assertFalse(any(thread.is_alive() for thread in (request_thread, closer, listener)))

    def test_loop_failure_before_first_trigger_preserves_error_and_never_releases(self):
        server = self.server()
        calls = []
        failure = OSError('synthetic pre-listener-loop failure')
        with patch.object(server._server, 'run', side_effect=failure):
            with self.assertRaises(OSError) as raised:
                server.run(on_ready=lambda: calls.append('ready'),
                           on_stopped=lambda: calls.append('stopped'))
        self.assertIs(raised.exception, failure)
        self.assertEqual(calls, ['stopped'])
        self.assertIsNone(server._owner)
        close_server(server)
        self.assertEqual(server.task_dispatcher.threads, set())
        self.assertEqual(server._channels(), {})

    def test_close_while_first_trigger_is_pending_suppresses_ready(self):
        server = self.server()
        entered, continue_loop, close_queued = (threading.Event() for _ in range(3))
        calls, errors = [], []
        underlying_run = server._server.run
        pull_trigger = server._trigger.pull_trigger

        def held_run():
            entered.set()
            if not continue_loop.wait(3):
                raise AssertionError('Test did not release its owned listener loop')
            return underlying_run()

        def queued(callback):
            result = pull_trigger(callback)
            if server._closing:
                close_queued.set()
            return result

        def run():
            try:
                server.run(on_ready=lambda: calls.append('ready'),
                           on_stopped=lambda: calls.append('stopped'))
            except BaseException as error:
                errors.append(error)

        def close():
            try:
                close_server(server)
            except BaseException as error:
                errors.append(error)

        listener = threading.Thread(target=run, name='startup-pending-listener')
        closer = threading.Thread(target=close, name='startup-racing-close')
        with patch.object(server._server, 'run', side_effect=held_run), \
                patch.object(server._trigger, 'pull_trigger', side_effect=queued):
            listener.start()
            try:
                self.assertTrue(entered.wait(3))
                closer.start()
                self.assertTrue(close_queued.wait(3))
            finally:
                continue_loop.set()
                listener.join(3)
                if closer.ident is not None:
                    closer.join(3)
                close_server(server)
        self.assertFalse(listener.is_alive())
        self.assertFalse(closer.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(calls, ['stopped'])
        self.assertEqual(server.task_dispatcher.threads, set())
        self.assertEqual(server._channels(), {})

    def test_stopped_callback_failure_still_cleans_pending_close_and_wakes_waiter(self):
        server = self.server()
        entered, return_from_loop, close_queued = (threading.Event() for _ in range(3))
        errors = []
        failure = RuntimeError('Synthetic stopped callback failure')
        pull_trigger = server._trigger.pull_trigger
        def held_run():
            entered.set()
            if not return_from_loop.wait(3):
                raise AssertionError('Test did not return from its owned loop')
        def queued(callback):
            result = pull_trigger(callback)
            if server._closing:
                close_queued.set()
            return result
        def stopped():
            raise failure
        def run():
            try:
                server.run(on_stopped=stopped)
            except BaseException as error:
                errors.append(error)
        def close():
            try:
                close_server(server)
            except BaseException as error:
                errors.append(error)
        listener, closer = threading.Thread(target=run), threading.Thread(target=close)
        with patch.object(server._server, 'run', side_effect=held_run), \
                patch.object(server._trigger, 'pull_trigger', side_effect=queued):
            listener.start()
            try:
                self.assertTrue(entered.wait(3))
                closer.start()
                self.assertTrue(close_queued.wait(3))
            finally:
                return_from_loop.set()
                listener.join(3)
                if closer.ident is not None:
                    closer.join(3)
                close_server(server)
        self.assertEqual(errors, [failure])
        self.assertFalse(listener.is_alive() or closer.is_alive())
        self.assertEqual(server.task_dispatcher.threads, set())
        self.assertEqual(server._channels(), {})


if __name__ == '__main__':
    unittest.main()
