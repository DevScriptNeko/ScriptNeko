"""Assistant persistence contains only private chat data and read-only facts."""
import json

from .sqlite import UnitOfWork
from .projects import ProjectsRepository

JSON_FIELDS = {'provider_plan', 'context', 'history', 'facts', 'proposals', 'graphics_actions', 'tag_suggestions', 'navigation', 'review_result', 'request', 'result'}
TURN_FIELDS = set('id project_id actor_id operation_id fingerprint message state provider_plan context history facts answer proposals graphics_actions tag_suggestions navigation calls_used tokens_used usage_known error_code lease_owner lease_until review_result created_at updated_at'.split())
NO_GRAPHICS=" AND json_array_length(graphics_actions)=0 AND json_type(context,'$._graphic_image') IS NULL"+''.join(
    " AND json_type(facts,'$."+key+"') IS NULL" for key in ('selected_graphic','selected_graphic_upload','list_graphics','graphic_details','graphic_tag_catalog','graphic_upload_details','graphic_image_edit_configuration','list_graphic_image_edits','get_graphic_image_edit'))


def decode(row):
    if row is None:
        return None
    value = dict(row)
    for key in JSON_FIELDS & value.keys():
        if value[key] is not None:
            value[key] = json.loads(value[key])
    if 'usage_known' in value:
        value['usage_known'] = bool(value['usage_known'])
    return value


def encode(values):
    return {key: json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
            if key in JSON_FIELDS and value is not None else value for key, value in values.items()}


