"""V32 extends the canonical task aggregate and preserves existing receipts."""


def task_workspace(connection, projects_file):
    for name, definition in (
        ('priority', "TEXT NOT NULL DEFAULT 'normal' CHECK(priority IN ('low','normal','high','urgent'))"),
        ('due_date', 'TEXT'),
        ('labels', "TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(labels) AND json_type(labels)='array')"),
        ('progress', 'INTEGER NOT NULL DEFAULT 0 CHECK(typeof(progress)=\'integer\' AND progress BETWEEN 0 AND 100)'),
        ('checklist', "TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(checklist) AND json_type(checklist)='array')"),
    ):
        connection.execute(f'ALTER TABLE translator_tasks ADD COLUMN {name} {definition}')
    connection.execute("UPDATE translator_tasks SET progress=100 WHERE status='resolved'")
    connection.execute('CREATE INDEX tasks_priority_due ON translator_tasks(project_id,priority,due_date,id)')
    connection.execute('CREATE INDEX tasks_assignee ON translator_tasks(project_id,assigned_to,status,id)')
    connection.execute('''CREATE TABLE task_activity (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER NOT NULL REFERENCES translator_tasks(id) ON DELETE CASCADE,
        user_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        username TEXT,
        action TEXT NOT NULL CHECK(action IN ('created','updated','replied')),
        revision INTEGER NOT NULL,
        changes TEXT NOT NULL CHECK(json_valid(changes)),
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    connection.execute('CREATE INDEX task_activity_page ON task_activity(task_id,id)')
