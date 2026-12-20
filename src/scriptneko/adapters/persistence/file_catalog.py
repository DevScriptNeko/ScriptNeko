"""Catalogue metadata, authority and entry locations from one SQLite snapshot."""

from .projects import ProjectsUnitOfWork
from .edits import EditsRepository
from .translation_content import TRANSLATED_ENTRY_SQL
from .package_people import label_sql


class FileCatalogRepository:
    def __init__(self, connection):
        self.conn = connection
        self.edits = EditsRepository(connection)

    def authorize(self, actor, project_id):
        return self.edits.authorize(actor, project_id, "editor")

    def entry(self, identity):
        return self.edits.entry(identity)

    def files(self, project_id):
        rows = self.conn.execute(
            f"""WITH project AS (SELECT id,folder FROM projects WHERE id=? AND metadata IS NOT NULL), counts AS (
            SELECT d.id AS document_id,COUNT(*) AS entry_count,
            SUM(CASE WHEN {TRANSLATED_ENTRY_SQL} THEN 1 ELSE 0 END) AS translated_count
            FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id
            JOIN project p ON p.id=d.project_id GROUP BY d.id
        ), keys AS (
            SELECT d.file_key FROM documents d JOIN project p ON p.id=d.project_id
        ) SELECT k.file_key,c.entry_count,c.translated_count,
            COALESCE(s.status,'incomplete') AS status,COALESCE(s.pipeline_status,'untranslated') AS pipeline_status,
            u.id AS user_id,{label_sql('translator_file_assignments', 'f', 'user_id', 'u.username')} AS username,d.id AS document_id,COALESCE(w.revision,0) AS workflow_revision,
            EXISTS(SELECT 1 FROM translator_editor_attachments a WHERE a.document_id=d.id) AS has_attachment
        FROM keys k
        LEFT JOIN documents d ON d.file_key=k.file_key AND d.project_id=(SELECT id FROM project)
        LEFT JOIN counts c ON c.document_id=d.id
        LEFT JOIN translator_editor_file_status s ON s.document_id=d.id
        LEFT JOIN translator_file_assignments f ON f.document_id=d.id
        LEFT JOIN translator_users u ON u.id=f.user_id
        LEFT JOIN document_workflow_revisions w ON w.document_id=d.id ORDER BY k.file_key""",
            (project_id,),
        )
        result = {}
        for row in rows:
            result[row["file_key"]] = {
                "file_key": row["file_key"],
                "document_id": row["document_id"],
                "workflow_revision": row["workflow_revision"],
                "entry_count": row["entry_count"] or 0,
                "translated_count": row["translated_count"] or 0,
                "synced": row["entry_count"] is not None,
                "status": row["status"],
                "pipeline_status": row["pipeline_status"] or "untranslated",
                "assigned_to": {"user_id": row["user_id"], "username": row["username"]}
                if row["username"] is not None
                else None,
                "has_attachment": bool(row["has_attachment"]),
            }
        return result


class FileCatalogWork(ProjectsUnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.files = FileCatalogRepository(self.connection)
        return self