class AiAssistantRepository:
    def __init__(self, connection):
        self.conn = connection

    def turn(self, uid, pid, turn_id):
        return decode(self.conn.execute('SELECT * FROM ai_assistant_turns WHERE actor_id=? AND project_id=? AND id=?', (uid, pid, turn_id)).fetchone())

    def by_id(self, turn_id):
        return decode(self.conn.execute('SELECT * FROM ai_assistant_turns WHERE id=?', (turn_id,)).fetchone())

    def operation(self, uid, op):
        return decode(self.conn.execute('SELECT fingerprint,result FROM ai_assistant_operations WHERE actor_id=? AND operation_id=?', (uid, op)).fetchone())

    def record(self, uid, op, fingerprint, result):
        self.conn.execute('INSERT INTO ai_assistant_operations VALUES (?,?,?,?)', (uid, op, fingerprint, json.dumps(result, ensure_ascii=False, allow_nan=False)))

    def page(self, uid, pid, limit, offset, *, include_graphics=True):
        scope=' FROM ai_assistant_turns WHERE actor_id=? AND project_id=?'+('' if include_graphics else NO_GRAPHICS)
        total = self.conn.execute('SELECT COUNT(*)'+scope, (uid, pid)).fetchone()[0]
        rows = [decode(row) for row in self.conn.execute('SELECT *'+scope+' ORDER BY created_at DESC,id DESC LIMIT ? OFFSET ?', (uid, pid, limit, offset))]
        return rows, total

    def history(self, uid, pid, *, include_graphics=True):
        scope=" WHERE actor_id=? AND project_id=? AND state='completed'"+('' if include_graphics else NO_GRAPHICS)
        rows = self.conn.execute('SELECT message,answer FROM ai_assistant_turns'+scope+' ORDER BY created_at DESC,id DESC LIMIT 6', (uid, pid))
        return [dict(row) for row in rows][::-1]

    def queued(self):
        return decode(self.conn.execute("SELECT * FROM ai_assistant_turns WHERE state='queued' ORDER BY created_at,id LIMIT 1").fetchone())

    def ready(self, now):
        return self.conn.execute("SELECT 1 FROM ai_assistant_turns WHERE state='queued' OR state='running' AND lease_until<=? LIMIT 1",(now,)).fetchone() is not None

    def disable(self, now):
        return self.conn.execute("UPDATE ai_assistant_turns SET state='cancelled',error_code='disabled',lease_owner=NULL,lease_until=NULL,updated_at=? WHERE state IN ('queued','running')",(now,)).rowcount

    def active(self, uid, pid=None):
        clause="actor_id=? AND state IN ('queued','running','uncertain')"
        parameters=(uid,)
        if pid is not None:
            clause+=' AND project_id=?'
            parameters=(uid,pid)
        return self.conn.execute('SELECT 1 FROM ai_assistant_turns WHERE '+clause,parameters).fetchone() is not None

    def capacity(self, uid):
        size="length(CAST(context AS BLOB))+length(CAST(history AS BLOB))+length(CAST(facts AS BLOB))+length(CAST(COALESCE(answer,'') AS BLOB))+length(CAST(proposals AS BLOB))+length(CAST(graphics_actions AS BLOB))+length(CAST(tag_suggestions AS BLOB))+length(CAST(COALESCE(navigation,'') AS BLOB))+length(CAST(COALESCE(review_result,'') AS BLOB))"
        private=self.conn.execute('SELECT COUNT(*),COALESCE(SUM('+size+'),0) FROM ai_assistant_turns WHERE actor_id=?',(uid,)).fetchone()
        private_exchanges=self.conn.execute('''SELECT COALESCE(SUM(length(CAST(COALESCE(e.request,'') AS BLOB))+length(CAST(COALESCE(e.response,'') AS BLOB))),0)
            FROM ai_assistant_exchanges e JOIN ai_assistant_turns t ON t.id=e.turn_id WHERE t.actor_id=?''',(uid,)).fetchone()[0]
        installation=self.conn.execute('SELECT COUNT(*),COALESCE(SUM('+size+'),0) FROM ai_assistant_turns').fetchone()
        installation_exchanges=self.conn.execute("SELECT COALESCE(SUM(length(CAST(COALESCE(request,'') AS BLOB))+length(CAST(COALESCE(response,'') AS BLOB))),0) FROM ai_assistant_exchanges").fetchone()[0]
        active=self.conn.execute("SELECT COUNT(*) FROM ai_assistant_turns WHERE state IN ('queued','running','uncertain')").fetchone()[0]
        receipts=self.conn.execute('SELECT COUNT(*) FROM ai_assistant_operations WHERE actor_id=?',(uid,)).fetchone()[0]
        return dict(private_count=private[0],private_bytes=private[1]+private_exchanges,
            installation_count=installation[0],installation_bytes=installation[1]+installation_exchanges,
            active_count=active,operation_count=receipts)

    def interrupted(self, now, *, startup=False):
        clause="state='running'"+('' if startup else ' AND lease_until<=?')
        parameters=() if startup else (now,)
        return [row['id'] for row in self.conn.execute('SELECT id FROM ai_assistant_turns WHERE '+clause,parameters)]

    def clear(self, uid, pid):
        return self.conn.execute('DELETE FROM ai_assistant_turns WHERE actor_id=? AND project_id=?',(uid,pid)).rowcount

    def insert(self, values):
        values = dict(values)
        values.setdefault('navigation', None)
        if set(values) != TURN_FIELDS:
            raise ValueError('Invalid assistant insertion')
        values = encode(values)
        self.conn.execute('INSERT INTO ai_assistant_turns (' + ','.join(values) + ') VALUES (' + ','.join('?' for _ in values) + ')', tuple(values.values()))

    def update(self, turn_id, values):
        allowed = set('state facts answer proposals graphics_actions tag_suggestions navigation calls_used tokens_used usage_known error_code lease_owner lease_until review_result updated_at'.split())
        if not values or set(values) - allowed:
            raise ValueError('Invalid assistant update')
        values = encode(values)
        self.conn.execute('UPDATE ai_assistant_turns SET ' + ','.join(key + '=?' for key in values) + ' WHERE id=?', (*values.values(), turn_id))

    def exchanges(self, turn_id):
        return [decode(row) for row in self.conn.execute('SELECT * FROM ai_assistant_exchanges WHERE turn_id=? ORDER BY number', (turn_id,))]

    def reserve(self, turn_id, exchange_id, number, now):
        self.conn.execute("INSERT INTO ai_assistant_exchanges(id,turn_id,number,state,created_at) VALUES (?,?,?,'dispatching',?)", (exchange_id, turn_id, number, now))

    def exchange(self, exchange_id, values):
        if not values or set(values) - {'state','request','response','usage_tokens'}:
            raise ValueError('Invalid assistant exchange')
        values = encode(values)
        self.conn.execute('UPDATE ai_assistant_exchanges SET ' + ','.join(key + '=?' for key in values) + ' WHERE id=?', (*values.values(), exchange_id))

    def facts(self, pid, tool, *, interval=None, limit=10):
        scope = ' FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id WHERE d.project_id=?'
        if tool == 'recent_dialogues':
            query = '''SELECT e.id,e.document_id,e.unit_id,substr(e.source_text,1,32000) AS source_text,substr(e.target_text,1,32000) AS target_text,substr(e.speaker,1,1000) AS speaker,e.revision,
                d.file_key,e.last_modified,e.entry_status,
                (length(e.source_text)>32000) AS source_truncated,
                (length(e.target_text)>32000) AS target_truncated''' + scope + ' ORDER BY e.last_modified DESC,e.id DESC LIMIT ?'
            # Bound individual blobs in SQL before fetching user-authored text.
            rows = []
            for row in self.conn.execute(query, (pid, limit)):
                value = dict(row)
                for key in ('source_text','target_text','speaker'):
                    value[key] = (value[key] or '')[:32000]
                for key in ('source_truncated','target_truncated'):
                    value[key] = bool(value[key])
                rows.append(value)
            return dict(kind=tool, ordering='last_modified_desc', dialogues=rows)
        if tool == 'project_summary':
            row = self.conn.execute('''SELECT COUNT(*) AS total_dialogues,
                COALESCE(SUM(CASE WHEN COALESCE(e.target_text,'')!='' THEN 1 ELSE 0 END),0) AS saved_translations,
                COALESCE(SUM(CASE WHEN e.entry_status='approved' THEN 1 ELSE 0 END),0) AS approved_dialogues''' + scope, (pid,)).fetchone()
            return dict(kind=tool, **dict(row))
        if tool == 'weekly_progress' and interval:
            query = '''SELECT COUNT(*) AS edit_events,COUNT(DISTINCT h.entry_id) AS distinct_dialogues,
                COALESCE(SUM(CASE WHEN COALESCE(h.old_text,'')='' AND COALESCE(h.new_text,'')!='' THEN 1 ELSE 0 END),0) AS new_translation_events,
                COALESCE(SUM(CASE WHEN json_valid(h.changes) THEN CASE WHEN json_type(h.changes,'$.entry_status') IS NOT NULL THEN 1 ELSE 0 END ELSE 0 END),0) AS status_events
                FROM translator_editor_history h JOIN translator_editor_entries e ON e.id=h.entry_id
                JOIN documents d ON d.id=e.document_id WHERE d.project_id=? AND h.edited_at>=? AND h.edited_at<?'''
            return dict(kind=tool, timezone='UTC', period=interval, **dict(self.conn.execute(query, (pid, interval['start'], interval['end'])).fetchone()))
        raise ValueError('Unknown host assistant fact')


class AiAssistantWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        from .graphic_image_edits import GraphicImageEditsRepository
        self.image_edits=GraphicImageEditsRepository(self.connection)
        self.projects = ProjectsRepository(self.connection)
        self.assistant = AiAssistantRepository(self.connection)
        from .ai_assistant_limits import AiAssistantLimitsRepository
        from .edits import EditsRepository
        from .project_graphics import ProjectGraphicsRepository
        from .tasks import TasksRepository
        self.assistant_limits = AiAssistantLimitsRepository(self.connection)
        self.edits = EditsRepository(self.connection)
        self.graphics = ProjectGraphicsRepository(self.connection)
        self.tasks = TasksRepository(self.connection)
        return self
