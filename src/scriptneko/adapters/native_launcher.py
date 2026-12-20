"""Spawn and register the optional native process without exposing credentials."""
from dataclasses import dataclass, field
from collections import deque
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from scriptneko.services.edits import EditError

_PROCESS_TYPE = subprocess.Popen


@dataclass
class NativeChild:
    process: subprocess.Popen[bytes]
    token: str = field(repr=False)
    language: str = ''
    signal_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    signal_failed: bool = False
    signal_queue: deque = field(default_factory=deque, repr=False)
    signal_active: bool = False


def _signal_child(child, command):
    """Avoid blocking HTTP requests if a child stops reading its private pipe."""
    stream = child.process.stdin
    if stream is None:
        return False
    with child.signal_lock:
        if child.signal_failed or len(child.signal_queue) >= 8:
            return False
        child.signal_queue.append(command)
        if child.signal_active:
            return True
        child.signal_active = True
    def send():
        while True:
            with child.signal_lock:
                if not child.signal_queue:
                    child.signal_active = False
                    return
                item = child.signal_queue.popleft()
            try:
                if stream.write(item) != len(item):
                    raise OSError('Incomplete native control command')
                stream.flush()
            except (OSError, ValueError):
                with child.signal_lock:
                    child.signal_failed = True
                    child.signal_queue.clear()
                    child.signal_active = False
                return
    threading.Thread(target=send, daemon=True).start()
    return True


def _reap_control_pipe(process):
    try:
        process.wait()
    except (OSError, ValueError):
        pass
    finally:
        if process.stdin is not None:
            try:
                process.stdin.close()
            except (OSError, ValueError):
                pass


class NativeLauncher:
    def __init__(self, helper, data_root, base_url, closing, lock, processes, *, server_id, authorize):
        self.helper, self.data_root, self.base_url = Path(helper), data_root, base_url
        self.closing, self.lock, self.processes = closing, lock, processes
        self.server_id, self.authorize, self.active = server_id, authorize, {}
        self.standby = None

    def prewarm(self):
        """Prepare an unbound local worker; it has no project credentials."""
        with self.lock:
            if (self.closing.is_set() or os.name != 'nt' or not self.helper.is_file()
                    or (self.standby is not None and self.standby.poll() is None)):
                return
            python = Path(sys.executable)
            if python.name.lower() == 'python.exe' and python.with_name('pythonw.exe').is_file():
                python = python.with_name('pythonw.exe')
            environment = dict(os.environ, SCRIPTNEKO_DATA_DIR=str(self.data_root),
                               SCRIPTNEKO_NATIVE_WARM_PIPE='1')
            environment.pop('SCRIPTNEKO_DEVICE_TOKEN', None)
            try:
                process = subprocess.Popen([str(python), str(self.helper), '--prewarm'],
                    cwd=str(self.helper.parent), close_fds=True, stdin=subprocess.PIPE,
                    env=environment, creationflags=subprocess.CREATE_NO_WINDOW)
            except OSError:
                return
            self.processes.append(process)
            self.standby = process
            if isinstance(process, _PROCESS_TYPE):
                threading.Thread(target=_reap_control_pipe, args=(process,), daemon=True).start()

    def __call__(self, project_id, token, language, *, actor_id, hidden=False):
        # Sharing the lifecycle lock closes the race between spawn/registration
        # and server shutdown taking ownership of its child processes.
        with self.lock:
            if self.closing.is_set():
                raise EditError('unavailable', 'Server is stopping')
            if os.name != 'nt':
                raise EditError('unavailable', 'Native overlay requires Windows')
            if not self.helper.is_file():
                raise EditError('unavailable', 'Native overlay helper is unavailable')
            # Membership and credential issuance have already succeeded in the
            # service. Reuse only a child this launcher owns for that complete
            # server/project/account identity; title matching alone is unsafe.
            for identity, child in list(self.active.items()):
                if child.process.poll() is not None:
                    if child.process.stdin is not None:
                        try:
                            child.process.stdin.close()
                        except (OSError, ValueError):
                            pass
                    del self.active[identity]
            identity = (self.server_id, project_id, actor_id)
            child = self.active.get(identity)
            if child is not None:
                title = f'GTR Native Overlay [{self.server_id}:{project_id}:{actor_id}]'
                from scriptneko.desktop.windows import _window_with_title, _surface_existing_window
                window = _window_with_title(title, pid=child.process.pid)
                # A newly issued credential cannot renew the token already in
                # another process. Revalidate that child's token (expiry, revoke
                # generation and account stamp) before offering a warm reopen.
                if self.authorize(child.token, project_id) and child.language == language:
                    if hidden:
                        return
                    if window:
                        _surface_existing_window(window)
                    else:
                        # The child is starting or intentionally hidden. Its
                        # authenticated parent is the only writer of this pipe.
                        if child.signal_failed:
                            raise EditError('unavailable', 'Could not reopen the native overlay; restart it')
                        _signal_child(child, b'SHOW\n')
                    return
                if window:
                    from scriptneko.desktop.windows import _close_owned_window
                    _close_owned_window(window)
                else:
                    _signal_child(child, b'CLOSE\n')
                try:
                    # WM_CLOSE uses the renderer's normal close path, retaining
                    # its draft. A replacement must wait for the native lease.
                    child.process.wait(timeout=2)
                except subprocess.TimeoutExpired as error:
                    raise EditError('unavailable', 'Previous native overlay is still closing; try again') from error
                del self.active[identity]
            standby, self.standby = self.standby, None
            if standby is not None and standby.poll() is None:
                child = NativeChild(standby, token, language)
                payload = json.dumps(dict(base=self.base_url(), project_id=project_id,
                                          language=language, token=token, hidden=hidden), ensure_ascii=True).encode('ascii') + b'\n'
                if _signal_child(child, payload):
                    self.active[identity] = child
                    return
            python = Path(sys.executable)
            if python.name.lower() == 'python.exe' and python.with_name('pythonw.exe').is_file():
                python = python.with_name('pythonw.exe')
            try:
                process = subprocess.Popen(
                    [str(python), str(self.helper), '--base', self.base_url(), '--project-id', project_id, '--language', language]
                    + (['--start-hidden'] if hidden else []),
                    cwd=str(self.helper.parent), close_fds=True, stdin=subprocess.PIPE,
                    env=dict(os.environ, SCRIPTNEKO_DEVICE_TOKEN=token, SCRIPTNEKO_DATA_DIR=str(self.data_root),
                             SCRIPTNEKO_NATIVE_LAUNCHED_AT=str(time.monotonic()), SCRIPTNEKO_NATIVE_WARM_PIPE='1'),
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            except OSError as error:
                raise EditError('unavailable', 'Could not start native overlay') from error
            self.processes.append(process)
            self.active[identity] = NativeChild(process, token, language)
            if isinstance(process, _PROCESS_TYPE):
                threading.Thread(target=_reap_control_pipe, args=(process,), daemon=True).start()
