"""Resources owned by one application; shutdown is explicit and idempotent."""
from concurrent.futures import CancelledError, ThreadPoolExecutor, wait
from contextlib import contextmanager
import logging
from logging.handlers import RotatingFileHandler
import threading
import subprocess
import time
import uuid
from .startup_timings import phase


class RuntimeExecutor(ThreadPoolExecutor):
    def __init__(self, runtime, max_workers):
        self.runtime = runtime
        self.futures = set()
        self.futures_lock = threading.Lock()
        super().__init__(max_workers=max_workers, thread_name_prefix='scriptneko-worker')

    def submit(self, function, /, *args, **kwargs):
        def work():
            if not self.runtime.wait_for_workers():
                raise CancelledError('Runtime stopped before worker admission')
            with self.runtime.context():
                return function(*args, **kwargs)
        future = super().submit(work)
        with self.futures_lock:
            self.futures.add(future)
        def completed(done):
            with self.futures_lock:
                self.futures.discard(done)
        future.add_done_callback(completed)
        return future


class Runtime:
    def __init__(self, paths, config, settings, *, defer_workers=False):
        self.paths, self.config, self.settings = paths, config, settings
        self.startup_timings = None
        self.app = None
        self.closing = threading.Event()
        self.closed = False
        self.socket_closed = False
        self.threads = []
        self.executors = []
        self.processes = []
        self.lock = threading.RLock()
        # Embedded applications keep immediate execution. The CLI holds only
        # executor callbacks until mandatory recovery and its listener are ready.
        self._defer_workers = defer_workers
        self._workers_ready = threading.Event()
        self._worker_startup_cancelled = False
        self._worker_startup_thread = None
        if not defer_workers:
            self._workers_ready.set()
        self.close_lock = threading.Lock()
        self.request_condition = threading.Condition()
        self.active_requests = 0
        from scriptneko.adapters.native_events import NativeEvents
        self.native_events = NativeEvents(self.closing)
        self.loggers = []
        self.supervisor_success = None
        self.supervisor_failures = 0
        identity = uuid.uuid4().hex
        self.api_logger = logging.Logger('scriptneko.api.' + identity, logging.INFO)
        self.error_logger = logging.Logger('scriptneko.error.' + identity, logging.ERROR)

    @contextmanager
    def context(self):
        with self.app.app_context():
            yield self

    def initialize_database(self):
        from scriptneko.adapters.persistence.migrations import migrate
        migrate(self.paths.database, projects_file=self.paths.projects_config)

    def start(self):
        """Resume authorized queued jobs; uncertain attempts remain stopped."""
        with phase(self.startup_timings, 'runtime.total'):
            return self._start()

    def _start(self):
        with self.lock:
            if self.closed:
                raise RuntimeError('Runtime has been closed')
            if self.loggers:
                return
            from .context_migration import migrate_context
            with phase(self.startup_timings, 'runtime.context_migration'):
                migrate_context(self.project_work, self.paths.projects)
            from .avatar_migration import migrate_avatars
            with phase(self.startup_timings, 'runtime.avatar_migration'):
                migrate_avatars(self.project_work, self.paths.projects)
            from .character_portraits import migrate_character_portraits
            from scriptneko.adapters.persistence.project_enrichment import EnrichmentWork
            from functools import partial
            with phase(self.startup_timings, 'runtime.portrait_migration'):
                migrate_character_portraits(partial(EnrichmentWork, self.paths.database), self.paths.projects)
            from .queue_migration import migrate_queue
            with phase(self.startup_timings, 'runtime.queue_migration'):
                migrate_queue(self)
            with phase(self.startup_timings, 'runtime.log_handlers'):
                for logger, path, size in ((self.api_logger, self.paths.api_log, 5 * 1024 * 1024),
                                           (self.error_logger, self.paths.error_log, 2 * 1024 * 1024)):
                    handler = RotatingFileHandler(path, maxBytes=size, backupCount=3, encoding='utf-8')
                    handler.setFormatter(logging.Formatter('%(message)s'))
                    logger.addHandler(handler)
                    self.loggers.append((logger, handler))
        # File classification is a dashboard projection, not recovery. Its first
        # authorized snapshot performs the normal scan with current visibility,
        # recipes and baseline evidence. Do not parse every project's files
        # before the listener (and even the login page) can become available.
        def deliver_edits():
            while not self.closing.is_set():
                try:
                    self.editing.deliver(force=False)
                    self.jobs.tick()
                    self.ai_team_runner.tick()
                    if getattr(self,'project_automation_runner',None) is not None:self.project_automation_runner.tick()
                    self.ai_assistant_runner.tick()
                    self.graphic_image_edit_runner.tick()
                    self.supervisor_success = time.monotonic()
                except Exception:
                    self.supervisor_failures += 1
                    self.error_logger.error('{"event":"supervisor_error"}')
                finally:
                    self.attachments.drain()
                    self.chat.drain()
                self.closing.wait(2)
        with phase(self.startup_timings, 'runtime.supervisor'):
            self.start_background(deliver_edits)

    def executor(self, max_workers):
        with self.lock:
            if self.closing.is_set():
                raise RuntimeError('Runtime is stopping')
            executor = RuntimeExecutor(self, max_workers)
            self.executors.append(executor)
            return executor

    def wait_for_workers(self):
        """Wait without the runtime lock or an application/database context."""
        if not self._defer_workers:
            return True
        self._workers_ready.wait()
        with self.lock:
            return not self.closing.is_set() and not self._worker_startup_cancelled

    def release_workers(self):
        """Admit deferred callbacks once; shutdown can never reopen admission."""
        with self.lock:
            if self.closing.is_set() or self._worker_startup_cancelled or self._workers_ready.is_set():
                return False
            self._workers_ready.set()
            return True

    def resume_workers_after(self, grace=1.0):
        """Give the running listener a bounded head start, including headless CLI."""
        with self.lock:
            if (not self._defer_workers or self.closing.is_set()
                    or self._worker_startup_cancelled or self._workers_ready.is_set()):
                return None
            if self._worker_startup_thread is not None:
                return self._worker_startup_thread
            def resume():
                # Release/cancellation/close wakes this owned thread promptly.
                if not self._workers_ready.wait(grace):
                    self.release_workers()
            self._worker_startup_thread = self.start_background(resume)
            if self.startup_timings is not None:
                self.startup_timings.ready(self.start_background)
            return self._worker_startup_thread

    def cancel_worker_startup(self):
        """Abandon unadmitted work without changing its durable queue state."""
        with self.lock:
            if self._defer_workers:
                self._worker_startup_cancelled = True
                self._workers_ready.set()

    def start_background(self, target, *args, **kwargs):
        def work():
            with self.context():
                target(*args, **kwargs)
        with self.lock:
            if self.closing.is_set():
                raise RuntimeError('Runtime is stopping')
            thread = threading.Thread(target=work, daemon=True, name='scriptneko-background')
            self.threads = [t for t in self.threads if t.is_alive()]
            self.threads.append(thread)
            try:
                thread.start()
            except BaseException:
                self.threads.remove(thread)
                raise
            return thread

    def close(self, timeout=30):
        with self.close_lock:
            self._close(timeout)

    def _close(self, timeout):
        deadline = time.monotonic() + timeout
        remaining = lambda: max(0, deadline - time.monotonic())
        with self.lock:
            if self.closed:
                return
            self.closing.set()
            self.cancel_worker_startup()
            self.native_events.wake()
            if library := getattr(self, 'game_library', None):
                library.stop()
            if applications := getattr(self, 'game_applications', None):
                applications.stop()
            if launcher := getattr(self, 'game_launcher', None):
                launcher.stop()
            if image_editor := getattr(self, 'local_graphic_editor', None):
                image_editor.stop()
            if luna := getattr(self, 'luna_installation', None):
                luna.stop()
        # Never tear down providers or log handlers while a worker is using them.
        with self.request_condition:
            if not self.request_condition.wait_for(lambda: self.active_requests == 0, remaining()):
                raise TimeoutError('HTTP requests still active; runtime remains in stopping state')
        if mcp := getattr(self, 'mcp_server', None):
            mcp.close(timeout=remaining())
        for thread in self.threads:
            if thread is not threading.current_thread():
                thread.join(remaining())
                if thread.is_alive():
                    raise TimeoutError('Background task still active; retry close after it finishes')
        for executor in self.executors:
            executor.shutdown(wait=False, cancel_futures=True)
            with executor.futures_lock:
                pending = list(executor.futures)
            if pending and wait(pending, timeout=remaining()).not_done:
                raise TimeoutError('Translation worker still active; retry close after it finishes')
            executor.shutdown(wait=True, cancel_futures=True)
        if diagnostics := getattr(self, 'support_diagnostics', None):
            diagnostics.close()
        if packages := getattr(self, 'plugin_packages', None):
            packages.port.close()
        if not self.socket_closed:
            for sid in list(self.presence.sessions) if hasattr(self, 'presence') else []:
                self.socketio.server.disconnect(sid)
            self.socketio.server.shutdown()
            self.socket_closed = True
        if presence := getattr(self, 'presence', None):
            presence.close()
        if windows := getattr(self, 'local_overlay_windows', None):
            windows.close()
        with self.context():
            self.plugins.shutdown()
        for process in self.processes:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
        for logger, handler in self.loggers:
            logger.removeHandler(handler)
            handler.close()
        self.loggers.clear()
        self.closed = True
        if lease := getattr(self, 'data_lease', None):
            lease.close()
