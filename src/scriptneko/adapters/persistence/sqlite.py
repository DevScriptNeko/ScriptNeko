# SPDX-License-Identifier: GPL-3.0-only
"""SQLite connection ownership and explicit transaction boundary."""
import sqlite3
import logging
from contextlib import contextmanager
import re
from pathlib import Path
from threading import RLock

_boundaries = {}
_boundary_registry = RLock()


def mutation_boundary(path):
    """One installation writer boundary shared with detached package capture."""
    key = str(Path(path).resolve()).casefold()
    with _boundary_registry:
        return _boundaries.setdefault(key, RLock())


class Cursor(sqlite3.Cursor):
    def execute(self, sql, parameters=(), /):
        self.connection._write(sql)
        return super().execute(sql, parameters)

    def executemany(self, sql, parameters, /):
        self.connection._write(sql)
        return super().executemany(sql, parameters)

    def executescript(self, sql, /):
        self.connection._write('BEGIN IMMEDIATE')
        return super().executescript(sql)


class Connection(sqlite3.Connection):
    def _write(self, sql):
        normalized = sql.lstrip().upper()
        if not getattr(self, '_boundary_held', False) and normalized.startswith((
                'INSERT', 'UPDATE', 'DELETE', 'REPLACE', 'CREATE', 'ALTER',
                'DROP', 'VACUUM', 'BEGIN IMMEDIATE', 'BEGIN EXCLUSIVE')):
            lock = getattr(self, '_mutation_boundary', None)
            if lock is not None:
                if not lock.acquire(timeout=30):
                    raise sqlite3.OperationalError('database is busy')
                self._boundary_held = True

    def execute(self, sql, parameters=(), /):
        self._write(sql)
        return super().execute(sql, parameters)

    def executemany(self, sql, parameters, /):
        self._write(sql)
        return super().executemany(sql, parameters)

    def cursor(self, factory=Cursor):
        return super().cursor(factory)

    def executescript(self, sql, /):
        self._write('BEGIN IMMEDIATE')
        return super().executescript(sql)

    def _release_boundary(self):
        if getattr(self, '_boundary_held', False):
            self._boundary_held = False
            self._mutation_boundary.release()

    def commit(self):
        super().commit()
        self._release_boundary()

    def rollback(self):
        try:
            super().rollback()
        finally:
            self._release_boundary()

    def close(self):
        try:
            super().close()
        finally:
            self._release_boundary()

    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


def connect(path):
    conn = sqlite3.connect(path, timeout=30, factory=Connection, check_same_thread=False)
    try:
        conn._mutation_boundary = mutation_boundary(path)
        conn.create_function('storage_key', 1, str.casefold, deterministic=True)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('PRAGMA busy_timeout=30000')
    except BaseException:
        conn.close()
        raise
    return conn


@contextmanager
def keep_wal_open(path):
    """Keep the WAL open between independent units of work without pinning a snapshot."""
    with connect(path) as connection:
        # Opening a connection alone doesn't attach it to the WAL. Finish the
        # read in autocommit mode so checkpoints and other writers can proceed.
        connection.execute('PRAGMA schema_version').fetchone()
        yield


class UnitOfWork:
    """Commit is explicit. Exceptions and forgotten commits roll back and close."""
    def __init__(self, path, *, write=False):
        self.path, self.write = path, write
        self.connection = None
        self._after_commit = []
        self._savepoint_depth = 0

    def _begin_on(self, connection):
        self.connection = connection
        connection.execute('BEGIN IMMEDIATE' if self.write else 'BEGIN')

    def __enter__(self):
        connection = connect(self.path)
        try:
            self._begin_on(connection)
        except BaseException:
            connection.close()
            raise
        return self

    @contextmanager
    def _using_idle_connection(self, connection):
        """Use a caller-owned connection for exactly one fresh writer transaction."""
        if not self.write or self.connection is not None or connection.in_transaction:
            raise ValueError('A fresh writer and an idle connection are required')
        try:
            self._begin_on(connection)
            yield self
        finally:
            # Even a failed BEGIN IMMEDIATE can hold the mutation boundary.
            try:
                self._finish_transaction()
            finally:
                self.connection = None

    def commit(self):
        if self._savepoint_depth:
            raise ValueError('Cannot commit inside an unfinished savepoint')
        self.connection.commit()
        callbacks, self._after_commit = self._after_commit, []
        for callback in callbacks:
            try:
                callback()
            except Exception:
                logging.getLogger(__name__).warning('Committed change notification failed', exc_info=True)

    def after_commit(self, callback):
        """Publish caller-owned effects only after the whole aggregate commits."""
        if not self.write or not callable(callback):
            raise ValueError('A writer and callable commit effect are required')
        self._after_commit.append(callback)

    @contextmanager
    def savepoint(self, name):
        """Rollback both writes and their queued effects as one subaggregate."""
        if (not self.write or self.connection is None or not self.connection.in_transaction
                or type(name) is not str or re.fullmatch('[a-z][a-z0-9_]{0,63}', name) is None):
            raise ValueError('A writer transaction and a safe savepoint name are required')
        mark = len(self._after_commit)
        self.connection.execute('SAVEPOINT ' + name)
        self._savepoint_depth += 1
        try:
            yield
        except BaseException:
            try:
                self.connection.execute('ROLLBACK TO ' + name)
            finally:
                del self._after_commit[mark:]
            raise
        finally:
            try:
                self.connection.execute('RELEASE ' + name)
            finally:
                self._savepoint_depth -= 1

    def _finish_transaction(self):
        try:
            self.connection.rollback()
        finally:
            self._after_commit.clear()

    def __exit__(self, *args):
        try:
            self._finish_transaction()
        finally:
            self.connection.close()
