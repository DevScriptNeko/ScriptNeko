"""V56 private image-edit jobs; paid ledger survives private output cleanup."""


def graphic_image_edits(conn,_):
    conn.execute('''CREATE TABLE graphic_image_edits (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
        graphic_id TEXT NOT NULL, version_id TEXT NOT NULL,
        actor_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        operation_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('queued','running','received','ready','applied','failed','uncertain','cancelled')),
        revision INTEGER NOT NULL DEFAULT 0, body TEXT NOT NULL, plan TEXT NOT NULL,
        context TEXT NOT NULL, request TEXT NOT NULL, input_image BLOB NOT NULL,
        input_sha256 TEXT NOT NULL, input_width INTEGER NOT NULL,input_height INTEGER NOT NULL,
        source_version_id TEXT NOT NULL, graphic_revision INTEGER NOT NULL,
        raw_output BLOB, output_image BLOB, output_metadata TEXT,
        warnings TEXT NOT NULL DEFAULT '[]', reserved_tokens INTEGER NOT NULL,
        tokens_used INTEGER NOT NULL DEFAULT 0, usage_known INTEGER NOT NULL DEFAULT 0,
        error_code TEXT, lease_owner TEXT, lease_until REAL, cancel_requested INTEGER NOT NULL DEFAULT 0,
        dispatch_started INTEGER NOT NULL DEFAULT 0 CHECK(dispatch_started IN (0,1)),
        applied_version_id TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL,
        FOREIGN KEY(project_id,graphic_id) REFERENCES project_graphics(project_id,id),
        FOREIGN KEY(project_id,graphic_id,version_id) REFERENCES project_graphic_versions(project_id,graphic_id,id),
        UNIQUE(actor_id,operation_id))''')
    conn.execute('CREATE INDEX graphic_image_edit_queue ON graphic_image_edits(state,created_at,id)')
    conn.execute('CREATE INDEX graphic_image_edit_account ON graphic_image_edits(actor_id,project_id,created_at,id)')
    conn.execute('''CREATE TABLE graphic_image_edit_operations (
        actor_id INTEGER NOT NULL,operation_id TEXT NOT NULL,project_id TEXT NOT NULL,
        fingerprint TEXT NOT NULL,result TEXT NOT NULL,PRIMARY KEY(actor_id,operation_id))''')
