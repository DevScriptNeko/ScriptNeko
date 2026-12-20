"""V10: transactionally invalidate paginated dialogue reads on relevant writes."""


def dialogue_query_revision(conn, projects_file):
    conn.execute('CREATE TABLE dialogue_query_clock (id INTEGER PRIMARY KEY CHECK(id=1), epoch TEXT NOT NULL, revision INTEGER NOT NULL)')
    conn.execute('INSERT INTO dialogue_query_clock VALUES (1,lower(hex(randomblob(16))),0)')
    # Conservative database-wide invalidation also covers legacy writers while
    # they migrate. These triggers only update a clock, never application data.
    for table in ('translator_editor_entries', 'translator_editor_history',
                  'translator_comments', 'translator_editor_attachments',
                  'translator_users', 'documents', 'projects'):
        for action in ('INSERT', 'UPDATE', 'DELETE'):
            conn.execute(f'''CREATE TRIGGER query_clock_{table}_{action.lower()}
                AFTER {action} ON {table} BEGIN
                UPDATE dialogue_query_clock SET revision=revision+1 WHERE id=1;
                END''')
