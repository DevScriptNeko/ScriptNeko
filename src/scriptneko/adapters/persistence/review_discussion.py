"""Review comments and history belong to a document and external unit key."""

from .sqlite import UnitOfWork
from .edits import EditsRepository
from .comment_receipts import CommentReceipts
from .package_people import label_sql


class ReviewRepository:
    def __init__(self, connection):
        self.conn = connection
        self.edits = EditsRepository(connection)
        self.receipts = CommentReceipts(connection)

    def authorize(self, actor, project_id):
        return self.edits.authorize(actor, project_id, "review")

    def entry(self, entry_id):
        return self.edits.entry(entry_id)

    @staticmethod
    def key(entry):
        return entry["document_id"], entry["unit_id"]

    def comments(self, entry, *, limit, offset, around):
        key = self.key(entry)
        scope = " FROM translator_comments WHERE kind='review' AND document_id=? AND unit_id=?"
        total = self.conn.execute("SELECT COUNT(*)" + scope, key).fetchone()[0]
        last = max(0, (total - 1) // limit * limit)
        if around is not None:
            stamp = self.conn.execute(
                "SELECT COALESCE(created_at,'') FROM translator_comments WHERE id=?",
                (around,),
            ).fetchone()[0]
            rank = self.conn.execute(
                "SELECT COUNT(*)" + scope + " AND (COALESCE(created_at,''),id) < (?,?)",
                (*key, stamp, around),
            ).fetchone()[0]
            offset = rank // limit * limit
        else:
            offset = last if offset == "last" else min(offset, last)
        rows = [
            dict(r)
            for r in self.conn.execute(
                f"""SELECT c.id,c.user_id,c.comment_text,c.created_at,{label_sql('translator_comments', 'c', 'user_id', 'u.username')} AS username
            FROM translator_comments c LEFT JOIN translator_users u ON u.id=c.user_id
            WHERE c.kind='review' AND c.document_id=? AND c.unit_id=? ORDER BY COALESCE(c.created_at,''),c.id LIMIT ? OFFSET ?""",
                (*key, limit, offset),
            )
        ]
        return {"comments": rows, "total": total, "limit": limit, "offset": offset}

    def history(self, entry):
        return [
            dict(r)
            for r in self.conn.execute(
                f"""SELECT h.id,h.old_text,h.new_text,h.edited_at,h.ip_address,{label_sql('translator_edit_history', 'h', 'user_id', 'u.username')} AS username
            FROM translator_edit_history h LEFT JOIN translator_users u ON u.id=h.user_id
            WHERE h.document_id=? AND h.unit_id=? ORDER BY h.edited_at DESC,h.id DESC LIMIT 20""",
                self.key(entry),
            )
        ]

    def add(self, entry, user_id, text):
        return self.conn.execute(
            "INSERT INTO translator_comments(kind,document_id,unit_id,user_id,comment_text) VALUES ('review',?,?,?,?)",
            (*self.key(entry), user_id, text),
        ).lastrowid

    def comment(self, identity):
        return self.conn.execute(
            "SELECT id,kind,document_id,unit_id,user_id FROM translator_comments WHERE id=?",
            (identity,),
        ).fetchone()

    def delete(self, identity):
        self.conn.execute("DELETE FROM translator_comments WHERE id=?", (identity,))

    def receipt(self, actor, operation):
        return self.receipts.receipt(actor, operation)

    def record(self, actor, operation, fingerprint, identity):
        self.receipts.record(actor, operation, fingerprint, identity)


class ReviewWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.review = ReviewRepository(self.connection)
        return self
