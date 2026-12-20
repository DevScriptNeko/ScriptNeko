"""SQL boundary for jobs. All mutating calls use an explicit EditUnitOfWork."""

import json
from scriptneko.services.jobs import JobError, transition, summarize


def record(row):
    if row is None:
        return None
    result = dict(row)
    for name in ("snapshot", "result"):
        if result.get(name) is not None:
            result[name] = json.loads(result[name])
    return result


class JobRepository:
    def __init__(self, connection):
        self.conn = connection

    def summaries(self, *, identity=None, project_id=None, key=None, identities=None,
                  project_ids=None, documents_only=False):
        # Dashboard reads counters, never deserializes document/request payloads.
        where, args = (
            ("j.id=?", [identity])
            if identity
            else (
                "(j.document_id IS NULL OR j.rowid IN (SELECT MAX(rowid) FROM translation_jobs WHERE document_id IS NOT NULL GROUP BY document_id))",
                [],
            )
        )
        if identities is not None:
            if not identities:
                return []
            where, args = 'j.id IN (' + ','.join('?' for _ in identities) + ')', list(identities)
        if project_ids is not None:
            if not project_ids:
                return []
            # One bound JSON parameter, including installations whose authorized
            # project set exceeds SQLite's variable count. Scope is selected by
            # the caller on this same transaction, never from request folder text.
            where += ' AND j.project_id IN (SELECT value FROM json_each(?))'
            args.append(json.dumps(list(project_ids)))
        if documents_only:
            where += ' AND j.document_id IS NOT NULL'
        if project_id is not None:
            where += " AND j.document_id=(SELECT id FROM documents WHERE project_id=? AND file_key=?)"
            args.extend([project_id, key])
        rows = self.conn.execute(
            """SELECT j.id,j.project_id,j.document_id,p.folder,COALESCE(d.file_key,j.file_key) AS file_key,j.state,j.provider,j.created_at,j.updated_at,
            j.error_code,j.error_message,j.cancel_requested,j.control_revision,COALESCE(SUM(b.unit_count),0) AS total,
            COALESCE(SUM(CASE WHEN b.state='applied' THEN b.unit_count ELSE 0 END),0) AS done
            FROM translation_jobs j JOIN projects p ON p.id=j.project_id
            LEFT JOIN documents d ON d.id=j.document_id
            LEFT JOIN translation_batches b ON b.job_id=j.id WHERE """
            + where
            + " GROUP BY j.id",
            args,
        )
        return [summarize(row, row["total"], row["done"]) for row in rows]

    def get(self, identity):
        return record(
            self.conn.execute(
                "SELECT * FROM translation_jobs WHERE id=?", (identity,)
            ).fetchone()
        )

    def request_cancel(self, identity, value):
        self.conn.execute('UPDATE translation_jobs SET cancel_requested=? WHERE id=?', (value, identity))

    def retry_dispatching(self, identity):
        self.conn.execute("UPDATE translation_batches SET state='pending' WHERE job_id=? AND state='dispatching'", (identity,))

    def latest(self, project_id, file_key):
        return record(
            self.conn.execute(
                "SELECT * FROM translation_jobs WHERE document_id=(SELECT id FROM documents WHERE project_id=? AND file_key=?) ORDER BY rowid DESC LIMIT 1",
                (project_id, file_key),
            ).fetchone()
        )

    def batches(self, identity):
        return [
            record(row)
            for row in self.conn.execute(
                "SELECT * FROM translation_batches WHERE job_id=? ORDER BY position",
                (identity,),
            )
        ]

    def next_batch(self, identity):
        """Only decode the next unit of work, including any saved response."""
        return record(self.conn.execute(
            """SELECT * FROM translation_batches
               WHERE job_id=? AND state!='applied' ORDER BY position LIMIT 1""",
            (identity,),
        ).fetchone())

    def total_units(self, identity):
        return self.conn.execute(
            'SELECT COALESCE(SUM(unit_count),0) FROM translation_batches WHERE job_id=?',
            (identity,),
        ).fetchone()[0]

    def owner(self, identity, owner, now):
        row = self.get(identity)
        if not row or row["lease_owner"] != owner or (row["lease_until"] or 0) <= now:
            raise JobError("lease", "Worker no longer owns the job")
        return row

    def state(self, identity, state, now, *, code=None, message=None, next_run=0):
        row = self.get(identity)
        transition(row["state"], state)
        self.conn.execute(
            "UPDATE translation_jobs SET state=?,error_code=?,error_message=?,next_run=?,updated_at=? WHERE id=?",
            (state, code, message, next_run, now, identity),
        )
        if state != "running":
            self.conn.execute(
                "UPDATE translation_jobs SET lease_owner=NULL,lease_until=NULL WHERE id=?",
                (identity,),
            )

    def insert(self, job, batches):
        self.conn.execute(
            """INSERT INTO translation_jobs(id,folder,file_key,project_id,document_id,source_context,actor_id,provider,source_hash,snapshot,state,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                job["id"],
                job["folder"],
                job["file_key"],
                job["project_id"],
                job["document_id"],
                json.dumps(dict(version=1, document_id=job["document_id"]), separators=(',', ':')),
                job["actor_id"],
                job["provider"],
                job["source_hash"],
                json.dumps(job["snapshot"]),
                "queued",
                job["created_at"],
                job["created_at"],
            ),
        )
        for position, batch in enumerate(batches):
            self.conn.execute(
                "INSERT INTO translation_batches(id,job_id,position,snapshot,state,operation_id,unit_count) VALUES (?,?,?,?,?,?,?)",
                (
                    batch["id"],
                    job["id"],
                    position,
                    json.dumps(batch["snapshot"]),
                    "applied" if batch.get("completed", False) else "pending",
                    batch["operation_id"],
                    len(batch["snapshot"]["units"]),
                ),
            )

    def recover(self, now):
        changed = []
        for row in self.conn.execute(
            "SELECT * FROM translation_jobs WHERE state='running' AND lease_until<=?",
            (now,),
        ).fetchall():
            dispatched = self.conn.execute(
                "SELECT 1 FROM translation_batches WHERE job_id=? AND state='dispatching'",
                (row["id"],),
            ).fetchone()
            state = (
                "cancelled"
                if row["cancel_requested"] == 1
                else "uncertain"
                if dispatched
                else "paused"
                if row["cancel_requested"]
                else "queued"
            )
            self.state(
                row["id"],
                state,
                now,
                code="uncertain" if dispatched else None,
                message="Worker stopped during a provider call. Retrying may incur another charge."
                if dispatched
                else None,
            )
            if dispatched:
                self.conn.execute(
                    "UPDATE translation_attempts SET state='uncertain',finished_at=?,error_code='uncertain' WHERE state='dispatched' AND batch_id IN (SELECT id FROM translation_batches WHERE job_id=?)",
                    (now, row["id"]),
                )
            changed.append(dict(id=row['id'], project_id=row['project_id']))
        return changed

    def claim(self, owner, now, lease, identity=None):
        # The caller first recovers expired leases in this same transaction and
        # publishes any recovery hints only after its successful commit.
        row = self.conn.execute(
            "SELECT id FROM translation_jobs WHERE state IN ('queued','export_pending') AND next_run<=?"
            + (" AND id=?" if identity else "")
            + " ORDER BY rowid LIMIT 1",
            (now, identity) if identity else (now,),
        ).fetchone()
        if not row:
            return None
        self.state(row[0], "running", now)
        self.conn.execute(
            "UPDATE translation_jobs SET lease_owner=?,lease_until=? WHERE id=?",
            (owner, now + lease, row[0]),
        )
        return self.get(row[0])
