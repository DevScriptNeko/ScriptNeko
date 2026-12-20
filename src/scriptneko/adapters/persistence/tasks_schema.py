"""V7 keeps task IDs/data; adds revision, operation receipts and notification targets."""


def task_operations(connection, projects_file):
    connection.execute(
        "ALTER TABLE translator_tasks ADD COLUMN revision INTEGER NOT NULL DEFAULT 0"
    )
    connection.execute(
        "ALTER TABLE translator_editor_notifications ADD COLUMN task_id INTEGER"
    )
    connection.execute("""CREATE TABLE task_operations (
        actor_key TEXT NOT NULL,operation_id TEXT NOT NULL,fingerprint TEXT NOT NULL,result TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(actor_key,operation_id))""")
