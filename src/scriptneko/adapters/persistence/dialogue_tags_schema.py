"""Project-scoped dialogue labels, independent of translation revisions."""


def dialogue_tags(connection, _):
    schema = '''
        CREATE TABLE dialogue_tags (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id),
            name TEXT NOT NULL,
            name_key TEXT NOT NULL,
            color TEXT NOT NULL,
            revision INTEGER NOT NULL DEFAULT 0 CHECK(revision >= 0),
            created_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
            updated_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL,
            UNIQUE(project_id,name_key)
        );
        CREATE INDEX dialogue_tags_names ON dialogue_tags(project_id,name_key);
        CREATE TABLE dialogue_tag_states (
            entry_id INTEGER PRIMARY KEY REFERENCES translator_editor_entries(id) ON DELETE CASCADE,
            revision INTEGER NOT NULL DEFAULT 0 CHECK(revision >= 0)
        );
        CREATE TABLE dialogue_entry_tags (
            id TEXT PRIMARY KEY,
            entry_id INTEGER NOT NULL REFERENCES translator_editor_entries(id) ON DELETE CASCADE,
            tag_id TEXT NOT NULL REFERENCES dialogue_tags(id) ON DELETE CASCADE,
            assigned_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
            source TEXT NOT NULL CHECK(source IN ('browser','mcp','ai')),
            created_at REAL NOT NULL,
            UNIQUE(entry_id,tag_id)
        );
        CREATE INDEX dialogue_entry_tags_tag ON dialogue_entry_tags(tag_id,entry_id);
        CREATE TABLE dialogue_tag_history (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id),
            document_id TEXT NOT NULL REFERENCES documents(id),
            entry_id INTEGER NOT NULL REFERENCES translator_editor_entries(id) ON DELETE CASCADE,
            actor_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
            source TEXT NOT NULL CHECK(source IN ('browser','mcp','ai')),
            revision INTEGER NOT NULL CHECK(revision >= 0),
            before_tags TEXT NOT NULL,
            after_tags TEXT NOT NULL,
            created_at REAL NOT NULL
        );
        CREATE TABLE dialogue_tag_operations (
            actor_key TEXT NOT NULL,
            operation_id TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            result TEXT NOT NULL,
            PRIMARY KEY(actor_key,operation_id)
        );
    '''
    # The migration runner owns the transaction; executescript would commit it.
    for statement in schema.split(';'):
        if statement.strip():
            connection.execute(statement)
    for table in ('dialogue_tags', 'dialogue_entry_tags', 'dialogue_tag_history'):
        connection.execute(f'''CREATE TRIGGER package_attribution_delete_{table} AFTER DELETE ON {table}
            BEGIN DELETE FROM package_attributions WHERE table_name='{table}' AND row_id=OLD.id; END''')
