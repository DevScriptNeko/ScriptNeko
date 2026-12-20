"""Editor comments belong to entries; document and project follow their IDs."""

from .sqlite import UnitOfWork
from .edits import EditsRepository
from .comment_receipts import CommentReceipts
from .package_people import label_sql


class DiscussionRepository:
    def __init__(self, connection):
        self.conn = connection
        self.edits = EditsRepository(connection)
        self.receipts = CommentReceipts(connection)

    def authorize(self, actor, project_id):
        return self.edits.authorize(actor, project_id, "editor")

    def entry(self, entry_id):
        return self.edits.entry(entry_id)

    def has_comment(self, entry_id, comment_id):
        return (
            self.conn.execute(
                "SELECT 1 FROM translator_comments WHERE kind='editor' AND entry_id=? AND id=?",
                (entry_id, comment_id),
            ).fetchone()
            is not None
        )

    def comments(self, entry_id, *, limit, offset, around):
        scope = " FROM translator_comments WHERE kind='editor' AND entry_id=?"
        metadata = dict(
            self.conn.execute(
                "SELECT COUNT(*) AS total,COALESCE(MAX(id),0) AS latest_id"
                + scope,
                (entry_id,),
            ).fetchone()
        )
        last = max(0, (metadata["total"] - 1) // limit * limit)
        if around is not None:
            stamp = self.conn.execute(
                "SELECT COALESCE(created_at,'') FROM translator_comments WHERE id=?",
                (around,),
            ).fetchone()[0]
            rank = self.conn.execute(
                "SELECT COUNT(*)" + scope + " AND (COALESCE(created_at,''),id) < (?,?)",
                (entry_id, stamp, around),
            ).fetchone()[0]
            offset = rank // limit * limit
        else:
            offset = last if offset == "last" else min(offset, last)
        rows = [
            dict(row)
            for row in self.conn.execute(
                f"""
            SELECT c.id,c.comment_text,c.created_at,{label_sql('translator_comments', 'c', 'user_id', 'u.username')} AS username
            FROM translator_comments c LEFT JOIN translator_users u ON c.user_id=u.id
            WHERE c.kind='editor' AND c.entry_id=? ORDER BY COALESCE(c.created_at,''),c.id LIMIT ? OFFSET ?
        """,
                (entry_id, limit, offset),
            )
        ]
        return {"comments": rows, **metadata, "limit": limit, "offset": offset}

    def history(self, entry_id):
        return [
            dict(row)
            for row in self.conn.execute(
                f"""
            SELECT h.id,h.old_text,h.new_text,h.edited_at,h.ip_address,{label_sql('translator_editor_history', 'h', 'user_id', 'u.username')} AS username
            FROM translator_editor_history h LEFT JOIN translator_users u ON h.user_id=u.id
            WHERE h.entry_id=? ORDER BY h.edited_at DESC,h.id DESC LIMIT 20
        """,
                (entry_id,),
            )
        ]

    def add(self, entry_id, user_id, text):
        return self.conn.execute(
            """INSERT INTO translator_comments(kind,entry_id,user_id,comment_text)
            VALUES ('editor',?,?,?)""",
            (entry_id, user_id, text),
        ).lastrowid

    def recipients(self, project_id):
        return [
            dict(row)
            for row in self.conn.execute(
                """SELECT u.id,u.username FROM translator_users u
            WHERE u.is_active=1 AND (u.role='admin' OR EXISTS (
                SELECT 1 FROM translator_project_access a WHERE a.user_id=u.id AND a.project_id=?))""",
                (project_id,),
            )
        ]

    def notify(self, user_id, entry, sender, text):
        import json
        snapshot = dict(version=1, project_id=entry['project_id'], folder=entry['folder'],
                        document_id=entry['document_id'], entry_id=entry['id'],
                        file_key=entry['file_key'], unit_id=entry['unit_id'], task_id=None)
        self.conn.execute(
            """INSERT INTO translator_editor_notifications
            (user_id,project_id,document_id,entry_id,target_kind,context_snapshot,from_user_id,from_username,message)
            SELECT ?,?,?,?,'entry',?,id,username,? FROM translator_users WHERE id=?""",
            (
                user_id,
                entry["project_id"],
                entry["document_id"],
                entry["id"],
                json.dumps(snapshot),
                text,
                sender,
            ),
        )

    def receipt(self, actor, operation):
        return self.receipts.receipt(actor, operation)

    def record(self, actor, operation, fingerprint, identity):
        self.receipts.record(actor, operation, fingerprint, identity)

    def activity(self, project_id, limit, offset):
        rows = [
            dict(row)
            for row in self.conn.execute(
                f"""
            SELECT h.id AS id,h.entry_id,h.old_text,h.new_text,h.edited_at AS event_at,
                   h.ip_address,{label_sql('translator_editor_history', 'h', 'user_id', 'u.username')} AS username,d.file_key,e.unit_id,e.speaker,'edit' AS kind,NULL AS comment_text
            FROM translator_editor_history h JOIN translator_editor_entries e ON h.entry_id=e.id
            JOIN documents d ON d.id=e.document_id JOIN projects p ON p.id=d.project_id
            LEFT JOIN translator_users u ON h.user_id=u.id WHERE p.id=?
            UNION ALL
            SELECT c.id,e.id,NULL,NULL,c.created_at,NULL,{label_sql('translator_comments', 'c', 'user_id', 'u.username')},d.file_key,e.unit_id,e.speaker,'comment',c.comment_text
            FROM translator_comments c JOIN translator_editor_entries e ON c.entry_id=e.id
            JOIN documents d ON d.id=e.document_id JOIN projects p ON p.id=d.project_id
            LEFT JOIN translator_users u ON c.user_id=u.id WHERE c.kind='editor' AND p.id=?
            ORDER BY event_at DESC,kind DESC,id DESC LIMIT ? OFFSET ?
        """,
                (project_id, project_id, limit, offset),
            )
        ]
        total = self.conn.execute(
            """SELECT
            (SELECT COUNT(*) FROM translator_editor_history h JOIN translator_editor_entries e ON h.entry_id=e.id
             JOIN documents d ON d.id=e.document_id JOIN projects p ON p.id=d.project_id WHERE p.id=?) +
            (SELECT COUNT(*) FROM translator_comments c JOIN translator_editor_entries e ON c.entry_id=e.id
             JOIN documents d ON d.id=e.document_id JOIN projects p ON p.id=d.project_id WHERE c.kind='editor' AND p.id=?)
        """,
            (project_id, project_id),
        ).fetchone()[0]
        return rows, total


class DiscussionWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.discussion = DiscussionRepository(self.connection)
        return self
