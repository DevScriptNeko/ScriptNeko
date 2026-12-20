"""V5 durable jobs, attempts and per-receiver edit deliveries."""


def durable_jobs(conn, projects_file):
    conn.execute("""CREATE TABLE translation_jobs (
        id TEXT PRIMARY KEY, folder TEXT NOT NULL, file_key TEXT NOT NULL,
        project_id TEXT NOT NULL REFERENCES projects(id), actor_id INTEGER NOT NULL REFERENCES translator_users(id),
        provider TEXT NOT NULL, source_hash TEXT NOT NULL, snapshot TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('queued','running','paused','uncertain','failed','export_pending','completed','cancelled')),
        cancel_requested INTEGER NOT NULL DEFAULT 0 CHECK(cancel_requested IN (0,1,2)), lease_owner TEXT, lease_until REAL,
        next_run REAL NOT NULL DEFAULT 0, error_code TEXT, error_message TEXT,
        created_at REAL NOT NULL, updated_at REAL NOT NULL)""")
    conn.execute(
        "CREATE UNIQUE INDEX translation_job_active_document ON translation_jobs(folder,file_key) WHERE state NOT IN ('completed','cancelled')"
    )
    conn.execute("""CREATE TABLE translation_batches (
        id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES translation_jobs(id), position INTEGER NOT NULL,
        snapshot TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','dispatching','received','applied')),
        result TEXT, operation_id TEXT NOT NULL UNIQUE, unit_count INTEGER NOT NULL CHECK(unit_count>=0), UNIQUE(job_id,position))""")
    conn.execute("""CREATE TABLE translation_attempts (
        id TEXT PRIMARY KEY, batch_id TEXT NOT NULL REFERENCES translation_batches(id), number INTEGER NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('dispatched','received','failed','uncertain')), started_at REAL NOT NULL, finished_at REAL,
        error_code TEXT, UNIQUE(batch_id,number))""")
    conn.execute("""CREATE TABLE event_deliveries (
        event_id TEXT NOT NULL REFERENCES edit_outbox(id), receiver TEXT NOT NULL,
        delivered_at REAL, attempts INTEGER NOT NULL DEFAULT 0, next_run REAL NOT NULL DEFAULT 0,
        error_code TEXT, PRIMARY KEY(event_id,receiver))""")
    conn.execute(
        "CREATE INDEX translation_job_queue ON translation_jobs(state,next_run)"
    )
