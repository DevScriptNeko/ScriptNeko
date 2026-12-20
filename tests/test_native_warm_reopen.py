"""Real owned child, private pipe and hidden Tk surfaces with synthetic data."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from contextlib import nullcontext
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from uuid import uuid4

from scriptneko.adapters.native_launcher import NativeLauncher

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.name == 'nt', 'Owned native process requires Windows')
class WarmReopenTests(unittest.TestCase):
    def test_close_reopen_and_revocation_use_the_owned_child_safely(self):
        project, document, server_id = uuid4().hex, str(uuid4()), uuid4().hex

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                if self.headers.get('Authorization') not in ('Bearer first-test-token', 'Bearer second-test-token'):
                    self.send_error(401); return
                if self.path.endswith('/handshake'):
                    value = dict(success=True, api_version=2, project_id=project, server_id=server_id,
                                 actor_id=1, project_name='Warm fixture')
                elif '/state' in self.path:
                    value = dict(success=True, index=0, live_index=-1, total=1,
                        spelling=dict(enabled=False, language='', revision='0'*64, dictionaries_generation=0),
                        entry=dict(id=1, revision=0, project_id=project, document_id=document,
                                   source_text='Synthetic source', target_text='Synthetic translation',
                                   speaker='Fixture', file_key='fixture.json', target_locale='pl'))
                elif self.path.endswith('/events'):
                    self.send_response(200); self.send_header('Content-Type', 'text/event-stream')
                    self.send_header('Content-Length', '0'); self.end_headers(); return
                else:
                    self.send_error(404); return
                raw = json.dumps(value).encode('utf8')
                self.send_response(200); self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True); server_thread.start()
        processes = []
        temporary = tempfile.TemporaryDirectory(prefix='native-warm-test-')
        self.addCleanup(temporary.cleanup)
        try:
            with nullcontext(temporary.name) as directory:
                folder = Path(directory)
                hidden, reopened, hidden_again = (folder/name for name in ('hidden.json', 'reopened.json', 'hidden-again.json'))
                helper = folder/'helper.py'
                code = '''import json, os, sys, tkinter as tk
from pathlib import Path
from unittest.mock import patch
sys.path[:0] = [ROOT + '/src', ROOT]
from scriptneko.desktop.renderer import NativeOverlay
from scriptneko.desktop.launcher import main
attributes = tk.Tk.attributes
def invisible(widget, *args):
    if len(args) == 2 and args[0] == '-alpha': args = ('-alpha', 0)
    return attributes(widget, *args)
def snapshot(view):
    layers = (view.header_window, view.input_shield, view.source_shield,
              view.source_divider_window, *view.resize_windows.values(), view.backdrop)
    return dict(pid=os.getpid(), root=view.root.state(), hidden=view.hidden,
                layers=[layer.state() for layer in layers], text=view.text())
original = NativeOverlay.reopen
def reopen(view):
    original(view)
    Path(REOPENED).write_text(json.dumps(snapshot(view)), encoding='utf8')
    def hide_again():
        view.close_button.invoke()
        Path(HIDDEN_AGAIN).write_text(json.dumps(snapshot(view)), encoding='utf8')
    view.root.after(100, hide_again)
def run(view):
    def check():
        if 'first_text_rendered' not in view.startup.events:
            view.root.after(20, check); return
        view.replace_text('Unsaved synthetic draft')
        view.controller.dirty = True
        view.controller.save_now = lambda: None
        view.close_button.invoke()
        Path(HIDDEN).write_text(json.dumps(snapshot(view)), encoding='utf8')
    view.root.after(20, check)
    view.root.after(30000, view.close)
    view.root.mainloop()
with patch.object(tk.Tk, 'attributes', invisible), patch.object(tk.Toplevel, 'attributes', invisible), \\
     patch.object(tk.Tk, 'focus_force'), patch.object(NativeOverlay, 'reopen', reopen), \\
     patch.object(NativeOverlay, 'run', run):
    main()
'''
                for marker, value in [('ROOT', str(ROOT)), ('HIDDEN_AGAIN', str(hidden_again)),
                                      ('REOPENED', str(reopened)), ('HIDDEN', str(hidden))]:
                    code = code.replace(marker, repr(value))
                helper.write_text(code, encoding='utf8')
                valid = {'first': True}
                launcher = NativeLauncher(helper, folder, lambda:f'http://127.0.0.1:{server.server_port}',
                    threading.Event(), threading.RLock(), processes, server_id=server_id,
                    authorize=lambda token, _project: token == 'second-test-token' or
                                                      (token == 'first-test-token' and valid['first']))

                def wait(path, timeout=15):
                    deadline = time.monotonic() + timeout
                    while not path.exists() and time.monotonic() < deadline:
                        if processes and processes[-1].poll() is not None:
                            self.fail('Synthetic native child exited before the expected event')
                        time.sleep(.02)
                    self.assertTrue(path.exists(), f'Missing synthetic event: {path.name}')
                    return json.loads(path.read_text(encoding='utf8'))

                launcher(project, 'first-test-token', 'pl', actor_id=1)
                first = processes[0]
                first_hidden = wait(hidden)
                self.assertGreater(first_hidden['pid'], 0)
                self.assertTrue(first_hidden['hidden'])
                self.assertEqual(first_hidden['root'], 'withdrawn')
                self.assertTrue(all(state == 'withdrawn' for state in first_hidden['layers']))
                self.assertEqual(first_hidden['text'], 'Unsaved synthetic draft')
                started = time.monotonic()
                launcher(project, 'second-test-token', 'pl', actor_id=1)
                visible = wait(reopened, timeout=8)
                elapsed = time.monotonic()-started
                self.assertEqual(len(processes), 1)
                # A Windows virtualenv launcher may add a short parent process;
                # the actual Tk owner must nevertheless be the very same child.
                self.assertEqual(visible['pid'], first_hidden['pid'])
                self.assertFalse(visible['hidden'])
                self.assertEqual(visible['root'], 'normal')
                self.assertEqual(visible['text'], 'Unsaved synthetic draft')
                self.assertTrue(wait(hidden_again)['hidden'])
                valid['first'] = False
                launcher(project, 'second-test-token', 'pl', actor_id=1)
                self.assertIsNotNone(first.poll(), 'Revoked hidden child must close before replacement')
                self.assertEqual(len(processes), 2)
                self.assertNotEqual(first.pid, processes[1].pid)
                print(f'Owned warm reopen: {elapsed*1000:.0f} ms', flush=True)
        finally:
            for process in processes:
                if process.poll() is None:
                    try:
                        process.stdin.write(b'CLOSE\n'); process.stdin.flush(); process.wait(timeout=8)
                    except (OSError, ValueError, TimeoutError):
                        process.terminate(); process.wait(timeout=5)
                    except Exception:
                        process.terminate(); process.wait(timeout=5)
            server.shutdown(); server.server_close(); server_thread.join(3)
