"""Durable portable-package operations and post-commit extension plans."""


def package_transfers(conn, _):
    conn.execute('''CREATE TABLE project_package_operations (
        id TEXT PRIMARY KEY NOT NULL,
        actor_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        kind TEXT NOT NULL CHECK(kind IN ('export','import')),
        status TEXT NOT NULL,
        request TEXT NOT NULL CHECK(json_valid(request)),
        fingerprint TEXT NOT NULL,
        revision INTEGER NOT NULL DEFAULT 1,
        phase TEXT NOT NULL DEFAULT 'queued',
        progress INTEGER NOT NULL DEFAULT 0 CHECK(progress BETWEEN 0 AND 100),
        summary TEXT CHECK(summary IS NULL OR json_valid(summary)),
        result TEXT CHECK(result IS NULL OR json_valid(result)),
        error_code TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    conn.execute('CREATE INDEX project_packages_actor ON project_package_operations(actor_id,updated_at)')
    conn.execute('''CREATE TABLE project_package_parts (
        operation_id TEXT NOT NULL REFERENCES project_package_operations(id) ON DELETE CASCADE,
        position INTEGER NOT NULL CHECK(position>=0),
        size INTEGER NOT NULL CHECK(size>0), digest TEXT NOT NULL,
        PRIMARY KEY(operation_id,position))''')
    conn.execute('''CREATE TABLE package_extension_payloads (
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        plugin_id TEXT NOT NULL,
        envelope TEXT NOT NULL CHECK(json_valid(envelope)),
        status TEXT NOT NULL CHECK(status IN ('ready','inactive')),
        state TEXT CHECK(state IS NULL OR json_valid(state)),
        context TEXT NOT NULL CHECK(json_valid(context)),
        requires_apply INTEGER NOT NULL DEFAULT 0 CHECK(requires_apply IN (0,1)),
        PRIMARY KEY(project_id,plugin_id))''')
    conn.execute('''CREATE TABLE package_ai_history (
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        position INTEGER NOT NULL,
        payload TEXT NOT NULL CHECK(json_valid(payload)),
        PRIMARY KEY(project_id,position))''')
