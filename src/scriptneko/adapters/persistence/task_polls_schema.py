"""Task polls: fixed choices, one account vote and transactional close state."""


def task_polls(connection, projects_file):
    connection.execute("ALTER TABLE translator_tasks ADD COLUMN kind TEXT NOT NULL DEFAULT 'task' CHECK(kind IN ('task','poll'))")
    connection.execute("""CREATE TABLE task_polls (
        task_id INTEGER PRIMARY KEY REFERENCES translator_tasks(id) ON DELETE CASCADE,
        closed INTEGER NOT NULL DEFAULT 0 CHECK(closed IN (0,1)))""")
    connection.execute("""CREATE TABLE task_poll_options (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER NOT NULL REFERENCES task_polls(task_id) ON DELETE CASCADE,
        position INTEGER NOT NULL CHECK(position BETWEEN 0 AND 9),
        text TEXT NOT NULL CHECK(length(text) BETWEEN 1 AND 200),
        UNIQUE(task_id,position), UNIQUE(task_id,id))""")
    connection.execute("""CREATE TABLE task_poll_votes (
        task_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL REFERENCES translator_users(id) ON DELETE CASCADE,
        option_id INTEGER NOT NULL,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(task_id,user_id),
        FOREIGN KEY(task_id,option_id) REFERENCES task_poll_options(task_id,id) ON DELETE CASCADE)""")
    connection.execute('CREATE INDEX task_poll_results ON task_poll_votes(task_id,option_id)')
    connection.execute("""CREATE TRIGGER task_poll_kind BEFORE INSERT ON task_polls
        WHEN (SELECT kind FROM translator_tasks WHERE id=NEW.task_id)!='poll'
        BEGIN SELECT RAISE(ABORT,'Task kind must be poll'); END""")
