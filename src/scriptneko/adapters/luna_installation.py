"""Explicit local Luna pairing, with private host-only installation receipts.

Only the native folder picker grants a write target. Browser commands never
contain a path. A matching actor/project receipt is required before refreshing
an expired client; unrelated selfbuild.py files are never replaced.
"""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from threading import Lock
from uuid import uuid4

from itsdangerous import SignatureExpired
from scriptneko.game_library.paths import (
    GameLibraryPathError, directory_entries, open_readonly, pinned_directory,
)
from scriptneko.paths import within
from scriptneko.services.edits import EditError
from .local_game_native import WindowsDirectoryPicker, pinned_executable


MAX_CLIENT_BYTES = 2 * 1024**2


class LunaInstallation:
    def __init__(self, directory, credentials, source, base_url, *, authorize,
                 picker=None, supported=None, stopping=lambda: False):
        self.directory = Path(directory).absolute()
        self.credentials, self.source, self.base_url = credentials, source, base_url
        self.authorize, self.stopping = authorize, stopping
        self.picker = WindowsDirectoryPicker() if picker is None else picker
        self.supported = os.name == 'nt' if supported is None else supported
        self.selecting = Lock()
        if self.supported:
            if any(p.is_symlink() or p.is_junction() for p in (self.directory, *self.directory.parents)):
                raise EditError('unavailable', 'Local Luna storage is unavailable')
            self.directory.mkdir(parents=True, mode=0o700, exist_ok=True)
            self.database = within(self.directory, 'installations.sqlite3')
            if not self.database.exists():
                fd = os.open(self.database, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(fd)
            with self.db() as db:
                db.execute('''CREATE TABLE IF NOT EXISTS installations(
                    actor INTEGER NOT NULL, project TEXT NOT NULL, record TEXT NOT NULL,
                    PRIMARY KEY(actor,project))''')

    @contextmanager
    def db(self):
        for suffix in ('', '-journal', '-wal', '-shm'):
            within(self.directory, 'installations.sqlite3' + suffix)
        db = sqlite3.connect(self.database, timeout=5)
        try:
            db.execute('PRAGMA synchronous=FULL')
            with db:
                yield db
        finally:
            db.close()

    def stop(self):
        self.picker.cancel()

    def _record(self, actor, project):
        with self.db() as db:
            row = db.execute('SELECT record FROM installations WHERE actor=? AND project=?', (actor, project)).fetchone()
        return json.loads(row[0]) if row else None

    def _save(self, actor, project, record):
        with self.db() as db:
            db.execute('''INSERT INTO installations VALUES(?,?,?) ON CONFLICT(actor,project)
                DO UPDATE SET record=excluded.record''', (actor, project, json.dumps(record)))

    def _public(self, state='not_installed', record=None):
        return dict(success=True, supported=bool(self.supported), installed=state == 'installed',
                    state=state, folder_name=Path(record['folder']).name if record else None,
                    executable_path=str(Path(record['folder']) / record['executable']) if record else None)

    def _check(self, actor, project):
        self.authorize(actor, project)
        if self.stopping():
            raise EditError('unavailable', 'Local Luna setup is stopping')

    @staticmethod
    def _layout(value):
        with pinned_directory(value) as folder:
            entries = directory_entries(folder, max_entries=4096)
            executable = next((name for name, directory in entries
                               if not directory and name.casefold() == 'lunatranslator.exe'), None)
            userconfig = next((name for name, directory in entries
                               if directory and name.casefold() == 'userconfig'), None)
            if not executable:
                raise EditError('invalid', 'Choose the Luna folder containing LunaTranslator.exe')
            if not userconfig:
                raise EditError('invalid', 'The Luna folder must contain userconfig; start Luna once first')
            # The selected EXE is validated, never executed by this operation.
            with pinned_executable(folder / executable), pinned_directory(folder / userconfig):
                info = folder.stat()
                return folder, executable, userconfig, [str(info.st_dev), str(info.st_ino)]

    @staticmethod
    def _client(folder, userconfig):
        try:
            with open_readonly(folder, userconfig + '/selfbuild.py') as stream:
                data = stream.read(MAX_CLIENT_BYTES + 1)
                if len(data) > MAX_CLIENT_BYTES:
                    raise EditError('conflict', 'An unrelated selfbuild.py already exists in this Luna folder')
                return data
        except GameLibraryPathError as error:
            if error.code == 'missing_path':
                return None
            raise

    def _state(self, actor, project, record):
        if not record:
            return 'not_installed'
        try:
            folder, executable, userconfig, identity = self._layout(record['folder'])
            if identity != record['identity'] or executable != record['executable'] or userconfig != record['userconfig']:
                return 'changed'
            data = self._client(folder, userconfig)
            if data is None:
                return 'missing'
            if sha256(data).hexdigest() != record['sha256']:
                return 'changed'
            if record.get('uncertain'):
                return 'changed'
            if self.credentials.validate(record['token'], project, 'hook') is None:
                try:
                    from .device_credentials import MAX_AGE
                    self.credentials.serializer().loads(record['token'], max_age=MAX_AGE)
                except SignatureExpired:
                    return 'expired'
                except Exception:
                    pass
                return 'revoked'
            if record['base_url'] != self.base_url():
                return 'revoked'
            return 'installed'
        except (OSError, ValueError, EditError):
            return 'unavailable'

    def status(self, actor, project):
        self._check(actor, project)
        if not self.supported:
            return self._public('unavailable')
        record = self._record(actor, project)
        return self._public(self._state(actor, project, record), record)

    @contextmanager
    def _managed_file(self, destination, *, exists, delete_access=False):
        """No-follow, exclusive lease: attest and refresh through the SAME handle.

        Windows ancestry stays pinned throughout. CREATE_NEW never follows an
        existing final component. OPEN_EXISTING denies concurrent readers/writers
        and reparse points are rejected before any bytes are written.
        """
        if os.name == 'nt':
            import ctypes
            from ctypes import wintypes
            import msvcrt
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                           wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
            kernel.CreateFileW.restype = wintypes.HANDLE
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            handle = kernel.CreateFileW(str(destination), 0xC0000000 | (0x10000 if delete_access else 0), 0, None,
                                        3 if exists else 1, 0x00200000, None)
            if handle == ctypes.c_void_p(-1).value:
                raise EditError('conflict', 'Luna client is busy or an unrelated selfbuild.py already exists')
            try:
                from scriptneko.game_library.paths import _win
                if _win().attrs(handle) & 0x10:
                    raise GameLibraryPathError('unsafe_path')
                fd = msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY)
            except BaseException:
                kernel.CloseHandle(handle)
                raise
        else:
            flags = os.O_RDWR | os.O_NOFOLLOW | (0 if exists else os.O_CREAT | os.O_EXCL)
            fd = os.open(destination, flags, 0o600)
        with os.fdopen(fd, 'r+b') as stream:
            info = os.fstat(stream.fileno())
            import stat
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise GameLibraryPathError('unsafe_path')
            yield stream

    @staticmethod
    def _rename_new(stream, stage, destination):
        if os.name != 'nt':
            # The production feature is Windows-only. Tests still exercise a
            # no-replace publication; link fails if a destination already exists.
            os.link(stage, destination, follow_symlinks=False)
            stage.unlink()
            return
        import ctypes
        from ctypes import wintypes
        import msvcrt
        name = str(destination)
        encoded = name.encode('utf-16-le')
        class RenameInfo(ctypes.Structure):
            _fields_ = [('Flags', wintypes.DWORD), ('RootDirectory', wintypes.HANDLE),
                        ('FileNameLength', wintypes.DWORD), ('FileName', wintypes.WCHAR * 1)]
        # FILE_RENAME_INFO has a variable UTF-16 tail. Use a fixed ABI header
        # and explicit zero-initialized byte storage rather than constructing
        # variable-size ctypes classes. Retain a NUL beyond FileNameLength.
        # This also handles astral names without Python character counts.
        buffer = ctypes.create_string_buffer(max(ctypes.sizeof(RenameInfo),
            RenameInfo.FileName.offset + len(encoded) + 2))
        info = RenameInfo.from_buffer(buffer)
        info.Flags, info.RootDirectory, info.FileNameLength = 0, None, len(encoded)
        ctypes.memmove(ctypes.addressof(buffer) + RenameInfo.FileName.offset, encoded, len(encoded))
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.SetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
        kernel.SetFileInformationByHandle.restype = wintypes.BOOL
        # Rename the held file object, not a potentially swapped staging path.
        # ReplaceIfExists=False also rejects a raced foreign selfbuild.py.
        if not kernel.SetFileInformationByHandle(msvcrt.get_osfhandle(stream.fileno()), 3,
                                                 buffer, ctypes.sizeof(buffer)):
            error = EditError('conflict', 'Luna client could not be published; an existing file was not replaced')
            error.native_code = ctypes.get_last_error()
            raise error

    @staticmethod
    def _discard_stage(stream, stage):
        if os.name != 'nt':
            stage.unlink(missing_ok=True)
            return
        import ctypes
        from ctypes import wintypes
        import msvcrt
        remove = wintypes.BOOL(True)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.SetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
        kernel.SetFileInformationByHandle.restype = wintypes.BOOL
        # Delete only our still-open temporary file, never a pathname guessed
        # after close. A failed cleanup leaves an inert .tmp, never selfbuild.py.
        kernel.SetFileInformationByHandle(msvcrt.get_osfhandle(stream.fileno()), 4,
                                          ctypes.byref(remove), ctypes.sizeof(remove))

    def _publish_new(self, folder, data):
        stage = folder / ('.scriptneko-luna-' + uuid4().hex + '.tmp')
        with self._managed_file(stage, exists=False, delete_access=True) as stream:
            try:
                stream.write(data); stream.flush(); os.fsync(stream.fileno())
                self._rename_new(stream, stage, folder / 'selfbuild.py')
            except BaseException:
                self._discard_stage(stream, stage)
                raise

    def select(self, actor, project):
        self._check(actor, project)
        if not self.supported:
            raise EditError('unavailable', 'Local Luna setup requires Windows')
        if not self.selecting.acquire(blocking=False):
            raise EditError('conflict', 'Luna folder selection is already open')
        try:
            # Capture the browser owner before even inspecting the old receipt.
            context = self.picker.capture_context()
            old = self._record(actor, project)
            initial = None
            if old:
                try:
                    with pinned_directory(old['folder']) as chosen:
                        initial = chosen
                except (OSError, ValueError):
                    pass
            selected = self.picker(initial_directory=initial, context=context)
            self._check(actor, project)
            if selected is None:
                return self.status(actor, project) | dict(cancelled=True, installed_now=False)
            with pinned_directory(selected) as folder:
                folder, executable, userconfig, identity = self._layout(folder)
                with pinned_directory(folder / userconfig):
                    current = self._client(folder, userconfig)
                    owned = bool(old and os.path.normcase(old['folder']) == os.path.normcase(str(folder))
                                 and old['identity'] == identity
                                 and current is not None and sha256(current).hexdigest() == old['sha256'])
                    if current is not None and not owned:
                        raise EditError('conflict', 'An unrelated selfbuild.py already exists; choose another Luna folder')
                    if owned and self._state(actor, project, old) == 'installed':
                        return self._public('installed', old) | dict(cancelled=False, installed_now=False)
                    self._check(actor, project)
                    token = self.credentials.issue(actor, project, 'hook')
                    base = self.base_url()
                    data = self.source(base, project, token).encode('utf-8')
                    if not 0 < len(data) <= MAX_CLIENT_BYTES:
                        raise EditError('unavailable', 'Generated Luna client exceeds the installation limit')
                    record = dict(folder=str(folder), executable=executable, userconfig=userconfig,
                                  identity=identity, token=token, sha256=sha256(data).hexdigest(), base_url=base)
                    # Persist final-hash intent before atomic publication. A
                    # crash leaves either no final file or a complete known one.
                    self._save(actor, project, record)
                    rollback_uncertain = False
                    try:
                        if not owned:
                            self._publish_new(folder / userconfig, data)
                            return self._public('installed', record) | dict(cancelled=False, installed_now=True)
                        with self._managed_file(folder / userconfig / 'selfbuild.py', exists=owned) as stream:
                            before = stream.read(MAX_CLIENT_BYTES + 1)
                            if owned and sha256(before).hexdigest() != old['sha256']:
                                raise EditError('conflict', 'The Luna client changed before installation')
                            self._check(actor, project)
                            try:
                                stream.seek(0); stream.write(data); stream.truncate(); stream.flush(); os.fsync(stream.fileno())
                            except BaseException:
                                try:
                                    stream.seek(0); stream.write(before); stream.truncate(); stream.flush(); os.fsync(stream.fileno())
                                except BaseException:
                                    rollback_uncertain = True
                                    # Retain an explicit failed intent even when
                                    # readback happens to match buffered bytes.
                                    self._save(actor, project, record | {'uncertain': True})
                                    raise
                                raise
                    except BaseException:
                        # Restore old ownership only on proven old bytes (or a
                        # failed new-stage creation with no published target).
                        # A complete new file keeps its committed intent even
                        # if the response was interrupted after publication.
                        if old and not rollback_uncertain:
                            try:
                                after = self._client(folder, userconfig)
                                if ((owned and after is not None and sha256(after).hexdigest() == old['sha256'])
                                        or (not owned and after is None)):
                                    self._save(actor, project, old)
                            except (OSError, ValueError):
                                pass
                        raise
                    return self._public('installed', record) | dict(cancelled=False, installed_now=True)
        except EditError:
            raise
        except (OSError, GameLibraryPathError, ValueError):
            raise EditError('unavailable', 'Luna folder is unavailable, linked, or not writable') from None
        finally:
            self.selecting.release()
