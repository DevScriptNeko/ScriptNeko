"""Bounded, recoverable native application; no HTTP paths or executable commands.

The caller supplies an explicitly granted root and trusted export paths. Each
destination is independently constrained by the immutable application plan.
Directory ancestors remain pinned against replacement for the whole operation.
Installed files are replaced atomically, never modified through hard links.
"""
from contextlib import contextmanager, ExitStack
from hashlib import sha256
import ctypes
import errno
import json
import os
from pathlib import Path
import re
import shutil
from threading import Lock
import unicodedata
from uuid import uuid4

from scriptneko.game_library.paths import (
    GameLibraryPathError, file_identity, open_readonly, pinned_directory, read_scope, validated_local_root,
)


# Kept independent of the plugin host so the standalone installer can embed it.
MAX_FILES = 8192
MAX_EXTRA_FILES = 4096
MAX_BYTES = 16 * 1024**3
MAX_JSON = 32 * 1024**2
CHUNK = 1024**2
META = '.scriptneko'
JOURNAL = META + '/application.json'
PHASES = {'prepared', 'applying', 'rolling_back', 'recovery_required', 'completed'}
_ID = re.compile(r'[a-f0-9]{32}\Z')
_HASH = re.compile(r'[a-f0-9]{64}\Z')
_locks = {}
_locks_guard = Lock()


class GameApplicationError(ValueError):
    """Stable public code; deliberately never contains machine paths."""
    def __init__(self, code, *, differences=()):
        super().__init__(code)
        self.code = code
        self.differences = tuple(differences)


def _require(condition, code):
    if not condition:
        raise GameApplicationError(code)


def _identifier(value):
    return type(value) is str and _ID.fullmatch(value) is not None


def _digest(value, code='invalid_plan'):
    _require(type(value) is dict and type(value.get('size')) is int
             and 0 <= value['size'] <= MAX_BYTES and type(value.get('sha256')) is str
             and _HASH.fullmatch(value['sha256']) is not None, code)
    return {'size': value['size'], 'sha256': value['sha256']}


def _parts(value, *, metadata=False):
    _require(type(value) is str and 0 < len(value) <= 4096, 'invalid_plan')
    parts = value.split('/')
    _require(len(parts) <= 64, 'invalid_plan')
    for part in parts:
        _require(part and part not in {'.', '..'} and unicodedata.normalize('NFC', part) == part
                 and len(part.encode('utf-16-le', errors='surrogatepass')) <= 510
                 and not part.endswith((' ', '.'))
                 and not any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF
                             or c in '<>:"\\|?*' for c in part)
                 and not re.match(r'(?i)^(con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.|$)', part),
                 'invalid_plan')
        _require(metadata or not part.casefold().startswith(META), 'invalid_plan')
    return parts


def _base(plan):
    return {key: plan.get(key) for key in ('schema_version', 'project_id', 'source_import_id', 'fingerprint')}


def _tree(values):
    files = {value.casefold() for value in values}
    _require(len(files) == len(values), 'invalid_plan')
    directories = {}
    for value in values:
        parts = _parts(value)
        for index in range(1, len(parts)):
            prefix = '/'.join(parts[:index])
            key = prefix.casefold()
            _require(key not in files and directories.get(key, prefix) == prefix, 'invalid_plan')
            directories[key] = prefix


def _plan(value):
    _require(type(value) is dict and value.get('schema_version') == 1
             and _identifier(value.get('project_id')) and _identifier(value.get('source_import_id'))
             and type(value.get('fingerprint')) is str and _HASH.fullmatch(value['fingerprint'])
             and type(value.get('files')) is list and 1 <= len(value['files']) <= MAX_FILES,
             'invalid_plan')
    files = []
    for item in value['files']:
        _require(type(item) is dict, 'invalid_plan')
        name, path = '/'.join(_parts(item.get('name'))), '/'.join(_parts(item.get('path')))
        files.append({'name': name, 'path': path, **_digest(item)})
    _tree([file['name'] for file in files])
    _tree([file['path'] for file in files])
    _require(sum(file['size'] for file in files) <= MAX_BYTES, 'invalid_plan')
    return _base(value) | {'files': files}


def _state(value, plan, code='invalid_state'):
    _require(type(value) is dict and _base(value) == _base(plan)
             and type(value.get('files')) is list and len(value['files']) == len(plan['files']), code)
    result = []
    for item, source in zip(value['files'], plan['files']):
        _require(type(item) is dict and item.get('name') == source['name']
                 and item.get('path') == source['path'] and _digest(item.get('original'), code) == _digest(source), code)
        result.append({'name': source['name'], 'path': source['path'],
                       'original': _digest(source), 'applied': _digest(item.get('applied'), code)})
    extras = value.get('extras', [])
    _require(type(extras) is list and len(extras) <= MAX_EXTRA_FILES
             and len(extras) + len(result) <= MAX_FILES, code)
    normalized = []
    for extra in extras:
        _require(type(extra) is dict and set(extra) == {'path', 'original', 'applied', 'original_backup'}, code)
        path = '/'.join(_parts(extra.get('path')))
        original = None if extra['original'] is None else _digest(extra['original'], code)
        applied = None if extra['applied'] is None else _digest(extra['applied'], code)
        backup = extra['original_backup']
        _require((backup is None and (original is None or original == applied)) or
                 (original is not None and type(backup) is str and re.fullmatch(
                     r'\.scriptneko/operations/[a-f0-9]{32}/originals/(?:0|[1-9][0-9]{0,3})\.bin', backup)), code)
        normalized.append({'path': path, 'original': original, 'applied': applied, 'original_backup': backup})
    _tree([file['path'] for file in result] + [extra['path'] for extra in normalized])
    _require(sum(file['applied']['size'] for file in result) +
             sum(extra['applied']['size'] for extra in normalized if extra['applied'] is not None) <= MAX_BYTES, code)
    _require(sum(file['size'] for file in plan['files']) +
             sum(extra['original']['size'] for extra in normalized if extra['original'] is not None) <= MAX_BYTES, code)
    return _base(plan) | {'files': result} | ({'extras': normalized} if normalized else {})


