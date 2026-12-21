"""Real Windows mapping and CLI startup against a disposable device endpoint."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from scriptneko.desktop.startup import StartupTimings


class StartupTimingsTests(unittest.TestCase):
    def test_diagnostic_has_bounded_monotonic_times_and_no_client_payload(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'startup.json'
            startup = StartupTimings(started='nan', report=path)
            startup.mark('authenticated')
            startup.mark('window_ready')
            startup.mark('authenticated')
            payload = json.loads(path.read_text())
            self.assertEqual(set(payload), {'schema_version', 'elapsed_ms'})
            self.assertEqual(list(payload['elapsed_ms']), ['authenticated', 'window_ready'])
            self.assertGreaterEqual(payload['elapsed_ms']['window_ready'], payload['elapsed_ms']['authenticated'])
            self.assertLess(payload['elapsed_ms']['window_ready'], 1000)


@unittest.skipUnless(sys.platform == 'win32', 'Real Windows/Tk startup')
class NativeStartupTests(unittest.TestCase):
    def test_warm_close_hides_all_surfaces_and_reopen_preserves_the_draft(self):
        import tkinter as tk
        from scriptneko.desktop.renderer import NativeOverlay, OverlayController
        from scriptneko.desktop.drafts import DraftStore
        identity = dict(server_id=uuid4().hex, project_id=uuid4().hex, actor_id=1, project_name='Warm fixture')
        transport = Mock()
        attributes = tk.Tk.attributes
        def invisible(widget, *args):
            if len(args) == 2 and args[0] == '-alpha': args = ('-alpha', 0)
            return attributes(widget, *args)
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(tk.Tk, 'attributes', invisible), \
             patch.object(tk.Toplevel, 'attributes', invisible), \
             patch.object(tk.Tk, 'focus_force'), \
             patch.object(OverlayController, 'start'):
            view = NativeOverlay('http://127.0.0.1:1', identity['project_id'],
                                 transport=transport, identity=identity, preferences_root=Path(folder),
                                 warm_reopen=True)
            try:
                entry = dict(id=1, revision=0, project_id=identity['project_id'], document_id=str(uuid4()),
                             source_text='Synthetic source', target_text='Original', speaker='Fixture')
                view.controller.apply_state(dict(success=True, index=0, total=1, live_index=-1, entry=entry))
                view.replace_text('Unsaved synthetic draft')
                view.controller.dirty = True
                deadline = time.monotonic() + 3
                while view.source_photo is None and time.monotonic() < deadline:
                    view.root.update()
                    time.sleep(.02)
                original_photo = view.source_photo
                self.assertIsNotNone(original_photo)
                geometry = view.root.geometry()
                with patch.object(view.controller, 'save_now'):
                    view.close_button.invoke()
                self.assertTrue(view.hidden)
                self.assertFalse(view.controller.closed)
                self.assertEqual(view.root.state(), 'withdrawn')
                for helper in (view.header_window, view.input_shield, view.source_shield,
                               view.source_divider_window, *view.resize_windows.values(), view.backdrop):
                    self.assertEqual(helper.state(), 'withdrawn')
                self.assertEqual(DraftStore(view.controller.drafts.path).get(1)['content'], 'Unsaved synthetic draft')
                self.assertIsNotNone(view.hide_timer)
                view.source_text = 'Updated while hidden'
                view.changed()
                time.sleep(.04)
                view.root.update()
                self.assertIs(view.source_photo, original_photo)
                view.reopen()
                self.assertFalse(view.hidden)
                self.assertIsNone(view.hide_timer)
                self.assertEqual(view.root.state(), 'normal')
                self.assertEqual(view.root.geometry(), geometry)
                self.assertEqual(view.backdrop.geometry(), geometry)
                self.assertEqual(view.text(), 'Unsaved synthetic draft')
                deadline = time.monotonic() + 3
                while view.source_photo is original_photo and time.monotonic() < deadline:
                    view.root.update()
                    time.sleep(.02)
                self.assertIsNot(view.source_photo, original_photo)
                view.WARM_IDLE_MS = 40
                with patch.object(view.controller, 'save_now'):
                    view.hide()
                deadline = time.monotonic() + 3
                while not view.controller.closed and time.monotonic() < deadline:
                    view.root.update()
                    time.sleep(.01)
                self.assertTrue(view.controller.closed, 'Hidden idle overlay did not exit')
                self.assertEqual(DraftStore(view.controller.drafts.path).get(1)['content'], 'Unsaved synthetic draft')
            finally:
                if not view.controller.closed:
                    view.close()

    def test_gdi_buffer_keeps_rgb_channels_and_transparency_key(self):
        from io import BytesIO
        from PIL import Image
        from scriptneko.desktop.windows import _render_grayscale_text
        ppm, natural_height, overflow = _render_grayscale_text('MMMM', 280, 36,
                                                              '#cc3300', height=80)
        with Image.open(BytesIO(ppm)) as pixels:
            colors = {color for _count, color in pixels.getcolors(280 * 80)}
            self.assertEqual(pixels.size, (280, 80))
            self.assertIn((204, 51, 0), colors)
            self.assertIn((1, 0, 1), colors)
            self.assertNotIn((0, 51, 204), colors)
        self.assertLess(natural_height, 80)
        self.assertFalse(overflow)

    def test_window_lookup_rejects_identical_title_owned_by_another_process(self):
        import tkinter as tk
        from scriptneko.desktop.windows import _window_with_title
        title = 'ScriptNeko startup fixture ' + uuid4().hex
        view = tk.Tk()
        view.withdraw()
        view.attributes('-alpha', 0)
        view.title(title)
        try:
            view.deiconify()
            view.update()
            self.assertIsNone(_window_with_title(title, pid=os.getpid() + 1))
            self.assertIsNotNone(_window_with_title(title, pid=os.getpid()))
        finally:
            view.destroy()

    def test_native_wm_close_retains_unsaved_draft(self):
        import tkinter as tk
        from scriptneko.desktop.renderer import NativeOverlay, OverlayController
        from scriptneko.desktop.windows import _close_owned_window, _window_with_title
        from scriptneko.desktop.drafts import DraftStore
        identity = dict(server_id=uuid4().hex, project_id=uuid4().hex, actor_id=1, project_name='Close fixture')
        class Transport:
            def handshake(self): return identity
            def close(self): pass
        original_attributes = tk.Tk.attributes
        def invisible(widget, *args):
            if len(args) == 2 and args[0] == '-alpha': args = ('-alpha', 0)
            return original_attributes(widget, *args)
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(tk.Tk, 'attributes', invisible), \
             patch.object(tk.Toplevel, 'attributes', invisible), \
             patch.object(tk.Tk, 'focus_force'), \
             patch.object(OverlayController, 'start'):
            view = NativeOverlay('http://127.0.0.1:1', identity['project_id'],
                                 transport=Transport(), preferences_root=Path(folder))
            try:
                view.controller.apply_state(dict(success=True, index=0, total=1, live_index=-1,
                    entry=dict(id=1, revision=0, project_id=identity['project_id'], document_id=str(uuid4()),
                               source_text='Synthetic source', target_text='Original', speaker='Fixture')))
                view.translation.insert('end', ' unsaved')
                view.controller.text_modified()
                draft_path = view.controller.drafts.path
                window = _window_with_title(view.title, pid=os.getpid())
                self.assertIsNotNone(window)
                _close_owned_window(window)
                view.root.update()
                self.assertTrue(view.controller.closed)
                self.assertEqual(DraftStore(draft_path).get(1)['content'], 'Original unsaved')
            finally:
                if not view.controller.closed: view.close()

    def test_all_layers_match_saved_position_before_constructor_returns(self):
        import tkinter as tk
        from scriptneko.desktop.renderer import NativeOverlay, OverlayController
        from scriptneko.desktop.preferences import Preferences
        identity = dict(server_id='startup', project_id='fixture', actor_id=1, project_name='Fixture')
        class Transport:
            def handshake(self):
                return identity
            def close(self):
                pass
        original_attributes = tk.Tk.attributes
        def invisible(widget, *args):
            if len(args) == 2 and args[0] == '-alpha':
                args = ('-alpha', 0)
            return original_attributes(widget, *args)
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(tk.Tk, 'attributes', invisible), \
             patch.object(tk.Toplevel, 'attributes', invisible), \
             patch.object(tk.Tk, 'focus_force'), \
             patch.object(OverlayController, 'start'):
            from scriptneko.desktop.windows import _enable_dpi_awareness
            _enable_dpi_awareness()
            probe = tk.Tk()
            probe.withdraw()
            try:
                dpi = round(probe.winfo_fpixels('1i'))
            finally:
                probe.destroy()
            Preferences(identity, root=folder).save({'geometry': '520x300+402+315', 'geometry_dpi': dpi})
            view = NativeOverlay('http://127.0.0.1:1', 'fixture', transport=Transport(),
                                 preferences_root=Path(folder))
            try:
                # No update(), delayed sync or drag may be needed after return.
                self.assertEqual(view.root.geometry(), '520x300+402+315')
                self.assertEqual(view.backdrop.geometry(), view.root.geometry())
                for helper in (view.header_window, *view.resize_windows.values(),
                               view.input_shield, view.source_shield, view.source_divider_window):
                    self.assertEqual(helper.state(), 'normal')
                    self.assertEqual(helper.geometry(), view.helper_geometries[helper])
                self.assertEqual((view.input_shield.winfo_x(), view.input_shield.winfo_y()),
                                 (view.translation_container.winfo_rootx(), view.translation_container.winfo_rooty()))
                self.assertEqual((view.source_shield.winfo_x(), view.source_shield.winfo_y()),
                                 (view.source_container.winfo_rootx(), view.source_container.winfo_rooty()))
                self.assertEqual((view.source_divider_window.winfo_x(), view.source_divider_window.winfo_y()),
                                 (view.source_divider.winfo_rootx(), view.source_divider.winfo_rooty()))
            finally:
                view.close()

    def test_cli_uses_one_handshake_and_reports_first_dialogue_pixels(self):
        from collections import Counter
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        root = Path(__file__).resolve().parents[1]
        project, document, server_id = uuid4().hex, str(uuid4()), uuid4().hex
        requests = Counter()
        class DeviceHandler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass
            def do_GET(self):
                requests[self.path.rsplit('/', 1)[-1]] += 1
                if self.headers.get('Authorization') != 'Bearer synthetic-startup-only':
                    self.send_error(401)
                    return
                if self.path.endswith('/handshake'):
                    payload = dict(success=True, api_version=2, project_id=project,
                                   server_id=server_id, actor_id=1, project_name='Startup fixture')
                elif self.path.endswith('/state'):
                    payload = dict(success=True, index=0, live_index=-1, total=1,
                        spelling=dict(enabled=False, language='', revision='0' * 64,
                                      dictionaries_generation=0),
                        entry=dict(id=1, revision=0, project_id=project, document_id=document,
                                   source_text='Synthetic source', target_text='Synthetic translation',
                                   speaker='Fixture', file_key='fixture.json', target_locale='pl'))
                elif self.path.endswith('/events'):
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/event-stream')
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                else:
                    self.send_error(404)
                    return
                raw = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
        server = ThreadingHTTPServer(('127.0.0.1', 0), DeviceHandler)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            helper, report = directory / 'probe.py', directory / 'timings.json'
            helper.write_text('''import json, sys, tkinter as tk
from unittest.mock import patch
sys.path[:0] = [SOURCE, ROOT]
from scriptneko.desktop.renderer import NativeOverlay
from scriptneko.desktop.launcher import main
attributes = tk.Tk.attributes
def invisible(widget, *args):
    if len(args) == 2 and args[0] == '-alpha': args = ('-alpha', 0)
    return attributes(widget, *args)
def run(view):
    def check():
        if 'first_text_rendered' in view.startup.events:
            print(json.dumps({'geometry': view.root.geometry(), 'backdrop': view.backdrop.geometry(),
                'source_pixels': view.source_photo is not None, 'target_pixels': view.translation_photo is not None}))
            view.close()
        else: view.root.after(5, check)
    view.root.after(5, check)
    view.root.after(10000, view.close)
    view.root.mainloop()
with patch.object(tk.Tk, 'attributes', invisible), patch.object(tk.Toplevel, 'attributes', invisible), patch.object(tk.Tk, 'focus_force'), patch.object(NativeOverlay, 'run', run):
    main()
'''.replace('SOURCE', repr(str(root / 'src'))).replace('ROOT', repr(str(root))), encoding='utf-8')
            started = time.monotonic()
            process = subprocess.run([sys.executable, str(helper), '--base',
                f'http://127.0.0.1:{server.server_port}', '--project-id', project,
                '--language', 'pl', '--startup-report', str(report)],
                env=dict(os.environ, SCRIPTNEKO_DEVICE_TOKEN='synthetic-startup-only',
                         SCRIPTNEKO_DATA_DIR=folder, SCRIPTNEKO_NATIVE_LAUNCHED_AT=str(started)),
                capture_output=True, text=True, timeout=20)
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assertTrue(process.stdout.strip(), 'Native startup did not render: ' + process.stderr)
            result = json.loads(process.stdout)
            self.assertEqual(result['geometry'], result['backdrop'])
            self.assertTrue(result['source_pixels'] and result['target_pixels'])
            self.assertEqual(requests['handshake'], 1)
            timings = json.loads(report.read_text())['elapsed_ms']
            self.assertLess(timings['authenticated'], timings['window_ready'])
            self.assertLess(timings['window_ready'], timings['first_state_received'])
            self.assertLess(timings['first_state_received'], timings['first_text_rendered'])
            print('Native CLI startup fixture (ms):', json.dumps(timings))


if __name__ == '__main__':
    unittest.main()
