"""Preserve historical messages; add conditional groups and durable commands."""


def chat_commands(conn, _):
    conn.execute(
        "ALTER TABLE translator_chat_groups ADD COLUMN revision INTEGER NOT NULL DEFAULT 0"
    )
    conn.execute("""CREATE TABLE chat_operations (
        actor_key TEXT NOT NULL, operation_id TEXT NOT NULL,
        fingerprint TEXT NOT NULL, result TEXT NOT NULL,
        PRIMARY KEY(actor_key,operation_id))""")
    conn.execute("""CREATE TABLE chat_outbox (
        id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT NOT NULL,
        recipient_id INTEGER NOT NULL, event TEXT NOT NULL, payload TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0, next_attempt REAL NOT NULL DEFAULT 0)""")
    conn.execute("CREATE INDEX chat_outbox_pending ON chat_outbox(next_attempt,id)")
