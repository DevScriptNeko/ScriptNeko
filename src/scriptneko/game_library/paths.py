"""Read-only, handle-relative access to explicitly selected local directories.

No pathname is validated and subsequently reopened for data access. Windows
children are opened relative to pinned native directory handles; POSIX uses
openat/O_NOFOLLOW. Reparse points, symlinks and remote Windows drives fail closed.
"""
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager, ExitStack
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import re
import stat
from types import MappingProxyType
import unicodedata


class GameLibraryPathError(ValueError):
    def __init__(self, code='unsafe_path'):
        super().__init__(code)
        self.code = code


def _component(value):
    if (not isinstance(value, str) or not value or value in {'.', '..'}
            or len(value.encode('utf-16-le', errors='surrogatepass')) > 510
            or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in value)
            or any(c in value for c in '/\\:*?"<>|') or value.endswith((' ', '.'))
            or re.match(r'^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)', value, re.I)):
        raise GameLibraryPathError()
    return value


def _relative(value):
    if not isinstance(value, str) or len(value) > 4096 or '\\' in value:
        raise GameLibraryPathError()
    parts = value.split('/')
    if len(parts) > 64:
        raise GameLibraryPathError('path_depth')
    return tuple(_component(part) for part in parts)


def _root_path(value):
    try:
        root = Path(value)
    except (TypeError, ValueError):
        raise GameLibraryPathError() from None
    if not root.is_absolute() or '..' in root.parts or len(root.parts) <= 1:
        raise GameLibraryPathError()
    if os.name == 'nt':
        if not re.fullmatch('[a-zA-Z]:', root.drive) or root.root != '\\':
            raise GameLibraryPathError('remote_path')
    for part in root.parts[1:]:
        _component(part)
    return root


class _FileTime(ctypes.Structure):
    _fields_ = [('low', ctypes.c_uint32), ('high', ctypes.c_uint32)]


class _ByHandleFileInformation(ctypes.Structure):
    # Fixed Win32 widths also make the metadata layout testable on POSIX.
    _fields_ = [('dwFileAttributes', ctypes.c_uint32),
                ('ftCreationTime', _FileTime), ('ftLastAccessTime', _FileTime),
                ('ftLastWriteTime', _FileTime), ('dwVolumeSerialNumber', ctypes.c_uint32),
                ('nFileSizeHigh', ctypes.c_uint32), ('nFileSizeLow', ctypes.c_uint32),
                ('nNumberOfLinks', ctypes.c_uint32), ('nFileIndexHigh', ctypes.c_uint32),
                ('nFileIndexLow', ctypes.c_uint32)]


_UNSUPPORTED_METADATA = frozenset({1, 50, 87})
_LEGACY_ID_FILESYSTEMS = frozenset({'ntfs', 'fat', 'fat32', 'exfat'})


