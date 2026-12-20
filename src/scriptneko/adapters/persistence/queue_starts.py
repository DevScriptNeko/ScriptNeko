"""Durable, bounded start manifests; each item commits with its job."""

import json
from .job_submissions import JobSubmissionsRepository, JobSubmissionsWork


def queue_starts(conn, projects_file):
    conn.execute('CREATE TABLE queue_start_fence (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL)')
    conn.execute('INSERT INTO queue_start_fence VALUES (1,0)')
    conn.execute('''CREATE TABLE queue_start_operations (
        operation_id TEXT PRIMARY KEY, actor_id INTEGER NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('pending','completed','interrupted')),
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    conn.execute('''CREATE TABLE queue_start_items (
        operation_id TEXT NOT NULL REFERENCES queue_start_operations(operation_id),
        position INTEGER NOT NULL, scope TEXT NOT NULL,
        state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','started','skipped','rejected')),
        error_code TEXT, job_id TEXT,
        PRIMARY KEY(operation_id,position))''')
    conn.execute('CREATE INDEX queue_start_pending ON queue_start_items(operation_id,state,position)')


def queue_project_scopes(conn, projects_file):
    # Existing receipts are global, even when their manifest had one project.
    # Never infer a command destination from mutable/historical item contents.
    conn.execute('ALTER TABLE queue_start_operations ADD COLUMN project_id TEXT REFERENCES projects(id)')
    conn.execute('ALTER TABLE queue_pause_operations ADD COLUMN project_id TEXT REFERENCES projects(id)')
    conn.execute('''CREATE TABLE queue_project_fences (
        project_id TEXT PRIMARY KEY REFERENCES projects(id), revision INTEGER NOT NULL)''')


def start_fence(conn, project_id=None):
    global_revision = conn.execute('SELECT revision FROM queue_start_fence WHERE id=1').fetchone()[0]
    if project_id is not None:
        row = conn.execute('SELECT revision FROM queue_project_fences WHERE project_id=?', (project_id,)).fetchone()
        return global_revision, row[0] if row else 0
    return global_revision, [tuple(row) for row in conn.execute(
        'SELECT project_id,revision FROM queue_project_fences ORDER BY project_id')]


class QueueStartsRepository(JobSubmissionsRepository):
    def projects(self, project_id=None):
        return [dict(row) for row in self.conn.execute(
            'SELECT id,folder,metadata FROM projects WHERE metadata IS NOT NULL'
            + (' AND id=?' if project_id is not None else '') + ' ORDER BY id',
            (project_id,) if project_id is not None else ())]

    def fence(self, project_id=None):
        return start_fence(self.conn, project_id)

    def latest_control(self, project_id, key):
        row = self.conn.execute('''SELECT id,state,control_revision FROM translation_jobs
            WHERE document_id=(SELECT id FROM documents WHERE project_id=? AND file_key=?) ORDER BY rowid DESC LIMIT 1''',(project_id,key)).fetchone()
        return dict(row) if row else None

    def document_for(self, project_id, key):
        row = self.conn.execute('SELECT id FROM documents WHERE project_id=? AND file_key=?', (project_id, key)).fetchone()
        return row['id'] if row else None

    def operation(self, identity):
        row = self.conn.execute('SELECT * FROM queue_start_operations WHERE operation_id=?',(identity,)).fetchone()
        return dict(row) if row else None

    def create_start(self, identity, uid, items, project_id=None):
        self.conn.execute('INSERT INTO queue_start_operations(operation_id,actor_id,state,project_id) VALUES (?,?,?,?)',
                          (identity,uid,'pending' if items else 'completed',project_id))
        self.conn.executemany('INSERT INTO queue_start_items(operation_id,position,scope) VALUES (?,?,?)',
                             [(identity,i,json.dumps(item)) for i,item in enumerate(items)])

    def next_item(self, identity):
        row = self.conn.execute('''SELECT * FROM queue_start_items
            WHERE operation_id=? AND state='pending' ORDER BY position LIMIT 1''',(identity,)).fetchone()
        return dict(row) | {'scope':json.loads(row['scope'])} if row else None

    def finish_item(self, identity, position, state, *, code=None, job=None):
        self.conn.execute('''UPDATE queue_start_items SET state=?,error_code=?,job_id=?
            WHERE operation_id=? AND position=?''',(state,code,job,identity,position))
        if self.next_item(identity) is None:
            self.conn.execute("UPDATE queue_start_operations SET state='completed' WHERE operation_id=?",(identity,))

    def start_result(self, identity):
        operation = self.operation(identity)
        counts = dict(pending=0,started=0,skipped=0,rejected=0)
        counts.update(dict(self.conn.execute('''SELECT state,COUNT(*) FROM queue_start_items
            WHERE operation_id=? GROUP BY state''',(identity,))))
        errors = [json.loads(row['scope']) | {'code':row['error_code']} for row in self.conn.execute('''
            SELECT scope,error_code FROM queue_start_items WHERE operation_id=? AND state='rejected'
            ORDER BY position LIMIT 100''',(identity,))]
        return dict(success=True, operation_id=identity, project_id=operation['project_id'], state=operation['state'], total=sum(counts.values()),
                    **counts, errors=[{k:row[k] for k in ('project_id','folder','file_key','code')} for row in errors])


class QueueStartsWork(JobSubmissionsWork):
    def begin_item(self):
        self.connection.execute('SAVEPOINT queue_item')

    def accept_item(self):
        self.connection.execute('RELEASE queue_item')

    def rollback_item(self):
        self.connection.execute('ROLLBACK TO queue_item')
        self.connection.execute('RELEASE queue_item')

    def __enter__(self):
        super().__enter__()
        self.jobs = QueueStartsRepository(self.connection)
        return self
