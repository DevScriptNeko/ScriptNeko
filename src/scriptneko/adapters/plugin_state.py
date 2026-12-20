"""Namespaced plugin JSON state; no SQL connections escape this adapter.

Each plugin owns a separate SQLite file. Migrations of all scopes commit together.
Callbacks are synchronous pure transforms; exceptions roll back the transaction.
"""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import threading
from scriptneko.sdk import PluginError
from scriptneko.sdk.contracts import _callback, _invoke
from scriptneko.sdk._scope import invocation_scope

_GATES = {}
_GATES_LOCK = threading.Lock()


def encode(value):
    if not isinstance(value, dict):
        raise PluginError("Plugin state must be a JSON object", code="input")
    data = json.dumps(value, ensure_ascii=False, allow_nan=False)
    if len(data.encode("utf-8")) > 1024 * 1024:
        raise PluginError("Plugin state exceeds 1 MiB per scope", code="limit")
    return data


class PluginState:
    @staticmethod
    def shared_boundary(directory):
        """One installation boundary shared by manager instances in this process."""
        identity = str(Path(directory).resolve()).casefold()
        with _GATES_LOCK:
            return _GATES.setdefault(identity, threading.RLock())

    def __init__(self, directory, *, boundary=None):
        self.directory = Path(directory)
        self.version = 0
        self.migrate = None
        self.boundary = boundary if boundary is not None else self.shared_boundary(directory)

    @contextmanager
    def work(self):
        with self.boundary:
            self.directory.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.directory / "state.sqlite3", timeout=10)
            try:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute("CREATE TABLE IF NOT EXISTS state(scope TEXT PRIMARY KEY, version INTEGER NOT NULL, data TEXT NOT NULL)")
                yield connection
                connection.commit()
            finally:
                connection.close()

    @staticmethod
    def converted(version, data, target, migrate):
        if version > target:
            raise PluginError("Plugin data requires a newer plugin version", code="version")
        if version < target:
            if not migrate:
                raise PluginError("Plugin data migration missing", code="version")
            with invocation_scope(None):
                data = _invoke(migrate, version, data)
        return encode(data)

    def initialize(self, target, migrate):
        with self.work() as conn:
            rows = list(conn.execute("SELECT scope,version,data FROM state")) or [("installation", 0, "{}")]
            for scope, version, raw in rows:
                data = self.converted(version, json.loads(raw), target, migrate)
                conn.execute("INSERT OR REPLACE INTO state VALUES (?,?,?)", (scope, target, data))
        self.version, self.migrate = target, migrate

    def transact(self, scope, transform=None):
        if transform is not None:
            _callback(transform)
        with self.work() as conn:
            row = conn.execute("SELECT version,data FROM state WHERE scope=?", (scope,)).fetchone()
            version, raw = row if row else (0, "{}")
            data = json.loads(self.converted(version, json.loads(raw), self.version, self.migrate))
            if transform is not None:
                with invocation_scope(None):
                    data = _invoke(transform, data)
                conn.execute("INSERT OR REPLACE INTO state VALUES (?,?,?)", (scope, self.version, encode(data)))
            return json.loads(encode(data))

    def project_snapshot(self, project_id):
        """Read the exact project scope without initializing or migrating a store."""
        path = self.directory / 'state.sqlite3'
        with self.boundary:
            if not path.is_file():
                return None
            connection = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=10)
            try:
                if not connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='state'").fetchone():
                    return None
                row = connection.execute('SELECT version,data FROM state WHERE scope=?', ('project:' + project_id,)).fetchone()
                if row is None:
                    return None
                return {'version': row[0], 'data': json.loads(encode(json.loads(row[1])))}
            finally:
                connection.close()

    def publish_project(self, project_id, data, *, version=None):
        """Publish a staged native scope once. Replay may only confirm equal state.

        Core persistence owns the durable intent and its receipt. This method
        never overwrites an existing scope or runs a migration/import callback.
        """
        raw = encode(data)
        version = self.version if version is None else version
        scope = 'project:' + project_id
        with self.work() as connection:
            row = connection.execute('SELECT version,data FROM state WHERE scope=?', (scope,)).fetchone()
            if row is not None:
                if row[0] == version and json.loads(row[1]) == json.loads(raw):
                    return False
                raise PluginError('Destination plugin project state already exists', code='portable_extension_conflict')
            connection.execute('INSERT INTO state VALUES (?,?,?)', (scope, version, raw))
            return True
