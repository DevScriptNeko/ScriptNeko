"""V19: reader-scoped task visibility, without changing task revisions."""


def task_reads(conn, projects_file):
    conn.execute("""CREATE TABLE task_reads (
        actor_key TEXT NOT NULL,
        task_id INTEGER NOT NULL REFERENCES translator_tasks(id) ON DELETE CASCADE,
        PRIMARY KEY(actor_key,task_id))""")
    conn.execute("CREATE INDEX idx_task_reads_task ON task_reads(task_id)")
    conn.execute("""CREATE INDEX idx_tasks_page ON translator_tasks
        (project_folder,(status='resolved'),created_at DESC,id DESC)""")
