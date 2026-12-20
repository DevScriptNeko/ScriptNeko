"""File group persistence, exclusively inside FileGroupsWork transactions."""
import json
import sqlite3
from scriptneko.services.edits import EditError
from .edits import EditsRepository
from .projects import DocumentsRepository
from .sqlite import UnitOfWork


class FileGroupsRepository:
    def __init__(self, connection):
        self.conn = connection

    def authorize(self, actor, project_id):
        return EditsRepository(self.conn).authorize(actor, project_id, "editor")

    def public(self, row):
        if row is None:
            return None
        result = dict(row)
        result["file_keys"] = [member["file_key"] for member in self.conn.execute("""
            SELECT d.file_key FROM translator_editor_file_group_members m
            JOIN documents d ON d.id=m.document_id WHERE m.group_id=? ORDER BY m.position
        """, (row["id"],))]
        return result

    def list(self, project_id):
        return [self.public(row) for row in self.conn.execute("""
            SELECT g.id,g.group_name,g.sort_order,g.revision
            FROM translator_editor_file_groups g JOIN projects p ON p.id=g.project_id
            WHERE p.id=? AND p.metadata IS NOT NULL ORDER BY g.sort_order,g.group_name COLLATE NOCASE,g.id
        """, (project_id,))]

    def get(self, project_id, identity):
        return self.public(self.conn.execute("""
            SELECT g.id,g.group_name,g.sort_order,g.revision
            FROM translator_editor_file_groups g JOIN projects p ON p.id=g.project_id
            WHERE p.id=? AND p.metadata IS NOT NULL AND g.id=?
        """, (project_id, identity)).fetchone())

    def register_documents(self, project_id, keys):
        """Register exact relative keys deliberately within the new group write."""
        documents = DocumentsRepository(self.conn)
        return [documents.ensure(project_id, key) for key in keys]

    def save(self, project_id, name, document_ids, *, group_id=None):
        try:
            if group_id is None:
                written = self.conn.execute("""INSERT INTO translator_editor_file_groups(project_id,group_name)
                    SELECT id,? FROM projects WHERE id=? AND metadata IS NOT NULL""",
                    (name, project_id))
                if written.rowcount != 1:
                    raise EditError('not_found', 'Project not found')
                group_id = written.lastrowid
            else:
                written = self.conn.execute("""UPDATE translator_editor_file_groups SET group_name=?,revision=revision+1
                    WHERE id=? AND project_id=?""", (name, group_id, project_id))
                if written.rowcount != 1:
                    raise EditError('not_found', 'Group not found in project')
                self.conn.execute('DELETE FROM translator_editor_file_group_members WHERE group_id=?', (group_id,))
            self.conn.executemany("""INSERT INTO translator_editor_file_group_members(group_id,position,document_id)
                VALUES (?,?,?)""", [(group_id, position, document_id) for position, document_id in enumerate(document_ids)])
            return group_id
        except sqlite3.IntegrityError as error:
            if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
                raise EditError("conflict", "A group with this name already exists") from error
            raise

    def delete(self, project_id, identity):
        self.conn.execute("""DELETE FROM translator_editor_file_groups
            WHERE id=? AND project_id=(SELECT id FROM projects WHERE id=? AND metadata IS NOT NULL)""",
            (identity, project_id))

    def receipt(self, actor, operation):
        row = self.conn.execute("SELECT fingerprint,result FROM file_group_operations WHERE actor_key=? AND operation_id=?",
                                (actor, operation)).fetchone()
        return {"fingerprint": row["fingerprint"], "result": json.loads(row["result"])} if row else None

    def record(self, actor, operation, fingerprint, result):
        self.conn.execute("INSERT INTO file_group_operations(actor_key,operation_id,fingerprint,result) VALUES (?,?,?,?)",
                          (actor, operation, fingerprint, json.dumps(result)))


class FileGroupsWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.groups = FileGroupsRepository(self.connection)
        return self
