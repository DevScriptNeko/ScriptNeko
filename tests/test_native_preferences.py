"""Explicit native imports survive interruption without replacing local work."""

from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from scriptneko.desktop.drafts import DraftStore
from scriptneko.desktop.controller import OverlayController
from scriptneko.desktop.preferences import Preferences


class PreferencesImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'old.json'
        self.source.write_text('{"font_size":19}', encoding='utf-8')
        self.drafts = self.source.with_suffix('.drafts.json')
        self.drafts.write_text('{"8":{"content":"Szkic"}}', encoding='utf-8')
        self.identity = dict(server_id='server', project_id='project', actor_id=1)
        self.preferences = Preferences(self.identity, root=self.root)

    def interrupt(self):
        import os
        link = os.link

        def fail(source, target):
            if target == self.preferences.path:
                raise OSError('Synthetic disk failure')
            link(source, target)

        with patch('scriptneko.desktop.preferences.os.link', side_effect=fail):
            with self.assertRaises(OSError):
                self.preferences.import_legacy(self.source)

    def test_interrupted_pair_blocks_normal_use_then_retries_same_source(self):
        original = (self.source.read_bytes(), self.drafts.read_bytes())
        self.interrupt()
        self.assertFalse(self.preferences.path.exists())
        self.assertTrue(self.preferences.path.with_suffix('.drafts.json').exists())
        restarted = Preferences(self.identity | {'project_name':'Renamed'}, root=self.root)
        for action in (restarted.ensure_ready, lambda: restarted.load({}), lambda: restarted.save({})):
            with self.assertRaisesRegex(ValueError, 'Unfinished'):
                action()
        restarted.import_legacy(self.source)
        self.assertFalse(restarted.import_path.exists())
        self.assertEqual(restarted.load({}), {'font_size': 19})
        self.assertEqual(DraftStore(restarted.path.with_suffix('.drafts.json')).get(8),
                         dict(content='Szkic', revision=0, unverified=True))
        view, transport = Mock(), Mock()
        view.text.return_value = 'Szkic'
        view.conflict.return_value = None
        controller = OverlayController(view, transport, DraftStore(restarted.path.with_suffix('.drafts.json')), Mock())
        controller.show_entry(dict(id=8, revision=4, target_text='Server'))
        view.replace_text.assert_called_once_with('Szkic', reset_undo=True)
        controller.save_now()
        transport.save.assert_not_called()
        self.assertEqual((self.source.read_bytes(), self.drafts.read_bytes()), original)
        self.assertFalse(list(restarted.path.parent.glob('*.tmp')))
        with self.assertRaisesRegex(ValueError, 'already has preferences'):
            restarted.import_legacy(self.source)

    def test_changed_source_or_destination_cannot_be_merged_on_retry(self):
        self.interrupt()
        journal = self.preferences.import_path.read_bytes()
        original = self.drafts.read_bytes()
        self.drafts.write_text('{"8":{"content":"other"}}', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'different source'):
            self.preferences.import_legacy(self.source)
        self.assertFalse(self.preferences.path.exists())
        self.drafts.write_bytes(original)
        destination = self.preferences.path.with_suffix('.drafts.json')
        destination.write_text('{"8":{"content":"newer local work"}}', encoding='utf-8')
        newer = destination.read_bytes()
        with self.assertRaisesRegex(ValueError, 'refusing to overwrite'):
            self.preferences.import_legacy(self.source)
        self.assertFalse(self.preferences.path.exists())
        self.assertEqual(destination.read_bytes(), newer)
        self.assertEqual(self.preferences.import_path.read_bytes(), journal)

    def test_death_after_publishing_pair_can_finish_without_republishing(self):
        program = '''
import json, os, sys
from pathlib import Path
from scriptneko.desktop.preferences import Preferences
p = Preferences(json.loads(sys.argv[1]), root=sys.argv[2])
link = os.link
def die_after_publish(source, destination):
    link(source, destination)
    if destination == p.path:
        os._exit(37)
os.link = die_after_publish
p.import_legacy(Path(sys.argv[2]) / 'old.json')
'''
        result = subprocess.run([sys.executable, '-c', program, json.dumps(self.identity), str(self.root)],
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 37, result.stderr)
        self.assertTrue(self.preferences.import_path.exists())
        published = {path: path.read_bytes() for path in
                     (self.preferences.path, self.preferences.path.with_suffix('.drafts.json'))}
        with patch('scriptneko.desktop.preferences.os.link', side_effect=AssertionError('No second publication')):
            self.preferences.import_legacy(self.source)
        self.preferences.ensure_ready()
        self.assertEqual({path: path.read_bytes() for path in published}, published)

    def test_untrusted_runtime_fields_do_not_survive_explicit_import(self):
        self.drafts.write_text(json.dumps({'8': dict(content='Szkic', revision='old',
            request={'operation_id': 'previous-command'}, remote={'id': 99})}), encoding='utf-8')
        self.preferences.import_legacy(self.source)
        store = DraftStore(self.preferences.path.with_suffix('.drafts.json'))
        entry = dict(id=8, revision=4, project_id='project', document_id='document', target_text='server')
        with self.assertRaisesRegex(ValueError, 'Explicit legacy draft review'):
            store.begin(entry, 'Szkic')
        store.get(8)['remote'] = entry
        store.resolve(8, True)
        command = store.begin(entry, 'Szkic')
        self.assertEqual(command['expected_revision'], 4)
        self.assertEqual(command['document_id'], 'document')
        self.assertNotEqual(command['operation_id'], 'previous-command')

    def test_invalid_drafts_fail_before_any_import_is_published(self):
        for records in ([], {'01': {'content': 'x'}}, {'١': {'content': 'x'}},
                        {'0': {'content': 'x'}}, {'8': {'content': None}}, {'8': []}):
            with self.subTest(records=records):
                self.drafts.write_text(json.dumps(records), encoding='utf-8')
                with self.assertRaises(ValueError):
                    self.preferences.import_legacy(self.source)
                self.assertFalse(self.preferences.import_path.exists())
                self.assertFalse(self.preferences.path.exists())
                self.assertFalse(self.preferences.path.with_suffix('.drafts.json').exists())

    def test_import_without_drafts_and_existing_drafts_conflict(self):
        self.drafts.unlink()
        target = self.preferences.path.with_suffix('.drafts.json')
        target.parent.mkdir(parents=True)
        target.write_text('{}', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'already has drafts'):
            self.preferences.import_legacy(self.source)
        self.assertEqual(target.read_text(encoding='utf-8'), '{}')
        self.assertFalse(self.preferences.import_path.exists())
        target.unlink()
        self.preferences.import_legacy(self.source)
        self.assertEqual(self.preferences.load({}), {'font_size': 19})
        self.assertFalse(target.exists())