class _WindowsIO:
    """Small Win32/NT wrapper. Never used or imported from a third-party DLL."""
    DIRECTORY = 0x10
    REPARSE = 0x400
    READ = 0x80000000
    SYNC = 0x100000

    def __init__(self):
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.nt = ctypes.WinDLL('ntdll', use_last_error=True)

        class UnicodeString(ctypes.Structure):
            _fields_ = [('Length', wintypes.USHORT), ('MaximumLength', wintypes.USHORT),
                        ('Buffer', wintypes.LPWSTR)]

        class ObjectAttributes(ctypes.Structure):
            _fields_ = [('Length', wintypes.ULONG), ('RootDirectory', wintypes.HANDLE),
                        ('ObjectName', ctypes.POINTER(UnicodeString)), ('Attributes', wintypes.ULONG),
                        ('SecurityDescriptor', wintypes.LPVOID), ('SecurityQualityOfService', wintypes.LPVOID)]

        class IOStatus(ctypes.Structure):
            _fields_ = [('Status', ctypes.c_void_p), ('Information', ctypes.c_size_t)]

        self.UnicodeString, self.ObjectAttributes, self.IOStatus = UnicodeString, ObjectAttributes, IOStatus
        self.kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                            wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        self.kernel.CreateFileW.restype = wintypes.HANDLE
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel.CloseHandle.restype = wintypes.BOOL
        self.kernel.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
        self.kernel.GetDriveTypeW.restype = wintypes.UINT
        self.kernel.QueryDosDeviceW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
        self.kernel.QueryDosDeviceW.restype = wintypes.DWORD
        self.kernel.GetFileInformationByHandleEx.argtypes = [wintypes.HANDLE, ctypes.c_int,
                                                            wintypes.LPVOID, wintypes.DWORD]
        self.kernel.GetFileInformationByHandleEx.restype = wintypes.BOOL
        self.kernel.GetFileInformationByHandle.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(_ByHandleFileInformation)]
        self.kernel.GetFileInformationByHandle.restype = wintypes.BOOL
        self.kernel.GetVolumeInformationByHandleW.argtypes = [
            wintypes.HANDLE, wintypes.LPWSTR, ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32), wintypes.LPWSTR, ctypes.c_uint32]
        self.kernel.GetVolumeInformationByHandleW.restype = wintypes.BOOL
        self.nt.NtCreateFile.argtypes = [ctypes.POINTER(wintypes.HANDLE), wintypes.ULONG,
                                        ctypes.POINTER(ObjectAttributes), ctypes.POINTER(IOStatus),
                                        ctypes.c_void_p, wintypes.ULONG, wintypes.ULONG, wintypes.ULONG,
                                        wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG]
        self.nt.NtCreateFile.restype = ctypes.c_long

    def close(self, handle):
        self.kernel.CloseHandle(handle)

    def file_info(self, handle):
        data = _ByHandleFileInformation()
        if not self.kernel.GetFileInformationByHandle(handle, ctypes.byref(data)):
            raise GameLibraryPathError('metadata_unavailable')
        return data

    def volume_info(self, handle):
        filesystem = ctypes.create_unicode_buffer(261)
        serial, maximum, flags = ctypes.c_uint32(), ctypes.c_uint32(), ctypes.c_uint32()
        if not self.kernel.GetVolumeInformationByHandleW(
                handle, None, 0, ctypes.byref(serial), ctypes.byref(maximum),
                ctypes.byref(flags), filesystem, len(filesystem)):
            raise GameLibraryPathError('metadata_unavailable')
        return filesystem.value.casefold(), serial.value

    def attrs(self, handle):
        data = (ctypes.c_uint32 * 2)()
        if self.kernel.GetFileInformationByHandleEx(handle, 9, data, ctypes.sizeof(data)):
            attrs = data[0]
        elif ctypes.get_last_error() in _UNSUPPORTED_METADATA:
            attrs = self.file_info(handle).dwFileAttributes
        else:
            raise GameLibraryPathError('metadata_unavailable')
        if attrs & self.REPARSE:
            raise GameLibraryPathError('linked_path')
        return attrs

    def drive(self, anchor, *, share=7):
        if self.kernel.GetDriveTypeW(anchor) not in {2, 3, 6}:
            raise GameLibraryPathError('remote_path')
        device = ctypes.create_unicode_buffer(32768)
        if not self.kernel.QueryDosDeviceW(anchor[:2], device, len(device)):
            raise GameLibraryPathError('path_unavailable')
        # A SUBST/DOS alias may hide additional path components (including a
        # junction) before our first handle. Accept physical local volumes,
        # not aliases or redirector devices that bypass ancestor validation.
        mapped = device.value.casefold()
        if (not mapped.startswith('\\device\\')
                or mapped.startswith(('\\device\\mup', '\\device\\lanmanredirector', '\\device\\webdavredirector'))):
            raise GameLibraryPathError('remote_path')
        handle = self.kernel.CreateFileW('\\\\?\\' + anchor, self.READ, share, None, 3,
                                         0x02000000 | 0x00200000, None)
        if handle == ctypes.c_void_p(-1).value:
            raise GameLibraryPathError('path_unavailable')
        try:
            if not self.attrs(handle) & self.DIRECTORY:
                raise GameLibraryPathError()
        except BaseException:
            self.close(handle)
            raise
        return handle

    def child(self, parent, name, directory, *, share=7):
        _component(name)
        text = ctypes.create_unicode_buffer(name)
        encoded = name.encode('utf-16-le')
        string = self.UnicodeString(len(encoded), len(encoded) + 2, ctypes.cast(text, wintypes.LPWSTR))
        attributes = self.ObjectAttributes(ctypes.sizeof(self.ObjectAttributes), parent,
                                            ctypes.pointer(string), 0x40 | 0x1000, None, None)
        handle, status = wintypes.HANDLE(), self.IOStatus()
        options = 0x00200000 | 0x20 | (1 if directory else 0x40)
        result = self.nt.NtCreateFile(ctypes.byref(handle), self.READ | self.SYNC,
                                     ctypes.byref(attributes), ctypes.byref(status), None, 0, share, 1,
                                     options, None, 0)
        if result < 0:
            if result & 0xffffffff in {0xC0000034, 0xC000003A}:
                raise GameLibraryPathError('missing_path')
            raise GameLibraryPathError('path_unavailable')
        try:
            attrs = self.attrs(handle.value)
            if bool(attrs & self.DIRECTORY) != directory:
                raise GameLibraryPathError()
        except BaseException:
            self.close(handle.value)
            raise
        return handle.value

    def entries(self, handle):
        # FILE_FULL_DIR_INFO: the variable UTF-16 FileName begins at byte 68.
        first = True
        while True:
            data = ctypes.create_string_buffer(65536)
            if not self.kernel.GetFileInformationByHandleEx(handle, 15 if first else 14, data, len(data)):
                if ctypes.get_last_error() == 18:  # ERROR_NO_MORE_FILES
                    return
                raise GameLibraryPathError('directory_unavailable')
            first = False
            offset = 0
            while True:
                next_offset = int.from_bytes(data[offset:offset + 4], 'little')
                attrs = int.from_bytes(data[offset + 56:offset + 60], 'little')
                length = int.from_bytes(data[offset + 60:offset + 64], 'little')
                if length % 2 or length > 510 or offset + 68 + length > len(data):
                    raise GameLibraryPathError('invalid_directory_metadata')
                name = data[offset + 68:offset + 68 + length].decode('utf-16-le')
                if name not in {'.', '..'}:
                    if attrs & self.REPARSE:
                        raise GameLibraryPathError('linked_path')
                    yield name, bool(attrs & self.DIRECTORY)
                if not next_offset:
                    break
                if next_offset < 68 + length or offset + next_offset >= len(data):
                    raise GameLibraryPathError('invalid_directory_metadata')
                offset += next_offset


