"""Explicit Windows executable selection and a pinned, argument-free process start.

No native dialog is created at import time. Native calls are isolated here so
service tests can inject a picker and launcher without running any application.
"""
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import struct
import subprocess
from threading import Event, Lock
from uuid import UUID

from scriptneko.game_library.paths import (
    GameLibraryPathError, file_identity, open_readonly, validated_local_root,
    pinned_directory as pinned_local_directory,
)


MAX_EXECUTABLE_BYTES = 2 * 1024**3
ENVIRONMENT_KEYS = frozenset({
    'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATH', 'PATHEXT', 'USERPROFILE',
    'TEMP', 'TMP', 'APPDATA', 'LOCALAPPDATA', 'PROGRAMDATA', 'PROGRAMFILES',
    'PROGRAMFILES(X86)', 'PROGRAMW6432', 'COMMONPROGRAMFILES',
    'COMMONPROGRAMFILES(X86)', 'COMMONPROGRAMW6432', 'HOMEDRIVE', 'HOMEPATH',
    'USERNAME', 'USERDOMAIN', 'NUMBER_OF_PROCESSORS', 'PROCESSOR_ARCHITECTURE',
    'PROCESSOR_IDENTIFIER', 'OS', 'PUBLIC', 'STEAMPATH',
})


@contextmanager
def pinned_directory(value):
    """Attest the chosen directory itself, ignoring mutable child/mtime metadata.

    Identity is read from the same no-reparse handle chain used to validate the
    path. A replacement directory at an old pathname does not inherit consent.
    """
    # The shared path primitive pins each ancestor against rename/deletion while
    # allowing atomic replacement of game data within that directory. Therefore
    # stat below observes the same selected directory, never a newly linked path.
    with pinned_local_directory(value) as path:
        info = path.stat()
        identity = {'volume_id': str(info.st_dev), 'file_id': str(info.st_ino)}
        yield path, {'path': str(path), 'identity': identity}


def child_environment(environment=None):
    """Allow known operating-system paths, never arbitrary inherited API keys."""
    environment = os.environ if environment is None else environment
    return {name: value for name, value in environment.items()
            if name.upper() in ENVIRONMENT_KEYS and isinstance(value, str)}


def _portable_executable(value):
    if not isinstance(value, (str, Path)):
        raise GameLibraryPathError('unsafe_path')
    path = Path(value)
    if (not path.is_absolute() or path.suffix.casefold() != '.exe'
            or '..' in path.parts or len(str(path)) > 4096):
        raise GameLibraryPathError('unsafe_path')
    return path


def _pe(stream, size):
    """Validate a bounded DOS/PE header, executable characteristics and sections."""
    if size < 128 or size > MAX_EXECUTABLE_BYTES:
        raise GameLibraryPathError('invalid_executable')
    dos = stream.read(64)
    if len(dos) != 64 or dos[:2] != b'MZ':
        raise GameLibraryPathError('invalid_executable')
    offset = struct.unpack_from('<I', dos, 60)[0]
    if not 64 <= offset <= min(size - 24, 1024**2):
        raise GameLibraryPathError('invalid_executable')
    stream.seek(offset)
    header = stream.read(24)
    if len(header) != 24 or header[:4] != b'PE\0\0':
        raise GameLibraryPathError('invalid_executable')
    machine, sections = struct.unpack_from('<HH', header, 4)
    optional_size, characteristics = struct.unpack_from('<HH', header, 20)
    if (machine not in {0x14C, 0x8664, 0xAA64} or not 1 <= sections <= 96
            or not characteristics & 0x2 or characteristics & 0x2000
            or not 96 <= optional_size <= 4096
            or offset + 24 + optional_size + sections * 40 > size):
        raise GameLibraryPathError('invalid_executable')
    optional = stream.read(optional_size)
    magic = struct.unpack_from('<H', optional, 0)[0]
    subsystem = struct.unpack_from('<H', optional, 68)[0]
    if magic != (0x10B if machine == 0x14C else 0x20B) or subsystem not in {2, 3}:
        raise GameLibraryPathError('invalid_executable')
    for _ in range(sections):
        section = stream.read(40)
        raw_size, raw_offset = struct.unpack_from('<II', section, 16)
        if raw_size and (not raw_offset or raw_offset + raw_size > size):
            raise GameLibraryPathError('invalid_executable')


