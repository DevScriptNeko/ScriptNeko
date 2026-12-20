"""Windows Tk + real Local Device HTTP, persistence, SSE and server restarts.

Only window presentation is suppressed. No game, global preferences or existing
installation is used. Widget input is programmatic, not a visual desktop audit.
"""
from contextlib import ExitStack, closing
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'tools'), str(ROOT)]
from bootstrap_admin import bootstrap
from verify_restart import process_tree
from verify_team_tls import wait_port_released
from scriptneko import create_app
from scriptneko.services.edits import Actor
from scriptneko.desktop.drafts import DraftStore
from scriptneko.desktop.transport import NativeTransport
from fixture_data import FixtureData


@unittest.skipUnless(os.name == 'nt', 'Real Windows Tk and GDI workflow')
class NativeWorkflowTests(unittest.TestCase):
    def test_real_launcher_accepts_project_id_and_preserves_preference_identity(self):
        import threading
        from scriptneko.adapters.native_launcher import NativeLauncher
        from scriptneko.desktop.preferences import Preferences
        result = self.directory / 'launcher-result.json'
        helper = self.directory / 'launch_probe.py'
        helper.write_text('''import json, sys, tkinter as tk
from pathlib import Path
from unittest.mock import patch
sys.path[:0] = [ROOT + '/src', ROOT]
from scriptneko.desktop.renderer import NativeOverlay
from scriptneko.desktop.launcher import main
original = NativeOverlay.run
def run(view):
    Path(RESULT).write_text(json.dumps({'path': str(view.preferences.path), 'title': view.title}))
    view.root.after(200, view.close)
    original(view)
with patch.object(tk.Tk, 'deiconify'), patch.object(tk.Toplevel, 'deiconify'), patch.object(NativeOverlay, '_raise_layers'), patch.object(NativeOverlay, 'run', run):
    main()
'''.replace('ROOT', repr(str(ROOT))).replace('RESULT', repr(str(result))), encoding='utf-8')
        processes = []
        launcher = NativeLauncher(helper, self.data, lambda:self.base,
                                  threading.Event(), threading.RLock(), processes,
                                  server_id=self.client.identity['server_id'], authorize=lambda *_:True)
        launcher(self.project_id, self.token, 'pl', actor_id=self.client.identity['actor_id'])
        process = processes[0]
        try:
            self.assertEqual(process.wait(timeout=25), 0)
            payload = json.loads(result.read_text())
            self.assertEqual(payload['path'], str(Preferences(self.client.identity, root=self.data).path))
            self.assertIn(self.project_id, payload['title'])
            self.assertNotIn(self.token, payload['title'])
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)

    def setUp(self):
        self.resources = ExitStack()
        self.addCleanup(self.resources.close)
        self.directory = Path(self.resources.enter_context(tempfile.TemporaryDirectory(prefix='native workflow ')))
        self.data = self.directory / 'data'
        (self.data / 'game_templates').mkdir(parents=True)
        (self.data / 'config.json').write_text(json.dumps({'PLUGINS': {'gemini': {'enabled': False}}}))
        (self.data / 'game_templates/qa.json').write_text(json.dumps({'schema_version': 2,
            'name': 'qa', 'description': 'Synthetic', 'file_extension': '.json', 'template_type': 'json',
            'config': {'mapping': {'records': ['entries', {'each': True}], 'id': {'mode': 'field', 'value': {'pointer': '/id'}}, 'sources': [{'pointer': '/text'}]}},
        }))
        uid = bootstrap('native-qa', secrets.token_urlsafe(32), self.data)
        app = create_app(self.data, environ={})
        runtime = app.extensions['scriptneko']
        try:
            with runtime.context():
                runtime.projects.create(uid, {'folder': 'Synthetic', 'name': 'Native workflow',
                                             'templates': ['qa']})
                units = [{'unit_id': str(i), 'source_text': f'Synthetic source {i}',
                          'speaker': 'QA', 'order': i} for i in range(2)]
                self.source = self.data / 'projects/Synthetic/dialogue.json'
                self.source.write_text(json.dumps({'entries': [{'id': u['unit_id'], 'text': u['source_text']} for u in units]}))
                self.source_bytes = self.source.read_bytes()
                self.project_id, document_id = FixtureData(runtime.paths.database).document('Synthetic', 'dialogue.json')
                runtime.editing.import_units(Actor(uid), self.project_id, document_id, units)
                for entry in runtime.editing.entries(self.project_id):
                    runtime.edits.update_entry(Actor(uid), entry['project_id'], entry['document_id'], entry['id'],
                        dict(expected_revision=entry['revision'], operation_id=secrets.token_hex(16),
                             changes={'target_text': 'Initial ' + entry['unit_id']}))
                self.token = runtime.device_credentials.issue(uid, self.project_id, 'native')
        finally:
            runtime.close()
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            self.port = listener.getsockname()[1]
        self.base = f'http://127.0.0.1:{self.port}'
        self.server = ExitStack()
        # A child process may retain its inherited Windows log handle briefly.
        # Let the OS remove the log on last close, outside the data tree, and
        # stop the server before closing the parent's handle (ExitStack is LIFO).
        self.log = self.resources.enter_context(tempfile.TemporaryFile(mode='w+b'))
        self.resources.callback(self.stop_server)
        self.start_server()
        self.client = NativeTransport(self.base, self.project_id, self.token)
        self.client.handshake()
        self.resources.callback(self.client.close)
        self.views = []
        self.callback_errors = []
        self.resources.enter_context(patch('threading.excepthook',
            side_effect=lambda error: self.callback_errors.append((error.exc_type, error.exc_value, error.exc_traceback))))
        self.resources.callback(self.close_views)

    def start_server(self):
        environment = {k: v for k, v in os.environ.items() if not k.upper().startswith(('PYTHON', 'SCRIPTNEKO_'))}
        command = [sys.executable, str(ROOT / 'app.py'), '--data-dir', str(self.data),
                   '--host', '127.0.0.1', '--port', str(self.port), '--profile', 'local']
        process = self.server.enter_context(process_tree(sys.executable, command, cwd=ROOT, env=environment, log=self.log))
        with requests.Session() as client:
            client.trust_env = False
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                self.assertIsNone(process.poll(), 'Fixture server exited')
                try:
                    response = client.get(self.base + '/healthz', timeout=1)
                    if response.status_code == 200 and response.json()['status'] == 'ready':
                        return
                except requests.RequestException:
                    pass
                time.sleep(.05)
        self.fail('Fixture server did not start')

    def stop_server(self):
        self.server.close()
        wait_port_released(self.port)

    def close_views(self):
        for view in self.views:
            if not view.controller.closed:
                view.close()

    def open_view(self):
        import tkinter as tk
        from scriptneko.desktop.renderer import NativeOverlay
        # Real Tk interpreter/widgets/timers/GDI; suppress only presentation and
        # foreground changes so automated tests never cover the user's desktop.
        with patch.object(tk.Tk, 'deiconify'), patch.object(tk.Toplevel, 'deiconify'), \
             patch.object(tk.Tk, 'focus_force'), patch.object(NativeOverlay, '_raise_layers'):
            view = NativeOverlay(self.base, self.project_id, self.token, preferences_root=self.directory / 'preferences')
        self.views.append(view)
        view.root.report_callback_exception = lambda *error: self.callback_errors.append(error)
        self.wait(lambda: view.controller.loaded and view.controller.entry is not None)
        return view

    def wait(self, condition, timeout=10):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for view in self.views:
                if not view.controller.closed:
                    view.root.update()
            if self.callback_errors:
                error = self.callback_errors[0]
                raise error[1].with_traceback(error[2])
            if condition():
                return
            time.sleep(.01)
        self.fail('Native workflow condition timed out')

    def edit(self, view, text):
        view.translation.delete('1.0', 'end')
        view.translation.insert('1.0', text)
        # Tk's real <<Modified>> binding must schedule the 650ms autosave.
        self.wait(lambda: view.controller.dirty)

    def state(self, index=0):
        return self.client.request('/state?index=' + str(index))['entry']

    def close_view(self, view):
        started = time.monotonic()
        view.close_button.invoke()
        self.assertTrue(view.controller.closed)
        self.assertLess(time.monotonic() - started, .8)
        # Tcl outlives the destroyed root until the Python wrapper is collected.
        # Dangling callbacks must not fire when another Tk window pumps events.
        self.assertFalse(view.root.tk.call('after', 'info'))

    def remote_save(self, text, index=0):
        entry = self.state(index)
        return self.client.save(dict(id=entry['id'], project_id=entry['project_id'], document_id=entry['document_id'],
            content=text, expected_revision=entry['revision'], operation_id=secrets.token_hex(16)))

    def test_autosave_sse_theme_navigation_close_and_reopen(self):
        view = self.open_view()
        self.wait(lambda: view.controller.connected)
        initial = view.controller.entry.copy()
        text = 'Zażółć gęślą jaźń 🐈\nDrugi wiersz <literal>.'
        self.edit(view, text)
        view.gear_button.invoke()
        self.assertTrue(view.settings_visible)
        view.native_theme_picker.set('Neko Light (neko-light)')
        view.native_theme_picker.event_generate('<<ComboboxSelected>>')
        view.root.update()
        self.assertEqual(view.settings['native_theme'], 'neko-light')
        self.assertEqual(view.text(), text)
        self.assertEqual(view.backdrop.cget('bg'), view.theme_registry.themes['neko-light'].values['background'])
        view.font_size_var.set(20)
        view._apply_settings()
        view.settings_done_button.invoke()
        self.assertFalse(view.settings_visible)
        self.wait(lambda: not view.controller.dirty and not view.controller.pending)
        saved = self.state()
        self.assertEqual((saved['target_text'], saved['revision']), (text, initial['revision'] + 1))
        self.assertIsNone(view.controller.drafts.get(initial['id']))
        self.assertTrue(self.remote_save('Zmiana z drugiego klienta')['success'])
        self.wait(lambda: view.text() == 'Zmiana z drugiego klienta')
        view.next_button.invoke()
        self.wait(lambda: view.controller.index == 1 and view.text() == 'Initial 1')
        second_id = view.controller.entry['id']
        self.edit(view, '')  # An intentional blank target must survive export and reopen.
        self.wait(lambda: not view.controller.dirty)
        # Native navigation intentionally lists translated hook pairs only.
        # Verify the saved blank by stable ID, not a now-compacted hook index.
        with closing(sqlite3.connect((self.data / 'translator.db').as_uri() + '?mode=ro', uri=True)) as connection:
            self.assertEqual(connection.execute('SELECT target_text FROM translator_editor_entries WHERE id=?',
                                                (second_id,)).fetchone()[0], '')
        self.wait(lambda: view.controller.index == 0 and view.text() == 'Zmiana z drugiego klienta')
        self.close_view(view)
        reopened = self.open_view()
        self.assertEqual(reopened.text(), 'Zmiana z drugiego klienta')
        self.assertEqual(reopened.settings['native_theme'], 'neko-light')
        self.assertEqual(reopened.font_size_var.get(), 20)
        self.assertEqual(self.source.read_bytes(), self.source_bytes)
        exported = self.data / 'projects/Synthetic/output/dialogue.json'
        self.wait(lambda: exported.exists() and json.loads(exported.read_text(encoding='utf-8'))['entries'][1]['text'] == '')
        self.assertFalse(self.callback_errors)

    def test_offline_draft_close_server_restart_reopen_and_retry(self):
        view = self.open_view()
        initial = view.controller.entry.copy()
        self.stop_server()
        self.edit(view, 'Szkic offline — ocalał po zamknięciu')
        self.wait(lambda: not view.controller.pending and view.status_label.cget('text') == view.tr('native.saveFailed'))
        draft = DraftStore(view.controller.drafts.path).get(initial['id'])
        operation = draft['request']['operation_id']
        self.close_view(view)
        self.assertEqual(DraftStore(view.controller.drafts.path).get(initial['id'])['request']['operation_id'], operation)
        self.start_server()
        reopened = self.open_view()
        self.assertEqual(reopened.text(), draft['content'])
        self.assertTrue(reopened.controller.dirty)
        self.assertEqual(self.state()['target_text'], initial['target_text'])
        reopened.save_now()
        self.wait(lambda: not reopened.controller.dirty)
        saved = self.state()
        self.assertEqual((saved['target_text'], saved['revision']), (draft['content'], initial['revision'] + 1))
        self.assertIsNone(DraftStore(reopened.controller.drafts.path).get(initial['id']))

    def test_committed_but_lost_ack_reopens_and_replays_same_receipt(self):
        view = self.open_view()
        initial = view.controller.entry.copy()
        real_save = view.transport.save

        def lose_ack(command):
            result = real_save(command)
            self.assertTrue(result['success'])
            raise OSError('Synthetic connection loss after the real server committed')

        with patch.object(view.transport, 'save', side_effect=lose_ack):
            self.edit(view, 'Zapis zatwierdzony, odpowiedź utracona')
            self.wait(lambda: not view.controller.pending and view.status_label.cget('text') == view.tr('native.saveFailed'))
        persisted = self.state()
        self.assertEqual(persisted['revision'], initial['revision'] + 1)
        pending = DraftStore(view.controller.drafts.path).get(initial['id'])['request']
        self.close_view(view)
        reopened = self.open_view()
        self.assertTrue(reopened.controller.dirty)
        self.assertEqual(reopened.controller.drafts.get(initial['id'])['request'], pending)
        # A lost ACK must replay its receipt, not open a spurious conflict dialog.
        with patch.object(reopened, 'conflict', side_effect=AssertionError('Receipt replay prompted a conflict')):
            reopened.save_now()
            self.wait(lambda: not reopened.controller.dirty)
        self.assertEqual(self.state()['revision'], persisted['revision'])
        self.assertEqual(self.state()['target_text'], pending['content'])


if __name__ == '__main__':
    unittest.main()
