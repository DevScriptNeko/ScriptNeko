"""Append-only durable parent orchestration; no existing content is rewritten."""
def project_automation(conn, _projects_file):
    conn.execute("""CREATE TABLE project_automation_runs (
      id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), actor_id INTEGER NOT NULL,
      operation_id TEXT NOT NULL, fingerprint TEXT NOT NULL, state TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
      plan TEXT NOT NULL, scope TEXT NOT NULL, turns_used INTEGER NOT NULL DEFAULT 0,
      tokens_reserved INTEGER NOT NULL DEFAULT 0, tokens_used INTEGER NOT NULL DEFAULT 0,
      cost_reserved_micros INTEGER NOT NULL DEFAULT 0, cost_committed_micros INTEGER NOT NULL DEFAULT 0,
      active_seconds REAL NOT NULL DEFAULT 0, started_at REAL, updated_at REAL NOT NULL, created_at REAL NOT NULL,
      lease_owner TEXT, lease_until REAL, error_code TEXT, stage TEXT NOT NULL DEFAULT 'preflight',
      steps_done INTEGER NOT NULL DEFAULT 0, steps_total INTEGER NOT NULL, result TEXT NOT NULL DEFAULT '{}',
      UNIQUE(actor_id, operation_id))""")
    conn.execute("""CREATE UNIQUE INDEX project_automation_one_active ON project_automation_runs(project_id)
      WHERE state IN ('running','pausing','stopping','paused','needs_input','budget_exhausted','uncertain')""")
    conn.execute("""CREATE TABLE project_automation_steps (
      id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES project_automation_runs(id), position INTEGER NOT NULL,
      stage TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending', scope TEXT NOT NULL,
      child_id TEXT, data TEXT NOT NULL DEFAULT '{}', result TEXT NOT NULL DEFAULT '{}', error_code TEXT,
      UNIQUE(run_id, position))""")
    conn.execute("""CREATE TABLE project_automation_dispatches (
      id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES project_automation_runs(id), step_id TEXT NOT NULL,
      tokens INTEGER NOT NULL, cost_micros INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'reserved',
      reported_tokens INTEGER, created_at REAL NOT NULL)""")
    conn.execute("""CREATE TABLE project_automation_operations (
      actor_id INTEGER NOT NULL, operation_id TEXT NOT NULL, fingerprint TEXT NOT NULL, result TEXT NOT NULL,
      PRIMARY KEY(actor_id, operation_id))""")
    conn.execute("""CREATE TABLE project_automation_events (
      seq INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES project_automation_runs(id),
      kind TEXT NOT NULL, data TEXT NOT NULL, created_at REAL NOT NULL)""")
    conn.execute("CREATE INDEX project_automation_event_run ON project_automation_events(run_id, seq)")
