"""CLI worker admission preserves recovery and gives the listener a head start."""
from concurrent.futures import CancelledError
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.request import ProxyHandler, build_opener

from flask import Flask

from scriptneko import create_app
from scriptneko.adapters.persistence.sqlite import connect, mutation_boundary
from scriptneko.bootstrap.lifecycle import Runtime
from scriptneko.bootstrap.server import close_server, make_server


class WorkerStartupGateTests(unittest.TestCase):
    def runtime(self, *, deferred=False):
        runtime = Runtime(SimpleNamespace(), {}, SimpleNamespace(), defer_workers=deferred)
        runtime.app = Flask('worker-startup-gate')
        runtime.plugins = SimpleNamespace(shutdown=lambda: None)
        runtime.socketio = SimpleNamespace(server=SimpleNamespace(shutdown=lambda: None))
        self.addCleanup(runtime.close)
        return runtime

    def test_embedded_default_executes_without_release_and_keeps_context(self):
        from flask import current_app
        runtime = self.runtime()
        self.assertEqual(runtime.executor(1).submit(lambda: current_app.name).result(2),
                         'worker-startup-gate')
        self.assertFalse(runtime.release_workers())

    def test_deferred_callback_waits_before_context_and_release_is_idempotent(self):
        runtime = self.runtime(deferred=True)
        waiting, context_entered = threading.Event(), threading.Event()
        original_wait = runtime.wait_for_workers
        calls = []
        def wait():
            waiting.set()
            return original_wait()
        @contextmanager
        def context():
            context_entered.set()
            with runtime.app.app_context():
                yield
        with patch.object(runtime, 'wait_for_workers', side_effect=wait), \
                patch.object(runtime, 'context', context):
            future = runtime.executor(1).submit(lambda: calls.append('called'))
            self.assertTrue(waiting.wait(2))
            self.assertFalse(context_entered.is_set())
            self.assertTrue(runtime.release_workers())
            self.assertFalse(runtime.release_workers())
            future.result(2)
            self.assertTrue(context_entered.is_set())
        self.assertEqual(calls, ['called'])

    def test_no_browser_or_request_is_required_and_grace_is_owned_once(self):
        runtime = self.runtime(deferred=True)
        entered = threading.Event()
        future = runtime.executor(1).submit(entered.set)
        thread = runtime.resume_workers_after(.08)
        self.assertIs(runtime.resume_workers_after(.08), thread)
        self.assertFalse(entered.wait(.02))
        future.result(2)
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertIn(thread, runtime.threads)

    def test_shutdown_before_listener_cancels_wait_without_entering_callback(self):
        runtime = self.runtime(deferred=True)
        entered = threading.Event()
        future = runtime.executor(1).submit(entered.set)
        runtime.close(timeout=2)
        self.assertFalse(entered.is_set())
        self.assertFalse(runtime.release_workers())
        with self.assertRaises(CancelledError):
            future.result(2)

    def test_listener_failure_during_grace_cancels_and_wakes_owned_thread(self):
        runtime = self.runtime(deferred=True)
        entered = threading.Event()
        future = runtime.executor(1).submit(entered.set)
        thread = runtime.resume_workers_after(30)
        runtime.cancel_worker_startup()
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertFalse(runtime.release_workers())
        with self.assertRaises(CancelledError):
            future.result(2)
        self.assertFalse(entered.is_set())

    def test_close_and_ready_race_never_runs_unadmitted_work(self):
        for _ in range(10):
            runtime = self.runtime(deferred=True)
            entered = threading.Event()
            future = runtime.executor(1).submit(entered.set)
            barrier = threading.Barrier(3)
            starter = threading.Thread(target=lambda: (barrier.wait(2), runtime.resume_workers_after(1)))
            closer = threading.Thread(target=lambda: (barrier.wait(2), runtime.close(timeout=2)))
            starter.start(); closer.start(); barrier.wait(2)
            starter.join(2); closer.join(2)
            self.assertFalse(starter.is_alive() or closer.is_alive())
            self.assertFalse(entered.is_set())
            with self.assertRaises(CancelledError):
                future.result(2)

    def test_cli_explicitly_defers_workers_and_listener_owns_release(self):
        from scriptneko.bootstrap.cli import main
        runtime = Mock(settings=SimpleNamespace(host='127.0.0.1', port=20134))
        runtime.installation_setup.arm.return_value = None
        app = SimpleNamespace(extensions={'scriptneko': runtime}, config={}, logger=Mock())
        server = Mock()
        with tempfile.TemporaryDirectory() as temporary, \
                patch('scriptneko.bootstrap.cli.create_app', return_value=app) as factory, \
                patch('scriptneko.bootstrap.server.make_server', return_value=server), \
                patch('scriptneko.bootstrap.server.close_server'), \
                patch('scriptneko.adapters.process_control.SourceRestartScheduler'), \
                patch('scriptneko.bootstrap.launcher_control.install_launcher_control'), \
                patch('scriptneko.bootstrap.browser_start.open_when_ready') as browser, \
                redirect_stdout(StringIO()):
            main(['--data-dir', temporary, '--no-browser'])
        self.assertIs(factory.call_args.kwargs['defer_workers'], True)
        server.run.assert_called_once_with(on_ready=runtime.resume_workers_after,
                                           on_closing=runtime.cancel_worker_startup,
                                           on_stopped=runtime.cancel_worker_startup)
        runtime.start.assert_called_once_with()
        runtime.resume_workers_after.assert_not_called()
        browser.assert_not_called()

    def test_desktop_listener_prepares_native_after_cancellable_delay(self):
        from scriptneko.bootstrap.cli import main
        runtime = Mock(settings=SimpleNamespace(host='127.0.0.1', port=20134))
        runtime.installation_setup.arm.return_value = None
        runtime.closing.wait.return_value = False
        app = SimpleNamespace(extensions={'scriptneko': runtime}, config={}, logger=Mock())
        server = Mock()
        server.run.side_effect = lambda **kwargs: kwargs['on_ready']()
        def run_thread(*, target, daemon):
            self.assertTrue(daemon)
            return SimpleNamespace(start=target)
        with tempfile.TemporaryDirectory() as temporary, \
                patch('scriptneko.bootstrap.cli.sys.platform', 'win32'), \
                patch('scriptneko.bootstrap.cli.create_app', return_value=app), \
                patch('scriptneko.bootstrap.server.make_server', return_value=server), \
                patch('scriptneko.bootstrap.server.close_server'), \
                patch('scriptneko.adapters.process_control.SourceRestartScheduler'), \
                patch('scriptneko.bootstrap.launcher_control.install_launcher_control'), \
                patch('scriptneko.bootstrap.browser_start.open_when_ready'), \
                patch('threading.Thread', side_effect=run_thread), redirect_stdout(StringIO()):
            main(['--data-dir', temporary])
        runtime.resume_workers_after.assert_called_once_with()
        runtime.closing.wait.assert_called_once_with(5)
        runtime.native_launcher.prewarm.assert_called_once_with()

    def test_final_cli_bind_conflict_closes_without_releasing_waiting_worker(self):
        from scriptneko.bootstrap.cli import main
        runtime = self.runtime(deferred=True)
        runtime.settings = SimpleNamespace(host='127.0.0.1', port=20134)
        app = SimpleNamespace(extensions={'scriptneko': runtime}, config={})
        entered = threading.Event()
        future = runtime.executor(1).submit(entered.set)
        with tempfile.TemporaryDirectory() as temporary, \
                patch('scriptneko.bootstrap.cli.create_app', return_value=app), \
                patch('scriptneko.bootstrap.server.make_server', side_effect=OSError('Synthetic bind conflict')), \
                redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit) as failure:
                main(['--data-dir', temporary, '--no-browser'])
        self.assertEqual(failure.exception.code, 1)
        self.assertTrue(runtime.closed)
        self.assertFalse(entered.is_set())
        with self.assertRaises(CancelledError):
            future.result(2)

    def test_grace_thread_start_failure_cancels_gate_closes_loop_and_propagates(self):
        runtime = self.runtime(deferred=True)
        runtime.settings = SimpleNamespace(host='127.0.0.1', port=0)
        runtime.socketio.server.eio = SimpleNamespace()
        runtime.app.config['MAX_CONTENT_LENGTH'] = 1024
        runtime.app.extensions['scriptneko'] = runtime
        entered = threading.Event()
        future = runtime.executor(1).submit(entered.set)
        server = make_server(runtime.app, threads=2)
        self.addCleanup(close_server, server)
        failure = RuntimeError('Synthetic grace thread start failure')
        def ready():
            with patch('threading.Thread.start', side_effect=failure):
                runtime.resume_workers_after()
        with self.assertRaises(RuntimeError) as raised:
            server.run(on_ready=ready, on_closing=runtime.cancel_worker_startup,
                       on_stopped=runtime.cancel_worker_startup)
        self.assertIs(raised.exception, failure)
        self.assertEqual(runtime.threads, [], 'A thread that failed to start must not break shutdown joins')
        self.assertFalse(entered.is_set())
        with self.assertRaises(CancelledError):
            future.result(2)
        self.assertEqual(server.task_dispatcher.threads, set())
        self.assertEqual(server._channels(), {})
        runtime.close(timeout=2)


