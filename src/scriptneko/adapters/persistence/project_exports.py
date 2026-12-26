"""Project export authority and canonical document inventory."""

from .projects import ProjectsUnitOfWork
from .edits import EditsRepository
from scriptneko.languages import is_project_metadata
from scriptneko.paths import components
from scriptneko.services.edits import EditError
from scriptneko.services.ocr_patch import MAX_TEXT_BYTES


class ExportRepository:
    def __init__(self, connection):
        self.conn = connection

    def authorize(self, actor, project, kind):
        rights = EditsRepository(self.conn).authorize(
            actor, project.id, "review" if kind in ("output", "ocr") else "editor"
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

    def ocr_entries(self, project_id):
        """Only published OCR capture documents and their current dialogue keys."""
        documents = self.conn.execute(
            """SELECT d.id,d.file_key,b.document_id IS NOT NULL AS reviewed
               FROM documents d LEFT JOIN document_baselines b ON b.document_id=d.id
               WHERE d.project_id=? AND lower(substr(d.file_key,-9))='.ocr.json'
               ORDER BY d.file_key LIMIT 10001""", (project_id,)
        )
        for index, document in enumerate(documents):
            if index >= 10000:
                raise EditError("too_large", "Too many OCR documents")
            try:
                parts = components(document["file_key"])
            except ValueError as exc:
                raise EditError("conflict", "Invalid OCR document path") from exc
            if (is_project_metadata(parts[-1])
                    or any(p.casefold() in {"output", "output2", "__pycache__", ".git", "msg"}
                           for p in parts[:-1])):
                continue
            # Reviewed imports retain removed entries for history. A changed
            # recording must not revive translations of absent lines.
            scope = ""
            if document["reviewed"]:
                scope = """ AND unit_id IN (
                    SELECT json_extract(u.value,'$.key')
                    FROM document_baselines b, json_each(b.snapshot,'$.units') u
                    WHERE b.document_id=:doc)"""
            # Bound individual values before materializing UTF-8 in Python.
            for row in self.conn.execute(
                """SELECT CASE WHEN length(CAST(unit_id AS BLOB))=64 THEN unit_id END,
                          CASE WHEN length(CAST(source_text AS BLOB))<=:cap THEN source_text
                               WHEN source_text IS NULL THEN '' END,
                          CASE WHEN length(CAST(target_text AS BLOB))<=:cap THEN target_text
                               WHEN target_text IS NULL THEN '' END
                   FROM translator_editor_entries WHERE document_id=:doc""" + scope + " ORDER BY id",
                {"doc": document["id"], "cap": MAX_TEXT_BYTES},
            ):
                if row[1] is None or row[2] is None:
                    raise EditError("too_large", "OCR source or translation exceeds 16 KiB")
                yield tuple(row)


class ExportWork(ProjectsUnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.exports = ExportRepository(self.connection)
        return self
