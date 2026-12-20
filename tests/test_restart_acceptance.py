"""Real argument roundtrip and cleanup of descendants whose parent already exited."""
import errno
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from verify_restart import process_tree, verify, verify_port_released


class RestartAcceptanceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='restart acceptance ')
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def await_file(self, path):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if path.exists():
                try:
                    return json.loads(path.read_text(encoding='utf-8'))
                except ValueError:
                    pass
            time.sleep(.02)
        self.fail('Synthetic child did not publish its result')

    def test_exec_preserves_spaces_quotes_unicode_empty_and_trailing_slashes(self):
        script, output = self.directory / 'argument probe.py', self.directory / 'result.json'
        script.write_text('import json,sys; from pathlib import Path; '
            'Path(sys.argv[1]).write_text(json.dumps(sys.argv[2:]),encoding="utf-8")', encoding='utf-8')
        arguments = ['with spaces', 'quote"inside', '', 'trailing space \\', 'Zażółć & $()']
        program = ('import sys; from scriptneko.adapters.process_control import _exec_source; '
                   'sys.argv=sys.argv[1:]; _exec_source()')
        # exec can outlive its immediate parent; no disposable log handle is
        # needed for this probe, whose result is an explicitly closed JSON file.
        with open(os.devnull, 'wb') as log:
            with process_tree(sys.executable, [sys.executable, '-I', '-c', program, str(script), str(output), *arguments],
                              cwd=ROOT, env=os.environ.copy(), log=log):
                self.assertEqual(self.await_file(output), arguments)

    def test_cleanup_reaches_child_after_original_parent_exits(self):
        output = self.directory / 'listener.json'
        child = ('import json,socket,sys,time; from pathlib import Path; '
                 's=socket.socket(); s.bind(("127.0.0.1",0)); s.listen(); '
                 'Path(sys.argv[1]).write_text(json.dumps(s.getsockname()[1])); time.sleep(60)')
        parent = ('import subprocess,sys; '
                  'subprocess.Popen([sys.executable,"-I","-c",sys.argv[1],sys.argv[2]],stdin=subprocess.DEVNULL)')
        with (self.directory / 'process.log').open('wb') as log:
            with process_tree(sys.executable, [sys.executable, '-I', '-c', parent, child, str(output)],
                              cwd=ROOT, env=os.environ.copy(), log=log) as process:
                port = self.await_file(output)
                self.assertEqual(process.wait(timeout=10), 0)
                with socket.socket() as blocked:
                    with self.assertRaises(OSError):
                        blocked.bind(('127.0.0.1', port))
            deadline = time.monotonic() + 5
            while True:
                try:
                    with socket.socket() as released:
                        released.bind(('127.0.0.1', port))
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        self.fail('Owned descendant survived cleanup')
                    time.sleep(.02)

    def test_existing_output_is_never_adopted_or_overwritten(self):
        marker = self.directory / 'receipt.json'
        marker.write_bytes(b'keep existing report')
        with self.assertRaises(FileExistsError):
            verify(ROOT, self.directory, 'source')
        self.assertEqual(marker.read_bytes(), b'keep existing report')
        self.assertEqual(list(self.directory.iterdir()), [marker])

    def test_port_probe_rejects_a_live_listener(self):
        with socket.socket() as listener:
            # Even a reusable listener must not be mistaken for successful cleanup.
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            port = listener.getsockname()[1]
            with self.assertRaises(OSError):
                verify_port_released(port)
        verify_port_released(port)

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux TCP TIME_WAIT semantics')
    def test_port_probe_accepts_time_wait_after_listener_stops(self):
        with socket.socket() as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            port = listener.getsockname()[1]
            with socket.create_connection(('127.0.0.1', port), timeout=2) as client:
                connection, _ = listener.accept()
                with connection:
                    connection.shutdown(socket.SHUT_WR)
                    self.assertEqual(client.recv(1), b'')
            with self.assertRaises(OSError):
                verify_port_released(port)
        # Prove the fixture retained TIME_WAIT: the previous probe fails here.
        with socket.socket() as old_probe:
            with self.assertRaises(OSError) as error:
                old_probe.bind(('127.0.0.1', port))
        self.assertEqual(error.exception.errno, errno.EADDRINUSE)
        verify_port_released(port)
