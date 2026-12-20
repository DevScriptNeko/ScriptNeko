"""Atomic job creation/reset receipts and import repositories."""
import json
from .job_controls import JobControlsWork, JobControlsRepository
from .edits import EditsRepository


def job_submissions(conn, projects_file):
    conn.execute('''CREATE TABLE job_submission_operations (
        operation_id TEXT PRIMARY KEY, actor_id INTEGER NOT NULL,
        project_id TEXT NOT NULL REFERENCES projects(id), request_hash TEXT NOT NULL,
        result TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')


class JobSubmissionsRepository(JobControlsRepository):
    def metadata(self, identity):
        row = self.conn.execute('SELECT id,folder,metadata FROM projects WHERE id=? AND metadata IS NOT NULL', (identity,)).fetchone()
        return dict(row) if row else None

    def submission(self, operation):
        row = self.conn.execute('SELECT * FROM job_submission_operations WHERE operation_id=?', (operation,)).fetchone()
        return dict(row) | {'result': json.loads(row['result'])} if row else None

    def submitted(self, operation, actor, project, fingerprint, result):
        self.conn.execute('INSERT INTO job_submission_operations(operation_id,actor_id,project_id,request_hash,result) VALUES (?,?,?,?,?)',
                          (operation, actor, project, fingerprint, json.dumps(result)))


class JobSubmissionsWork(JobControlsWork):
    def __enter__(self):
        super().__enter__()
        self.jobs = JobSubmissionsRepository(self.connection)
        self.edits = EditsRepository(self.connection)
        return self