@contextmanager
def pinned_executable(value):
    """Hold a no-reparse directory chain and read-only EXE lease until spawn ends.

    Windows FILE_SHARE_READ denies writes/deletion to the executable and ancestor
    directory renames while CreateProcess resolves the explicit absolute path.
    The non-Windows path is only useful for isolated tests; the host service
    advertises this feature exclusively on Windows.
    """
    path = _portable_executable(value)
    with open_readonly(path.parent, path.name, prevent_changes=True) as stream:
        before = dict(file_identity(stream))
        _pe(stream, before['size'])
        stream.seek(0)
        digest = sha256()
        while chunk := stream.read(1024**2):
            digest.update(chunk)
        after = dict(file_identity(stream))
        if before != after:
            raise GameLibraryPathError('source_changed')
        yield path, {'path': str(path), 'identity': before, 'sha256': digest.hexdigest()}


def launch_process(path):
    """Caller must retain its pinned_executable context across this entire call."""
    return subprocess.Popen(
        [str(path)], executable=str(path), shell=False, cwd=str(path.parent),
        env=child_environment(), close_fds=True,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0),
    )


def _picker_apis():
    """Load only system DLLs; tests replace this port without displaying a dialog."""
    dialog = ctypes.WinDLL('comdlg32', use_last_error=True)
    user = ctypes.WinDLL('user32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    user_specs = {
        'GetParent': ([wintypes.HWND], wintypes.HWND),
        'GetAncestor': ([wintypes.HWND, wintypes.UINT], wintypes.HWND),
        'GetForegroundWindow': ([], wintypes.HWND),
        'GetClassNameW': ([wintypes.HWND, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
        'GetWindowThreadProcessId': ([wintypes.HWND, ctypes.POINTER(wintypes.DWORD)], wintypes.DWORD),
        'IsWindow': ([wintypes.HWND], wintypes.BOOL),
        'IsWindowVisible': ([wintypes.HWND], wintypes.BOOL),
        'BringWindowToTop': ([wintypes.HWND], wintypes.BOOL),
        'SetForegroundWindow': ([wintypes.HWND], wintypes.BOOL),
        'PostMessageW': ([wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM], wintypes.BOOL),
    }
    for name, (arguments, result) in user_specs.items():
        function = getattr(user, name)
        function.argtypes, function.restype = arguments, result
    kernel.ProcessIdToSessionId.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    kernel.ProcessIdToSessionId.restype = wintypes.BOOL
    return dialog, user, kernel


def _window_process(user, window):
    process = wintypes.DWORD()
    if not window or not user.GetWindowThreadProcessId(window, ctypes.byref(process)):
        return None
    return process.value or None


@dataclass(frozen=True, slots=True)
class _PickerContext:
    """Ephemeral native user-gesture context, never serialized or accepted via HTTP."""
    window: int
    process: int
    session: int
    class_name: str


def _picker_owner(user, kernel):
    """Own the picker by the browser that is actually receiving the user's click.

    Chromium's native class also covers Edge and Electron (including the in-app
    browser). No window handle, process name or title comes from an HTTP body.
    If the foreground is not a supported browser, leave the picker unowned.
    """
    foreground = user.GetForegroundWindow()
    window = user.GetAncestor(foreground, 2) if foreground else None  # GA_ROOT
    if not window or not user.IsWindow(window) or not user.IsWindowVisible(window):
        return None
    class_name = ctypes.create_unicode_buffer(256)
    if (not user.GetClassNameW(window, class_name, len(class_name))
            or class_name.value not in {'Chrome_WidgetWin_1', 'MozillaWindowClass'}):
        return None
    process = _window_process(user, window)
    source_session, our_session = wintypes.DWORD(), wintypes.DWORD()
    if (not process
            or not kernel.ProcessIdToSessionId(process, ctypes.byref(source_session))
            or not kernel.ProcessIdToSessionId(os.getpid(), ctypes.byref(our_session))
            or source_session.value != our_session.value):
        return None
    # Do not turn a browser that has already lost focus into a modal owner.
    if user.GetForegroundWindow() != foreground:
        return None
    return _PickerContext(window, process, source_session.value, class_name.value)


class WindowsExecutablePicker:
    """One native EXE picker; cancel() closes an outstanding dialog on shutdown."""
    def __init__(self):
        self._stopping, self._lock, self._window = Event(), Lock(), None

    def capture_context(self):
        """Snapshot the active browser before queuing work or resolving import I/O.

        A delayed worker must not accidentally make a newly active Electron
        application (e.g. VS Code) the owner of an older browser request.
        """
        if os.name != 'nt' or self._stopping.is_set():
            return None
        _, user, kernel = _picker_apis()
        return _picker_owner(user, kernel)

    def cancel(self):
        self._stopping.set()
        with self._lock:
            window = self._window
        if window and os.name == 'nt':
            user = ctypes.WinDLL('user32', use_last_error=True)
            user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user.PostMessageW.restype = wintypes.BOOL
            user.PostMessageW(window, 0x0010, 0, 0)  # WM_CLOSE

    def __call__(self, *, initial_directory=None, context):
        if os.name != 'nt' or self._stopping.is_set():
            return None
        directory = validated_local_root(initial_directory) if initial_directory is not None else None
        if directory is not None and len(str(directory)) > 4096:
            raise GameLibraryPathError('unsafe_path')
        dialog, user, kernel = _picker_apis()
        hook_type = getattr(ctypes, 'WINFUNCTYPE', ctypes.CFUNCTYPE)(
            ctypes.c_size_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        class NotificationHeader(ctypes.Structure):
            _fields_ = [('hwndFrom', wintypes.HWND), ('idFrom', ctypes.c_size_t),
                        ('code', wintypes.UINT)]

        class OpenFileName(ctypes.Structure):
            _fields_ = [
                ('lStructSize', wintypes.DWORD), ('hwndOwner', wintypes.HWND),
                ('hInstance', wintypes.HINSTANCE), ('lpstrFilter', wintypes.LPCWSTR),
                ('lpstrCustomFilter', wintypes.LPWSTR), ('nMaxCustFilter', wintypes.DWORD),
                ('nFilterIndex', wintypes.DWORD), ('lpstrFile', wintypes.LPWSTR),
                ('nMaxFile', wintypes.DWORD), ('lpstrFileTitle', wintypes.LPWSTR),
                ('nMaxFileTitle', wintypes.DWORD), ('lpstrInitialDir', wintypes.LPCWSTR),
                ('lpstrTitle', wintypes.LPCWSTR), ('Flags', wintypes.DWORD),
                ('nFileOffset', wintypes.WORD), ('nFileExtension', wintypes.WORD),
                ('lpstrDefExt', wintypes.LPCWSTR), ('lCustData', wintypes.LPARAM),
                ('lpfnHook', hook_type), ('lpTemplateName', wintypes.LPCWSTR),
                ('pvReserved', wintypes.LPVOID), ('dwReserved', wintypes.DWORD),
                ('FlagsEx', wintypes.DWORD),
            ]

        # Verification cannot replace a lost gesture with the current window.
        # None stays unowned; a changed browser/window/session stays unowned.
        owner = (context if isinstance(context, _PickerContext)
                 and _picker_owner(user, kernel) == context else None)

        def own_window(window):
            parent = user.GetParent(window) or window
            if user.IsWindow(parent) and _window_process(user, parent) == os.getpid():
                return parent
            return None

        def show_in_front(parent):
            # Only raise our dialog, and stop requesting focus if the user has
            # switched away while it was being created. Ownership keeps it
            # above Chrome even when Windows denies SetForegroundWindow.
            foreground = user.GetForegroundWindow()
            if foreground == parent or (owner and foreground == owner.window
                    and _window_process(user, owner.window) == owner.process):
                user.BringWindowToTop(parent)
                user.SetForegroundWindow(parent)

        @hook_type
        def hook(window, message, _wparam, _lparam):
            initializing = message == 0x0110  # WM_INITDIALOG: Explorer-style hook child.
            initialized = (message == 0x004E and _lparam
                           and ctypes.cast(_lparam, ctypes.POINTER(NotificationHeader)).contents.code
                           == (-601 & 0xffffffff))  # CDN_INITDONE
            if initializing or initialized:
                parent = own_window(window)
                if parent is None:
                    return 0
                with self._lock:
                    self._window = parent
                if self._stopping.is_set():
                    user.PostMessageW(parent, 0x0010, 0, 0)
                else:
                    show_in_front(parent)
            return 0

        filename = ctypes.create_unicode_buffer(32768)
        if directory is not None:
            # A full path in lpstrFile with lpstrInitialDir unset takes priority
            # over comdlg32's remembered folder on Windows 7 and later. Merely
            # setting lpstrInitialDir can reopen a different project's directory.
            filename.value = str(directory / '*.exe')
        options = OpenFileName()
        options.lStructSize = ctypes.sizeof(options)
        if (owner and user.GetForegroundWindow() == owner.window and user.IsWindow(owner.window)
                and _window_process(user, owner.window) == owner.process):
            options.hwndOwner = owner.window
        options.lpstrFilter = '*.exe\0*.exe\0\0'
        options.nFilterIndex = 1
        options.lpstrFile = ctypes.cast(filename, wintypes.LPWSTR)
        options.nMaxFile = len(filename)
        options.lpstrTitle = 'ScriptNeko'
        # FILEMUSTEXIST | PATHMUSTEXIST | NOCHANGEDIR | EXPLORER |
        # ENABLEHOOK | HIDEREADONLY | NODEREFERENCELINKS (reject .lnk later).
        options.Flags = 0x1000 | 0x800 | 0x8 | 0x80000 | 0x20 | 0x4 | 0x100000
        options.lpfnHook = hook
        dialog.GetOpenFileNameW.argtypes = [ctypes.POINTER(OpenFileName)]
        dialog.GetOpenFileNameW.restype = wintypes.BOOL
        dialog.CommDlgExtendedError.argtypes = []
        dialog.CommDlgExtendedError.restype = wintypes.DWORD
        try:
            if dialog.GetOpenFileNameW(ctypes.byref(options)):
                return None if self._stopping.is_set() else Path(filename.value)
            if dialog.CommDlgExtendedError():
                raise OSError('Native executable picker unavailable')
            return None
        finally:
            with self._lock:
                self._window = None


class _Guid(ctypes.Structure):
    _fields_ = [('data', ctypes.c_ubyte * 16)]

    @classmethod
    def parse(cls, value):
        return cls.from_buffer_copy(UUID(value).bytes_le)


_HRESULT = ctypes.c_int32
_COM_CALL = getattr(ctypes, 'WINFUNCTYPE', ctypes.CFUNCTYPE)


def _com_call(pointer, index, result, *arguments):
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return _COM_CALL(result, ctypes.c_void_p, *arguments)(table[index])


def _com_check(result):
    if result & 0x80000000:
        raise OSError('Native directory picker unavailable')


def _com_release(pointer):
    if pointer:
        _com_call(pointer, 2, wintypes.ULONG)(pointer)


class _FolderDialogEvents:
    """Apartment-local IFileDialogEvents; retain callbacks until Unadvise."""
    def __init__(self, on_window):
        self.references = 1
        self.callbacks = []
        unknown = UUID('00000000-0000-0000-C000-000000000046').bytes_le
        events = UUID('973510DB-7D7F-452B-8975-74A85828D354').bytes_le

        def query(_this, interface, target):
            if ctypes.string_at(interface, 16) in {unknown, events}:
                target[0] = ctypes.addressof(self.object)
                self.references += 1
                return 0
            target[0] = None
            return -2147467262  # E_NOINTERFACE

        def add(_this):
            self.references += 1
            return self.references

        def release(_this):
            self.references -= 1
            return self.references

        def notify(_this, dialog, *_):
            # IOleWindow::GetWindow is queried on the dialog's own STA thread.
            # Never infer ownership from whichever application is now focused.
            pointer, window = ctypes.c_void_p(), wintypes.HWND()
            interface = _Guid.parse('00000114-0000-0000-C000-000000000046')
            try:
                result = _com_call(dialog, 0, _HRESULT, ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_void_p))(
                    dialog, ctypes.byref(interface), ctypes.byref(pointer))
                if not result & 0x80000000 and pointer:
                    result = _com_call(pointer, 3, _HRESULT, ctypes.POINTER(wintypes.HWND))(
                        pointer, ctypes.byref(window))
                    if not result & 0x80000000 and window:
                        on_window(window.value)
            except Exception:
                # Native callback exceptions must never escape through COM.
                pass
            finally:
                _com_release(pointer)
            return 0

        def response(_this, dialog, _item, answer):
            answer[0] = 0  # FDESVR_DEFAULT / FDEOR_DEFAULT
            return notify(_this, dialog)

        definitions = [
            (_HRESULT, query, ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_void_p)),
            (wintypes.ULONG, add), (wintypes.ULONG, release),
            (_HRESULT, notify, ctypes.c_void_p),
            (_HRESULT, notify, ctypes.c_void_p, ctypes.c_void_p),
            (_HRESULT, notify, ctypes.c_void_p),
            (_HRESULT, notify, ctypes.c_void_p),
            (_HRESULT, response, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)),
            (_HRESULT, notify, ctypes.c_void_p),
            (_HRESULT, response, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)),
        ]
        for result, function, *arguments in definitions:
            self.callbacks.append(_COM_CALL(result, ctypes.c_void_p, *arguments)(function))
        self.table = (ctypes.c_void_p * len(self.callbacks))(
            *(ctypes.cast(function, ctypes.c_void_p).value for function in self.callbacks))

        class Object(ctypes.Structure):
            _fields_ = [('table', ctypes.POINTER(ctypes.c_void_p))]

        self.object = Object(self.table)


