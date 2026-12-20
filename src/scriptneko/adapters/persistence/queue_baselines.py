"""Durable initial translation state; the filesystem is never a state reader."""
import json


def queue_baselines(conn, projects_file):
    conn.execute('''CREATE TABLE translation_baselines (
        project_id TEXT NOT NULL REFERENCES projects(id), file_key TEXT NOT NULL,
        payload TEXT NOT NULL, PRIMARY KEY(project_id,file_key))''')
    conn.execute('''CREATE TABLE queue_adoption (
        version INTEGER PRIMARY KEY CHECK(version=1), completed INTEGER NOT NULL DEFAULT 0
        CHECK(completed IN (0,1)))''')
    conn.execute('INSERT INTO queue_adoption(version) VALUES (1)')
    conn.execute("""UPDATE translation_jobs SET snapshot=json_remove(snapshot,'$.legacy_adopted')
        WHERE json_type(snapshot,'$.legacy_adopted') IS NOT NULL""")


class BaselinesRepository:
    def __init__(self, connection):
        self.conn = connection

    def get(self, project_id, key):
        row = self.conn.execute('SELECT payload FROM translation_baselines WHERE project_id=? AND file_key=?',
                                (project_id, key)).fetchone()
        return json.loads(row[0]) if row else None

    def save(self, project_id, key, value):
        self.conn.execute('''INSERT INTO translation_baselines VALUES (?,?,?)
            ON CONFLICT(project_id,file_key) DO UPDATE SET payload=excluded.payload''',
            (project_id, key, json.dumps(value, ensure_ascii=False)))

    def report(self):
        return [dict(project_id=row['project_id'], file_key=row['file_key'], **json.loads(row['payload']))
                for row in self.conn.execute('SELECT * FROM translation_baselines ORDER BY project_id,file_key')]
