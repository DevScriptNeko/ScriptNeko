"""V50: durable proposal workflows; executable leases never become project data."""


def ai_team(conn, _):
    conn.execute('''CREATE TABLE ai_team_runs (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
        document_id TEXT NOT NULL REFERENCES documents(id),
        actor_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        state TEXT NOT NULL CHECK(state IN ('queued','running','paused','uncertain','failed','awaiting_review','completed','cancelled','imported')),
        revision INTEGER NOT NULL DEFAULT 0, snapshot TEXT NOT NULL, settings TEXT NOT NULL,
        source TEXT NOT NULL, next_role INTEGER NOT NULL DEFAULT 0,
        calls_used INTEGER NOT NULL DEFAULT 0, tokens_used INTEGER NOT NULL DEFAULT 0,
        usage_known INTEGER NOT NULL DEFAULT 1 CHECK(usage_known IN (0,1)),
        error_code TEXT, control_request TEXT,
        lease_owner TEXT, lease_until REAL,
        created_at REAL NOT NULL, updated_at REAL NOT NULL)''')
    conn.execute("CREATE INDEX ai_team_queue ON ai_team_runs(state,created_at,id)")
    conn.execute("CREATE INDEX ai_team_project_runs ON ai_team_runs(project_id,created_at,id)")
    conn.execute("CREATE UNIQUE INDEX ai_team_active_document ON ai_team_runs(document_id) WHERE state IN ('queued','running','paused','uncertain','awaiting_review') AND json_extract(source,'$.channel')='internal'")
    conn.execute('''CREATE TABLE ai_team_proposals (
        id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES ai_team_runs(id) ON DELETE CASCADE,
        project_id TEXT NOT NULL REFERENCES projects(id), document_id TEXT NOT NULL REFERENCES documents(id),
        entry_id INTEGER NOT NULL REFERENCES translator_editor_entries(id),
        base_revision INTEGER NOT NULL, source_text TEXT NOT NULL, target_before TEXT NOT NULL,
        proposed_text TEXT NOT NULL, rationale TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('translator','proofreader','lore')),
        diagnostics TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','accepted','rejected','superseded')),
        revision INTEGER NOT NULL DEFAULT 0, accepted_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        accepted_operation_id TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL,
        UNIQUE(run_id,entry_id))''')
    conn.execute('CREATE INDEX ai_team_proposal_project ON ai_team_proposals(project_id,run_id,id)')
    conn.execute('''CREATE TABLE ai_team_attempts (
        id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES ai_team_runs(id) ON DELETE CASCADE,
        role TEXT NOT NULL CHECK(role IN ('translator','proofreader','lore')),
        round INTEGER NOT NULL, number INTEGER NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('dispatching','received','completed','failed','uncertain')),
        request TEXT, response TEXT, results TEXT, usage_tokens INTEGER,
        error_code TEXT, started_at REAL NOT NULL, finished_at REAL,
        UNIQUE(run_id,number))''')
    conn.execute('''CREATE TABLE ai_team_operations (
        actor_key TEXT NOT NULL, operation_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
        result TEXT NOT NULL, PRIMARY KEY(actor_key,operation_id))''')
    conn.execute('''CREATE TABLE ai_team_task_intents (
        id TEXT PRIMARY KEY, proposal_id TEXT NOT NULL UNIQUE REFERENCES ai_team_proposals(id),
        project_id TEXT NOT NULL REFERENCES projects(id),
        actor_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        operation_id TEXT NOT NULL, payload TEXT NOT NULL, result TEXT,
        created_at REAL NOT NULL)''')
    conn.execute('''CREATE TABLE ai_team_task_origins (
        task_id INTEGER PRIMARY KEY REFERENCES translator_tasks(id) ON DELETE CASCADE,
        run_id TEXT NOT NULL REFERENCES ai_team_runs(id),
        proposal_id TEXT NOT NULL REFERENCES ai_team_proposals(id),
        role TEXT NOT NULL CHECK(role IN ('translator','proofreader','lore')),
        provider TEXT NOT NULL, model TEXT NOT NULL)''')
    for table in ('ai_team_runs','ai_team_proposals'):
        conn.execute(f'''CREATE TRIGGER package_attribution_delete_{table} AFTER DELETE ON {table}
            BEGIN DELETE FROM package_attributions WHERE table_name='{table}' AND row_id=OLD.id; END''')
