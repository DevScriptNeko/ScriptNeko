"""Exercise a real preloaded Windows child with isolated synthetic data."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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


@unittest.skipUnless(os.name == 'nt', 'Native overlay requires Windows')
class NativePrewarmTests(unittest.TestCase):
    def test_unbound_worker_renders_only_after_authorized_launch(self):
        project, document, server_id = uuid4().hex, str(uuid4()), uuid4().hex
        requests = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_): pass
            def do_GET(self):
                requests.append(self.path)
                if self.headers.get('Authorization') != 'Bearer synthetic-test-token':
                    self.send_error(401); return
                if self.path.endswith('/handshake'):
                    value = dict(success=True, api_version=2, project_id=project,
                                 server_id=server_id, actor_id=1, project_name='Fixture')
                elif '/state' in self.path:
                    value = dict(success=True, index=0, live_index=-1, total=1,
                        spelling=dict(enabled=False, language='', revision='0'*64, dictionaries_generation=0),
                        entry=dict(id=1, revision=0, project_id=project, document_id=document,
                                   source_text='Synthetic source', target_text='Synthetic translation',
                                   speaker='Fixture', file_key='fixture.json', target_locale='pl'))
                elif self.path.endswith('/events'):
                    self.send_response(200); self.send_header('Content-Length', '0'); self.end_headers(); return
                else:
                    self.send_error(404); return
                raw = json.dumps(value).encode()
                self.send_response(200); self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        processes = []
        try:
            with tempfile.TemporaryDirectory(prefix='native-prewarm-') as directory:
                folder = Path(directory)
                ready, prepared, painted = folder/'ready', folder/'prepared', folder/'painted'
                helper = folder/'helper.py'
                source = '''import json, os, sys, tkinter as tk
from pathlib import Path
from unittest.mock import patch
sys.path[:0] = [ROOT + '/src', ROOT]
from scriptneko.desktop.renderer import NativeOverlay
from scriptneko.desktop.launcher import main, prewarm
attributes = tk.Tk.attributes
def invisible(widget, *args):
    if len(args) == 2 and args[0] == '-alpha': args = ('-alpha', 0)
    return attributes(widget, *args)
def run(view):
    def prepared():
        if not view.controller.loaded:
            view.root.after(20, prepared); return
        layers = (view.header_window, view.input_shield, view.source_shield,
                  view.source_divider_window, *view.resize_windows.values(), view.backdrop)
        Path(PREPARED).write_text(json.dumps(dict(hidden=view.hidden, root=view.root.state(),
            layers=[item.state() for item in layers])))
    def check():
        if 'first_text_rendered' not in view.startup.events:
            view.root.after(20, check); return
        Path(PAINTED).write_text(json.dumps(dict(pid=os.getpid(), events=view.startup.events)))
        view.root.after(100, view.close)
    view.root.after(20, prepared)
    view.root.after(20, check)
    view.root.after(25000, view.close)
    view.root.mainloop()
with patch.object(tk.Tk, 'attributes', invisible), patch.object(tk.Toplevel, 'attributes', invisible), \\
     patch.object(tk.Tk, 'focus_force'), patch.object(NativeOverlay, 'run', run):
    if sys.argv[1:] == ['--prewarm']:
        Path(READY).write_text(str(os.getpid()))
        prewarm()
    else: main()
'''
                for marker, value in [('ROOT', ROOT), ('READY', ready), ('PREPARED', prepared), ('PAINTED', painted)]:
                    source = source.replace(marker, repr(str(value)))
                helper.write_text(source, encoding='utf8')
                launcher = NativeLauncher(helper, folder, lambda:f'http://127.0.0.1:{server.server_port}',
                    threading.Event(), threading.RLock(), processes, server_id=server_id, authorize=lambda *_:True)
                def wait(path, timeout=25):
                    deadline = time.monotonic()+timeout
                    while not path.exists() and time.monotonic()<deadline:
                        if processes and processes[-1].poll() is not None:
                            self.fail('Preloaded child exited before rendering')
                        time.sleep(.02)
                    self.assertTrue(path.exists(), f'Missing {path.name}')
                launcher.prewarm(); wait(ready)
                self.assertEqual(requests, [], 'Preloading must not access project data')
                first = processes[0]
                launcher(project, 'synthetic-test-token', 'pl', actor_id=1, hidden=True)
                wait(prepared)
                snapshot = json.loads(prepared.read_text())
                self.assertTrue(snapshot['hidden'])
                self.assertEqual(snapshot['root'], 'withdrawn')
                self.assertTrue(all(state == 'withdrawn' for state in snapshot['layers']))
                started = time.monotonic()
                launcher(project, 'synthetic-test-token', 'pl', actor_id=1)
                wait(painted)
                self.assertEqual(len(processes), 1)
                report = json.loads(painted.read_text())
                self.assertEqual(str(report['pid']), ready.read_text())
                self.assertTrue(any(path.endswith('/handshake') for path in requests))
                print(f'Preloaded first render: {(time.monotonic()-started)*1000:.0f} ms', flush=True)
                print(f"Startup stages: {report['events']}", flush=True)
                self.assertEqual(first.wait(timeout=10), 0)
        finally:
            for process in processes:
                if process.poll() is None:
                    process.terminate(); process.wait(timeout=5)
            server.shutdown(); server.server_close(); thread.join(3)
