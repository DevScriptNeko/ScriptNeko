"""V14: control revisions and durable command receipts, no payload migration."""


def job_controls(conn, projects_file):
    conn.execute(
        "ALTER TABLE translation_jobs ADD COLUMN control_revision INTEGER NOT NULL DEFAULT 0 CHECK(control_revision>=0)"
    )
    conn.execute("""CREATE TRIGGER translation_job_control_revision
        AFTER UPDATE OF state,cancel_requested ON translation_jobs
        WHEN OLD.state IS NOT NEW.state OR OLD.cancel_requested IS NOT NEW.cancel_requested
        BEGIN
          UPDATE translation_jobs SET control_revision=control_revision+1 WHERE id=NEW.id;
        END""")
    conn.execute("""CREATE TABLE job_control_operations (
        operation_id TEXT PRIMARY KEY, actor_id INTEGER NOT NULL,
        job_id TEXT NOT NULL REFERENCES translation_jobs(id),
        request_hash TEXT NOT NULL, result TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
