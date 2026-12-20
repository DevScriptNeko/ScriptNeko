"""Drive the Win32 hook through fake DLL ports; never open a native window."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from scriptneko.adapters import local_game_native as native
from scriptneko.game_library.paths import GameLibraryPathError


class Header(ctypes.Structure):
    _fields_ = [('hwndFrom', wintypes.HWND), ('idFrom', ctypes.c_size_t),
                ('code', wintypes.UINT)]


class FakeWindows:
    BROWSER, DIALOG, CHILD, OTHER = 100, 200, 201, 300

    def __init__(self):
        self.foreground = self.BROWSER
        self.browser_class = 'Chrome_WidgetWin_1'
        self.other_class = 'OtherWindow'
        self.browser_process = 9001
        self.other_process = 9002
        self.browser_session = self.session = 12
        self.calls = []
        self.before_hook = None
        self.on_hook = None
        self.dialog_result, self.error = False, 0
        self.options = None
        self.initial_file = None
        self.user = SimpleNamespace(
            GetForegroundWindow=lambda: self.foreground,
            GetAncestor=lambda window, _kind: window,
            IsWindow=lambda window: window in {self.BROWSER, self.DIALOG, self.CHILD, self.OTHER},
            IsWindowVisible=lambda window: True,
            GetClassNameW=self.class_name,
            GetWindowThreadProcessId=self.process,
            GetParent=lambda window: self.DIALOG if window == self.CHILD else None,
            BringWindowToTop=self.bring,
            SetForegroundWindow=self.activate,
            PostMessageW=lambda *args: self.calls.append(('post', *args)) or True,
        )
        self.kernel = SimpleNamespace(ProcessIdToSessionId=self.process_session)
        self.dialog = SimpleNamespace(GetOpenFileNameW=Mock(side_effect=self.open),
                                      CommDlgExtendedError=Mock(side_effect=lambda: self.error))

    def class_name(self, window, target, _size):
        target.value = self.browser_class if window == self.BROWSER else self.other_class
        return len(target.value)

    def process(self, window, target):
        value = (self.browser_process if window == self.BROWSER else
                 self.other_process if window == self.OTHER else os.getpid())
        ctypes.cast(target, ctypes.POINTER(wintypes.DWORD)).contents.value = value
        return 1

    def process_session(self, process, target):
        value = self.browser_session if process == self.browser_process else self.session
        ctypes.cast(target, ctypes.POINTER(wintypes.DWORD)).contents.value = value
        return True

    def bring(self, window):
        self.calls.append(('bring', window))
        return True

    def activate(self, window):
        self.calls.append(('activate', window))
        # A background server may be denied foreground permission by Windows.
        # Correct native ownership must therefore be set independently.
        return False

    def open(self, pointer):
        self.options = options = pointer._obj
        self.initial_file = options.lpstrFile
        if self.before_hook:
            self.before_hook()
        options.lpfnHook(self.CHILD, 0x0110, 0, 0)
        if self.on_hook:
            self.on_hook()
        notification = Header(self.DIALOG, 0, -601 & 0xffffffff)
        options.lpfnHook(self.CHILD, 0x004E, 0, ctypes.addressof(notification))
        return self.dialog_result

    def apis(self):
        return self.dialog, self.user, self.kernel


class NativeExecutablePickerTests(unittest.TestCase):
    def setUp(self):
        self.windows = FakeWindows()
        self.picker = native.WindowsExecutablePicker()
        self.factory = self.enterContext(patch.object(native, '_picker_apis', self.windows.apis))
        # Keep pathlib and filesystem validation on the real host OS. Only the
        # module's native availability gate is faked for non-Windows CI.
        self.enterContext(patch.object(native, 'os', SimpleNamespace(name='nt', getpid=os.getpid)))

    def choose(self, **options):
        return self.picker(context=self.picker.capture_context(), **options)

    def test_snapshot_cannot_rebind_to_another_electron_app_during_delayed_import_io(self):
        context = self.picker.capture_context()
        self.assertIsNotNone(context)
        self.assertIsNone(self.windows.options)  # Snapshot alone never opens a dialog.
        self.windows.other_class = 'Chrome_WidgetWin_1'
        self.windows.foreground = self.windows.OTHER
        self.picker(context=context)
        self.assertIsNone(self.windows.options.hwndOwner)
        self.assertEqual(self.windows.calls, [])

    def test_missing_context_is_required_and_none_never_recaptures_foreground_browser(self):
        with self.assertRaises(TypeError):
            self.picker()
        self.picker(context=None)
        self.assertIsNone(self.windows.options.hwndOwner)
        self.assertEqual(self.windows.calls, [])

    def test_context_is_immutable_native_token_and_untrusted_values_are_not_window_handles(self):
        context = self.picker.capture_context()
        with self.assertRaises(AttributeError):
            context.window = self.windows.OTHER
        for value in [(self.windows.BROWSER, self.windows.browser_process),
                      {'window': self.windows.BROWSER, 'process': self.windows.browser_process}]:
            with self.subTest(value=value):
                self.picker(context=value)
                self.assertIsNone(self.windows.options.hwndOwner)
        self.assertEqual(self.windows.calls, [])

    def test_changed_window_class_or_session_invalidates_a_captured_context(self):
        context = self.picker.capture_context()
        self.windows.browser_class = 'MozillaWindowClass'
        self.picker(context=context)
        self.assertIsNone(self.windows.options.hwndOwner)
        self.windows.browser_class = context.class_name
        self.windows.browser_session = self.windows.session = context.session + 1
        self.picker(context=context)
        self.assertIsNone(self.windows.options.hwndOwner)
        self.assertEqual(self.windows.calls, [])

    def test_browser_owns_dialog_and_only_our_dialog_is_raised_after_initialization(self):
        self.assertIsNone(self.choose())
        self.assertEqual(self.windows.options.hwndOwner, self.windows.BROWSER)
        self.assertEqual(self.windows.calls, [
            ('bring', self.windows.DIALOG), ('activate', self.windows.DIALOG),
            ('bring', self.windows.DIALOG), ('activate', self.windows.DIALOG),
        ])
        self.assertIsNone(self.picker._window)
        # The original safety flags remain: no CWD change or link dereference.
        self.assertEqual(self.windows.options.Flags & (0x8 | 0x100000), 0x8 | 0x100000)
        self.assertEqual(self.windows.options.Flags & (0x80000 | 0x20), 0x80000 | 0x20)

    def test_firefox_owner_is_supported_and_unknown_foreground_windows_are_not_owned(self):
        self.windows.browser_class = 'MozillaWindowClass'
        self.choose()
        self.assertEqual(self.windows.options.hwndOwner, self.windows.BROWSER)
        self.windows.browser_class = 'Notepad'
        self.windows.calls.clear()
        self.choose()
        self.assertIsNone(self.windows.options.hwndOwner)
        self.assertEqual(self.windows.calls, [])

    def test_other_windows_session_is_never_an_owner(self):
        self.windows.browser_session = self.windows.session + 1
        self.choose()
        self.assertIsNone(self.windows.options.hwndOwner)
        self.assertEqual(self.windows.calls, [])

    def test_switching_to_another_application_before_hook_does_not_steal_focus(self):
        self.windows.before_hook = lambda: setattr(self.windows, 'foreground', self.windows.OTHER)
        self.choose()
        self.assertEqual(self.windows.calls, [])

    def test_reused_owner_handle_does_not_raise_our_dialog_over_a_different_process(self):
        self.windows.before_hook = lambda: setattr(self.windows, 'browser_process', 9002)
        self.choose()
        self.assertEqual(self.windows.calls, [])

    def test_user_switching_away_after_init_prevents_second_foreground_request(self):
        self.windows.on_hook = lambda: setattr(self.windows, 'foreground', self.windows.OTHER)
        self.choose()
        self.assertEqual(self.windows.calls, [
            ('bring', self.windows.DIALOG), ('activate', self.windows.DIALOG),
        ])

    def test_trusted_initial_directory_overrides_windows_mru_without_changing_cwd(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            previous = Path.cwd()
            self.choose(initial_directory=root)
            self.assertEqual(self.windows.initial_file, str(root / '*.exe'))
            # An explicit lpstrInitialDir could lose to comdlg32's MRU folder.
            self.assertIsNone(self.windows.options.lpstrInitialDir)
            self.assertEqual(Path.cwd(), previous)

    def test_unsafe_or_missing_initial_directory_fails_before_native_dialog(self):
        for value in [Path('relative'), Path.cwd() / 'missing-native-picker-fixture-dir']:
            with self.subTest(value=str(value)), self.assertRaises(GameLibraryPathError):
                self.choose(initial_directory=value)
        self.assertIsNone(self.windows.options)

    def test_shutdown_during_init_closes_only_our_own_picker(self):
        self.windows.before_hook = self.picker._stopping.set
        self.choose()
        self.assertTrue(self.windows.calls)
        self.assertTrue(all(call == ('post', self.windows.DIALOG, 0x0010, 0, 0)
                            for call in self.windows.calls))
        self.assertIsNone(self.picker._window)

    def test_already_stopping_does_not_open_a_dialog(self):
        self.picker._stopping.set()
        self.assertIsNone(self.choose())
        self.assertIsNone(self.windows.options)

    def test_native_error_clears_dialog_handle_and_does_not_include_private_paths(self):
        self.windows.error = 1
        with self.assertRaisesRegex(OSError, '^Native executable picker unavailable$'):
            self.choose()
        self.assertIsNone(self.picker._window)


class NativeDirectoryPickerTests(unittest.TestCase):
    def setUp(self):
        self.windows = FakeWindows()
        self.picker = native.WindowsDirectoryPicker()
        self.enterContext(patch.object(native, '_picker_apis', self.windows.apis))
        self.enterContext(patch.object(native, 'os', SimpleNamespace(name='nt', getpid=os.getpid)))
        self.show = self.enterContext(patch.object(native._WindowsFolderDialog, 'show'))
        self.show.return_value = None

    def choose(self, **options):
        return self.picker(context=self.picker.capture_context(), **options)

    def test_modern_folder_dialog_uses_the_captured_browser_owner_and_project_root(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)

            def show(*, owner, initial_directory, on_window):
                self.assertEqual(owner, self.windows.BROWSER)
                self.assertEqual(initial_directory, root)
                on_window(self.windows.DIALOG)
                return root

            self.show.side_effect = show
            self.assertEqual(self.choose(initial_directory=root), root)
            self.assertEqual(self.windows.calls, [('bring', self.windows.DIALOG), ('activate', self.windows.DIALOG)])
            self.assertIsNone(self.picker._window)

    def test_folder_dialog_does_not_rebind_a_stale_browser_gesture_or_raise_a_foreign_window(self):
        context = self.picker.capture_context()
        self.windows.foreground = self.windows.OTHER

        def show(*, owner, initial_directory, on_window):
            self.assertIsNone(owner)
            on_window(self.windows.OTHER)
            return None

        self.show.side_effect = show
        self.assertIsNone(self.picker(context=context))
        self.assertEqual(self.windows.calls, [])

    def test_stopping_during_folder_initialization_closes_our_window_and_discards_selection(self):
        def show(*, owner, initial_directory, on_window):
            self.picker._stopping.set()
            on_window(self.windows.DIALOG)
            return Path.cwd()

        self.show.side_effect = show
        self.assertIsNone(self.choose())
        self.assertEqual(self.windows.calls, [('post', self.windows.DIALOG, 0x0010, 0, 0)])
        self.assertIsNone(self.picker._window)

    def test_switching_to_another_application_while_folder_dialog_opens_never_steals_focus(self):
        def show(*, owner, initial_directory, on_window):
            self.windows.foreground = self.windows.OTHER
            on_window(self.windows.DIALOG)
            return None

        self.show.side_effect = show
        self.choose()
        self.assertEqual(self.windows.calls, [])

    def test_invalid_directory_or_stopped_service_never_opens_the_folder_dialog(self):
        with self.assertRaises(GameLibraryPathError):
            self.choose(initial_directory='relative-path')
        self.show.assert_not_called()
        self.picker._stopping.set()
        self.assertIsNone(self.choose())
        self.show.assert_not_called()

    def test_missing_context_is_required_and_failed_native_port_leaves_no_window_handle(self):
        with self.assertRaises(TypeError):
            self.picker()
        self.show.side_effect = OSError('Native directory picker unavailable')
        with self.assertRaisesRegex(OSError, '^Native directory picker unavailable$'):
            self.picker(context=None)
        self.assertIsNone(self.picker._window)


class NativeFolderComContractTests(unittest.TestCase):
    def test_com_callback_query_interface_has_real_vtable_and_retains_callbacks(self):
        events = native._FolderDialogEvents(lambda _: None)
        pointer = ctypes.cast(ctypes.byref(events.object), ctypes.c_void_p)
        target = ctypes.c_void_p()
        interface = native._Guid.parse('973510DB-7D7F-452B-8975-74A85828D354')
        call = native._com_call(pointer, 0, native._HRESULT,
                                ctypes.POINTER(native._Guid), ctypes.POINTER(ctypes.c_void_p))
        self.assertEqual(call(pointer, ctypes.byref(interface), ctypes.byref(target)), 0)
        self.assertEqual(target.value, pointer.value)
        self.assertEqual(events.references, 2)
        native._com_release(target)
        self.assertEqual(events.references, 1)
        interface = native._Guid.parse('D57C7288-D4AD-4768-BE02-9D969532D960')
        self.assertEqual(call(pointer, ctypes.byref(interface), ctypes.byref(target)), -2147467262)
        self.assertIsNone(target.value)

    @unittest.skipUnless(os.name == 'nt', 'Uses the real Windows COM interfaces without showing a window')
    def test_real_com_folder_configuration_and_release_without_ever_showing_a_dialog(self):
        outcomes = []
        real_call = native._com_call

        def intercept(pointer, index, result, *arguments):
            if index == 3:  # IModalWindow::Show: never call the real modal window.
                return lambda *_: -2147023673  # ERROR_CANCELLED
            return real_call(pointer, index, result, *arguments)

        def run(root):
            try:
                with patch.object(native, '_com_call', intercept):
                    outcomes.append(native._WindowsFolderDialog().show(
                        owner=None, initial_directory=root, on_window=lambda _: self.fail('Native window opened')))
            except BaseException as error:
                outcomes.append(error)

        with TemporaryDirectory() as temporary:
            worker = Thread(target=run, args=(Path(temporary),))
            worker.start()
            worker.join(timeout=5)
            self.assertFalse(worker.is_alive())
        self.assertEqual(outcomes, [None])


if __name__ == '__main__':
    unittest.main()