def _journal(value, plan):
    if type(value) is dict and value.get('schema_version') == 1:
        raise GameApplicationError('foreign_recovery_required')
    _require(type(value) is dict and type(value.get('schema_version')) is int
             and value['schema_version'] in {2, 3} and value.get('engine') == 'native'
             and all(value.get(key) == plan[key] for key in ('project_id', 'source_import_id', 'fingerprint'))
             and _identifier(value.get('operation_id')) and type(value.get('backup')) is bool
             and type(value.get('phase')) is str and value['phase'] in PHASES and type(value.get('entries')) is list
             and 1 <= len(value['entries']) <= MAX_FILES, 'invalid_journal')
    previous = None if value.get('previous_state') is None else _state(value['previous_state'], plan, 'invalid_journal')
    following = _state(value.get('next_state'), plan, 'invalid_journal')
    old_extras = {extra['path']: extra for extra in (previous or {}).get('extras', [])}
    new_extras = {extra['path']: extra for extra in following.get('extras', [])}
    _require(set(old_extras) <= set(new_extras) and
             (value['schema_version'] == 3 or not old_extras and not new_extras), 'invalid_journal')
    by_name = {source['name']: index for index, source in enumerate(plan['files'])}
    seen, seen_extras = set(), set()
    for index, entry in enumerate(value['entries']):
        _require(type(entry) is dict and type(entry.get('index')) is int and entry['index'] == index
                 and type(entry.get('status')) is str and entry['status'] in
                 {'pending', 'applying', 'applied', 'restored'}, 'invalid_journal')
        if entry.get('kind') == 'extra':
            path = entry.get('path')
            _require(type(path) is str and path in new_extras and path not in seen_extras
                     and entry.get('name') == path and value['schema_version'] == 3, 'invalid_journal')
            extra, old = new_extras[path], old_extras.get(path)
            before = old['applied'] if old else extra['original']
            _require(entry.get('before') == before and entry.get('after') == extra['applied']
                     and before != extra['applied'], 'invalid_journal')
            if old:
                _require(extra['original'] == old['original'] and
                         (extra['original_backup'] == old['original_backup'] or
                          old['original_backup'] is None and extra['original_backup'] ==
                          META + '/operations/' + value['operation_id'] + '/originals/' + str(index) + '.bin'),
                         'invalid_journal')
            elif extra['original'] is not None:
                _require(extra['original_backup'] == META + '/operations/' + value['operation_id'] +
                         '/originals/' + str(index) + '.bin', 'invalid_journal')
            _require(before is None or value['backup'], 'invalid_journal')
            seen_extras.add(path)
            continue
        _require('kind' not in entry, 'invalid_journal')
        name = entry.get('name')
        _require(type(name) is str and name in by_name and name not in seen, 'invalid_journal')
        source_index = by_name[name]
        source = plan['files'][source_index]
        before = previous['files'][source_index]['applied'] if previous else _digest(source)
        after = following['files'][source_index]['applied']
        _require(entry.get('path') == source['path'] and _digest(entry.get('before'), 'invalid_journal') == before
                 and _digest(entry.get('after'), 'invalid_journal') == after and before != after, 'invalid_journal')
        seen.add(source['name'])
    for index, source in enumerate(plan['files']):
        if source['name'] not in seen:
            _require(following['files'][index]['applied'] ==
                     (previous['files'][index]['applied'] if previous else _digest(source)), 'invalid_journal')
    for path, extra in new_extras.items():
        if path not in seen_extras:
            _require(path in old_extras and extra == old_extras[path], 'invalid_journal')
    return value


def _public_error(error):
    if isinstance(error, GameApplicationError):
        return error
    if isinstance(error, GameLibraryPathError):
        return GameApplicationError('unsafe_path')
    if isinstance(error, OSError):
        return GameApplicationError('storage_full' if error.errno == errno.ENOSPC else
                                    'permission_denied' if error.errno in {errno.EACCES, errno.EPERM} else 'filesystem_error')
    return GameApplicationError('filesystem_error')


