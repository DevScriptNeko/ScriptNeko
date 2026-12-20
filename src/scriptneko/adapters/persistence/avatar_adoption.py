"""V25: durable avatar publication intents and append-only migration evidence."""
import json


def avatar_adoption(conn, projects_file):
    conn.execute('''CREATE TABLE avatar_adoption (
        version INTEGER PRIMARY KEY CHECK(version=1), captured INTEGER NOT NULL DEFAULT 0 CHECK(captured IN (0,1)))''')
    conn.execute('INSERT INTO avatar_adoption(version) VALUES (1)')
    conn.execute('''CREATE TABLE avatar_imports (
        id INTEGER PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), source_name TEXT NOT NULL,
        evidence TEXT NOT NULL, speaker TEXT, expected_sha256 TEXT,
        state TEXT NOT NULL CHECK(state IN ('pending','blocked','published','kept','ignored')), issue TEXT,
        UNIQUE(project_id,source_name))''')
    conn.execute('CREATE INDEX avatar_imports_state ON avatar_imports(state)')
    conn.execute('''CREATE TABLE avatar_import_events (
        id INTEGER PRIMARY KEY, import_id INTEGER NOT NULL REFERENCES avatar_imports(id),
        state TEXT NOT NULL, details TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    conn.execute('CREATE INDEX avatar_import_events_import ON avatar_import_events(import_id,id)')


class AvatarImports:
    def __init__(self, connection):
        self.conn = connection

    def get(self, identity):
        row = self.conn.execute('SELECT * FROM avatar_imports WHERE id=?', (identity,)).fetchone()
        return dict(row) if row else None

    def capture(self, project_id, source, evidence, state, issue=None, speaker=None, digest=None):
        if self.conn.execute('SELECT 1 FROM avatar_imports WHERE project_id=? AND source_name=?', (project_id, source)).fetchone():
            return
        cursor = self.conn.execute('''INSERT INTO avatar_imports
            (project_id,source_name,evidence,speaker,expected_sha256,state,issue) VALUES (?,?,?,?,?,?,?)''',
            (project_id, source, json.dumps(evidence), speaker, digest, state, issue))
        self.event(cursor.lastrowid, state, dict(action='capture', issue=issue))

    def event(self, identity, state, details):
        self.conn.execute('INSERT INTO avatar_import_events(import_id,state,details) VALUES (?,?,?)',
                          (identity, state, json.dumps(details)))

    def transition(self, identity, state, issue=None, *, action):
        self.conn.execute('UPDATE avatar_imports SET state=?,issue=? WHERE id=?', (state, issue, identity))
        self.event(identity, state, dict(action=action, issue=issue))

    def assign(self, identity, name, digest):
        self.conn.execute('UPDATE avatar_imports SET speaker=?,expected_sha256=? WHERE id=?', (name, digest, identity))
        self.transition(identity, 'pending', action='assign')
        self.event(identity, 'pending', dict(speaker=name, sha256=digest))
