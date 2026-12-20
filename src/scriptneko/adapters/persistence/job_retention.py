"""Terminal payload compaction and its receipt share one transaction."""

import json
from .self_account import CredentialsUnitOfWork


def job_retention(conn, projects_file):
    conn.execute('''CREATE TABLE job_retention_operations (
        operation_id TEXT PRIMARY KEY, actor_id INTEGER NOT NULL,
        request_hash TEXT NOT NULL, result TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')


class JobRetentionRepository:
    def __init__(self, connection):
        self.conn = connection

    def candidates(self, cutoff):
        # Retired projects remain eligible. Never fetch request/result payloads.
        rows = [dict(row) for row in self.conn.execute('''
            SELECT id,folder,file_key,state,control_revision AS revision,updated_at
            FROM translation_jobs WHERE state IN ('completed','cancelled')
            AND updated_at<? AND json_extract(snapshot,'$.compacted_at') IS NULL
            ORDER BY updated_at,id LIMIT 1001''', (cutoff,))]
        return rows[:1000], len(rows) > 1000

    def compact(self, identity, now):
        self.conn.execute('''UPDATE translation_attempts SET response_text=NULL,response_tokens=NULL
            WHERE batch_id IN (SELECT id FROM translation_batches WHERE job_id=?)''', (identity,))
        self.conn.execute('''UPDATE translation_batches SET
            snapshot=json_object('unit_count',unit_count,'compacted_at',?), result=NULL
            WHERE job_id=?''', (now,identity))
        self.conn.execute('UPDATE translation_jobs SET snapshot=? WHERE id=?',
                          (json.dumps({'compacted_at':now}),identity))

    def hint_jobs(self, identities):
        # Internal metadata only; does not change the reviewed retention digest
        # or its durable receipt, including scopes containing retired projects.
        return [dict(row) for row in self.conn.execute('''SELECT id,project_id
            FROM translation_jobs WHERE id IN (SELECT value FROM json_each(?))''',
            (json.dumps(identities),))]

    def receipt(self, identity):
        row = self.conn.execute('SELECT * FROM job_retention_operations WHERE operation_id=?',(identity,)).fetchone()
        return dict(row) | {'result':json.loads(row['result'])} if row else None

    def save(self, identity, actor, fingerprint, result):
        self.conn.execute('''INSERT INTO job_retention_operations
            (operation_id,actor_id,request_hash,result) VALUES (?,?,?,?)''',
            (identity,actor,fingerprint,json.dumps(result)))


class JobRetentionWork(CredentialsUnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.retention = JobRetentionRepository(self.connection)
        return self
