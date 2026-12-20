"""Authorization for the glossary aggregate stored in project metadata."""

import json
from .edits import EditsRepository


class GlossaryRepository:
    def __init__(self, connection):
        self.conn = connection
        self.surface = "editor"

    def authorize(self, actor, project_id):
        return EditsRepository(self.conn).authorize(actor, project_id, self.surface, module='glossary')

    def receipt(self, actor_key, operation_id):
        row = self.conn.execute('''SELECT fingerprint,result FROM glossary_term_operations
            WHERE actor_key=? AND operation_id=?''', (actor_key, operation_id)).fetchone()
        return dict(fingerprint=row['fingerprint'], result=json.loads(row['result'])) if row else None

    def record(self, actor_key, operation_id, fingerprint, result):
        self.conn.execute('''INSERT INTO glossary_term_operations
            (actor_key,operation_id,fingerprint,result) VALUES (?,?,?,?)''',
            (actor_key, operation_id, fingerprint, json.dumps(result, ensure_ascii=False)))
