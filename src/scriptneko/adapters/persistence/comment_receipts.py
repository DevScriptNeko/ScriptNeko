"""Shared durable creation receipts; callers include their scope in fingerprints."""


class CommentReceipts:
    def __init__(self, connection):
        self.conn = connection

    def receipt(self, actor, operation):
        return self.conn.execute(
            "SELECT fingerprint,comment_id FROM comment_operations WHERE actor_key=? AND operation_id=?",
            (actor, operation),
        ).fetchone()

    def record(self, actor, operation, fingerprint, identity):
        self.conn.execute(
            "INSERT INTO comment_operations(actor_key,operation_id,fingerprint,comment_id) VALUES (?,?,?,?)",
            (actor, operation, fingerprint, identity),
        )
