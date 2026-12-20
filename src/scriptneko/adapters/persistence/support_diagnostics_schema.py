"""Installation-owned diagnostic evidence and paid-call operation receipts."""
def support_diagnostics(conn, _):
    conn.execute('''CREATE TABLE support_diagnostic_reports (
        id TEXT PRIMARY KEY,
        actor_id INTEGER NOT NULL REFERENCES translator_users(id) ON DELETE CASCADE,
        operation_id TEXT NOT NULL,
        fingerprint TEXT NOT NULL,
        costly INTEGER NOT NULL CHECK(costly IN (0,1)),
        state TEXT NOT NULL CHECK(state IN ('running','completed','failed','interrupted')),
        created_at REAL NOT NULL,
        expires_at REAL NOT NULL,
        report TEXT,
        UNIQUE(actor_id,operation_id)
    )''')
    conn.execute('CREATE INDEX support_diagnostic_expiry ON support_diagnostic_reports(expires_at,costly)')

