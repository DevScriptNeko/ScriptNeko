"""Control receipt and credentials share the same SQLite transaction."""

import json
from .self_account import CredentialsUnitOfWork
from .jobs import JobRepository


class JobControlsRepository(JobRepository):
    def project(self, identity):
        row = self.conn.execute(
            "SELECT folder FROM projects WHERE id=? AND metadata IS NOT NULL",
            (identity,),
        ).fetchone()
        return row["folder"] if row else None

    def receipt(self, operation):
        row = self.conn.execute(
            "SELECT actor_id,job_id,request_hash,result FROM job_control_operations WHERE operation_id=?",
            (operation,),
        ).fetchone()
        return dict(row) | {"result": json.loads(row["result"])} if row else None

    def save(self, operation, actor, job, fingerprint, result):
        self.conn.execute(
            "INSERT INTO job_control_operations(operation_id,actor_id,job_id,request_hash,result) VALUES (?,?,?,?,?)",
            (operation, actor, job, fingerprint, json.dumps(result)),
        )


class JobControlsWork(CredentialsUnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.jobs = JobControlsRepository(self.connection)
        return self
