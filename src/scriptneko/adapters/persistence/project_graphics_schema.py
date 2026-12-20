"""V55 project graphics: transactional bytes, version evidence and scoped relations."""


def project_graphics(conn, _):
    statements = (
        'CREATE UNIQUE INDEX task_project_identity ON translator_tasks(project_id,id)',
        '''CREATE TABLE project_graphic_blobs (
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
            sha256 TEXT NOT NULL, mime TEXT NOT NULL CHECK(mime IN ('image/png','image/jpeg')),
            size INTEGER NOT NULL CHECK(size BETWEEN 1 AND 33554432),
            width INTEGER NOT NULL CHECK(width BETWEEN 1 AND 8192), height INTEGER NOT NULL CHECK(height BETWEEN 1 AND 8192),
            content BLOB NOT NULL CHECK(length(content)=size),
            UNIQUE(project_id,sha256), UNIQUE(project_id,id), CHECK(width*height<=16000000))''',
        '''CREATE TABLE project_graphics (
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
            name TEXT NOT NULL, game_path TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL DEFAULT '', source_text TEXT NOT NULL DEFAULT '',
            assigned_to INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
            created_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
            archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1)), purged INTEGER NOT NULL DEFAULT 0 CHECK(purged IN (0,1)),
            revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0), tag_revision INTEGER NOT NULL DEFAULT 0 CHECK(tag_revision>=0),
            current_source_version_id TEXT,
            created_at REAL NOT NULL, updated_at REAL NOT NULL, UNIQUE(project_id,id),
            FOREIGN KEY(project_id,id,current_source_version_id) REFERENCES project_graphic_versions(project_id,graphic_id,id) DEFERRABLE INITIALLY DEFERRED)''',
        '''CREATE TABLE project_graphic_versions (
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), graphic_id TEXT NOT NULL,
            blob_id TEXT, kind TEXT NOT NULL CHECK(kind IN ('source','localized')), locale TEXT NOT NULL,
            number INTEGER NOT NULL CHECK(number BETWEEN 1 AND 100), filename TEXT NOT NULL,
            mime TEXT NOT NULL CHECK(mime IN ('image/png','image/jpeg')), size INTEGER NOT NULL CHECK(size BETWEEN 1 AND 33554432),
            sha256 TEXT NOT NULL, width INTEGER NOT NULL CHECK(width BETWEEN 1 AND 8192), height INTEGER NOT NULL CHECK(height BETWEEN 1 AND 8192),
            source_version_id TEXT,
            created_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL, created_at REAL NOT NULL,
            review_state TEXT NOT NULL DEFAULT 'draft' CHECK(review_state IN ('draft','in_review','approved','changes_requested')),
            review_revision INTEGER NOT NULL DEFAULT 0 CHECK(review_revision>=0), review_reason TEXT NOT NULL DEFAULT '',
            reviewed_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL, reviewed_at REAL,
            FOREIGN KEY(project_id,graphic_id) REFERENCES project_graphics(project_id,id),
            FOREIGN KEY(project_id,blob_id) REFERENCES project_graphic_blobs(project_id,id),
            FOREIGN KEY(project_id,graphic_id,source_version_id) REFERENCES project_graphic_versions(project_id,graphic_id,id) DEFERRABLE INITIALLY DEFERRED,
            UNIQUE(graphic_id,number), UNIQUE(project_id,id), UNIQUE(project_id,graphic_id,id), UNIQUE(project_id,graphic_id,locale,id), CHECK(width*height<=16000000),
            CHECK((kind='source' AND source_version_id IS NULL) OR (kind='localized' AND source_version_id IS NOT NULL)))''',
        '''CREATE TABLE project_graphic_localizations (
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), graphic_id TEXT NOT NULL,
            locale TEXT NOT NULL, target_text TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'not_started' CHECK(status IN ('not_started','in_progress','in_review','approved','changes_requested')),
            revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
            current_version_id TEXT,
            approved_version_id TEXT,
            updated_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL, updated_at REAL NOT NULL,
            FOREIGN KEY(project_id,graphic_id) REFERENCES project_graphics(project_id,id),
            FOREIGN KEY(project_id,graphic_id,locale,current_version_id) REFERENCES project_graphic_versions(project_id,graphic_id,locale,id) DEFERRABLE INITIALLY DEFERRED,
            FOREIGN KEY(project_id,graphic_id,locale,approved_version_id) REFERENCES project_graphic_versions(project_id,graphic_id,locale,id) DEFERRABLE INITIALLY DEFERRED,
            UNIQUE(graphic_id,locale))''',
        '''CREATE TABLE project_graphic_reviews (
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), graphic_id TEXT NOT NULL,
            version_id TEXT NOT NULL, source_version_id TEXT NOT NULL,
            state TEXT NOT NULL CHECK(state IN ('in_review','approved','changes_requested')), reason TEXT NOT NULL,
            user_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL, revision INTEGER NOT NULL, created_at REAL NOT NULL,
            FOREIGN KEY(project_id,graphic_id) REFERENCES project_graphics(project_id,id),
            FOREIGN KEY(project_id,graphic_id,version_id) REFERENCES project_graphic_versions(project_id,graphic_id,id) DEFERRABLE INITIALLY DEFERRED,
            FOREIGN KEY(project_id,graphic_id,source_version_id) REFERENCES project_graphic_versions(project_id,graphic_id,id) DEFERRABLE INITIALLY DEFERRED)''',
        '''CREATE TABLE project_graphic_comments (
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), graphic_id TEXT NOT NULL,
            version_id TEXT, body TEXT NOT NULL,
            user_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL, revision INTEGER NOT NULL DEFAULT 0,
            created_at REAL NOT NULL, updated_at REAL NOT NULL,
            FOREIGN KEY(project_id,graphic_id) REFERENCES project_graphics(project_id,id),
            FOREIGN KEY(project_id,graphic_id,version_id) REFERENCES project_graphic_versions(project_id,graphic_id,id) DEFERRABLE INITIALLY DEFERRED,
            UNIQUE(project_id,graphic_id,id))''',
        '''CREATE TABLE project_graphic_tags (
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), name TEXT NOT NULL, name_key TEXT NOT NULL,
            color TEXT NOT NULL CHECK(color IN ('purple','blue','green','yellow','red','pink','gray')),
            revision INTEGER NOT NULL DEFAULT 0, created_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
            created_at REAL NOT NULL, UNIQUE(project_id,name_key), UNIQUE(project_id,id))''',
        '''CREATE TABLE project_graphic_tag_assignments (
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), graphic_id TEXT NOT NULL, tag_id TEXT NOT NULL,
            assigned_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL, created_at REAL NOT NULL,
            FOREIGN KEY(project_id,graphic_id) REFERENCES project_graphics(project_id,id),
            FOREIGN KEY(project_id,tag_id) REFERENCES project_graphic_tags(project_id,id), UNIQUE(graphic_id,tag_id))''',
        '''CREATE TABLE task_graphic_links (
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), graphic_id TEXT NOT NULL,
            task_id INTEGER NOT NULL, version_id TEXT, comment_id TEXT,
            created_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL, created_at REAL NOT NULL,
            FOREIGN KEY(project_id,graphic_id) REFERENCES project_graphics(project_id,id),
            FOREIGN KEY(project_id,task_id) REFERENCES translator_tasks(project_id,id) ON DELETE CASCADE,
            FOREIGN KEY(project_id,graphic_id,version_id) REFERENCES project_graphic_versions(project_id,graphic_id,id) DEFERRABLE INITIALLY DEFERRED,
            FOREIGN KEY(project_id,graphic_id,comment_id) REFERENCES project_graphic_comments(project_id,graphic_id,id) DEFERRABLE INITIALLY DEFERRED,
            UNIQUE(graphic_id,task_id))''',
        '''CREATE TABLE project_graphic_activity (
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), graphic_id TEXT NOT NULL,
            version_id TEXT, user_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
            action TEXT NOT NULL, changes TEXT NOT NULL, created_at REAL NOT NULL,
            FOREIGN KEY(project_id,graphic_id) REFERENCES project_graphics(project_id,id),
            FOREIGN KEY(project_id,graphic_id,version_id) REFERENCES project_graphic_versions(project_id,graphic_id,id) DEFERRABLE INITIALLY DEFERRED)''',
        '''CREATE TABLE project_graphic_operations (
            actor_id INTEGER NOT NULL, operation_id TEXT NOT NULL, project_id TEXT NOT NULL,
            fingerprint TEXT NOT NULL, result TEXT NOT NULL, created_at REAL NOT NULL,
            PRIMARY KEY(actor_id,operation_id))''',
        'CREATE INDEX graphic_catalog ON project_graphics(project_id,archived,updated_at,id)',
        'CREATE INDEX graphic_version_page ON project_graphic_versions(graphic_id,number)',
        'CREATE INDEX graphic_comment_page ON project_graphic_comments(graphic_id,created_at,id)',
        'CREATE INDEX graphic_activity_page ON project_graphic_activity(graphic_id,created_at,id)',
        'CREATE INDEX graphic_task_lookup ON task_graphic_links(task_id)',
        '''CREATE TRIGGER graphic_version_immutable BEFORE UPDATE OF project_id,graphic_id,kind,locale,number,filename,mime,size,sha256,width,height,source_version_id,created_at ON project_graphic_versions
            BEGIN SELECT RAISE(ABORT,'Graphic version evidence is immutable'); END''',
        '''CREATE TRIGGER graphic_blob_immutable BEFORE UPDATE ON project_graphic_blobs
            BEGIN SELECT RAISE(ABORT,'Graphic image bytes are immutable'); END''',
        '''CREATE TRIGGER graphic_version_blob_immutable BEFORE UPDATE OF blob_id ON project_graphic_versions
            WHEN NOT (NEW.blob_id IS OLD.blob_id OR (OLD.blob_id IS NOT NULL AND NEW.blob_id IS NULL))
            BEGIN SELECT RAISE(ABORT,'Graphic version bytes may only be explicitly purged'); END''',
    )
    for statement in statements:
        conn.execute(statement)