class _Filesystem:
    def __init__(self, root, fault=None):
        self.root = validated_local_root(root)
        self.pins = {}
        self.fault = fault
        self._read_lease = ExitStack()
        self.reader = None

    def __enter__(self):
        self.pin('')
        try:
            self.reader = self._read_lease.enter_context(read_scope(self.root))
        except BaseException:
            self._read_lease.close()
            self.unpin('')
            raise
        return self

    def __exit__(self, *_):
        try:
            self._read_lease.close()
        finally:
            self.reader = None
            self.unpin('')

    def pin(self, relative, *, create=False):
        if relative in self.pins:
            return
        parts = _parts(relative, metadata=True) if relative else []
        if parts:
            parent = '/'.join(parts[:-1])
            self.pin(parent, create=create)
            if create:
                try:
                    os.mkdir(self.root.joinpath(*parts))
                except FileExistsError:
                    pass
        stack = ExitStack()
        try:
            stack.enter_context(pinned_directory(self.root.joinpath(*parts)))
            self.pins[relative] = stack
        except BaseException:
            stack.close()
            raise

    def unpin(self, relative):
        for name in sorted(tuple(self.pins), key=len, reverse=True):
            if name == relative or name.startswith(relative + '/') or relative == '':
                self.pins.pop(name).close()

    def path(self, relative, *, create_parent=False):
        parts = _parts(relative, metadata=True)
        self.pin('/'.join(parts[:-1]), create=create_parent)
        return self.root.joinpath(*parts)

    def hook(self, event, **details):
        if self.fault:
            self.fault(event, details)

    def hash(self, relative, expected=None, *, checkpoint=None, alternate=None):
        self.path(relative)
        with self.reader.open(relative) as stream:
            identity = dict(file_identity(stream))
            _require(identity['size'] <= MAX_BYTES, 'source_changed')
            if expected is not None:
                _require(identity['size'] == expected['size'] or
                         alternate is not None and identity['size'] == alternate['size'], 'source_changed')
            digest, size = sha256(), 0
            while chunk := stream.read(CHUNK):
                if checkpoint:
                    checkpoint()
                size += len(chunk)
                _require(size <= MAX_BYTES, 'source_changed')
                digest.update(chunk)
            _require(dict(file_identity(stream)) == identity and size == identity['size'], 'source_changed')
            return {'size': size, 'sha256': digest.hexdigest()}

    def probe(self, relative, *, checkpoint=None):
        """Return an observed digest or absence; every existing ancestor is pinned."""
        try:
            return self.hash(relative, checkpoint=checkpoint)
        except GameLibraryPathError as error:
            if error.code == 'missing_path':
                return None
            raise

    @contextmanager
    def lease_json(self, relative):
        """Validate once and deny replacement or modification until the phase ends."""
        self.path(relative)
        with self.reader.open(relative) as stream:
            _require(os.fstat(stream.fileno()).st_size <= MAX_JSON, 'invalid_metadata')
            content = stream.read(MAX_JSON + 1)
            _require(len(content) <= MAX_JSON, 'invalid_metadata')
            try:
                value = json.loads(content)
            except (ValueError, UnicodeError, RecursionError) as error:
                raise GameApplicationError('invalid_metadata') from error
            yield value

    def read_json(self, relative):
        try:
            with self.lease_json(relative) as value:
                return value
        except GameLibraryPathError as error:
            if error.code == 'missing_path':
                return None
            raise

    @staticmethod
    def replace(source, destination, *, overwrite=True):
        if os.name == 'nt':
            from ctypes import wintypes
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel.MoveFileExW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
            kernel.MoveFileExW.restype = wintypes.BOOL
            if not kernel.MoveFileExW(str(source), str(destination), (1 if overwrite else 0) | 8):
                raise ctypes.WinError(ctypes.get_last_error())
        else:
            if overwrite:
                os.replace(source, destination)
            else:
                os.link(source, destination)
                source.unlink()
            fd = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)

    def write(self, relative, chunks, *, expected=None, before=None, absent=False):
        destination = self.path(relative, create_parent=True)
        temporary = destination.with_name('.sn-native-' + uuid4().hex + '.tmp')
        digest, size = sha256(), 0
        try:
            flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0)
            with os.fdopen(os.open(temporary, flags, 0o600), 'wb') as stream:
                for chunk in chunks:
                    size += len(chunk)
                    _require(size <= (expected['size'] if expected else MAX_JSON), 'output_mismatch')
                    digest.update(chunk)
                    stream.write(chunk)
                result = {'size': size, 'sha256': digest.hexdigest()}
                _require(expected is None or result == expected, 'output_mismatch')
                stream.flush()
                os.fsync(stream.fileno())
            if before is not None:
                _require(self.hash(relative, before) == before, 'source_changed')
            if absent:
                _require(self.probe(relative) is None, 'source_changed')
            self.hook('before_replace', path=relative)
            self.replace(temporary, destination, overwrite=not absent)
            self.hook('after_replace', path=relative)
            return result
        finally:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass

    def write_json(self, relative, value):
        data = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')
        _require(len(data) <= MAX_JSON, 'invalid_metadata')
        self.write(relative, [data])

    def copy_local(self, source, target, expected, *, before=None, absent=False, progress=None):
        with self.reader.open(source) as stream:
            def chunks():
                while chunk := stream.read(CHUNK):
                    if progress:
                        progress(len(chunk))
                    yield chunk
            return self.write(target, chunks(), expected=expected, before=before, absent=absent)

    def copy_export(self, source, target, expected, progress):
        _require(isinstance(source, Path) and source.is_absolute(), 'invalid_outputs')
        with open_readonly(source.parent, source.name, prevent_changes=True, writable_parents=True) as stream:
            _require(os.fstat(stream.fileno()).st_size == expected['size'], 'output_mismatch')
            def chunks():
                while chunk := stream.read(CHUNK):
                    progress(len(chunk))
                    yield chunk
            return self.write(target, chunks(), expected=expected)

    def remove(self, relative, *, expected=None):
        try:
            destination = self.path(relative)
            if expected is not None:
                _require(self.hash(relative, expected) == expected, 'source_changed')
            with self.reader.open(relative):
                pass
            self.hook('before_remove', path=relative)
            destination.unlink()
            self.hook('after_remove', path=relative)
        except GameLibraryPathError as error:
            if error.code != 'missing_path':
                raise

    def remove_directory(self, relative):
        path = self.path(relative)
        self.unpin(relative)
        try:
            path.rmdir()
        except FileNotFoundError:
            pass


