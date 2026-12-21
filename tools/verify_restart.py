"""Real restart acceptance against installed code, using only NEW synthetic data."""
import argparse
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import subprocess
import sys
import time

import requests

ROOT = Path(__file__).resolve().parents[1]


class WindowsTree:
    """Contain replacements even after an ancestor exits during Windows execv."""
    def __init__(self):
        class Limits(ctypes.Structure):
            _fields_ = [('process_time', ctypes.c_int64), ('job_time', ctypes.c_int64),
                        ('flags', wintypes.DWORD), ('minimum', ctypes.c_size_t),
                        ('maximum', ctypes.c_size_t), ('active', wintypes.DWORD),
                        ('affinity', ctypes.c_size_t), ('priority', wintypes.DWORD),
                        ('scheduling', wintypes.DWORD)]
        class Extended(ctypes.Structure):
            _fields_ = [('basic', Limits), ('io', ctypes.c_uint64 * 6),
                        ('memory', ctypes.c_size_t * 4)]
        class Accounting(ctypes.Structure):
            _fields_ = [('times', ctypes.c_int64 * 4), ('faults', wintypes.DWORD),
                        ('total', wintypes.DWORD), ('active', wintypes.DWORD), ('terminated', wintypes.DWORD)]
        self.accounting = Accounting
        self.api = ctypes.WinDLL('kernel32', use_last_error=True)
        for name, args, result in [
            ('CreateJobObjectW', [ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE),
            ('SetInformationJobObject', [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD], wintypes.BOOL),
            ('OpenProcess', [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
            ('AssignProcessToJobObject', [wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
            ('TerminateJobObject', [wintypes.HANDLE, wintypes.UINT], wintypes.BOOL),
            ('QueryInformationJobObject', [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                           wintypes.DWORD, ctypes.c_void_p], wintypes.BOOL),
            ('CloseHandle', [wintypes.HANDLE], wintypes.BOOL),
        ]:
            function = getattr(self.api, name)
            function.argtypes, function.restype = args, result
        self.handle = self.api.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = Extended()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self.api.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.get_last_error()
            self.close()
            raise ctypes.WinError(error)

    def assign(self, pid):
        process = self.api.OpenProcess(0x0101, False, pid)  # SET_QUOTA | TERMINATE
        if not process:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not self.api.AssignProcessToJobObject(self.handle, process):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            self.api.CloseHandle(process)

    def close(self):
        if self.handle:
            try:
                if not self.api.TerminateJobObject(self.handle, 1):
                    raise ctypes.WinError(ctypes.get_last_error())
                deadline = time.monotonic() + 10
                while True:
                    state = self.accounting()
                    if not self.api.QueryInformationJobObject(self.handle, 1, ctypes.byref(state), ctypes.sizeof(state), None):
                        raise ctypes.WinError(ctypes.get_last_error())
                    if not state.active:
                        break
                    if time.monotonic() >= deadline:
                        raise TimeoutError('Owned Windows process tree did not terminate')
                    time.sleep(.02)
            finally:
                self.api.CloseHandle(self.handle)
                self.handle = None


@contextmanager
def process_tree(python, command, *, cwd, env, log):
    # Gate child creation until the wrapper belongs to our job/process group.
    wrapper = ('import subprocess,sys; token=sys.stdin.buffer.read(1); '
               'sys.exit(subprocess.call(sys.argv[1:],stdin=subprocess.DEVNULL) if token==b"1" else 1)')
    tree = WindowsTree() if os.name == 'nt' else None
    process = None
    try:
        process = subprocess.Popen([str(python), '-I', '-c', wrapper, *command], cwd=cwd, env=env,
            stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
            start_new_session=os.name != 'nt')
        if tree:
            tree.assign(process.pid)
        process.stdin.write(b'1')
        process.stdin.flush()
        yield process
    finally:
        if tree:
            tree.close()
        elif process:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if process:
            if process.stdin:
                process.stdin.close()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)


def verify_port_released(port):
    """Require a new listener, respecting each platform's TIME_WAIT semantics."""
    with socket.socket() as address:
        # POSIX Waitress uses REUSEADDR to restart across old TCP connections.
        # Windows needs exclusivity: REUSEADDR there could hide a live server.
        option = socket.SO_EXCLUSIVEADDRUSE if os.name == 'nt' else socket.SO_REUSEADDR
        address.setsockopt(socket.SOL_SOCKET, option, 1)
        address.bind(('127.0.0.1', port))
        address.listen(1)


# Use the installed package in a separate interpreter. Only lock contention
# may be transient. Never print child stderr, credentials or command arguments.
LEASE_PROBE = """
import errno, sys
from scriptneko.bootstrap.locking import DataDirectoryBusy, DataDirectoryLock
try:
    with DataDirectoryLock(sys.argv[1]):
        pass
except DataDirectoryBusy as exc:
    if getattr(exc.__cause__, 'errno', None) in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EACCES):
        sys.exit(75)
    raise
"""


def verify_cleanup(python, data, port, *, cwd, env, timeout=5):
    """Wait for both resources after signalling the owned process tree."""
    # On POSIX wait() reaps the wrapper. Its descendants can still hold the
    # lease or the listening socket after killpg() has returned.
    deadline = time.monotonic() + timeout
    attempts = 0
    while True:
        attempts += 1
        probe = subprocess.run([str(python), '-I', '-c', LEASE_PROBE, str(data)],
                               cwd=cwd, env=env, capture_output=True, timeout=10)
        if probe.returncode == 0:
            try:
                verify_port_released(port)
                return attempts
            except OSError as error:
                if error.errno != errno.EADDRINUSE:
                    raise
                pending = 'listener'
        elif probe.returncode == 75:
            pending = 'data-directory lock'
        else:
            probe.check_returncode()
        if time.monotonic() >= deadline:
            raise TimeoutError('Owned server still holds the ' + pending)
        time.sleep(.05)


def verify(release, output, launcher, profile='local'):
    release, output = Path(release).resolve(), Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    result = {'status': 'failed', 'platform': sys.platform, 'launcher': launcher, 'profile': profile, 'steps': []}
    python = release / ('.venv/Scripts/python.exe' if os.name == 'nt' else '.venv/bin/python')
    environment = {k: v for k, v in os.environ.items() if not k.upper().startswith(('PYTHON', 'SCRIPTNEKO_', 'UV_'))}
    environment['PYTHONIOENCODING'] = 'utf-8'
    data = output / 'synthetic data'
    data.mkdir()
    (data / 'config.json').write_text('{"PLUGINS":{"gemini":{"enabled":false}}}', encoding='utf-8')
    password = secrets.token_urlsafe(32)
    bootstrap = ('import json,sys; from pathlib import Path; '
                 'sys.path.insert(0,str(Path(sys.argv[1])/"tools")); '
                 'from bootstrap_admin import bootstrap; bootstrap("restart-fixture",json.load(sys.stdin),sys.argv[2])')
    try:
        if profile not in {'local', 'team'} or launcher not in {'source', 'powershell'}:
            raise ValueError('Unsupported profile or launcher')
        result['source_hashes'] = {name: hashlib.sha256((release / name).read_bytes()).hexdigest() for name in (
            'Start.ps1', 'app.py', 'src/scriptneko/bootstrap/cli.py', 'src/scriptneko/adapters/process_control.py')}
        if (release / 'RELEASE.json').exists():
            sys.path.insert(0, str(ROOT / 'tools'))
            try:
                from verify_installation import verify_package
                result['release'] = verify_package(release)
            finally:
                sys.path.pop(0)
        if launcher == 'powershell' and os.name != 'nt':
            raise ValueError('PowerShell launcher requires Windows')
        subprocess.run([str(python), '-I', '-c', bootstrap, str(release), str(data)],
            input=json.dumps(password), text=True, capture_output=True, cwd=release, env=environment, timeout=30, check=True)
        with socket.socket() as address:
            address.bind(('127.0.0.1', 0))
            port = address.getsockname()[1]
        base = f'http://127.0.0.1:{port}'
        if launcher == 'powershell':
            command = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                       str(release / 'Start.ps1'), '-DataDir', str(data), '-Port', str(port), '-Profile', profile]
        else:
            command = [str(python), str(release / 'app.py'), '--data-dir', str(data), '--port', str(port), '--profile', profile]
        with (output / 'server.log').open('xb') as log, requests.Session() as client:
            client.trust_env = False
            with process_tree(python, command, cwd=release, env=environment, log=log) as launched:
                def ready(previous=None):
                    deadline = time.monotonic() + 45
                    observation = {}
                    while time.monotonic() < deadline:
                        observation['launcher_exit'] = launched.poll()
                        try:
                            path = '/api/v1/operations/process' if previous else '/healthz'
                            response = client.get(base + path, timeout=2)
                            observation['http'] = response.status_code
                            if response.status_code == 200:
                                state = response.json()
                                observation['ready'] = state.get('ready')
                                observation['same_instance'] = state.get('instance_id') == previous if previous else None
                                observation['restart'] = state.get('restart')
                                if (not previous and state.get('status') == 'ready') or (
                                    previous and state.get('ready') and state.get('instance_id') != previous):
                                    return state
                        except (requests.RequestException, ValueError):
                            observation['http'] = 'unavailable'
                        time.sleep(.2)
                    result['last_observation'] = observation
                    raise TimeoutError('Synthetic process did not become ready')
                ready()
                result['steps'].append('startup')
                page = client.get(base + '/login', timeout=5)
                token = re.search(r'name="csrf-token" content="([^"]+)"', page.text).group(1)
                client.headers.update({'X-CSRF-Token': token, 'Origin': base})
                response = client.post(base + '/api/v1/session/login',
                    json={'username': 'restart-fixture', 'password': password, 'challenges': {}}, timeout=10)
                assert response.status_code == 200 and response.json()['success']
                page = client.get(base + '/', timeout=5)
                token = re.search(r'name="csrf-token" content="([^"]+)"', page.text).group(1)
                client.headers['X-CSRF-Token'] = token
                result['steps'].append('real_login')
                for _ in range(2):
                    before = client.get(base + '/api/v1/operations/process', timeout=5).json()
                    assert before['ready'] and before['restart_available']
                    command_body = {'instance_id': before['instance_id'], 'operation_id': secrets.token_hex(16)}
                    response = client.post(base + '/api/v1/operations/restart', json=command_body, timeout=5)
                    assert response.status_code == 200 and response.json()['state'] == 'accepted'
                    ready(before['instance_id'])
                    # Original cookie remains valid, and old commands cannot reboot the replacement.
                    response = client.post(base + '/api/v1/operations/restart', json=command_body, timeout=5)
                    assert response.status_code == 409
                    result['steps'].append('restart_ready_session_and_old_command_fence')
        result['cleanup_attempts'] = verify_cleanup(python, data, port, cwd=release, env=environment)
        result['steps'].append('process_tree_cleanup_and_lease_release')
        result['status'] = 'passed'
    except Exception as error:
        result['error_type'] = type(error).__name__
        if isinstance(error, subprocess.CalledProcessError):
            result['child_exit_code'] = error.returncode
        if isinstance(error, TimeoutError) and str(error).startswith('Owned server still holds the '):
            result['cleanup_busy'] = str(error).removeprefix('Owned server still holds the ')
    finally:
        (output / 'receipt.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', type=Path, default=ROOT)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--launcher', choices=('source', 'powershell'), default='source')
    parser.add_argument('--profile', choices=('local', 'team'), default='local')
    args = parser.parse_args()
    receipt = verify(args.release, args.output, args.launcher, args.profile)
    print(json.dumps(receipt, indent=2))
    raise SystemExit(0 if receipt['status'] == 'passed' else 1)
