"""Expand canonical roles without granting new permissions to existing users."""


def graphics_permissions(conn, _):
    for table, fields, primary, foreign in (
        ('translator_user_roles', 'user_id INTEGER NOT NULL,', 'user_id,role',
         'FOREIGN KEY(user_id) REFERENCES translator_users(id) ON DELETE CASCADE'),
        ('translator_user_project_roles', 'user_id INTEGER NOT NULL,project_id TEXT NOT NULL,',
         'user_id,project_id,role',
         'FOREIGN KEY(user_id) REFERENCES translator_users(id) ON DELETE CASCADE, '
         'FOREIGN KEY(project_id) REFERENCES projects(id)'),
    ):
        conn.execute(f'''CREATE TABLE {table}_graphics (
            {fields} role TEXT NOT NULL CHECK(role IN
            ('translator','editor','proofreader','graphics_editor','graphics_reviewer')),
            PRIMARY KEY({primary}), {foreign})''')
        conn.execute(f'INSERT INTO {table}_graphics({primary}) SELECT {primary} FROM {table}')
        conn.execute(f'DROP TABLE {table}')
        conn.execute(f'ALTER TABLE {table}_graphics RENAME TO {table}')
    # V54 members with no ranks could translate implicitly. Record that existing
    # authority once; the current policy subsequently requires explicit ranks.
    conn.execute('''INSERT INTO translator_user_project_roles(user_id,project_id,role)
        SELECT a.user_id,a.project_id,'translator' FROM translator_project_access a
        JOIN projects p ON p.id=a.project_id JOIN translator_users u ON u.id=a.user_id
        WHERE p.metadata IS NOT NULL AND u.role!='admin'
            AND NOT EXISTS(SELECT 1 FROM translator_user_project_roles r WHERE r.user_id=a.user_id AND r.project_id=a.project_id)
            AND NOT EXISTS(SELECT 1 FROM translator_user_roles r WHERE r.user_id=a.user_id)''')