_windows = None


def _win():
    global _windows
    if _windows is None:
        _windows = _WindowsIO()
    return _windows


def _close(handle):
    _win().close(handle) if os.name == 'nt' else os.close(handle)


def _child(parent, name, directory, *, prevent_changes=False):
    if os.name == 'nt':
        return _win().child(parent, name, directory, share=1 if prevent_changes else 7)
    flags = os.O_RDONLY | os.O_NOFOLLOW | (os.O_DIRECTORY if directory else os.O_NONBLOCK)
    try:
        fd = os.open(_component(name), flags, dir_fd=parent)
        info = os.fstat(fd)
        if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
            os.close(fd)
            raise GameLibraryPathError()
        return fd
    except FileNotFoundError:
        raise GameLibraryPathError('missing_path') from None
    except OSError:
        raise GameLibraryPathError('path_unavailable') from None


@contextmanager
def _anchor(value, *, prevent_changes=False):
    root = _root_path(value)
    handles = []
    try:
        try:
            if os.name == 'nt':
                handle = _win().drive(root.anchor, share=1 if prevent_changes else 7)
            else:
                handle = os.open(root.anchor, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            handles.append(handle)
            for part in root.parts[1:]:
                handle = _child(handle, part, True, prevent_changes=prevent_changes)
                handles.append(handle)
        except OSError:
            raise GameLibraryPathError('path_unavailable') from None
        yield handle
    finally:
        for handle in reversed(handles):
            _close(handle)


def validated_local_root(value):
    root = _root_path(value)
    with _anchor(root):
        return root


@contextmanager
def _pinned_handle(value):
    """Own the complete non-reparse directory chain and its terminal handle."""
    root = _root_path(value)
    if os.name != 'nt':
        with _anchor(root) as handle:
            yield root, handle
        return
    handles = []
    try:
        handle = _win().drive(root.anchor, share=3)
        handles.append(handle)
        for part in root.parts[1:]:
            handle = _win().child(handle, part, True, share=3)
            handles.append(handle)
        yield root, handle
    finally:
        for handle in reversed(handles):
            _close(handle)


@contextmanager
def pinned_directory(value):
    """Pin every directory ancestor against rename while allowing child writes.

    Read-only file leases deliberately deny write sharing as well. A writer's
    directory lease needs FILE_SHARE_WRITE for atomic child replacement, but
    still denies FILE_SHARE_DELETE so no ancestor can become a junction or be
    renamed while the lease is held. It grants no path authority by itself.
    """
    with _pinned_handle(value) as (root, _):
        yield root


@contextmanager
def pinned_child_directories(root: Path) -> Iterator[Callable[[str], AbstractContextManager[Path]]]:
    """Lease a Windows directory chain once, then pin existing direct children.

    With ``pinned_child_directories(root) as pin``, use ``with pin(name) as path``
    for each child. Finish all child operations before exiting the outer scope.
    Each pin rejects reparse points and denies renames until its own exit.
    Unsafe or inaccessible directories raise GameLibraryPathError.
    """
    if os.name != 'nt':
        raise GameLibraryPathError('unsupported_platform')
    with _pinned_handle(root) as (base, parent):
        @contextmanager
        def pin(name):
            if parent is None:
                raise GameLibraryPathError('closed_scope')
            child = _win().child(parent, name, True, share=3)
            try:
                yield base / name
            finally:
                _close(child)

        try:
            yield pin
        finally:
            parent = None


class _ScopedReader:
    """Operation-local read authority; no directory or content cache."""
    __slots__ = ('_handle',)

    def __init__(self, handle):
        self._handle = handle

    def _live(self):
        if self._handle is None:
            raise GameLibraryPathError('closed_scope')
        return self._handle

    @contextmanager
    def open(self, relative):
        """Open a fresh, deny-write/delete file under the pinned root handle."""
        parts, parent, opened = _relative(relative), self._live(), []
        try:
            for part in parts[:-1]:
                parent = (_win().child(parent, part, True, share=3) if os.name == 'nt'
                          else _child(parent, part, True))
                opened.append(parent)
            handle = _child(parent, parts[-1], False, prevent_changes=True)
            if os.name == 'nt':
                import msvcrt
                try:
                    fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
                except BaseException:
                    _close(handle)
                    raise
            else:
                fd = handle
            try:
                stream = os.fdopen(fd, 'rb')
            except BaseException:
                os.close(fd)
                raise
            with stream:
                self._live()
                yield stream
        finally:
            for handle in reversed(opened):
                _close(handle)


@contextmanager
def read_scope(root):
    """Lease a root chain once; every relative file is still opened and checked.

    The returned reader is local to this context, has no ambient/process-global
    authority, retains no relative directory handles between reads, and cannot
    open another file after its scope closes. Parent leases permit atomic child
    replacement; each source file denies both writes and deletion on Windows.
    """
    with _pinned_handle(root) as (_, handle):
        reader = _ScopedReader(handle)
        try:
            yield reader
        finally:
            reader._handle = None


@contextmanager
def open_readonly(root, relative_path, *, prevent_changes=False, writable_parents=False):
    """Yield a binary file opened relative to a safe, pinned directory chain."""
    parts = _relative(relative_path)
    opened = []
    with ExitStack() as leases:
        if writable_parents:
            # Atomic writers must be allowed to rename children in the pinned
            # parent; the source file itself still denies writes and deletion.
            leases.enter_context(pinned_directory(Path(root).joinpath(*parts[:-1])))
        parent = leases.enter_context(_anchor(root, prevent_changes=prevent_changes and not writable_parents))
        try:
            for part in parts[:-1]:
                parent = _child(parent, part, True, prevent_changes=prevent_changes and not writable_parents)
                opened.append(parent)
            handle = _child(parent, parts[-1], False, prevent_changes=prevent_changes)
            if os.name == 'nt':
                import msvcrt
                try:
                    fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
                except BaseException:
                    _close(handle)
                    raise
            else:
                fd = handle
            with os.fdopen(fd, 'rb') as stream:
                yield stream
        finally:
            for handle in reversed(opened):
                _close(handle)


def file_identity(stream):
    """Immutable metadata snapshot from the same open file used for reading.

    Call ``dict(identity)`` when storing the snapshot as JSON.
    """
    fd = stream.fileno()
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode):
        raise GameLibraryPathError('not_regular_file')
    volume, file_id = str(info.st_dev), str(info.st_ino)
    if os.name == 'nt':
        import msvcrt
        windows, handle = _win(), msvcrt.get_osfhandle(fd)
        data = ctypes.create_string_buffer(24)  # FILE_ID_INFO
        if windows.kernel.GetFileInformationByHandleEx(handle, 18, data, len(data)):
            volume = str(int.from_bytes(data[:8], 'little'))
            file_id = data[8:24].hex()
        elif ctypes.get_last_error() in _UNSUPPORTED_METADATA:
            legacy = windows.file_info(handle)
            if legacy.dwFileAttributes & windows.REPARSE:
                raise GameLibraryPathError('linked_path')
            if legacy.dwFileAttributes & windows.DIRECTORY:
                raise GameLibraryPathError('not_regular_file')
            filesystem, serial = windows.volume_info(handle)
            index = (legacy.nFileIndexHigh << 32) | legacy.nFileIndexLow
            size = (legacy.nFileSizeHigh << 32) | legacy.nFileSizeLow
            ticks = (legacy.ftLastWriteTime.high << 32) | legacy.ftLastWriteTime.low
            modified = (ticks - 116444736000000000) * 100
            current = os.fstat(fd)
            if (filesystem not in _LEGACY_ID_FILESYSTEMS or not serial or not index or not ticks
                    or serial != legacy.dwVolumeSerialNumber):
                raise GameLibraryPathError('metadata_unavailable')
            if (not stat.S_ISREG(current.st_mode) or size != info.st_size or modified != info.st_mtime_ns
                    or current.st_size != info.st_size or current.st_mtime_ns != info.st_mtime_ns
                    or current.st_dev != info.st_dev or current.st_ino != info.st_ino):
                raise GameLibraryPathError('source_changed')
            # The identity fields are opaque witnesses. Prefix the legacy form
            # instead of presenting a 64-bit index as a FILE_ID_128 value.
            volume = f'win32-legacy64:{filesystem}:{serial:08x}'
            file_id = f'win32-legacy64:{index:016x}'
        else:
            raise GameLibraryPathError('metadata_unavailable')
    return MappingProxyType({'volume_id': volume, 'file_id': file_id,
                             'size': info.st_size, 'mtime_ns': info.st_mtime_ns})


