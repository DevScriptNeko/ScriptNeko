"""V56 private bounded graphics transfer and cross-orchestrator receipts."""


def graphics_ai_operations(conn, _):
    for statement in (
        '''CREATE TABLE graphic_upload_sessions (
            id TEXT PRIMARY KEY, actor_id INTEGER NOT NULL REFERENCES translator_users(id) ON DELETE CASCADE,
            project_id TEXT NOT NULL REFERENCES projects(id), operation_id TEXT NOT NULL,
            fingerprint TEXT NOT NULL, filename TEXT NOT NULL, sha256 TEXT NOT NULL,
            total_bytes INTEGER NOT NULL CHECK(total_bytes BETWEEN 1 AND 33554432),
            received_bytes INTEGER NOT NULL DEFAULT 0 CHECK(received_bytes>=0 AND received_bytes<=total_bytes),
            state TEXT NOT NULL DEFAULT 'receiving' CHECK(state IN ('receiving','ready','consumed','cancelled')),
            mime TEXT, width INTEGER, height INTEGER, consumed_operation_id TEXT,
            created_at REAL NOT NULL, expires_at REAL NOT NULL,
            UNIQUE(actor_id,operation_id), UNIQUE(actor_id,project_id,id))''',
        '''CREATE TABLE graphic_upload_chunks (
            upload_id TEXT NOT NULL REFERENCES graphic_upload_sessions(id) ON DELETE CASCADE,
            chunk_offset INTEGER NOT NULL CHECK(chunk_offset>=0),
            sha256 TEXT NOT NULL, content BLOB NOT NULL CHECK(length(content) BETWEEN 1 AND 49152),
            PRIMARY KEY(upload_id,chunk_offset))''',
        'CREATE INDEX graphic_upload_expiry ON graphic_upload_sessions(expires_at)',
        '''CREATE TABLE graphic_ai_action_receipts (
            actor_id INTEGER NOT NULL REFERENCES translator_users(id) ON DELETE CASCADE,
            project_id TEXT NOT NULL REFERENCES projects(id), operation_id TEXT NOT NULL,
            fingerprint TEXT NOT NULL, result TEXT NOT NULL, created_at REAL NOT NULL,
            PRIMARY KEY(actor_id,operation_id))''',
    ):
        conn.execute(statement)
