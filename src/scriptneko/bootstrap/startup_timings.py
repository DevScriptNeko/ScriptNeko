"""Private, bounded CLI startup evidence; no request or steady-state hooks."""
from contextlib import contextmanager, nullcontext
import json
import math
import os
from pathlib import Path
import stat
import threading
import time

STAGES = frozenset((
    'factory.total', 'factory.lease', 'factory.imports', 'factory.config',
    'factory.plugin_discovery', 'factory.catalogs', 'factory.theme',
    'factory.database', 'factory.composition', 'factory.retirement_recovery', 'factory.creation_recovery',
    'factory.plugin_formats', 'factory.plugin_assets', 'factory.recipe_context',
    'factory.avatar_migration', 'factory.portrait_migration', 'factory.queue_migration',
    'factory.image_recovery', 'factory.team_recovery', 'factory.automation_recovery',
    'factory.assistant_recovery', 'factory.support_recovery', 'factory.package_recovery',
    'runtime.total', 'runtime.context_migration', 'runtime.avatar_migration',
    'runtime.portrait_migration', 'runtime.queue_migration', 'runtime.log_handlers',
    'runtime.supervisor', 'listener.create', 'listener.ready',
))
OUTCOMES = frozenset(('ok', 'failed'))
MAX_RECORDS = 48
MAX_BYTES = 16 * 1024
LAST = 'startup-timings.json'
PREVIOUS = 'startup-timings.previous.json'
_PENDING = 'startup-timings.pending.json'
_PREVIOUS_PENDING = 'startup-timings.previous.pending.json'


def phase(timings, name):
    return timings.phase(name) if timings is not None else nullcontext()


def transition(timings, name):
    if timings is not None:
        timings.transition(name)


def _safe_file(path):
    try:
        details = path.lstat()
    except FileNotFoundError:
        return True
    return (stat.S_ISREG(details.st_mode) and details.st_size <= MAX_BYTES
            and not getattr(details, 'st_file_attributes', 0) &
            getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400))


def _duration(value):
    return type(value) in (int, float) and 0 <= value <= 10**12 and math.isfinite(value)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate diagnostic key')
        result[key] = value
    return result


def _checked_report(raw):
    if len(raw) > MAX_BYTES:
        return False
    try:
        value = json.loads(raw, object_pairs_hook=_unique)
        return (type(value) is dict and set(value) == {'schema_version', 'outcome', 'total_ms', 'stages'}
                and type(value['schema_version']) is int and value['schema_version'] == 1
                and value['outcome'] in ('ready', 'failed')
                and _duration(value['total_ms']) and type(value['stages']) is list
                and len(value['stages']) <= MAX_RECORDS
                and all(type(row) is dict and set(row) == {'stage', 'duration_ms', 'outcome'}
                        and type(row['stage']) is str and row['stage'] in STAGES
                        and type(row['outcome']) is str and row['outcome'] in OUTCOMES
                        and _duration(row['duration_ms']) for row in value['stages']))
    except (ValueError, TypeError, UnicodeError, RecursionError):
        return False


def _write_new(path, raw):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0)
    descriptor = os.open(path, flags, 0o600)
    with os.fdopen(descriptor, 'wb') as stream:
        stream.write(raw)


class StartupTimings:
    """One startup's fixed labels and durations; application exceptions are untouched."""
    def __init__(self, *, clock=time.monotonic):
        self._clock, self._last = clock, 0.0
        self._started = self._now()
        self._lock = threading.RLock()
        self._root = None
        self._records, self._seen = [], set()
        self._active = None
        self._ready_started = None
        self._finished = False
        self._flushed = False
        self._report = None

    def _now(self):
        try:
            value = float(self._clock())
            if math.isfinite(value) and value >= self._last:
                self._last = value
        except Exception:
            pass
        return self._last

    def bind(self, directory):
        # Called only after the factory has acquired this installation's lease.
        self._root = Path(directory)

    def _record(self, name, started, outcome):
        if self._finished or type(name) is not str or name not in STAGES or name in self._seen or len(self._records) >= MAX_RECORDS:
            return
        self._seen.add(name)
        self._records.append({'stage': name, 'duration_ms': round(min(10**12, max(0, self._now() - started) * 1000), 3),
                              'outcome': outcome})

    @contextmanager
    def phase(self, name):
        if type(name) is not str or name not in STAGES:
            yield
            return
        started = self._now()
        try:
            yield
        except BaseException:
            with self._lock:
                self._record(name, started, 'failed')
            raise
        else:
            with self._lock:
                self._record(name, started, 'ok')

    def transition(self, name):
        if type(name) is not str or name not in STAGES:
            return
        with self._lock:
            if self._finished:
                return
            self.stop_transition()
            self._active = name, self._now()

    def stop_transition(self, outcome='ok'):
        with self._lock:
            if self._active is not None:
                name, started = self._active
                self._active = None
                self._record(name, started, 'failed' if outcome == 'failed' else 'ok')

    def waiting_for_listener(self):
        with self._lock:
            if not self._finished and self._ready_started is None:
                self._ready_started = self._now()

    def _finish(self, outcome):
        with self._lock:
            if self._finished:
                return False
            self.stop_transition('failed' if outcome == 'failed' else 'ok')
            if self._ready_started is not None:
                self._record('listener.ready', self._ready_started, 'ok' if outcome == 'ready' else 'failed')
            self._report = {'schema_version': 1, 'outcome': outcome,
                            'total_ms': round(min(10**12, max(0, self._now() - self._started) * 1000), 3),
                            'stages': list(self._records)}
            self._finished = True
            return self._root is not None

    def ready(self, owned_background):
        if self._finish('ready'):
            try:
                # No file access in the listener callback. Runtime owns this one
                # finite thread and joins it during orderly shutdown.
                owned_background(self.flush)
            except Exception:
                pass

    def failed(self):
        if self._finish('failed'):
            self.flush()

    def flush(self):
        with self._lock:
            if self._flushed or self._report is None or self._root is None:
                return
            self._flushed = True
            raw = (json.dumps(self._report, separators=(',', ':'), allow_nan=False) + '\n').encode('utf8')
            directory = self._root
        paths = [directory / name for name in (LAST, PREVIOUS, _PENDING, _PREVIOUS_PENDING)]
        last, previous, pending, previous_pending = paths
        cleanup_allowed = False
        try:
            root_stat = directory.lstat()
            if (not stat.S_ISDIR(root_stat.st_mode) or getattr(root_stat, 'st_file_attributes', 0) &
                    getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)
                    or not all(_safe_file(path) for path in paths) or not _checked_report(raw)):
                return
            cleanup_allowed = True
            # Only our fixed, bounded, non-link temporary slots can be removed.
            for path in (pending, previous_pending):
                path.unlink(missing_ok=True)
            _write_new(pending, raw)
            if last.is_file():
                with last.open('rb') as stream:
                    older = stream.read(MAX_BYTES + 1)
                if _checked_report(older):
                    _write_new(previous_pending, older)
                    os.replace(previous_pending, previous)
            os.replace(pending, last)
        except Exception:
            # Disk permissions, full disks and diagnostics failures must never
            # change startup success, recovery order or the original exception.
            return
        finally:
            if cleanup_allowed:
                for path in (pending, previous_pending):
                    try:
                        if _safe_file(path):
                            path.unlink(missing_ok=True)
                    except OSError:
                        pass
