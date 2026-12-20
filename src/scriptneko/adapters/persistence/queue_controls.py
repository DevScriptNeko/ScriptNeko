"""Queue scope and receipt share the credentials/job write transaction."""

import json

from .job_controls import JobControlsRepository, JobControlsWork
from .queue_starts import start_fence


def queue_controls(conn, projects_file):
    conn.execute('''CREATE TABLE queue_pause_operations (
        operation_id TEXT PRIMARY KEY, actor_id INTEGER NOT NULL,
        revision TEXT NOT NULL, result TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')


class QueueControlsRepository(JobControlsRepository):
    def start_scope(self, project_id=None):
        epoch = start_fence(self.conn, project_id)
        starts = [row[0] for row in self.conn.execute(
            "SELECT operation_id FROM queue_start_operations o WHERE state='pending'"
            + (" AND (project_id=? OR (project_id IS NULL AND EXISTS (SELECT 1 FROM queue_start_items i"
               " WHERE i.operation_id=o.operation_id AND i.state='pending' AND json_extract(i.scope,'$.project_id')=?)))"
               if project_id is not None else '') + ' ORDER BY operation_id',
            (project_id, project_id) if project_id is not None else ())]
        return epoch, starts

    def interrupt_starts(self, project_id=None):
        if project_id is None:
            self.conn.execute('UPDATE queue_start_fence SET revision=revision+1 WHERE id=1')
            self.conn.execute("UPDATE queue_start_operations SET state='interrupted' WHERE state='pending'")
            return
        self.conn.execute('''INSERT INTO queue_project_fences(project_id,revision) VALUES (?,1)
            ON CONFLICT(project_id) DO UPDATE SET revision=revision+1''', (project_id,))
        self.conn.execute("UPDATE queue_start_operations SET state='interrupted' WHERE state='pending' AND project_id=?", (project_id,))
        # A global command may continue other projects. Freeze rejection of this
        # project's pending items in the same transaction as pausing its jobs.
        self.conn.execute('''UPDATE queue_start_items SET state='rejected',error_code='changed'
            WHERE state='pending' AND json_extract(scope,'$.project_id')=? AND operation_id IN
            (SELECT operation_id FROM queue_start_operations WHERE state='pending' AND project_id IS NULL)''', (project_id,))
        self.conn.execute('''UPDATE queue_start_operations SET state='completed'
            WHERE state='pending' AND project_id IS NULL AND NOT EXISTS
            (SELECT 1 FROM queue_start_items i WHERE i.operation_id=queue_start_operations.operation_id AND i.state='pending')''')

    def pause_candidates(self, project_id=None):
        # Include older active jobs and retired projects. Never weaken a pending
        # cancellation or repeat a pause that a worker is already finishing.
        return [dict(row) for row in self.conn.execute('''
            SELECT id,project_id,state,control_revision FROM translation_jobs
            WHERE state IN ('queued','running') AND cancel_requested=0'''
            + (' AND project_id=?' if project_id is not None else '') + ' ORDER BY id',
            (project_id,) if project_id is not None else ())]

    def queue_receipt(self, operation):
        row = self.conn.execute('SELECT * FROM queue_pause_operations WHERE operation_id=?',
                                (operation,)).fetchone()
        return dict(row) | {'result': json.loads(row['result'])} if row else None

    def save_queue_receipt(self, operation, actor, revision, result, project_id=None):
        self.conn.execute('''INSERT INTO queue_pause_operations
            (operation_id,actor_id,revision,result,project_id) VALUES (?,?,?,?,?)''',
                          (operation, actor, revision, json.dumps(result),project_id))


class QueueControlsWork(JobControlsWork):
    def __enter__(self):
        super().__enter__()
        self.jobs = QueueControlsRepository(self.connection)
        return self
