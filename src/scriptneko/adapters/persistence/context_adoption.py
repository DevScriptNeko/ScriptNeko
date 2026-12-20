"""V24: one-time project context adoption and immutable attempt evidence."""


def context_adoption(conn, projects_file):
    conn.execute('''CREATE TABLE context_adoption (
        version INTEGER PRIMARY KEY CHECK(version=1), completed INTEGER NOT NULL DEFAULT 0
        CHECK(completed IN (0,1)))''')
    conn.execute('INSERT INTO context_adoption(version) VALUES (1)')
    conn.execute('''CREATE TABLE context_import_attempts (
        id INTEGER PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
        evidence TEXT NOT NULL, issues TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    conn.execute('CREATE INDEX context_import_attempts_project ON context_import_attempts(project_id,id)')
