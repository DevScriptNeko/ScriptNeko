"""Current speaker inventory and project authority in a shared transaction."""

from .edits import EditsRepository


class SpeakersRepository:
    def __init__(self, connection):
        self.conn = connection

    def authorize(self, actor, project_id):
        return EditsRepository(self.conn).authorize(actor, project_id, "editor", module='characters')

    def names(self, project_id):
        return [
            r[0]
            for r in self.conn.execute(
                """SELECT DISTINCT e.speaker FROM translator_editor_entries e
            JOIN documents d ON d.id=e.document_id
            WHERE d.project_id=? AND e.speaker IS NOT NULL
            ORDER BY speaker COLLATE NOCASE, speaker""",
                (project_id,),
            )
        ]
