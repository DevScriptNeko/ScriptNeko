"""V33 task attachments share the aggregate's ACL and transactional backup boundary."""


def task_attachments(connection, projects_file):
    connection.execute('''CREATE TABLE task_attachments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER NOT NULL REFERENCES translator_tasks(id) ON DELETE CASCADE,
        user_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        filename TEXT NOT NULL,
        size INTEGER NOT NULL CHECK(size BETWEEN 1 AND 8388608),
        sha256 TEXT NOT NULL,
        content BLOB NOT NULL CHECK(length(content)=size),
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    connection.execute('CREATE INDEX task_attachments_page ON task_attachments(task_id,id)')
