"""Private check journal and bounded source sampling; no model transport."""
import json

from .ai_assistant import AiAssistantWork


def decode(row):
    if row is None:
        return None
    value = dict(row)
    for field in ('payload', 'result'):
        if value[field] is not None:
            value[field] = json.loads(value[field])
    return value


class CharacterGenderRepository:
    def __init__(self, connection):
        self.conn = connection

    def get(self, jid):
        return decode(self.conn.execute('SELECT * FROM character_gender_checks WHERE id=?', (jid,)).fetchone())

    def operation(self, uid, operation):
        return decode(self.conn.execute('SELECT * FROM character_gender_checks WHERE actor_id=? AND operation_id=?', (uid, operation)).fetchone())

    def insert(self, row):
        row = dict(row, payload=json.dumps(row['payload'], ensure_ascii=False, allow_nan=False))
        self.conn.execute('INSERT INTO character_gender_checks (' + ','.join(row) + ') VALUES ('
                          + ','.join('?' for _ in row) + ')', tuple(row.values()))

    def update(self, jid, **values):
        allowed = {'state', 'result', 'error_code', 'dispatched', 'response_received',
                   'tokens_used', 'usage_known', 'updated_at'}
        if not values or set(values) - allowed:
            raise ValueError('Invalid character-check journal update')
        if 'result' in values and values['result'] is not None:
            values['result'] = json.dumps(values['result'], ensure_ascii=False, allow_nan=False)
        self.conn.execute('UPDATE character_gender_checks SET ' + ','.join(key + '=?' for key in values)
                          + ' WHERE id=?', (*values.values(), jid))

    def active(self, uid):
        return self.conn.execute("SELECT 1 FROM character_gender_checks WHERE actor_id=? AND state IN ('queued','running')", (uid,)).fetchone() is not None

    def capacity(self, uid):
        size = "length(CAST(payload AS BLOB))+length(CAST(COALESCE(result,'') AS BLOB))"
        private = self.conn.execute('SELECT COUNT(*),COALESCE(SUM(' + size + '),0) FROM character_gender_checks WHERE actor_id=?', (uid,)).fetchone()
        total = self.conn.execute('SELECT COUNT(*),COALESCE(SUM(' + size + '),0) FROM character_gender_checks').fetchone()
        active = self.conn.execute("SELECT COUNT(*) FROM character_gender_checks WHERE state IN ('queued','running')").fetchone()[0]
        return private[0], private[1], total[0], total[1], active

    def samples(self, pid, speakers, limit):
        marks = ','.join('?' for _ in speakers)
        return [dict(row) for row in self.conn.execute('''SELECT e.id AS entry_id,e.document_id,e.revision,COALESCE(e.speaker,'') AS speaker,
            substr(e.source_text,1,1024) AS source,(length(e.source_text)>1024 OR instr(e.source_text,char(0))>0) AS truncated
            FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id
            WHERE d.project_id=? AND COALESCE(e.speaker,'') IN (''' + marks + ''')
            AND trim(COALESCE(e.source_text,''))!='' ORDER BY random() LIMIT ?''', (pid, *speakers, limit))]

    def current_sample(self, pid, entry):
        row = self.conn.execute('''SELECT e.id AS entry_id,e.document_id,e.revision,COALESCE(e.speaker,'') AS speaker,
            substr(e.source_text,1,1024) AS source,(length(e.source_text)>1024 OR instr(e.source_text,char(0))>0) AS truncated
            FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id
            WHERE d.project_id=? AND e.id=?''', (pid, entry)).fetchone()
        return dict(row) if row else None


class CharacterGenderWork(AiAssistantWork):
    def __enter__(self):
        super().__enter__()
        self.character_gender = CharacterGenderRepository(self.connection)
        return self
