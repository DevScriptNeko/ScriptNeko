"""V9 adds a shared workflow revision per document and durable command receipts."""


def file_workflow_operations(connection, projects_file):
    connection.execute("""CREATE TABLE document_workflow_revisions (
        document_id TEXT PRIMARY KEY REFERENCES documents(id), revision INTEGER NOT NULL DEFAULT 0)""")
    connection.execute("""CREATE TABLE file_workflow_operations (
        actor_key TEXT NOT NULL,operation_id TEXT NOT NULL,fingerprint TEXT NOT NULL,result TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(actor_key,operation_id))""")