def assert_unchanged(root, relative_path, identity):
    with open_readonly(root, relative_path) as stream:
        if dict(file_identity(stream)) != dict(identity):
            raise GameLibraryPathError('source_changed')


def directory_entries(root, *, max_entries=10000):
    """Immediate metadata entries only; never descend into installed games."""
    if type(max_entries) is not int or not 1 <= max_entries <= 250000:
        raise GameLibraryPathError('invalid_limits')
    result = []
    with _anchor(root) as handle:
        if os.name == 'nt':
            items = _win().entries(handle)
        else:
            def posix_entries():
                with os.scandir(handle) as entries:
                    for item in entries:
                        if item.is_symlink():
                            raise GameLibraryPathError('linked_path')
                        yield item.name, item.is_dir(follow_symlinks=False)
            items = posix_entries()
        for name, directory in items:
            if len(result) >= max_entries:
                raise GameLibraryPathError('file_count_limit')
            result.append((_component(name), directory))
    return tuple(result)


def list_relative_files(root, *, max_files=250000, max_depth=32, check=None):
    """Bounded metadata-only inventory. Never follow links or read file bytes."""
    if (type(max_files) is not int or not 1 <= max_files <= 250000
            or type(max_depth) is not int or not 0 <= max_depth <= 64):
        raise GameLibraryPathError('invalid_limits')
    result, seen = [], set()
    nodes = 0

    def walk(handle, prefix, depth):
        nonlocal nodes
        if check:
            check()
        if os.name == 'nt':
            entries = _win().entries(handle)
        else:
            def posix_entries():
                with os.scandir(handle) as items:
                    for item in items:
                        if item.is_symlink():
                            raise GameLibraryPathError('linked_path')
                        yield item.name, item.is_dir(follow_symlinks=False)
            entries = posix_entries()
        for name, directory in entries:
            if check:
                check()
            nodes += 1
            if nodes > max_files * 2 + max_depth + 1:
                raise GameLibraryPathError('file_count_limit')
            _component(name)
            path = f'{prefix}/{name}' if prefix else name
            if len(path) > 4096:
                raise GameLibraryPathError('path_depth')
            key = unicodedata.normalize('NFC', path).casefold()
            if key in seen:
                raise GameLibraryPathError('duplicate_path')
            seen.add(key)
            if directory:
                if depth >= max_depth:
                    raise GameLibraryPathError('path_depth')
                child = _child(handle, name, True)
                try:
                    walk(child, path, depth + 1)
                finally:
                    _close(child)
            else:
                if len(result) >= max_files:
                    raise GameLibraryPathError('file_count_limit')
                # Resolve through the pinned parent to reject special files and
                # a link swapped in after its directory entry was inspected.
                child = _child(handle, name, False)
                _close(child)
                result.append(path)

    with _anchor(root) as handle:
        walk(handle, '', 0)
    return tuple(sorted(result))
