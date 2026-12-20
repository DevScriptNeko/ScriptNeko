"""Module ceilings do not alter memberships, roles or existing AI approvals."""


def module_access(conn, _):
    conn.execute('''CREATE TABLE account_module_access (
        user_id INTEGER PRIMARY KEY REFERENCES translator_users(id) ON DELETE CASCADE,
        revision INTEGER NOT NULL CHECK(revision>=0),
        modules TEXT NOT NULL CHECK(json_valid(modules))
    )''')
    conn.execute('''CREATE TABLE project_module_access (
        project_id TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
        revision INTEGER NOT NULL CHECK(revision>=0),
        modules TEXT NOT NULL CHECK(json_valid(modules))
    )''')
    conn.execute('''CREATE TABLE module_access_operations (
        actor_id INTEGER NOT NULL REFERENCES translator_users(id) ON DELETE CASCADE,
        operation_id TEXT NOT NULL,
        fingerprint TEXT NOT NULL,
        result TEXT NOT NULL CHECK(json_valid(result)),
        PRIMARY KEY(actor_id,operation_id)
    )''')