class RecoveredExportStartupTests(unittest.TestCase):
    def test_real_app_recovery_stays_synchronous_then_export_resumes_once_after_html(self):
        from scriptneko.adapters.project_package_transfers import ProjectPackageTransfers
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            data, plugins = root / 'data', root / 'empty-plugins'
            first = create_app(data, environ={}, testing=True, plugin_root=plugins)
            runtime = first.extensions['scriptneko']
            identity = 'a' * 32
            try:
                self.assertTrue(runtime.executor(1).submit(lambda: True).result(2),
                                'Programmatic create_app must keep immediate admission')
                with connect(runtime.paths.database) as conn:
                    conn.execute('''INSERT INTO project_package_operations
                        (id,actor_id,kind,status,request,fingerprint) VALUES (?,NULL,'export','queued','{}','synthetic')''',
                        (identity,))
                    conn.commit()
                snapshot = runtime.project_packages._directory(identity) / 'snapshot'
                snapshot.mkdir(parents=True)
                (snapshot / 'owned.txt').write_text('synthetic interrupted snapshot', encoding='utf-8')
            finally:
                runtime.close()
            entered, finished, ready = threading.Event(), threading.Event(), threading.Event()
            calls, times, errors = [], {}, []
            def export(service, operation):
                with mutation_boundary(service.database):
                    calls.append(operation)
                    times['worker'] = time.monotonic()
                    entered.set()
                    # Synthetic capture holds the real installation writer.
                    deadline = time.monotonic() + .03
                    while time.monotonic() < deadline:
                        pass
                    service._update(operation, status='completed', phase='completed',
                                    result={'project_id': 'b' * 32})
                finished.set()
            with patch.object(ProjectPackageTransfers, '_export', autospec=True, side_effect=export), \
                    patch('requests.sessions.Session.request', side_effect=AssertionError('No provider requests')):
                stopped = create_app(data, environ={}, testing=True, plugin_root=plugins, defer_workers=True)
                stopped_runtime = stopped.extensions['scriptneko']
                self.assertFalse(entered.is_set())
                stopped_runtime.close(timeout=3)
                self.assertEqual(calls, [], 'Shutdown before listener readiness must not enter export')
                with connect(stopped_runtime.paths.database) as conn:
                    self.assertEqual(conn.execute('SELECT status FROM project_package_operations WHERE id=?',
                                                  (identity,)).fetchone()[0], 'queued')
                second = create_app(data, environ={}, testing=True, plugin_root=plugins, defer_workers=True)
                runtime = second.extensions['scriptneko']
                server, owner = None, None
                try:
                    directory = runtime.project_packages._directory(identity)
                    self.assertFalse(snapshot.exists(), 'Interrupted snapshot recovery must finish before serving')
                    self.assertEqual(len(list(directory.glob('interrupted-*'))), 1)
                    self.assertFalse(entered.is_set())
                    # Mandatory startup writer must not wait behind recovery work.
                    with connect(runtime.paths.database) as conn:
                        conn.execute('BEGIN IMMEDIATE')
                        self.assertEqual(conn.execute('SELECT status FROM project_package_operations WHERE id=?',
                                                      (identity,)).fetchone()[0], 'queued')
                        conn.commit()
                    runtime.start()
                    self.assertFalse(entered.is_set())
                    runtime.settings = replace(runtime.settings, host='127.0.0.1', port=0)
                    server = make_server(second, threads=2)
                    def run():
                        try:
                            def listening():
                                runtime.resume_workers_after()
                                ready.set()
                            server.run(on_ready=listening, on_closing=runtime.cancel_worker_startup,
                                       on_stopped=runtime.cancel_worker_startup)
                        except BaseException as error:
                            errors.append(error)
                    owner = threading.Thread(target=run, name='synthetic-recovered-export-listener')
                    owner.start()
                    self.assertTrue(ready.wait(3))
                    opener = build_opener(ProxyHandler({}))
                    with opener.open('http://127.0.0.1:' + str(server.effective_port) + '/login', timeout=3) as response:
                        self.assertEqual(response.status, 200)
                        self.assertIn(b'<!DOCTYPE html>', response.read())
                    times['html'] = time.monotonic()
                    self.assertFalse(entered.is_set())
                    self.assertTrue(finished.wait(3))
                    self.assertGreaterEqual(times['worker'], times['html'])
                    self.assertEqual(calls, [identity])
                    self.assertFalse(runtime.release_workers())
                finally:
                    if server is not None:
                        close_server(server)
                    if owner is not None:
                        owner.join(3)
                        self.assertFalse(owner.is_alive())
                    runtime.close()
                self.assertEqual(errors, [])
                third = create_app(data, environ={}, testing=True, plugin_root=plugins)
                try:
                    self.assertEqual(calls, [identity], 'A completed recovery must not be resubmitted on restart')
                finally:
                    third.extensions['scriptneko'].close()


if __name__ == '__main__':
    unittest.main()
