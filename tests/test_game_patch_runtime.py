"""Offline runtime boundaries, cancellation and hidden native window layout."""
from contextlib import redirect_stdout
from hashlib import sha256
import importlib.util
from io import StringIO
import json
from pathlib import Path
from queue import Queue
import shutil
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import Mock, patch

from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.runtime_gui import PatchInstaller, error_message
from scriptneko.game_patches.runtime_strings import catalog

ROOT = Path(__file__).resolve().parent.parent


def tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'tools' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def controller(operation='install'):
    value = PatchInstaller.__new__(PatchInstaller)
    value.operation = operation
    value.events = Queue()
    value.can_cancel = threading.Event()
    value.cancel_request = threading.Event()
    value.can_cancel.set()
    return value


def stub_install(install=lambda *args, **kwargs: None):
    module = types.ModuleType('scriptneko.game_patches.install')
    module.install_release = install
    module.restore_originals = module.recover_release = lambda *args, **kwargs: None
    return patch.dict(sys.modules, {module.__name__: module})


class RuntimeTests(unittest.TestCase):
    def test_gui_distinguishes_no_interruption_cleanup_recovery_and_missing_originals(self):
        for locale in ('en', 'pl'):
            for action, result, key in (
                ('recover', {'status': 'none'}, 'no_interruption'),
                ('recover', {'status': 'completed'}, 'cleanup_completed'),
                ('recover', {'status': 'recovered'}, 'recovered'),
                ('install', {'backupRequested': True, 'backupCreated': False,
                             'changed': 0, 'restoreAvailable': False}, 'installed_no_restore'),
                ('install', {'backupRequested': False, 'backupCreated': False,
                             'changed': 0, 'restoreAvailable': True}, 'installed'),
            ):
                ui = Mock(operation=action, events=Queue(), branding={}, copy=catalog(locale))
                ui.events.put(('done', result))
                PatchInstaller._drain(ui)
                ui._show_status.assert_called_once_with(catalog(locale)[key])

    def test_cancel_allowed_applying_but_not_commit_or_rollback(self):
        ui = controller()
        ui._on_progress({'phase': 'applying', 'done': 5, 'total': 10})
        self.assertTrue(ui.can_cancel.is_set())
        ui.cancel_request.set()
        with self.assertRaisesRegex(PatchError, 'aborted'):
            ui._checkpoint()
        for phase in ('committing', 'rolling_back', 'recovery_required', 'completed'):
            ui._on_progress({'phase': phase})
            self.assertFalse(ui.can_cancel.is_set())
            ui._checkpoint()

    def test_recovery_and_explicit_core_cancellable_flag(self):
        recovery = controller('recover')
        recovery.cancel_request.set()
        recovery._on_progress({'phase': 'checking', 'cancellable': True})
        self.assertFalse(recovery.can_cancel.is_set())
        recovery._checkpoint()
        install = controller()
        install._on_progress({'phase': 'checking', 'cancellable': False})
        self.assertFalse(install.can_cancel.is_set())

    def test_gui_errors_do_not_display_machine_paths(self):
        self.assertNotIn('secret', error_message(OSError('C:/private/secret.txt')))
        self.assertNotIn('secret', error_message(PatchError('C:/private/secret.txt')))
        self.assertEqual(error_message(PatchError('aborted')), 'The operation was cancelled.')
        self.assertEqual(error_message(PatchError('aborted'), 'pl-PL'), 'Operacja została anulowana.')
        self.assertEqual(error_message(PatchError('aborted'), 'ja'), 'The operation was cancelled.')

    def test_offline_gui_catalogs_are_complete_and_target_locale_has_fallback(self):
        english, polish = catalog('en'), catalog('pl_PL')
        self.assertEqual(set(english), set(polish))
        for key in english:
            if isinstance(english[key], dict):
                self.assertEqual(set(english[key]), set(polish[key]))
                self.assertTrue(all(english[key].values()))
                self.assertTrue(all(polish[key].values()))
            else:
                self.assertTrue(english[key])
                self.assertTrue(polish[key])
        for locale in (None, '', 'ja', 'fr-FR', 'x-test'):
            self.assertEqual(catalog(locale), english)
        self.assertEqual(catalog('PL-pl'), polish)

    def test_cli_rejects_implicit_actions_and_incompatible_arguments(self):
        entry = tool('game_patcher_entry')
        for argv in (['--package', 'elsewhere'], ['--game', 'game'], ['--backup'],
                     ['--apply'], ['--restore', '--package', 'patch', '--game', 'game', '--backup'],
                     ['--verify', 'patch', '--game', 'game']):
            with self.subTest(argv=argv), patch('sys.stderr', StringIO()):
                with self.assertRaises(SystemExit) as caught:
                    entry.main(argv)
                self.assertEqual(caught.exception.code, 2)

    def test_verify_writes_only_explicit_new_receipt(self):
        entry = tool('game_patcher_entry')
        with tempfile.TemporaryDirectory() as folder:
            receipt = Path(folder) / 'receipt.json'
            with patch('scriptneko.game_patches.reader.load_release', return_value={'runtime_version': '1.0.0', 'files': []}), stub_install(), redirect_stdout(StringIO()):
                self.assertEqual(entry.main(['--verify', folder, '--receipt', str(receipt)]), 0)
                self.assertEqual(json.loads(receipt.read_text()), {'ok': True, 'result': {'verified': True, 'runtime_version': '1.0.0'}})
                with self.assertRaises(FileExistsError):
                    entry.main(['--verify', folder, '--receipt', str(receipt)])

    def test_apply_explicit_package_game_and_backup(self):
        entry = tool('game_patcher_entry')
        calls = []
        def install(package, game, **kwargs):
            calls.append((package, game, kwargs))
            return {'changed': 1}
        with stub_install(install), redirect_stdout(StringIO()):
            self.assertEqual(entry.main(['--apply', '--package', 'patch', '--game', 'game', '--backup']), 0)
        self.assertEqual(calls, [(Path('patch'), Path('game'), {'backup': True})])

    def test_cli_errors_are_stable_codes(self):
        entry = tool('game_patcher_entry')
        output = StringIO()
        with patch('scriptneko.game_patches.reader.load_release', side_effect=OSError('C:/private/secret.txt')), stub_install(), redirect_stdout(output):
            self.assertEqual(entry.main(['--verify', 'patch']), 1)
        self.assertEqual(json.loads(output.getvalue()), {'ok': False, 'error': 'unavailable'})

    def test_verify_checks_payload_bytes_and_rejects_tampering(self):
        entry = tool('game_patcher_entry')
        payload = {'path': 'payload/0000.snd', 'size': 15, 'sha256': 'a' * 64}
        manifest = {'runtime_version': '1.0.0', 'files': [{'payload': payload}]}
        output = StringIO()
        with patch('scriptneko.game_patches.reader.load_release', return_value=manifest), patch('scriptneko.game_patches.reader.verify_file', side_effect=PatchError('payload_changed')) as verifier, stub_install(), redirect_stdout(output):
            self.assertEqual(entry.main(['--verify', 'patch']), 1)
            verifier.assert_called_once_with(Path('patch'), payload['path'], {'size': 15, 'sha256': 'a' * 64})
        self.assertEqual(json.loads(output.getvalue()), {'ok': False, 'error': 'payload_changed'})

    def test_fingerprint_covers_every_runtime_source(self):
        builder = tool('build_game_patcher')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for relative in builder.SOURCE_FILES:
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(relative.encode())
            original = builder.source_fingerprint(root)
            for relative in builder.SOURCE_FILES:
                target = root / relative
                previous = target.read_bytes()
                target.write_bytes(previous + b' changed')
                self.assertNotEqual(builder.source_fingerprint(root), original)
                target.write_bytes(previous)
            self.assertEqual(builder.source_fingerprint(root), original)

    def test_host_and_runtime_fingerprints_include_the_project_license_policy(self):
        from scriptneko.game_patches.package_build import SOURCE_FILES as host_sources
        builder = tool('build_game_patcher')
        self.assertEqual(set(builder.SOURCE_FILES), set(host_sources))
        self.assertTrue({'LICENSE', 'LICENSING.md'}.issubset(host_sources))

    def test_current_runtime_preserves_8192_file_and_extra_file_support(self):
        from scriptneko.game_patches import RUNTIME_VERSION
        from scriptneko.game_patches.reader import validate_manifest
        empty = {'size': 0, 'sha256': sha256(b'').hexdigest()}
        names = [f'owned/{index:04d}.bin' for index in range(8191)]
        plan = {'schema_version': 1, 'project_id': 'a' * 32, 'source_import_id': 'b' * 32,
                'files': [{'name': name, 'path': name, **empty} for name in names]}
        plan['fingerprint'] = sha256(json.dumps(plan, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        value = {'schema_version': 1, 'runtime_version': RUNTIME_VERSION, 'release_id': 'c' * 32,
                 'branding': dict.fromkeys(('author', 'welcome', 'instructions', 'changelog', 'credits', 'completion'), ''),
                 'locale': 'en', 'profile': {'profile_id': 'fixture:large', 'profile_version': '1.0.0',
                 'engine': 'Synthetic', 'title': 'Owned fixture', 'codecs': []}, 'plan': plan,
                 'files': [{'name': name, 'path': name, 'original': empty, 'output': empty, 'payload': None}
                           for name in names],
                 'extras': [{'path': 'owned/new.bin', 'output': empty,
                             'payload': {'path': 'extras/0000.bin', **empty}}]}
        value['branding'].update(title='Owned fixture', version='1', accent='#aabbcc', banner=None)
        validate_manifest(value)
        value['runtime_version'] = '1.4.0'
        validate_manifest(value)
        value['runtime_version'] = '1.3.0'
        with self.assertRaises(PatchError):
            validate_manifest(value)

    @unittest.skipUnless(sys.platform == 'win32', 'Pinned Windows runtime dependency notices')
    def test_installer_notices_keep_full_project_and_third_party_licenses(self):
        builder = tool('build_game_patcher')
        notices = builder.third_party_notices().decode('utf-8')
        self.assertIn('ScriptNeko original patcher code — GPL-3.0-only', notices)
        self.assertIn('Microsoft Visual C++ runtime for Windows x64', notices)
        self.assertIn('MSVCP140.dll', notices)
        self.assertIn((ROOT / 'LICENSE').read_text('utf-8').strip(), notices)
        self.assertIn((ROOT / 'LICENSING.md').read_text('utf-8').strip(), notices)
        for component, text in builder.vendor_notices():
            self.assertIn(component, notices)
            self.assertIn(text.strip(), notices)
        for component in ('Python ', 'Tcl', 'Tk', 'including bootloader exception'):
            self.assertIn(component, notices)

    def test_build_source_race_prevents_publication(self):
        builder = tool('build_game_patcher')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for relative in builder.SOURCE_FILES:
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b'source')
            def compile_runtime(command, source_root, work):
                self.assertEqual(source_root, root)
                self.assertEqual(Path(command[command.index('--distpath') + 1]), work / 'dist')
                dist = Path(command[command.index('--distpath') + 1])
                dist.mkdir(parents=True)
                (dist / builder.EXE_NAME).write_bytes(b'MZexample-runtime')
                (root / builder.SOURCE_FILES[0]).write_bytes(b'changed during compilation')
            destination = root / 'output'
            with patch.object(builder.sys, 'platform', 'win32'), patch.object(builder.importlib.metadata, 'version', return_value='6.22.3'), patch.object(builder, 'build_windows_executable', side_effect=compile_runtime), patch.object(builder, 'third_party_notices', return_value=b'Fixture notices'), patch.object(builder, 'build_environment', return_value={'python': '3.14.8'}):
                with self.assertRaisesRegex(RuntimeError, 'changed during compilation'):
                    builder.build(destination, root)
            self.assertFalse((destination / builder.EXE_NAME).exists())
            self.assertFalse((destination / 'runtime.json').exists())

    @unittest.skipUnless(sys.platform == 'win32', 'Pinned Windows runtime dependency DLLs and notices')
    def test_vendor_notices_are_hash_checked(self):
        builder = tool('build_game_patcher')
        notices = builder.vendor_notices()
        self.assertEqual(len(notices), 4)
        self.assertTrue(any('libffi 3.4.2' in name for name, text in notices))
        self.assertTrue(any('zlib-ng 2.2.4' in name for name, text in notices))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            target = root / 'tools/vendor/game-patcher-licenses'
            shutil.copytree(ROOT / 'tools/vendor/game-patcher-licenses', target)
            (target / 'libffi-LICENSE.txt').write_bytes(b'Altered attribution')
            with self.assertRaisesRegex(RuntimeError, 'checksum mismatch'):
                builder.vendor_notices(root)

    def test_refresh_notices_keeps_verified_executable_untouched(self):
        builder = tool('build_game_patcher')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for relative in builder.SOURCE_FILES:
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b'source')
            destination = root / 'runtime'
            destination.mkdir()
            executable = destination / builder.EXE_NAME
            raw = b'MZsynthetic-fixture'
            executable.write_bytes(raw)
            before = executable.stat().st_mtime_ns
            receipt = {'schema_version': 1, 'runtime_version': builder.RUNTIME_VERSION, 'executable': builder.EXE_NAME,
                       'source_fingerprint': builder.source_fingerprint(root), 'size': len(raw), 'sha256': sha256(raw).hexdigest()}
            source_raw = builder.create_source_bundle(root, b'Updated attribution', {'python': '3.14.8'})
            (destination / builder.SOURCE_NAME).write_bytes(source_raw)
            receipt.update(source_bundle=builder.SOURCE_NAME, source_bundle_size=len(source_raw),
                           source_bundle_sha256=sha256(source_raw).hexdigest())
            (destination / 'runtime.json').write_text(json.dumps(receipt), 'utf-8')
            with patch.object(builder, 'third_party_notices', return_value=b'Updated attribution'):
                result = builder.refresh_notices(destination, root)
            self.assertEqual(result['license_sha256'], sha256(b'Updated attribution').hexdigest())
            self.assertEqual((destination / 'THIRD_PARTY_LICENSES.txt').read_bytes(), b'Updated attribution')
            self.assertEqual(executable.read_bytes(), raw)
            self.assertEqual(executable.stat().st_mtime_ns, before)
            with patch.object(builder, 'third_party_notices', return_value=b'Different attribution'):
                with self.assertRaisesRegex(RuntimeError, 'rebuild the executable'):
                    builder.refresh_notices(destination, root)

    @unittest.skipUnless(sys.platform == 'win32', 'Hidden native Windows/Tk layout')
    def test_controls_fit_minimum_window_with_banner(self):
        import tkinter as tk
        from PIL import Image
        with tempfile.TemporaryDirectory() as folder:
            package = Path(folder)
            (package / 'assets').mkdir()
            target = package / 'assets/banner.png'
            Image.new('RGB', (1160, 290), '#242a43').save(target, 'PNG')
            raw = target.read_bytes()
            root = tk.Tk()
            root.withdraw()
            root.attributes('-alpha', 0)
            try:
                ui = PatchInstaller(root, package, {'locale': 'pl-PL', 'branding': {'title': 'Testowy patch językowy', 'version': '1.0', 'author': 'Zespół testowy',
                    'welcome': 'Ten instalator doda tłumaczenie do wskazanej, zgodnej wersji gry.',
                    'banner': {'path': 'assets/banner.png', 'size': len(raw), 'sha256': sha256(raw).hexdigest()}}})
                root.geometry('+0+0')
                root.deiconify()
                root.update()
                self.assertTrue(ui.backup.get())
                self.assertEqual(ui.banner_image.width(), 580)
                self.assertEqual(ui.banner_image.height(), 145)
                self.assertEqual(root.winfo_width(), 580)
                self.assertLessEqual(root.winfo_height(), 590)
                self.assertEqual(ui.banner_label.winfo_rootx(), root.winfo_rootx())
                self.assertEqual(ui.banner_label.winfo_rooty(), root.winfo_rooty())
                self.assertEqual(ui.banner_label.winfo_width(), root.winfo_width())
                bottom = ui.install_button.winfo_rooty() - root.winfo_rooty() + ui.install_button.winfo_height()
                self.assertLessEqual(bottom, root.winfo_height())
                self.assertLess(ui.info_button.winfo_rootx(), ui.cancel_button.winfo_rootx())
                self.assertLess(ui.cancel_button.winfo_rootx(), ui.install_button.winfo_rootx())
                self.assertIsNone(ui.notebook)
                self.assertEqual(str(ui.cancel_button['state']), 'normal')
                self.assertFalse(ui.progress_frame.winfo_ismapped())
            finally:
                root.destroy()

    @unittest.skipUnless(sys.platform == 'win32', 'Hidden native Windows/Tk layout')
    def test_folder_feedback_and_cancelled_progress_do_not_survive_retry(self):
        import tkinter as tk
        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            root.withdraw()
            root.attributes('-alpha', 0)
            try:
                ui = PatchInstaller(root, Path(folder), {'locale': 'pl', 'branding': {
                    'welcome': 'Powitanie', 'completion': 'Koniec instalacji'}})
                root.deiconify()
                ui.install_button.invoke()
                self.assertEqual(ui.status.get(), ui.copy['choose_first'])
                with patch('tkinter.filedialog.askdirectory', return_value=folder):
                    ui.pick_button.invoke()
                self.assertEqual(ui.status.get(), ui.copy['folder_ready'])
                ui.progress.set(57)
                ui.events.put(('error', ui.copy['errors']['aborted']))
                ui._drain()
                root.update()
                self.assertEqual(ui.progress.get(), 0)
                self.assertFalse(ui.progress_bar.winfo_ismapped())
                self.assertEqual(ui.status.get(), ui.copy['errors']['aborted'])
                ui.operation = 'install'
                ui.events.put(('done', {}))
                ui._drain()
                root.update()
                self.assertTrue(ui.progress_bar.winfo_ismapped())
                self.assertEqual(ui.welcome.get('1.0', 'end-1c'), 'Koniec instalacji')
                ui._info()
                with patch('threading.Thread.start'):
                    ui.restore_button.invoke()
                self.assertFalse(ui.info_window.winfo_exists())
                self.assertEqual(ui.welcome.get('1.0', 'end-1c'), 'Powitanie')
                ui._set_busy(False)
                ui.folder_input.delete(0, 'end')
                self.assertEqual(ui.status.get(), ui.copy['choose_first'])
            finally:
                root.destroy()

    @unittest.skipUnless(sys.platform == 'win32', 'Hidden native Windows/Tk layout')
    def test_information_has_only_populated_sections_and_maintenance(self):
        import tkinter as tk
        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            root.withdraw()
            root.attributes('-alpha', 0)
            try:
                ui = PatchInstaller(root, Path(folder), {'locale': 'pl', 'branding': {
                    'title': 'Test', 'version': '1', 'instructions': 'Krok pierwszy.',
                    'changelog': ' \n\t ', 'credits': 'Zespół tłumaczy.',
                }})
                root.deiconify()
                ui._info()
                ui.info_window.attributes('-alpha', 0)
                root.update()
                self.assertEqual(list(ui.pages), ['instructions', 'credits'])
                self.assertEqual([ui.notebook.tab(tab, 'text') for tab in ui.notebook.tabs()], ['Instrukcje', 'Podziękowania'])
                self.assertEqual(ui.pages['credits'].get('1.0', 'end-1c'), 'Zespół tłumaczy.')
                self.assertFalse(ui.welcome.winfo_ismapped())
                self.assertTrue(ui.restore_button.winfo_ismapped())
                self.assertTrue(ui.recover_button.winfo_ismapped())
                self.assertTrue(ui.source_button.winfo_ismapped())
                pending, visible_text = [ui.info_window], []
                while pending:
                    widget = pending.pop()
                    pending.extend(widget.winfo_children())
                    if 'text' in widget.keys():
                        visible_text.append(str(widget.cget('text')))
                self.assertNotIn('scriptneko.com', '\n'.join(visible_text))
                original = ui.info_window
                ui._info()
                self.assertIs(ui.info_window, original)
                self.assertEqual(len(root.winfo_children()), 2)  # body + a single information window
                ui.can_cancel.clear()
                ui._set_busy(True)
                for widget in (ui.install_button, ui.restore_button, ui.recover_button, ui.folder_input, ui.pick_button, ui.cancel_button):
                    self.assertEqual(str(widget['state']), 'disabled')
                ui._close()
                self.assertTrue(root.winfo_exists())
                self.assertFalse(ui.cancel_request.is_set())
                self.assertEqual(ui.status.get(), catalog('pl')['close_locked'])
                ui.can_cancel.set()
                ui._set_busy(True)
                self.assertEqual(str(ui.cancel_button['state']), 'normal')
                ui._cancel()
                self.assertTrue(ui.cancel_request.is_set())
                self.assertEqual(str(ui.cancel_button['state']), 'disabled')
                ui._set_busy(False)
                self.assertEqual(str(ui.restore_button['state']), 'normal')
                self.assertEqual(str(ui.recover_button['state']), 'normal')
                ui.info_window.destroy()
                ui._set_busy(False)  # destroyed information controls do not break the main window
                ui.branding.update(instructions='', credits='')
                ui._info()
                ui.info_window.attributes('-alpha', 0)
                root.update()
                self.assertIsNone(ui.notebook)
                self.assertEqual(ui.pages, {})
                self.assertTrue(ui.recover_button.winfo_ismapped())
            finally:
                root.destroy()

    @unittest.skipUnless(sys.platform == 'win32', 'Hidden native Windows/Tk layout')
    def test_palette_locale_completion_and_information_busy_state(self):
        import tkinter as tk
        from tkinter import ttk
        with tempfile.TemporaryDirectory() as folder:
            root = tk.Tk()
            root.withdraw()
            root.attributes('-alpha', 0)
            try:
                palette = {'background': '#171d15', 'surface': '#253221', 'field': '#32432b',
                           'text': '#f2ffed', 'muted': '#becfb6', 'border': '#566b4c',
                           'accent_text': '#112210', 'progress': '#99dd55'}
                ui = PatchInstaller(root, Path(folder), {'locale': 'de-DE', 'branding': {
                    'title': 'Test', 'version': '1', 'completion': 'Finished!', 'accent': '#aadd88', 'colors': palette,
                }})
                root.deiconify()
                root.update()
                self.assertEqual(ui.copy['folder'], 'Game folder')
                self.assertEqual(ui.pick_button['text'], 'Browse…')
                self.assertEqual(root['background'], palette['background'])
                self.assertEqual(ui.welcome['foreground'], palette['muted'])
                style = ttk.Style(root)
                for option, expected in [('background', '#aadd88'), ('foreground', '#112210')]:
                    self.assertEqual(style.lookup('Primary.Patch.TButton', option), expected)
                self.assertEqual(style.lookup('Patch.Horizontal.TProgressbar', 'background'), palette['progress'])
                ui.can_cancel.clear()
                ui._set_busy(True)
                ui._info()
                ui.info_window.attributes('-alpha', 0)
                root.update()
                self.assertEqual(str(ui.recover_button['state']), 'disabled')
                self.assertEqual(str(ui.cancel_button['state']), 'disabled')
                ui.operation = 'install'
                ui.events.put(('done', {}))
                ui._drain()
                root.update()
                self.assertEqual(ui.welcome.get('1.0', 'end-1c'), 'Finished!')
                self.assertEqual(ui.status.get(), 'The translation has been installed.')
                self.assertTrue(ui.welcome.winfo_ismapped())
                self.assertEqual(str(ui.cancel_button['state']), 'normal')
                self.assertEqual(str(ui.recover_button['state']), 'normal')
            finally:
                root.destroy()


if __name__ == '__main__':
    unittest.main()
