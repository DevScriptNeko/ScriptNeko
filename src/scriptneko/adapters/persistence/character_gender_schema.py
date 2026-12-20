"""Private paid-call identities and bounded, human-reviewed character suggestions."""


def character_gender_checks(conn, _):
    conn.execute('''CREATE TABLE character_gender_checks (
        id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        actor_id INTEGER NOT NULL REFERENCES translator_users(id) ON DELETE CASCADE,
        operation_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('queued','running','completed','failed','cancelled','uncertain')),
        payload TEXT NOT NULL, result TEXT, error_code TEXT,
        dispatched INTEGER NOT NULL DEFAULT 0 CHECK(dispatched IN (0,1)),
        response_received INTEGER NOT NULL DEFAULT 0 CHECK(response_received IN (0,1)),
        tokens_used INTEGER NOT NULL DEFAULT 0 CHECK(tokens_used>=0),
        usage_known INTEGER NOT NULL DEFAULT 1 CHECK(usage_known IN (0,1)),
        created_at REAL NOT NULL, updated_at REAL NOT NULL,
        UNIQUE(actor_id,operation_id))''')
    conn.execute("CREATE UNIQUE INDEX character_gender_active_actor ON character_gender_checks(actor_id) WHERE state IN ('queued','running')")
    conn.execute('CREATE INDEX character_gender_private ON character_gender_checks(actor_id,project_id,id)')
