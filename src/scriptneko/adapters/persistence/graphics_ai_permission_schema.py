"""Opt-in paid image permission; existing role grants are copied unchanged."""


def graphics_ai_permissions(conn, _):
    for table, fields, primary, foreign in (
        ('translator_user_roles', 'user_id INTEGER NOT NULL,', 'user_id,role',
         'FOREIGN KEY(user_id) REFERENCES translator_users(id) ON DELETE CASCADE'),
        ('translator_user_project_roles', 'user_id INTEGER NOT NULL,project_id TEXT NOT NULL,',
         'user_id,project_id,role', 'FOREIGN KEY(user_id) REFERENCES translator_users(id) ON DELETE CASCADE, '
         'FOREIGN KEY(project_id) REFERENCES projects(id)'),
    ):
        conn.execute(f'''CREATE TABLE {table}_ai (
            {fields} role TEXT NOT NULL CHECK(role IN
            ('translator','editor','proofreader','graphics_editor','graphics_reviewer','graphics_ai')),
            PRIMARY KEY({primary}), {foreign})''')
        conn.execute(f'INSERT INTO {table}_ai({primary}) SELECT {primary} FROM {table}')
        conn.execute(f'DROP TABLE {table}')
        conn.execute(f'ALTER TABLE {table}_ai RENAME TO {table}')
