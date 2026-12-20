"""Project export authority and canonical document inventory."""

from .projects import ProjectsUnitOfWork
from .edits import EditsRepository
from scriptneko.services.edits import EditError


class ExportRepository:
    def __init__(self, connection):
        self.conn = connection

    def authorize(self, actor, project, kind):
        rights = EditsRepository(self.conn).authorize(
            actor, project.id, "review" if kind == "output" else "editor"
        )
        member = (
            actor.user_id is not None
            and self.conn.execute(
                "SELECT 1 FROM translator_project_access WHERE user_id=? AND project_id=?",
                (actor.user_id, project.id),
            ).fetchone()
        )
        setting = "download_allow_user" if member else "download_allow_guest"
        if not rights["admin"] and not project.metadata.get(setting, bool(member)):
            raise EditError("download_forbidden", "Project downloads are disabled")

    def files(self, project_id):
        return {
            row['file_key']: row['id']
            for row in self.conn.execute(
                """
            SELECT d.id,d.file_key FROM documents d WHERE d.project_id=?
            AND EXISTS (SELECT 1 FROM translator_editor_entries e WHERE e.document_id=d.id)
            ORDER BY d.file_key""",
                (project_id,),
            )
        }


class ExportWork(ProjectsUnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.exports = ExportRepository(self.connection)
        return self
