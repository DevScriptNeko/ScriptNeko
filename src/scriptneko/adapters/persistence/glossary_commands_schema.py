"""Durable single-term glossary command receipts, independent of transports."""


def glossary_term_commands(conn, projects_file=None):
    conn.execute('''CREATE TABLE glossary_term_operations (
        actor_key TEXT NOT NULL,
        operation_id TEXT NOT NULL,
        fingerprint TEXT NOT NULL,
        result TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(actor_key,operation_id)
    )''')