def _progress(callback, phase, done=0, total=0, file=None):
    if callback:
        try:
            callback({'phase': phase, 'done': done, 'total': total, **({'file': file} if file else {})})
        except Exception as error:
            # The coordinator uses live progress as its revocation/shutdown
            # checkpoint. Recovery must finish even after that guard is revoked.
            if phase not in {'rolling_back', 'recovery_required', 'completed'}:
                code = getattr(error, 'code', None)
                raise GameApplicationError(code if code in {'forbidden', 'unavailable', 'aborted'} else 'aborted') from error


def _checkpoint(callback, phase):
    if callback:
        try:
            callback(phase)
        except Exception as error:
            code = getattr(error, 'code', None)
            raise GameApplicationError(code if code in {'forbidden', 'unavailable', 'aborted'} else 'aborted') from error


class NativeGameApplication:
    """Filesystem engine; coordinator owns actor authority and durable HTTP jobs.

    ``fault(event, details)`` is a test-only injection port. Normal exceptions
    attempt rollback; BaseException simulates abrupt process loss for recovery.
    """
    def __init__(self, *, fault=None):
        self._fault = fault

    @contextmanager
    def _locked(self, root, *, write):
        _require(os.name == 'nt', 'unsupported')
        try:
            root = validated_local_root(root)
        except (OSError, GameLibraryPathError) as error:
            raise _public_error(error) from error
        key = os.path.normcase(str(root))
        with _locks_guard:
            lock = _locks.setdefault(key, Lock())
        _require(lock.acquire(blocking=False), 'busy')
        try:
            with _Filesystem(root, self._fault) as fs:
                if not write:
                    yield fs
                    return
                fs.pin(META, create=True)
                lock_path = fs.path(META + '/native.lock')
                try:
                    fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                except FileExistsError:
                    pass
                else:
                    os.close(fd)
                with open_readonly(root, META + '/native.lock', prevent_changes=True, writable_parents=True) as stream:
                    try:
                        if os.name == 'nt':
                            import msvcrt
                            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                        else:
                            import fcntl
                            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except OSError as error:
                        raise GameApplicationError('busy') from error
                    try:
                        yield fs
                    finally:
                        if os.name == 'nt':
                            stream.seek(0)
                            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                        else:
                            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        except Exception as error:
            if isinstance(error, GameApplicationError):
                raise
            raise _public_error(error) from error
        finally:
            lock.release()

    @staticmethod
    def _state_path(plan):
        return META + '/state-' + plan['project_id'] + '.json'

    def _metadata(self, fs, plan):
        journal = self._read_journal(fs, plan)
        value = fs.read_json(self._state_path(plan))
        state = _state(value, plan) if value is not None else None
        return state, journal

    @staticmethod
    def _operation(journal):
        return META + '/operations/' + journal['operation_id']

    def _owner(self, fs, journal):
        marker = fs.read_json(self._operation(journal) + '/owner.json')
        _require(marker == {key: journal[key] for key in
                            ('schema_version', 'engine', 'project_id', 'source_import_id', 'fingerprint', 'operation_id')},
                 'invalid_journal')

    @staticmethod
    def _cursor(journal):
        # The operation plan stays immutable during application. Bind the small
        # durable write intent to its exact contents, including both states.
        data = json.dumps(journal, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()
        return {'operation_id': journal['operation_id'], 'journal_sha256': sha256(data).hexdigest(),
                'attempted': 0}

    def _read_journal(self, fs, plan):
        raw = fs.read_json(JOURNAL)
        if raw is None:
            return None
        if not isinstance(raw, dict) or raw.get('phase') != 'applying_indexed':
            return _journal(raw, plan)  # includes the older per-file journal
        journal = _journal(dict(raw, phase='applying'), plan)
        cursor = fs.read_json(self._operation(journal) + '/intent.json')
        _require(type(cursor) is dict and type(cursor.get('attempted')) is int
                 and 0 <= cursor['attempted'] <= len(journal['entries'])
                 and cursor == dict(self._cursor(journal), attempted=cursor['attempted'])
                 and all(item['status'] == 'pending' for item in journal['entries']), 'invalid_journal')
        # An interrupted atomic replace may have succeeded. Rollback checks
        # actual bytes before restoring each attempted entry. Later entries
        # are still foreign even if someone copied identical bytes there.
        for entry in journal['entries'][:cursor['attempted']]:
            entry['status'] = 'applying'
        return journal

    @contextmanager
    def _lease_journal(self, fs, journal):
        # On Windows the scoped reader denies writes and deletion on the
        # validated file for the entire phase, including between callbacks.
        with fs.lease_json(JOURNAL) as actual:
            _require(actual == journal, 'recovery_required')
            yield

    def _matches(self, fs, state, *, checkpoint=None):
        return (all(fs.hash(file['path'], file['applied'], checkpoint=checkpoint) == file['applied']
                    for file in state['files']) and
                all(fs.probe(extra['path'], checkpoint=checkpoint) == extra['applied']
                    for extra in state.get('extras', [])))

    def _extra_backups(self, fs, plan, extras, *, checkpoint=None):
        """Read each referenced receipt once, no matter how many extras it owns."""
        groups = {}
        for extra in extras:
            relative = extra['original_backup']
            if relative is not None:
                groups.setdefault(relative.split('/')[2], []).append(extra)
        verified = {}
        try:
            for identity, members in groups.items():
                receipt = _journal(fs.read_json(META + '/operations/' + identity + '/receipt.json'), plan)
                self._owner(fs, receipt)
                _require(receipt['phase'] == 'completed' and receipt['backup']
                         and receipt['operation_id'] == identity, 'invalid_backup')
                for extra in members:
                    relative = extra['original_backup']
                    index = int(relative.split('/')[-1][:-4])
                    entry = receipt['entries'][index]
                    _require(entry.get('kind') == 'extra' and entry['path'] == extra['path']
                             and entry['before'] == extra['original']
                             and fs.hash(relative, extra['original'], checkpoint=checkpoint) == extra['original'],
                             'invalid_backup')
                    verified[extra['path']] = fs.path(relative)
        except (IndexError, ValueError, OSError, GameLibraryPathError, GameApplicationError) as error:
            if getattr(error, 'code', None) in {'forbidden', 'unavailable', 'aborted'}:
                raise
            raise GameApplicationError('invalid_backup') from error
        return verified

    def _completed(self, fs, plan, journal):
        if journal['phase'] != 'completed':
            return False
        self._owner(fs, journal)
        state = fs.read_json(self._state_path(plan))
        if state != journal['next_state']:
            return False
        try:
            return self._matches(fs, journal['next_state'])
        except (GameLibraryPathError, GameApplicationError, OSError):
            return False

    def _cleanup(self, fs, plan, journal, *, keep_backup):
        operation = self._operation(journal)
        self._owner(fs, journal)
        if keep_backup:
            fs.write_json(operation + '/receipt.json', journal)
        # Retire the durable active decision BEFORE deleting any recovery bytes.
        current = fs.read_json(JOURNAL)
        if current is not None:
            _require(_journal(current, plan) == journal, 'recovery_required')
            fs.remove(JOURNAL)
        fs.remove(operation + '/intent.json')
        for folder in ('stage',) if keep_backup else ('stage', 'originals'):
            for entry in journal['entries']:
                fs.remove(operation + '/' + folder + '/' + str(entry['index']) + '.bin')
            fs.remove_directory(operation + '/' + folder)
        if not keep_backup:
            fs.remove(operation + '/owner.json')
            fs.remove(operation + '/receipt.json')
            fs.remove_directory(operation)

    def _rollback(self, fs, plan, journal, on_progress):
        self._owner(fs, journal)
        _require(self._read_journal(fs, plan) == journal, 'recovery_required')
        # Revocation is durable before touching any installed file. A published
        # completed decision must never survive a partial restoration.
        operation = self._operation(journal)
        try:
            journal['phase'] = 'rolling_back'
            fs.write_json(JOURNAL, journal)
            # A prepared transaction may have crashed during staging/backups;
            # no replacement occurs before all original bytes are verified.
            needs = []
            unknown = False
            for entry in journal['entries']:
                current = fs.probe(entry['path']) if entry.get('kind') == 'extra' else fs.hash(entry['path'])
                # A pending entry has never crossed the durable write intent.
                # Equal bytes created by another process during staging are
                # still foreign; do not delete a newly appeared extra file.
                if current == entry['after'] and entry['status'] != 'pending':
                    if entry['before'] is not None:
                        _require(fs.hash(operation + '/originals/' + str(entry['index']) + '.bin', entry['before'])
                                 == entry['before'], 'invalid_backup')
                    needs.append(entry)
                elif current != entry['before']:
                    unknown = True
            # A second crash is idempotent: the pass above skips any entry
            # already restored to its exact pre-operation contents.
            with self._lease_journal(fs, journal):
                for index, entry in enumerate(reversed(needs)):
                    if entry['before'] is None:
                        fs.remove(entry['path'], expected=entry['after'])
                    else:
                        fs.copy_local(operation + '/originals/' + str(entry['index']) + '.bin', entry['path'],
                                      entry['before'], before=entry['after'], absent=entry['after'] is None)
                    _require(fs.probe(entry['path']) == entry['before'], 'source_changed')
                    _progress(on_progress, 'rolling_back', index + 1, len(needs), entry['path'])
            _require(not unknown, 'source_changed')
            previous = journal['previous_state']
            expected = previous or (_base(plan) | {'files': [
                {'name': file['name'], 'path': file['path'], 'original': _digest(file), 'applied': _digest(file)}
                for file in plan['files']]})
            _require(self._matches(fs, expected), 'source_changed')
            current_state = fs.read_json(self._state_path(plan))
            _require(current_state is None or current_state in (previous, journal['next_state']), 'invalid_state')
            if previous is not None:
                fs.write_json(self._state_path(plan), previous)
            else:
                fs.remove(self._state_path(plan))
            self._cleanup(fs, plan, journal, keep_backup=False)
        except Exception as error:
            journal['phase'] = 'recovery_required'
            try:
                fs.write_json(JOURNAL, journal)
            except Exception:
                pass  # Keep all recovery material if durable state is uncertain.
            _progress(on_progress, 'recovery_required')
            raise GameApplicationError('recovery_required') from error

    def inspect(self, root, plan):
        plan = _plan(plan)
        with self._locked(root, write=False) as fs:
            _, journal = self._metadata(fs, plan)
            if journal:
                self._owner(fs, journal)
                completed = self._completed(fs, plan, journal)
                return {'pending': not completed, 'operationId': journal['operation_id'],
                        'phase': journal['phase'], 'engine': 'native'}
            return {'pending': False}

    def recover(self, root, plan, on_progress=None):
        plan = _plan(plan)
        with self._locked(root, write=True) as fs:
            _, journal = self._metadata(fs, plan)
            if journal is None:
                return {'status': 'none'}
            operation_id = journal['operation_id']
            if self._completed(fs, plan, journal):
                self._cleanup(fs, plan, journal, keep_backup=journal['backup'])
                return {'status': 'completed', 'operationId': operation_id}
            self._rollback(fs, plan, journal, on_progress)
            return {'status': 'recovered', 'operationId': operation_id}

    def run(self, root, plan, outputs, operation_id, backup=True, on_progress=None, *, checkpoint=None,
            extras=None, restore_extras=False):
        """Apply native outputs and optional opaque extra files in one transaction.

        Extra inputs are ``{path, source: absolute Path, size, sha256}``. Paths
        are relative to the game root. Existing originals are always retained,
        even when optional native backups are disabled. ``restore_extras`` uses
        recorded originals and removes files whose original state was absence.
        Executable inputs are copied as bytes; this engine never launches them.
        """
        plan = _plan(plan)
        _require(_identifier(operation_id) and type(backup) is bool and type(restore_extras) is bool,
                 'invalid_operation')
        extras = [] if extras is None else extras
        _require(type(extras) is list and len(extras) <= MAX_EXTRA_FILES
                 and len(extras) + len(plan['files']) <= MAX_FILES and
                 not (restore_extras and extras), 'invalid_outputs')
        extra_inputs = {}
        for item in extras:
            _require(type(item) is dict and set(item) == {'path', 'source', 'size', 'sha256'} and
                     isinstance(item.get('source'), Path) and item['source'].is_absolute(), 'invalid_outputs')
            path = '/'.join(_parts(item.get('path')))
            _require(path not in extra_inputs, 'invalid_outputs')
            extra_inputs[path] = {'source': item['source'], **_digest(item, 'invalid_outputs')}
        _tree([file['path'] for file in plan['files']] + list(extra_inputs))
        _require(type(outputs) is list and len(outputs) == len(plan['files']), 'invalid_outputs')
        exported = {}
        source_names = {file['name'] for file in plan['files']}
        for item in outputs:
            _require(type(item) is dict and item.get('name') in source_names
                     and item['name'] not in exported and isinstance(item.get('path'), Path)
                     and item['path'].is_absolute(), 'invalid_outputs')
            exported[item['name']] = {'path': item['path'], **_digest(item, 'invalid_outputs')}
        _require(sum(item['size'] for item in exported.values()) +
                 sum(item['size'] for item in extra_inputs.values()) <= MAX_BYTES, 'invalid_outputs')
        with self._locked(root, write=True) as fs:
            state, pending = self._metadata(fs, plan)
            if pending:
                _require(self._completed(fs, plan, pending), 'recovery_required')
                self._cleanup(fs, plan, pending, keep_backup=pending['backup'])
            known_extras = {extra['path']: dict(extra) for extra in (state or {}).get('extras', [])}
            _tree([file['path'] for file in plan['files']] + list(known_extras) +
                  [path for path in extra_inputs if path not in known_extras])
            extra_count = len(set(known_extras) | set(extra_inputs))
            _require(extra_count <= MAX_EXTRA_FILES and len(plan['files']) + extra_count <= MAX_FILES,
                     'invalid_outputs')
            entries, done = [], 0
            repaired, has_applied = [], False
            total = sum((state['files'][index]['applied'] if state else file)['size']
                        for index, file in enumerate(plan['files']))
            _progress(on_progress, 'checking', 0, total)
            for index, source in enumerate(plan['files']):
                _checkpoint(checkpoint, 'checking')
                expected = state['files'][index]['applied'] if state else _digest(source)
                try:
                    actual = fs.hash(source['path'], expected, alternate=source,
                                     checkpoint=lambda: _checkpoint(checkpoint, 'checking'))
                except (OSError, GameLibraryPathError, GameApplicationError) as error:
                    if getattr(error, 'code', None) in {'forbidden', 'unavailable', 'aborted'}:
                        raise
                    raise GameApplicationError('source_changed' if state else 'wrong_folder') from error
                if actual != expected:
                    _require(state and actual == _digest(source), 'source_changed' if state else 'wrong_folder')
                    repaired.append(source['path'])
                elif actual != _digest(source):
                    has_applied = True
                output = _digest(exported[source['name']])
                if actual != output:
                    entries.append({'index': len(entries), 'name': source['name'], 'path': source['path'],
                                    'before': actual, 'after': output, 'status': 'pending'})
                done += actual['size']
                _progress(on_progress, 'checking', done, total, source['path'])
            extra_sources = {}
            observed = {}
            for path in list(known_extras) + [path for path in extra_inputs if path not in known_extras]:
                _checkpoint(checkpoint, 'checking')
                old = known_extras.get(path)
                actual = fs.probe(path, checkpoint=lambda: _checkpoint(checkpoint, 'checking'))
                observed[path] = actual
                if old is not None:
                    if actual != old['applied']:
                        _require(actual == old['original'], 'source_changed')
                        repaired.append(path)
                    elif actual != old['original']:
                        has_applied = True
            if repaired:
                # Only a complete, checksum-proven reset is unambiguous. Make
                # it the durable rollback target before starting another patch.
                if has_applied:
                    raise GameApplicationError('source_changed', differences=repaired)
                previous = state
                state = _base(plan) | {'files': [dict(item, applied=item['original']) for item in previous['files']]}
                if known_extras:
                    known_extras = {path: dict(item, applied=item['original'], original_backup=None)
                                    for path, item in known_extras.items()}
                    state['extras'] = [dict(item) for item in known_extras.values()]
                _require(self._matches(fs, state, checkpoint=lambda: _checkpoint(checkpoint, 'checking'))
                         and _state(fs.read_json(self._state_path(plan)), plan) == previous, 'source_changed')
                fs.write_json(self._state_path(plan), state)
            verified = self._extra_backups(fs, plan, known_extras.values(),
                                           checkpoint=lambda: _checkpoint(checkpoint, 'checking'))
            for path, actual in observed.items():
                old = known_extras.get(path)
                if restore_extras:
                    output = old['original']
                    if actual != output and output is not None:
                        extra_sources[path] = verified[path]
                elif path in extra_inputs:
                    output = _digest(extra_inputs[path], 'invalid_outputs')
                    extra_sources[path] = extra_inputs[path]['source']
                else:
                    continue
                if actual == output:
                    continue
                extra = old or {'path': path, 'original': actual, 'applied': actual, 'original_backup': None}
                if extra['original'] is not None and extra['original_backup'] is None:
                    extra['original_backup'] = META + '/operations/' + operation_id + '/originals/' + str(len(entries)) + '.bin'
                extra['applied'] = output
                known_extras[path] = extra
                entries.append({'index': len(entries), 'kind': 'extra', 'name': path, 'path': path,
                                'before': actual, 'after': output, 'status': 'pending'})
            if not entries:
                _checkpoint(checkpoint, 'committing')
                _progress(on_progress, 'completed')
                return {'status': 'completed', 'changed': 0, 'backup': False, 'operationId': operation_id}
            following = _base(plan) | {'files': [
                {'name': file['name'], 'path': file['path'], 'original': _digest(file),
                 'applied': _digest(exported[file['name']])} for file in plan['files']]}
            if known_extras:
                following['extras'] = list(known_extras.values())
            following = _state(following, plan, 'invalid_outputs')
            retained_backup = backup or any(entry.get('kind') == 'extra' and entry['before'] is not None for entry in entries)
            journal = {**_base(plan), 'schema_version': 3 if known_extras else 2, 'engine': 'native', 'operation_id': operation_id,
                       'backup': retained_backup, 'phase': 'prepared', 'entries': entries,
                       'previous_state': state, 'next_state': following}
            _journal(journal, plan)
            _require(len(json.dumps(journal, ensure_ascii=False).encode('utf-8')) <= MAX_JSON, 'invalid_plan')
            required = sum((entry['before'] or {'size': 0})['size'] + (entry['after'] or {'size': 0})['size'] for entry in entries)
            required += max(max((entry['before'] or {'size': 0})['size'], (entry['after'] or {'size': 0})['size'])
                            for entry in entries) + 16 * 1024**2
            _require(shutil.disk_usage(fs.root).free >= required, 'storage_full')
            operation = self._operation(journal)
            fs.pin(META + '/operations', create=True)
            try:
                os.mkdir(fs.path(operation))
            except FileExistsError as error:
                raise GameApplicationError('operation_exists') from error
            fs.pin(operation)
            fs.write_json(operation + '/owner.json', {key: journal[key] for key in
                          ('schema_version', 'engine', 'project_id', 'source_import_id', 'fingerprint', 'operation_id')})
            fs.pin(operation + '/stage', create=True)
            fs.pin(operation + '/originals', create=True)
            journal_attempted, committed = False, False
            try:
                # Publish the native claim before long staging I/O, so a browser
                # client sees a foreign transaction and refuses new application.
                _require(fs.read_json(JOURNAL) is None, 'recovery_required')
                journal_attempted = True
                fs.write_json(JOURNAL, journal)
                with self._lease_journal(fs, journal):
                    for phase, field in (('staging', 'after'), ('backup', 'before')):
                        total, copied = sum(entry[field]['size'] for entry in entries if entry[field] is not None), 0
                        for entry in entries:
                            if entry[field] is None:
                                continue
                            _checkpoint(checkpoint, phase)
                            def progress(count):
                                nonlocal copied
                                _checkpoint(checkpoint, phase)
                                copied += count
                                _progress(on_progress, phase, copied, total, entry['path'])
                            if phase == 'staging':
                                target = operation + '/stage/' + str(entry['index']) + '.bin'
                                source = (extra_sources[entry['path']] if entry.get('kind') == 'extra' else
                                          exported[entry['name']]['path'])
                                fs.copy_export(source, target, entry['after'], progress)
                            else:
                                target = operation + '/originals/' + str(entry['index']) + '.bin'
                                fs.copy_local(entry['path'], target, entry['before'], progress=progress)
                            _require(fs.hash(target, checkpoint=lambda: _checkpoint(checkpoint, phase)) == entry[field], 'output_mismatch' if phase == 'staging' else 'invalid_backup')
                # Intents advance in order. A crash before publishing the new
                # phase still has the prepared journal and no installed writes.
                intent = operation + '/intent.json'
                journal['phase'] = 'applying'
                cursor = self._cursor(journal)
                fs.write_json(intent, cursor)
                journal['phase'] = 'applying_indexed'
                fs.write_json(JOURNAL, journal)
                with self._lease_journal(fs, journal):
                    total, done = sum(entry['after']['size'] for entry in entries if entry['after'] is not None), 0
                    for entry in entries:
                        _checkpoint(checkpoint, 'applying')
                        _require(fs.read_json(intent) == cursor, 'recovery_required')
                        cursor['attempted'] = entry['index'] + 1
                        fs.write_json(intent, cursor)
                        def applying_progress(count):
                            _checkpoint(checkpoint, 'applying')
                            _progress(on_progress, 'applying', done, total, entry['path'])
                        with fs.lease_json(intent) as durable:
                            _require(durable == cursor, 'recovery_required')
                            if entry['after'] is None:
                                fs.remove(entry['path'], expected=entry['before'])
                            else:
                                fs.copy_local(operation + '/stage/' + str(entry['index']) + '.bin', entry['path'],
                                              entry['after'], before=entry['before'], absent=entry['before'] is None,
                                              progress=applying_progress)
                            _require(fs.probe(entry['path'], checkpoint=lambda: _checkpoint(checkpoint, 'applying')) == entry['after'], 'source_changed')
                        done += entry['after']['size'] if entry['after'] is not None else 0
                        _progress(on_progress, 'applying', done, total, entry['path'])
                    _require(self._matches(fs, following, checkpoint=lambda: _checkpoint(checkpoint, 'applying')), 'source_changed')
                    # This is the only irreversible decision. The coordinator
                    # serializes its durable cancellation flag with this cutoff.
                    # Rollback/recovery intentionally never invokes checkpoints.
                    _checkpoint(checkpoint, 'committing')
                    fs.write_json(self._state_path(plan), following)
                for entry in entries:
                    entry['status'] = 'applied'
                journal['phase'] = 'completed'
                try:
                    fs.write_json(JOURNAL, journal)
                except Exception:
                    _require(fs.read_json(JOURNAL) == journal and self._completed(fs, plan, journal), 'recovery_required')
                committed = True
                cleanup_pending = False
                try:
                    self._cleanup(fs, plan, journal, keep_backup=retained_backup)
                except Exception:
                    cleanup_pending = True
                _progress(on_progress, 'completed', total, total)
                return {'status': 'completed', 'changed': len(entries), 'backup': retained_backup and not cleanup_pending,
                        'operationId': operation_id, 'cleanupPending': cleanup_pending}
            except Exception as error:
                if not committed and journal_attempted:
                    actual = self._read_journal(fs, plan)
                    if actual is not None:
                        _require(actual['operation_id'] == operation_id, 'recovery_required')
                        self._rollback(fs, plan, actual, on_progress)
                elif not journal_attempted:
                    try:
                        self._cleanup(fs, plan, journal, keep_backup=False)
                    except Exception:
                        pass
                if isinstance(error, GameApplicationError):
                    raise
                raise _public_error(error) from error


def run(root, plan, outputs, operation_id, backup=True, on_progress=None, *, checkpoint=None,
        extras=None, restore_extras=False):
    return NativeGameApplication().run(root, plan, outputs, operation_id, backup, on_progress,
                                       checkpoint=checkpoint, extras=extras, restore_extras=restore_extras)


def inspect(root, plan):
    return NativeGameApplication().inspect(root, plan)


def recover(root, plan, on_progress=None):
    return NativeGameApplication().recover(root, plan, on_progress)
