"""V6 adds receipts only; historical comments and notifications stay intact."""


def comment_operations(connection, projects_file):
    connection.execute("""CREATE TABLE comment_operations (
        actor_key TEXT NOT NULL, operation_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
        comment_id INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(actor_key,operation_id))""")