class _WindowsFolderDialog:
    """Common Item Dialog using FOS_PICKFOLDERS, no shell commands or helper EXE."""
    def show(self, *, owner, initial_directory, on_window):
        ole = ctypes.WinDLL('ole32', use_last_error=True)
        shell = ctypes.WinDLL('shell32', use_last_error=True)
        ole.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        ole.CoInitializeEx.restype = _HRESULT
        ole.CoUninitialize.argtypes, ole.CoUninitialize.restype = [], None
        ole.CoCreateInstance.argtypes = [ctypes.POINTER(_Guid), ctypes.c_void_p, wintypes.DWORD,
                                         ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_void_p)]
        ole.CoCreateInstance.restype = _HRESULT
        ole.CoTaskMemFree.argtypes, ole.CoTaskMemFree.restype = [ctypes.c_void_p], None
        shell.SHCreateItemFromParsingName.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p,
                                                      ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_void_p)]
        shell.SHCreateItemFromParsingName.restype = _HRESULT
        _com_check(ole.CoInitializeEx(None, 2))  # COINIT_APARTMENTTHREADED
        dialog, item, result_item, text = (ctypes.c_void_p() for _ in range(4))
        cookie, advised = wintypes.DWORD(), False
        try:
            clsid = _Guid.parse('DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7')
            interface = _Guid.parse('D57C7288-D4AD-4768-BE02-9D969532D960')
            _com_check(ole.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(interface), ctypes.byref(dialog)))
            # PICKFOLDERS | FORCEFILESYSTEM | PATHMUSTEXIST | NOCHANGEDIR |
            # NODEREFERENCELINKS | DONTADDTORECENT.
            options = 0x20 | 0x40 | 0x800 | 0x8 | 0x100000 | 0x2000000
            _com_check(_com_call(dialog, 9, _HRESULT, wintypes.DWORD)(dialog, options))
            _com_check(_com_call(dialog, 17, _HRESULT, wintypes.LPCWSTR)(dialog, 'ScriptNeko'))
            if initial_directory is not None:
                shell_item = _Guid.parse('43826D1E-E718-42EE-BC55-A1E261C37BFE')
                _com_check(shell.SHCreateItemFromParsingName(str(initial_directory), None,
                                                            ctypes.byref(shell_item), ctypes.byref(item)))
                # SetFolder overrides another project's or Windows' MRU folder.
                _com_check(_com_call(dialog, 12, _HRESULT, ctypes.c_void_p)(dialog, item))
            events = _FolderDialogEvents(on_window)
            _com_check(_com_call(dialog, 7, _HRESULT, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD))(
                dialog, ctypes.byref(events.object), ctypes.byref(cookie)))
            advised = True
            result = _com_call(dialog, 3, _HRESULT, wintypes.HWND)(dialog, owner)
            if result & 0xffffffff == 0x800704C7:  # HRESULT_FROM_WIN32(ERROR_CANCELLED)
                return None
            _com_check(result)
            _com_check(_com_call(dialog, 20, _HRESULT, ctypes.POINTER(ctypes.c_void_p))(
                dialog, ctypes.byref(result_item)))
            _com_check(_com_call(result_item, 5, _HRESULT, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))(
                result_item, 0x80058000, ctypes.byref(text)))  # SIGDN_FILESYSPATH
            return Path(ctypes.wstring_at(text))
        finally:
            if advised:
                _com_call(dialog, 8, _HRESULT, wintypes.DWORD)(dialog, cookie)
            if text:
                ole.CoTaskMemFree(text)
            for pointer in (result_item, item, dialog):
                _com_release(pointer)
            ole.CoUninitialize()


class WindowsDirectoryPicker(WindowsExecutablePicker):
    """Native folder selection sharing the EXE picker's captured browser owner."""
    def __call__(self, *, initial_directory=None, context):
        if os.name != 'nt' or self._stopping.is_set():
            return None
        directory = validated_local_root(initial_directory) if initial_directory is not None else None
        if directory is not None and len(str(directory)) > 4096:
            raise GameLibraryPathError('unsafe_path')
        _, user, kernel = _picker_apis()
        owner = (context if isinstance(context, _PickerContext)
                 and _picker_owner(user, kernel) == context else None)

        def on_window(window):
            if not user.IsWindow(window) or _window_process(user, window) != os.getpid():
                return
            with self._lock:
                self._window = window
            if self._stopping.is_set():
                user.PostMessageW(window, 0x0010, 0, 0)
            elif (owner and user.GetForegroundWindow() == owner.window
                  and _window_process(user, owner.window) == owner.process):
                user.BringWindowToTop(window)
                user.SetForegroundWindow(window)

        try:
            selected = _WindowsFolderDialog().show(
                owner=owner.window if owner else None, initial_directory=directory, on_window=on_window)
            return None if self._stopping.is_set() else selected
        finally:
            with self._lock:
                self._window = None
