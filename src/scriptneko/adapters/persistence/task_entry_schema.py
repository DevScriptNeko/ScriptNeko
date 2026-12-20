"""V41: a bounded dialogue-task projection on the existing task aggregate."""


def task_entry_index(connection, projects_file):
    connection.execute(
        "CREATE INDEX tasks_entry ON translator_tasks(project_id,entry_id,id)"
    )
