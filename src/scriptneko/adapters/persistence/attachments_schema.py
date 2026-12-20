"""Durable upload reservations, command receipts, invalidations and file cleanup."""


def attachment_operations(conn, _):
    conn.execute("""CREATE TABLE attachment_operations (
        actor_key TEXT NOT NULL, operation_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
        project_id TEXT NOT NULL, entry_id INTEGER NOT NULL, project_folder TEXT NOT NULL,
        file_key TEXT NOT NULL, filename TEXT NOT NULL, kind TEXT NOT NULL,
        state TEXT NOT NULL DEFAULT 'pending', result TEXT,
        created_at REAL NOT NULL, event_pending INTEGER NOT NULL DEFAULT 0,
        next_attempt REAL NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(actor_key,operation_id))""")
    conn.execute("""CREATE TABLE attachment_cleanup (
        project_folder TEXT NOT NULL, entry_id INTEGER NOT NULL, filename TEXT NOT NULL,
        next_attempt REAL NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(project_folder,entry_id,filename))""")
    conn.execute("""CREATE TRIGGER attachment_file_cleanup AFTER DELETE ON translator_editor_attachments
        BEGIN INSERT OR IGNORE INTO attachment_cleanup(project_folder,entry_id,filename)
        VALUES (OLD.project_folder,OLD.entry_id,OLD.filename); END""")
    conn.execute(
        "CREATE INDEX attachment_operations_pending ON attachment_operations(state,created_at)"
    )
    conn.execute(
        "CREATE INDEX attachment_events_pending ON attachment_operations(event_pending,next_attempt)"
    )
