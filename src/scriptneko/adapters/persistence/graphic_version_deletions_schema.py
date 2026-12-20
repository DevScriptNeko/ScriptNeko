"""Retain immutable version evidence when a localized version is withdrawn."""


def graphic_version_deletions(conn, _):
    conn.execute('''CREATE TABLE project_graphic_version_deletions (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
        graphic_id TEXT NOT NULL, version_id TEXT NOT NULL UNIQUE, created_at REAL NOT NULL,
        FOREIGN KEY(project_id,graphic_id,version_id)
            REFERENCES project_graphic_versions(project_id,graphic_id,id))''')
    conn.execute('''CREATE TRIGGER graphic_deleted_version_localized BEFORE INSERT ON project_graphic_version_deletions
        WHEN NOT EXISTS(SELECT 1 FROM project_graphic_versions v WHERE v.id=NEW.version_id
            AND v.project_id=NEW.project_id AND v.graphic_id=NEW.graphic_id AND v.kind='localized')
        BEGIN SELECT RAISE(ABORT,'Original graphic versions cannot be deleted'); END''')
    conn.execute('''CREATE TRIGGER graphic_deleted_version_unselected BEFORE INSERT ON project_graphic_version_deletions
        WHEN EXISTS(SELECT 1 FROM project_graphic_localizations l WHERE l.project_id=NEW.project_id
            AND l.graphic_id=NEW.graphic_id AND (l.current_version_id=NEW.version_id OR l.approved_version_id=NEW.version_id))
        BEGIN SELECT RAISE(ABORT,'Unselect a localized version before deleting it'); END''')
    conn.execute('''CREATE TRIGGER graphic_version_deletion_immutable BEFORE UPDATE ON project_graphic_version_deletions
        BEGIN SELECT RAISE(ABORT,'Graphic version deletion evidence is immutable'); END''')
    for operation in ('INSERT', 'UPDATE OF current_version_id,approved_version_id'):
        name = 'insert' if operation == 'INSERT' else 'update'
        conn.execute(f'''CREATE TRIGGER graphic_deleted_selection_{name} BEFORE {operation} ON project_graphic_localizations
            WHEN EXISTS(SELECT 1 FROM project_graphic_version_deletions d
                WHERE d.version_id=NEW.current_version_id OR d.version_id=NEW.approved_version_id)
            BEGIN SELECT RAISE(ABORT,'Deleted graphic versions cannot be selected'); END''')
