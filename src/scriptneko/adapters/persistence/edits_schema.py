"""Schema V3: conditional edits, operation receipts and transactional outbox."""


def edit_revisions(conn, projects_file):
    conn.execute('ALTER TABLE translator_editor_entries ADD COLUMN revision INTEGER NOT NULL DEFAULT 0')
    conn.execute('ALTER TABLE translator_editor_history ADD COLUMN revision INTEGER')
    conn.execute('ALTER TABLE translator_editor_history ADD COLUMN operation_id TEXT')
    conn.execute('ALTER TABLE translator_editor_history ADD COLUMN changes TEXT')
    conn.execute('''CREATE TABLE edit_operations (
        actor_key TEXT NOT NULL, operation_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
        result TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(actor_key,operation_id))''')
    conn.execute('''CREATE TABLE edit_outbox (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
        payload TEXT NOT NULL, delivered_at TEXT, attempts INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    conn.execute('CREATE INDEX edit_outbox_pending ON edit_outbox(delivered_at,created_at)')
    conn.execute('CREATE TABLE tm_generations (project_folder TEXT PRIMARY KEY, revision INTEGER NOT NULL)')
    for action, row in (('INSERT', 'NEW'), ('UPDATE', 'NEW'), ('DELETE', 'OLD')):
        conn.execute(f'''CREATE TRIGGER tm_generation_{action.lower()}
            AFTER {action} ON translator_translation_memory BEGIN
            INSERT INTO tm_generations(project_folder,revision) VALUES ({row}.project_folder,1)
            ON CONFLICT(project_folder) DO UPDATE SET revision=revision+1;
            END''')
