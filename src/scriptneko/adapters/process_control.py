"""Process-local restart receipt. Instance identity prevents cross-boot replay."""
from threading import RLock, Thread
from uuid import uuid4
import os
import subprocess
import sys
import time

from scriptneko.services.projects import ProjectError


def _exec_source():
    if os.name == 'nt' and os.environ.get('SCRIPTNEKO_LAUNCHER_CONTROL') == 'stdin-v1':
        # Windows CRT exec creates a different PID. The owning GUI must create
        # the replacement with a fresh private control pipe after this exit.
        # SourceRestartScheduler has already closed this runtime and listener.
        print('ScriptNeko launcher: restart-v1', flush=True)
        os._exit(75)
    arguments = [sys.executable, *sys.argv]
    if os.name == 'nt':
        # Windows CRT exec joins argv with spaces without quoting each argument.
        # Apply the CRT quoting rules, without introducing a shell.
        arguments = [subprocess.list2cmdline([argument]) for argument in arguments]
    os.execv(sys.executable, arguments)


class RuntimeProcessControl:
    def __init__(self, ready):
        self.instance_id = uuid4().hex
        self.ready = ready
        self.lock = RLock()
        self.scheduler = None
        self.receipt = None

    def install_scheduler(self, scheduler):
        with self.lock:
            if self.scheduler is not None or self.receipt:
                raise RuntimeError('Restart scheduler already configured')
            self.scheduler = scheduler

    def read(self):
        with self.lock:
            receipt = {k: self.receipt[k] for k in ('operation_id', 'state')} if self.receipt else None
            return dict(instance_id=self.instance_id, ready=bool(self.ready()),
                        restart_available=self.scheduler is not None, restart=receipt)

    def restart(self, instance_id, operation_id, actor_id):
        with self.lock:
            if instance_id != self.instance_id:
                raise ProjectError('conflict', 'Process changed; read current process before restarting')
            if self.receipt:
                if self.receipt['operation_id'] != operation_id or self.receipt['actor_id'] != actor_id:
                    raise ProjectError('conflict', 'A restart has already been requested for this process')
                return self._ack(True)
            if self.scheduler is None:
                raise ProjectError('conflict', 'Restart is managed by the external process supervisor')
            self.receipt = dict(operation_id=operation_id, actor_id=actor_id, state='accepted')
            try:
                self.scheduler(self._failed)
            except Exception:
                # Scheduling may have happened before its acknowledgement failed.
                # Never schedule a second replacement in this process.
                self._failed()
            return self._ack(False)

    def _failed(self):
        with self.lock:
            self.receipt['state'] = 'failed'

    def _ack(self, replayed):
        return dict(success=True, instance_id=self.instance_id,
                    operation_id=self.receipt['operation_id'], state=self.receipt['state'], replayed=replayed)


class SourceRestartScheduler:
    """The source launcher owns shutdown and replacement, not an HTTP route."""
    def __init__(self, close_runtime, close_server, log_failure, *,
                 spawn=None, pause=time.sleep, execute=None):
        self.close_runtime, self.close_server, self.log_failure = close_runtime, close_server, log_failure
        self.worker = None
        self.spawn = spawn or self._spawn
        self.pause = pause
        self.execute = execute or _exec_source

    def _spawn(self, function):
        # Closing the listener lets the CLI's main loop return. Replacement must
        # survive that return instead of being abandoned as a daemon thread.
        self.worker = Thread(target=function, daemon=False, name='scriptneko-restart')
        self.worker.start()

    def wait(self):
        if self.worker is not None:
            self.worker.join()

    def __call__(self, failed):
        def replace():
            self.pause(0.8)  # Give the bounded HTTP acknowledgement time to flush.
            try:
                self.close_runtime()
                self.close_server()
                self.execute()
            except Exception:
                failed()
                self.log_failure('process_restart_failed')
        self.spawn(replace)
