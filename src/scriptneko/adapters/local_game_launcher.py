"""Local installation bindings and durable, at-most-once native commands.

HTTP owns the direct-loopback/CSRF boundary. This adapter independently checks
the active actor/project authorization before reading private state, choosing a
file and spawning a process. Paths never enter or leave its public receipts.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
from threading import Condition, RLock
import time

from scriptneko.paths import within
from scriptneko.services.projects import ProjectError
from .local_game_native import (
    WindowsExecutablePicker, WindowsDirectoryPicker, launch_process,
    pinned_directory, pinned_executable,
)
from scriptneko.game_library.paths import GameLibraryPathError, validated_local_root


TERMINAL = frozenset({'selected', 'cancelled', 'launched', 'failed', 'uncertain'})
_ERRORS = {
    'selection_failed': 'Could not choose the local game file or directory.',
    'invalid_executable': 'Select a valid Windows game executable.',
    'unsafe_path': 'Select a file or directory on a local drive without linked folders.',
    'source_changed': 'The executable changed. Select it again before launching.',
    'launch_failed': 'The operating system could not start the selected executable.',
    'uncertain': 'The server stopped before confirming the launch. This command will not be repeated.',
    'selection_interrupted': 'The local game selection was interrupted. Select it again.',
    'directory_changed': 'The game directory changed. Select its folder again before applying translations.',
    'forbidden': 'Access to this operation was revoked.',
    'not_found': 'The project is no longer available.',
    'unavailable': 'The local launcher is stopping or unavailable.',
}


class GameLaunchError(ProjectError):
    """Public boundary error; messages deliberately omit machine paths."""


def _id(value):
    if not isinstance(value, str) or not re.fullmatch('[a-f0-9]{32}', value):
        raise GameLaunchError('invalid', 'Expected a canonical project or operation ID')
    return value


def _actor(value):
    if type(value) is not int or not 0 < value < 2**63:
        raise GameLaunchError('unauthenticated', 'Authenticated local administrator required')
    return value


def application_launch_id(operation_id):
    return sha256(('application-launch:' + _id(operation_id)).encode('ascii')).hexdigest()[:32]


class LocalGameLauncher:
    def __init__(self, directory, *, authorize, picker=None, folder_picker=None, launcher=None, initial_directory=None,
                 application_busy=None, executor=None, supported=None, max_operations=100000):
        if not callable(authorize) or type(max_operations) is not int or not 1 <= max_operations <= 100000:
            raise ValueError('Invalid local launcher configuration')
        if initial_directory is not None and not callable(initial_directory):
            raise ValueError('Invalid initial-directory resolver')
        if application_busy is not None and not callable(application_busy):
            raise ValueError('Invalid local application lifecycle port')
        self.directory = Path(directory).absolute()
        self._authorize = authorize
        self._initial_directory = initial_directory
        self._application_busy = application_busy
        self._picker = picker if picker is not None else WindowsExecutablePicker()
        self._folder_picker = folder_picker if folder_picker is not None else WindowsDirectoryPicker()
        self._launcher = launcher if launcher is not None else launch_process
        self._supported = os.name == 'nt' if supported is None else bool(supported)
        self._executor = executor
        self._owns_executor = executor is None
        self._limit = max_operations
        self._lock = RLock()
        self._changed = Condition(self._lock)
        self._stopping = False
        self._initialized = False
        self._active = set()
        self._selecting = False
        self._leases = {}
        self._launch_roots = {}
        if self._supported:
            with self._lock:
                self._initialize()

    def authorize(self, actor, project_id):
        actor, project_id = _actor(actor), _id(project_id)
        self._authorize(actor, project_id)

    def _initialize(self):
        if self._initialized:
            return
        if any(path.is_symlink() or path.is_junction() for path in (self.directory, *self.directory.parents)):
            raise GameLaunchError('unavailable', 'Local launch storage is unavailable')
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._database = within(self.directory, 'launches.sqlite3')
        # Fail closed on pre-planted SQLite sidecar links as well as the database.
        for suffix in ('', '-journal', '-wal', '-shm'):
            within(self.directory, 'launches.sqlite3' + suffix)
        if not self._database.exists():
            fd = os.open(self._database, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
        with self._db() as connection:
            connection.executescript('''
                CREATE TABLE IF NOT EXISTS bindings(
                    actor INTEGER NOT NULL, project_id TEXT NOT NULL, record TEXT NOT NULL,
                    PRIMARY KEY(actor, project_id));
                CREATE TABLE IF NOT EXISTS directories(
                    actor INTEGER NOT NULL, project_id TEXT NOT NULL, record TEXT NOT NULL,
                    PRIMARY KEY(actor, project_id));
                CREATE TABLE IF NOT EXISTS operations(
                    operation_id TEXT PRIMARY KEY, actor INTEGER NOT NULL, project_id TEXT NOT NULL,
                    kind TEXT NOT NULL, state TEXT NOT NULL, revision INTEGER NOT NULL,
                    binding TEXT, error TEXT, intent TEXT, created REAL NOT NULL,
                    location_revision TEXT);
                CREATE INDEX IF NOT EXISTS launcher_owner ON operations(actor, project_id, state);
            ''')
            if 'location_revision' not in {row['name'] for row in connection.execute('PRAGMA table_info(operations)')}:
                # Storage migration preserves previous at-most-once receipts.
                # They remain readable; no old command ever regains execution.
                connection.execute('ALTER TABLE operations ADD COLUMN location_revision TEXT')
            # A crash between recording an intent and confirming Popen is inherently
            # ambiguous. Preserve the receipt and NEVER execute that ID again.
            connection.execute("UPDATE operations SET state='uncertain',error=?,revision=revision+1 WHERE kind='launch' AND state='launching'",
                               (json.dumps(self._error('uncertain')),))
            connection.execute("UPDATE operations SET state='failed',error=?,revision=revision+1 WHERE kind IN ('selection','folder') AND state='selecting'",
                               (json.dumps(self._error('selection_interrupted')),))
        self._initialized = True

    @contextmanager
    def _db(self):
        # Each transaction owns its connection; no worker outlives a shared cursor.
        connection = sqlite3.connect(self._database, timeout=5, isolation_level='IMMEDIATE')
        connection.row_factory = sqlite3.Row
        try:
            connection.execute('PRAGMA synchronous=FULL')
            connection.execute('PRAGMA journal_mode=DELETE')
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _error(code):
        code = code if code in _ERRORS else 'unavailable'
        return {'code': code, 'message': _ERRORS[code]}

    @staticmethod
    def _binding(record):
        return {'filename': Path(record['path']).name} if record else None

    def _public(self, row):
        return {'success': True, 'operation_id': row['operation_id'], 'kind': row['kind'],
                'state': row['state'], 'revision': row['revision'],
                'binding': json.loads(row['binding']) if row['binding'] else None,
                'error': json.loads(row['error']) if row['error'] else None}

    def _owned(self, connection, actor, project_id, operation_id):
        row = connection.execute('SELECT * FROM operations WHERE operation_id=?', (operation_id,)).fetchone()
        if row is None or row['actor'] != actor or row['project_id'] != project_id:
            raise GameLaunchError('not_found', 'Local launch operation not found')
        return row

    def _reconcile(self, connection, row):
        """A worker that ended without publishing an acknowledgement cannot retry.

        Storage may have failed after CreateProcess returned. Once storage works
        again, status/replay must surface uncertainty instead of streaming an
        orphaned nonterminal receipt forever or scheduling another process.
        """
        if row['state'] not in TERMINAL and row['operation_id'] not in self._active:
            state = 'uncertain' if row['kind'] == 'launch' else 'failed'
            code = 'uncertain' if row['kind'] == 'launch' else 'selection_interrupted'
            connection.execute('UPDATE operations SET state=?,error=?,revision=revision+1 WHERE operation_id=?',
                               (state, json.dumps(self._error(code)), row['operation_id']))
            row = connection.execute('SELECT * FROM operations WHERE operation_id=?', (row['operation_id'],)).fetchone()
            self._changed.notify_all()
        return row

    def _record(self, connection, actor, project_id):
        row = connection.execute('SELECT record FROM bindings WHERE actor=? AND project_id=?', (actor, project_id)).fetchone()
        return json.loads(row['record']) if row else None

    def _directory_record(self, connection, actor, project_id):
        row = connection.execute('SELECT record FROM directories WHERE actor=? AND project_id=?', (actor, project_id)).fetchone()
        return json.loads(row['record']) if row else None

    def _location_revision(self, connection, actor, project_id):
        value = {'directory': self._directory_record(connection, actor, project_id),
                 'executable': self._record(connection, actor, project_id)}
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
        return sha256(encoded).hexdigest()

    def _match_location(self, connection, actor, project_id, expected_revision):
        if type(expected_revision) is not str or re.fullmatch('[a-f0-9]{64}', expected_revision) is None:
            raise GameLaunchError('invalid', 'Canonical location_revision required')
        if self._location_revision(connection, actor, project_id) != expected_revision:
            raise GameLaunchError('location_changed', 'The selected game installation changed. Review it and try again.')

    @staticmethod
    def _directory_binding(record):
        return {'name': Path(record['path']).name} if record else None

    @staticmethod
    def _contains(directory, executable):
        try:
            Path(executable).relative_to(Path(directory))
            return True
        except ValueError:
            return False

    @classmethod
    def _overlap(cls, left, right):
        return cls._contains(left, right) or cls._contains(right, left)

    def _assert_directory_idle(self, directory):
        if any(self._overlap(directory, root)
               for root in (*self._leases.values(), *self._launch_roots.values())):
            raise GameLaunchError('conflict', 'Wait for the current local game operation to finish')

    def _assert_idle(self, connection, actor, project_id, *, application=True, exclude_application=None):
        self._reconcile_owner(connection, actor, project_id)
        directory = self._directory_record(connection, actor, project_id)
        executable = self._record(connection, actor, project_id)
        if directory:
            self._assert_directory_idle(directory['path'])
        elif executable:
            self._assert_directory_idle(Path(executable['path']).parent)
        application_active = False
        if application and self._application_busy is not None:
            application_active = (self._application_busy(actor, project_id) if exclude_application is None else
                                  self._application_busy(actor, project_id, exclude_operation=exclude_application))
        if ((actor, project_id) in self._leases or application_active
                or connection.execute(
                "SELECT 1 FROM operations WHERE actor=? AND project_id=? AND state IN ('selecting','launching')",
                (actor, project_id)).fetchone()):
            raise GameLaunchError('conflict', 'Wait for the current local game operation to finish')

    def location(self, actor, project_id):
        """The public installation projection never discloses absolute paths."""
        self.authorize(actor, project_id)
        with self._lock:
            available = self._supported and not self._stopping
            if not available:
                return {'success': True, 'available': False, 'directory': None, 'executable': None, 'revision': None}
            with self._db() as connection:
                self._reconcile_owner(connection, actor, project_id)
                directory = self._directory_record(connection, actor, project_id)
                executable = self._record(connection, actor, project_id)
            if directory is None:
                # Show the trusted installation hint on first open. Resolving it
                # does not launch a process or apply any translation. An already
                # stored directory is displayed even when missing/replaced, so
                # the user can explicitly repair it with the native picker.
                resolved = self.get_directory(actor, project_id)
                if resolved is not None:
                    directory = {'path': str(resolved)}
            with self._db() as connection:
                revision = self._location_revision(connection, actor, project_id)
            return {'success': True, 'available': True,
                    'directory': self._directory_binding(directory), 'executable': self._binding(executable),
                    'revision': revision}

    def get_directory(self, actor, project_id):
        """Private host capability. Only a native selection or trusted import grants it."""
        self.authorize(actor, project_id)
        with self._lock:
            self._ready()
            with self._db() as connection:
                record = self._directory_record(connection, actor, project_id)
                executable = self._record(connection, actor, project_id)
            if record:
                try:
                    with pinned_directory(record['path']) as (path, current):
                        if current != record:
                            raise GameLaunchError('directory_changed', _ERRORS['directory_changed'])
                        return path
                except (OSError, ValueError):
                    raise GameLaunchError('directory_changed', _ERRORS['directory_changed']) from None
            # Local library imports already bind a trusted absolute installation
            # directory. Browser uploads/ZIPs do not create such authority.
            path = self._selection_directory(actor, project_id, executable, prefer_executable=False)
            if path is None:
                return None
            with pinned_directory(path) as (_, record):
                self.authorize(actor, project_id)
                with self._db() as connection:
                    connection.execute('INSERT INTO directories VALUES(?,?,?)',
                                       (actor, project_id, json.dumps(record)))
            return path

    @contextmanager
    def lease_directory(self, actor, project_id, *, expected_revision):
        """Exclude selection/launch without holding an HTTP/lifecycle lock during I/O."""
        self.authorize(actor, project_id)
        key = (actor, project_id)
        with ExitStack() as pins:
            with self._lock:
                self._ready()
                with self._db() as connection:
                    self._assert_idle(connection, actor, project_id, application=False)
                directory = self.get_directory(actor, project_id)
                if directory is None:
                    raise GameLaunchError('conflict', 'Choose a game directory before applying translations')
                selected, evidence = pins.enter_context(pinned_directory(directory))
                with self._db() as connection:
                    if self._directory_record(connection, actor, project_id) != evidence:
                        raise GameLaunchError('directory_changed', _ERRORS['directory_changed'])
                    self._match_location(connection, actor, project_id, expected_revision)
                self._assert_directory_idle(selected)
                self._leases[key] = selected
            try:
                # Keep the complete no-reparse directory chain pinned throughout
                # the write. The lifecycle lock remains free for HTTP and stop().
                yield selected
            finally:
                with self._lock:
                    self._leases.pop(key, None)
                    self._changed.notify_all()

    def _reconcile_owner(self, connection, actor, project_id):
        rows = connection.execute("SELECT * FROM operations WHERE actor=? AND project_id=? AND state IN ('selecting','launching')", (actor, project_id)).fetchall()
        for row in rows:
            self._reconcile(connection, row)

    def clear(self, actor, project_id):
        self.authorize(actor, project_id)
        with self._lock:
            self._ready()
            with self._db() as connection:
                self._assert_idle(connection, actor, project_id)
                connection.execute('DELETE FROM bindings WHERE actor=? AND project_id=?', (actor, project_id))
            return self.location(actor, project_id)

    def clear_directory(self, actor, project_id):
        self.authorize(actor, project_id)
        with self._lock:
            self._ready()
            with self._db() as connection:
                self._assert_idle(connection, actor, project_id)
                connection.execute('DELETE FROM directories WHERE actor=? AND project_id=?', (actor, project_id))
                connection.execute('DELETE FROM bindings WHERE actor=? AND project_id=?', (actor, project_id))
            return self.location(actor, project_id)

    def _ready(self):
        if not self._supported or self._stopping:
            raise GameLaunchError('unavailable', 'Local game launching requires an active Windows host')

    def _begin(self, actor, project_id, operation_id, kind, *, expected_revision=None, after_application=None):
        self.authorize(actor, project_id)
        operation_id = _id(operation_id)
        if kind == 'launch' and (type(expected_revision) is not str
                                or re.fullmatch('[a-f0-9]{64}', expected_revision) is None):
            raise GameLaunchError('invalid', 'Canonical location_revision required')
        if after_application is not None and (kind != 'launch' or operation_id != application_launch_id(after_application)):
            raise GameLaunchError('invalid', 'Invalid application launch handoff')
        with self._lock:
            self._ready()
            with self._db() as connection:
                existing = connection.execute('SELECT * FROM operations WHERE operation_id=?', (operation_id,)).fetchone()
                if existing:
                    existing = self._owned(connection, actor, project_id, operation_id)
                    if existing['kind'] != kind:
                        raise GameLaunchError('conflict', 'Operation ID already belongs to another local action')
                    if kind == 'launch' and existing['location_revision'] != expected_revision:
                        raise GameLaunchError('conflict', 'Operation ID already belongs to another game installation revision')
                    return self._public(self._reconcile(connection, existing))
                self._reconcile_owner(connection, actor, project_id)
                self._assert_idle(connection, actor, project_id, exclude_application=after_application)
                if (len(self._active) >= 4 or kind in {'selection', 'folder'} and self._selecting):
                    raise GameLaunchError('conflict', 'A local game operation is already in progress')
                if connection.execute('SELECT COUNT(*) FROM operations').fetchone()[0] >= self._limit:
                    raise GameLaunchError('limit', 'Local operation history is full; no launch receipts have been discarded')
                record = self._record(connection, actor, project_id)
                directory_record = self._directory_record(connection, actor, project_id)
                if kind == 'launch':
                    self._match_location(connection, actor, project_id, expected_revision)
                if kind == 'launch' and record is None:
                    raise GameLaunchError('conflict', 'Choose a game executable before launching')
                state = 'selecting' if kind in {'selection', 'folder'} else 'launching'
                public_binding = (self._directory_binding(directory_record)
                                  if kind == 'folder' else self._binding(record))
                launch_root = (Path(directory_record['path']) if directory_record else Path(record['path']).parent) if kind == 'launch' else None
                connection.execute('INSERT INTO operations VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                                   (operation_id, actor, project_id, kind, state, 1,
                                    json.dumps(public_binding), None,
                                    json.dumps(record) if record else None, time.time(),
                                    expected_revision if kind == 'launch' else None))
                receipt = self._public(self._owned(connection, actor, project_id, operation_id))
            self._active.add(operation_id)
            if kind == 'launch':
                self._launch_roots[operation_id] = launch_root
            if kind in {'selection', 'folder'}:
                self._selecting = True
            self._changed.notify_all()
            if self._executor is None:
                self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='scriptneko-game-launch')
            try:
                # Capture the clicked browser before queueing or filesystem I/O.
                # This private native context is never persisted or accepted in JSON.
                picker = self._folder_picker if kind == 'folder' else self._picker
                context = picker.capture_context() if kind in {'selection', 'folder'} else None
                self._executor.submit(self._work, actor, project_id, operation_id, kind, record, context)
            except Exception:
                # The durable ID is retained even if scheduling was ambiguous.
                try:
                    self._finish(operation_id, 'uncertain' if kind == 'launch' else 'failed',
                                 error='uncertain' if kind == 'launch' else 'unavailable')
                finally:
                    self._active.discard(operation_id)
                    self._launch_roots.pop(operation_id, None)
                    if kind in {'selection', 'folder'}:
                        self._selecting = False
                    self._changed.notify_all()
            return receipt

    def select(self, actor, project_id, operation_id):
        return self._begin(actor, project_id, operation_id, 'selection')

    def select_directory(self, actor, project_id, operation_id):
        return self._begin(actor, project_id, operation_id, 'folder')

    def launch(self, actor, project_id, operation_id, *, expected_revision):
        return self._begin(actor, project_id, operation_id, 'launch', expected_revision=expected_revision)

    def launch_after_application(self, actor, project_id, operation_id, *, expected_revision, application_id):
        """Host-only committed application handoff; never exposed by HTTP."""
        return self._begin(actor, project_id, operation_id, 'launch',
                           expected_revision=expected_revision, after_application=application_id)

    def _finish(self, operation_id, state, *, record=None, directory=None, error=None):
        with self._lock:
            with self._db() as connection:
                row = connection.execute('SELECT * FROM operations WHERE operation_id=?', (operation_id,)).fetchone()
                if not row or row['state'] in TERMINAL:
                    return
                if state == 'selected':
                    if directory or row['kind'] == 'folder':
                        self._assert_directory_idle((directory or record)['path'])
                    if row['kind'] == 'folder':
                        directory = record
                        executable = self._record(connection, row['actor'], row['project_id'])
                        if executable and not self._contains(directory['path'], executable['path']):
                            connection.execute('DELETE FROM bindings WHERE actor=? AND project_id=?',
                                               (row['actor'], row['project_id']))
                    else:
                        connection.execute('INSERT INTO bindings VALUES(?,?,?) ON CONFLICT(actor,project_id) DO UPDATE SET record=excluded.record',
                                           (row['actor'], row['project_id'], json.dumps(record)))
                    if directory:
                        connection.execute('INSERT INTO directories VALUES(?,?,?) ON CONFLICT(actor,project_id) DO UPDATE SET record=excluded.record',
                                           (row['actor'], row['project_id'], json.dumps(directory)))
                public_binding = (self._directory_binding(record) if row['kind'] == 'folder'
                                  else self._binding(record)) if record else None
                connection.execute('UPDATE operations SET state=?,revision=revision+1,binding=?,error=? WHERE operation_id=?',
                                   (state, json.dumps(public_binding) if record else row['binding'],
                                    json.dumps(self._error(error)) if error else None, operation_id))
            self._changed.notify_all()

    def _import_directory(self, actor, project_id):
        if self._initial_directory is not None:
            try:
                value = self._initial_directory(actor, project_id)
                if value is not None:
                    return validated_local_root(value)
            except ProjectError:
                raise
            except (OSError, ValueError):
                # An unavailable import folder must not block explicit selection.
                # ProjectError is deliberately not swallowed: revocation wins.
                pass
        return None

    def _selection_directory(self, actor, project_id, record, *, prefer_executable=True):
        # Both native pickers share the project installation root. Browser MRU
        # history and another project's directory cannot override this binding.
        with self._lock:
            with self._db() as connection:
                directory = self._directory_record(connection, actor, project_id)
        if directory:
            try:
                with pinned_directory(directory['path']) as (path, current):
                    if current == directory:
                        return path
            except (OSError, ValueError):
                pass
        if record and prefer_executable:
            try:
                return validated_local_root(Path(record['path']).parent)
            except (OSError, KeyError, TypeError, ValueError):
                pass
        directory = self._import_directory(actor, project_id)
        if directory is not None:
            return directory
        if record:
            try:
                return validated_local_root(Path(record['path']).parent)
            except (OSError, KeyError, TypeError, ValueError):
                pass
        return None

    def _compatible_directory(self, actor, project_id, executable, suggested):
        with self._lock:
            with self._db() as connection:
                remembered = self._directory_record(connection, actor, project_id)
        if remembered and self._contains(remembered['path'], executable):
            try:
                with pinned_directory(remembered['path']) as (_, current):
                    if current == remembered:
                        return remembered
            except (OSError, ValueError):
                pass
        imported = (suggested if suggested is not None and self._contains(suggested, executable)
                    else self._import_directory(actor, project_id))
        path = imported if imported is not None and self._contains(imported, executable) else Path(executable).parent
        with pinned_directory(path) as (_, current):
            return current

    def _work(self, actor, project_id, operation_id, kind, record, context):
        spawn_attempted = False
        try:
            self.authorize(actor, project_id)
            with self._lock:
                self._ready()
                with self._db() as connection:
                    if self._owned(connection, actor, project_id, operation_id)['state'] in TERMINAL:
                        return
            if kind in {'selection', 'folder'}:
                directory = self._selection_directory(actor, project_id, record)
                self.authorize(actor, project_id)
                with self._lock:
                    self._ready()
                picker = self._folder_picker if kind == 'folder' else self._picker
                selected = picker(initial_directory=directory, context=context)
                if selected is None:
                    self._finish(operation_id, 'cancelled')
                    return
                port = pinned_directory if kind == 'folder' else pinned_executable
                with port(selected) as (_, selected_record):
                    directory_record = (None if kind == 'folder' else
                                        self._compatible_directory(actor, project_id, selected, directory))
                    self.authorize(actor, project_id)
                    with self._lock:
                        self._ready()
                        self._finish(operation_id, 'selected', record=selected_record, directory=directory_record)
            else:
                with pinned_executable(record['path']) as (path, current):
                    if current != record:
                        raise GameLibraryPathError('source_changed')
                    self.authorize(actor, project_id)
                    # Hold the lifecycle lock across CreateProcess to close the
                    # check/spawn race with stop(). Games are NOT owned children.
                    with self._lock:
                        self._ready()
                        spawn_attempted = True
                        self._launcher(path)
                        self._finish(operation_id, 'launched', record=record)
        except Exception as error:
            if spawn_attempted:
                # Every failure after entering the process port is ambiguous,
                # including a storage or OS error publishing its acknowledgement.
                self._finish(operation_id, 'uncertain', error='uncertain')
            elif isinstance(error, GameLibraryPathError):
                code = error.code if error.code in {'invalid_executable', 'source_changed'} else 'unsafe_path'
                self._finish(operation_id, 'failed', error=code)
            elif isinstance(error, ProjectError):
                self._finish(operation_id, 'failed', error=error.code if error.code in {'forbidden', 'not_found'} else 'unavailable')
            else:
                self._finish(operation_id, 'failed', error='selection_failed' if kind in {'selection', 'folder'} else 'launch_failed')
        finally:
            with self._lock:
                self._active.discard(operation_id)
                self._launch_roots.pop(operation_id, None)
                if kind in {'selection', 'folder'}:
                    self._selecting = False
                self._changed.notify_all()

    def status(self, actor, project_id, operation_id):
        self.authorize(actor, project_id)
        operation_id = _id(operation_id)
        with self._lock:
            self._ready()
            with self._db() as connection:
                return self._public(self._reconcile(connection, self._owned(connection, actor, project_id, operation_id)))

    def events(self, actor, project_id, operation_id, *, after_revision=0, heartbeat=15):
        if type(after_revision) is not int or after_revision < 0 or not 0 < heartbeat <= 30:
            raise GameLaunchError('invalid', 'Invalid local operation stream options')
        revision = after_revision
        while True:
            with self._changed:
                receipt = self.status(actor, project_id, operation_id)
                if receipt['revision'] > revision:
                    revision = receipt['revision']
                else:
                    if receipt['state'] in TERMINAL:
                        return
                    self._changed.wait(timeout=heartbeat)
                    receipt = self.status(actor, project_id, operation_id)
            if receipt['revision'] > after_revision:
                after_revision = receipt['revision']
                yield receipt
            else:
                yield None
            if receipt['state'] in TERMINAL:
                return

    def stop(self):
        with self._lock:
            self._stopping = True
            self._changed.notify_all()
        for picker in (self._picker, self._folder_picker):
            cancel = getattr(picker, 'cancel', None)
            if callable(cancel):
                cancel()
        if self._owns_executor and self._executor is not None:
            self._executor.shutdown(wait=False, cancel_futures=True)
