"""Attachment metadata, receipts and recoverable filesystem ownership."""

import json
from .sqlite import UnitOfWork
from .edits import EditsRepository
from .projects import ProjectsRepository
from .package_people import label_sql


class AttachmentsRepository:
    def __init__(self, connection):
        self.conn = connection
        self.edits = EditsRepository(connection)

    def authorize(self, actor, project_id):
        return self.edits.authorize(actor, project_id, "editor")

    def entry(self, identity):
        return self.edits.entry(identity)

    def list(self, entry):
        return [
            dict(r)
            for r in self.conn.execute(
                f"""SELECT a.id,a.entry_id,a.filename,a.created_at,{label_sql('translator_editor_attachments', 'a', 'user_id', 'u.username')} AS username
            FROM translator_editor_attachments a LEFT JOIN translator_users u ON u.id=a.user_id
            WHERE a.entry_id=? AND a.document_id=? ORDER BY a.created_at,a.id""",
                (entry["id"], entry["document_id"]),
            )
        ]

    def get(self, identity):
        row = self.conn.execute(
            """SELECT a.*,d.project_id,d.file_key,p.folder AS storage_folder
                FROM translator_editor_attachments a JOIN documents d ON d.id=a.document_id
                JOIN projects p ON p.id=d.project_id WHERE a.id=?""", (identity,)
        ).fetchone()
        return dict(row) if row else None

    def operation(self, actor, operation):
        row = self.conn.execute(
            "SELECT * FROM attachment_operations WHERE actor_key=? AND operation_id=?",
            (actor, operation),
        ).fetchone()
        return dict(row) if row else None

    def reserve(
        self, actor, operation, fingerprint, project_id, entry, filename, kind, now, *, size=None
    ):
        self.conn.execute(
            """INSERT INTO attachment_operations
            (actor_key,operation_id,fingerprint,project_id,entry_id,target_document_id,storage_folder,file_key,filename,kind,created_at,size)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                actor,
                operation,
                fingerprint,
                project_id,
                entry["id"],
                entry["document_id"],
                entry["folder"],
                entry["file_key"],
                filename,
                kind,
                now,
                size,
            ),
        )

    def add(self, entry, filename, user_id, *, size):
        return self.conn.execute(
            """INSERT INTO translator_editor_attachments
            (entry_id,document_id,filename,user_id,size) VALUES (?,?,?,?,?)""",
            (
                entry["id"],
                entry["document_id"],
                filename,
                user_id,
                size,
            ),
        ).lastrowid

    def delete(self, identity):
        self.conn.execute(
            "DELETE FROM translator_editor_attachments WHERE id=?", (identity,)
        )

    def finish(self, actor, operation, result):
        self.conn.execute(
            "UPDATE attachment_operations SET state='complete',result=?,event_pending=1 WHERE actor_key=? AND operation_id=?",
            (json.dumps(result), actor, operation),
        )

    def pending(self, before):
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM attachment_operations WHERE state='pending' AND created_at<? LIMIT 50",
                (before,),
            )
        ]

    def expire(self, row):
        self.conn.execute(
            "UPDATE attachment_operations SET state='expired' WHERE actor_key=? AND operation_id=?",
            (row["actor_key"], row["operation_id"]),
        )
        for name in (row["filename"], "." + row["filename"] + ".part"):
            self.conn.execute(
                "INSERT OR IGNORE INTO attachment_cleanup(project_id,storage_folder,entry_id,filename,size) VALUES (?,?,?,?,?)",
                (row["project_id"], row["storage_folder"], row["entry_id"], name, row['size']),
            )

    def cleanup(self, now):
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM attachment_cleanup WHERE next_attempt<=? LIMIT 50",
                (now,),
            )
        ]

    def cleaned(self, row, now, failed=False):
        key = (row["project_id"], row["entry_id"], row["filename"])
        if failed:
            self.conn.execute(
                "UPDATE attachment_cleanup SET attempts=attempts+1,next_attempt=? WHERE project_id=? AND entry_id=? AND filename=?",
                (now + 30, *key),
            )
        else:
            self.conn.execute(
                "DELETE FROM attachment_cleanup WHERE project_id=? AND entry_id=? AND filename=?",
                key,
            )

    def referenced(self, row):
        return (
            self.conn.execute(
                """SELECT 1 FROM translator_editor_attachments a JOIN documents d ON d.id=a.document_id
                    JOIN projects p ON p.id=d.project_id
                    WHERE d.project_id=? AND a.entry_id=? AND a.filename=? AND p.folder=?""",
                (row["project_id"], row["entry_id"], row["filename"], row["storage_folder"]),
            ).fetchone()
            is not None
        )

    def events(self, now):
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM attachment_operations WHERE event_pending=1 AND next_attempt<=? LIMIT 50",
                (now,),
            )
        ]

    def delivered(self, row, now, failed=False):
        self.conn.execute(
            "UPDATE attachment_operations SET event_pending=?,attempts=attempts+1,next_attempt=? WHERE actor_key=? AND operation_id=?",
            (int(failed), now + 30, row["actor_key"], row["operation_id"]),
        )


class AttachmentsWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.attachments = AttachmentsRepository(self.connection)
        self.projects = ProjectsRepository(self.connection)
        return self