class LauncherImportTests(unittest.TestCase):
    def test_import_requires_exclusive_identity_before_writing(self):
        from scriptneko.desktop import launcher
        import scriptneko.desktop as package
        # Load real catalogs using the host platform before the Windows branch
        # simulation changes os.name, which pathlib also consults on Linux.
        localizations = launcher.Localizations()
        identity = dict(server_id='s', project_id='p', actor_id=1)
        for window, lease, expected in ((42, True, []), (None, False, ['lease']),
                                        (None, True, ['lease', 'import', 'ready', 'run'])):
            with self.subTest(window=window, lease=lease):
                events = []
                windows = SimpleNamespace(_enable_dpi_awareness=Mock(), _window_with_title=Mock(return_value=window),
                    _surface_existing_window=Mock(),
                    _acquire_single_instance=Mock(side_effect=lambda _: events.append('lease') or lease))
                preferences = Mock()
                preferences.import_legacy.side_effect = lambda _: events.append('import')
                preferences.ensure_ready.side_effect = lambda: events.append('ready')
                renderer = SimpleNamespace(NativeOverlay=Mock())
                renderer.NativeOverlay.return_value.run.side_effect = lambda: events.append('run')
                with (patch.object(launcher.os, 'name', 'nt'),
                      patch.object(launcher, 'Localizations', return_value=localizations),
                      patch.object(launcher, 'Preferences', return_value=preferences),
                      patch.object(launcher, 'NativeTransport') as transport,
                      patch.object(package, 'windows', windows, create=True),
                      patch.object(package, 'renderer', renderer, create=True),
                      patch.dict(sys.modules, {'scriptneko.desktop.windows': windows, 'scriptneko.desktop.renderer': renderer}),
                      patch.object(sys, 'argv', ['native_overlay.py', '--project-id', 'b'*32, '--import-preferences', 'old.json']),
                      redirect_stderr(io.StringIO())):
                    transport.return_value.handshake.return_value = identity
                    if window or not lease:
                        with self.assertRaises(SystemExit) as error:
                            launcher.main()
                        self.assertEqual(error.exception.code, 2)
                    else:
                        launcher.main()
                self.assertEqual(events, expected)
