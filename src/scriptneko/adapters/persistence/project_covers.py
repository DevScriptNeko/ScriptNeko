"""One bounded image per project, atomic metadata/content and command receipts."""
import json

from .project_info import ProjectInfoWork


def project_covers(connection, projects_file):
    connection.execute('''CREATE TABLE project_covers (
        project_id TEXT PRIMARY KEY REFERENCES projects(id),
        version INTEGER NOT NULL CHECK(typeof(version)='integer' AND version > 0),
        content BLOB, mime TEXT, digest TEXT,
        CHECK ((content IS NULL AND mime IS NULL AND digest IS NULL) OR
               (content IS NOT NULL AND mime IS NOT NULL AND digest IS NOT NULL AND
                typeof(content)='blob' AND length(content) BETWEEN 1 AND 5242880 AND mime IN
                ('image/png','image/jpeg','image/webp','image/gif') AND length(digest)=64 AND
                digest NOT GLOB '*[^0-9a-f]*')))''')
    connection.execute('''CREATE TABLE project_cover_operations (
        actor_id INTEGER NOT NULL REFERENCES translator_users(id),
        operation_id TEXT NOT NULL,
        project_id TEXT NOT NULL REFERENCES projects(id),
        fingerprint TEXT NOT NULL,
        result TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(actor_id, operation_id))''')


class CoverRepository:
    def __init__(self, connection):
        self.connection = connection

    def get(self, project_id, *, content=False):
        fields = '*' if content else 'project_id,version,mime,digest,length(content) AS size'
        row = self.connection.execute(
            f'SELECT {fields} FROM project_covers WHERE project_id=?', (project_id,)
        ).fetchone()
        return dict(row) if row else None

    def operation(self, actor_id, operation_id):
        row = self.connection.execute(
            'SELECT * FROM project_cover_operations WHERE actor_id=? AND operation_id=?',
            (actor_id, operation_id)
        ).fetchone()
        return dict(row) if row else None

    def set(self, project_id, version, data, mime, digest):
        self.connection.execute('''INSERT INTO project_covers(project_id,version,content,mime,digest)
            VALUES (?,?,?,?,?) ON CONFLICT(project_id) DO UPDATE SET
            version=excluded.version,content=excluded.content,mime=excluded.mime,digest=excluded.digest''',
            (project_id, version, data, mime, digest))

    def finish(self, actor_id, operation_id, project_id, fingerprint, result):
        self.connection.execute('''INSERT INTO project_cover_operations
            (actor_id,operation_id,project_id,fingerprint,result) VALUES (?,?,?,?,?)''',
            (actor_id, operation_id, project_id, fingerprint, json.dumps(result)))


class CoverWork(ProjectInfoWork):
    def __enter__(self):
        super().__enter__()
        self.covers = CoverRepository(self.connection)
        return self
