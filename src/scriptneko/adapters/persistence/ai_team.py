"""AI team repositories share canonical edit/task/project transaction ownership."""
import json

from .edits import EditUnitOfWork
from .projects import ProjectsRepository
from .tasks import TasksRepository
from .package_people import label_sql
from .project_graphics import ProjectGraphicsRepository


JSON_FIELDS = {'snapshot', 'settings', 'source', 'diagnostics', 'request', 'results', 'payload', 'result', 'evidence', 'actions', 'execution'}
INSERT_FIELDS = {
    'ai_team_runs': set('id project_id kind document_id actor_id state revision snapshot settings source next_role calls_used tokens_used tokens_reserved usage_known error_code control_request lease_owner lease_until created_at updated_at'.split()),
    'ai_team_graphic_proposals': set('id run_id project_id graphic_id base_revision evidence actions rationale role diagnostics state revision accepted_by accepted_operation_id execution created_at updated_at'.split()),
    'ai_team_graphic_task_origins': set('task_id run_id proposal_id role provider model'.split()),
    'ai_team_proposals': set('id run_id project_id document_id entry_id base_revision source_text target_before proposed_text rationale role diagnostics state revision accepted_by accepted_operation_id execution created_at updated_at'.split()),
    'ai_team_attempts': set('id run_id role round number state request response results usage_tokens token_reservation error_code started_at finished_at'.split()),
    'ai_team_task_intents': set('id proposal_id project_id actor_id operation_id payload result created_at'.split()),
    'ai_team_task_origins': set('task_id run_id proposal_id role provider model'.split()),
}
RUN_SELECT = 'SELECT r.*,' + label_sql('ai_team_runs','r','actor_id','u.username') + ' AS actor_username FROM ai_team_runs r LEFT JOIN translator_users u ON u.id=r.actor_id'
PROPOSAL_SELECT = 'SELECT p.*,' + label_sql('ai_team_proposals','p','accepted_by','u.username') + ' AS accepted_username FROM ai_team_proposals p LEFT JOIN translator_users u ON u.id=p.accepted_by'
GRAPHIC_PROPOSAL_SELECT = 'SELECT p.*,' + label_sql('ai_team_graphic_proposals','p','accepted_by','u.username') + ' AS accepted_username FROM ai_team_graphic_proposals p LEFT JOIN translator_users u ON u.id=p.accepted_by'


def decode(row):
    if row is None:
        return None
    value = dict(row)
    for name in JSON_FIELDS & value.keys():
        if value[name] is not None:
            value[name] = json.loads(value[name])
    if 'usage_known' in value:
        value['usage_known'] = bool(value['usage_known'])
    return value


class AiTeamRepository:
    def __init__(self, connection):
        self.conn = connection

    def receipt(self, actor_key, operation):
        return decode(self.conn.execute('SELECT fingerprint,result FROM ai_team_operations WHERE actor_key=? AND operation_id=?', (actor_key, operation)).fetchone())

    def record(self, actor_key, operation, fingerprint, result):
        self.conn.execute('INSERT INTO ai_team_operations VALUES (?,?,?,?)',
                          (actor_key, operation, fingerprint, json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(',',':'))))

    def run(self, project_id, run_id):
        return decode(self.conn.execute(RUN_SELECT+' WHERE r.project_id=? AND r.id=?', (project_id, run_id)).fetchone())

    def by_id(self, run_id):
        return decode(self.conn.execute(RUN_SELECT+' WHERE r.id=?', (run_id,)).fetchone())

    def proposal(self, project_id, proposal_id):
        row = decode(self.conn.execute(PROPOSAL_SELECT+' WHERE p.project_id=? AND p.id=?', (project_id, proposal_id)).fetchone())
        if row is not None:
            return row | {'kind':'dialogues'}
        row = decode(self.conn.execute(GRAPHIC_PROPOSAL_SELECT+' WHERE p.project_id=? AND p.id=?', (project_id, proposal_id)).fetchone())
        return row | {'kind':'graphics'} if row is not None else None

    def proposals(self, run_id):
        run = self.by_id(run_id)
        kind = run['kind'] if run else 'dialogues'
        query = GRAPHIC_PROPOSAL_SELECT if kind == 'graphics' else PROPOSAL_SELECT
        return [decode(row) | {'kind':kind} for row in self.conn.execute(query+' WHERE p.run_id=? ORDER BY p.created_at,p.id', (run_id,))]

    def active_graphics(self, ids):
        return self.conn.execute("SELECT 1 FROM ai_team_run_graphics g JOIN ai_team_runs r ON r.id=g.run_id WHERE g.graphic_id IN ("+','.join('?' for _ in ids)+") AND r.state IN ('queued','running','paused','uncertain') AND json_extract(r.source,'$.channel')='internal' LIMIT 1",tuple(ids)).fetchone() is not None

    def select_graphics(self, run_id, ids):
        self.conn.executemany('INSERT INTO ai_team_run_graphics(run_id,graphic_id) VALUES (?,?)',[(run_id,value) for value in ids])

    def pending(self, run):
        table = 'ai_team_graphic_proposals' if run['kind']=='graphics' else 'ai_team_proposals'
        return self.conn.execute("SELECT 1 FROM "+table+" WHERE run_id=? AND state='pending' LIMIT 1",(run['id'],)).fetchone() is not None

    def attempts(self, run_id):
        return [decode(row) for row in self.conn.execute('SELECT * FROM ai_team_attempts WHERE run_id=? ORDER BY number', (run_id,))]

    def attempt(self, run_id, attempt_id):
        return decode(self.conn.execute('SELECT * FROM ai_team_attempts WHERE run_id=? AND id=?', (run_id, attempt_id)).fetchone())

    def intent(self, proposal_id):
        return decode(self.conn.execute('SELECT * FROM ai_team_task_intents WHERE proposal_id=?', (proposal_id,)).fetchone())

    def active(self, document_id):
        return self.conn.execute("SELECT 1 FROM ai_team_runs WHERE document_id=? AND state IN ('queued','running','paused','uncertain') AND json_extract(source,'$.channel')='internal'", (document_id,)).fetchone() is not None

    def page(self, project_id, limit, offset, *, kind=None, modules=None):
        if kind is not None and kind not in {'dialogues','graphics'}:
            raise ValueError('Unknown AI team content kind')
        clause = 'project_id=?' + (' AND kind=?' if kind is not None else '')
        parameters = (project_id,) + ((kind,) if kind is not None else ())
        if modules is not None:
            kinds = [name for name in ('dialogues', 'graphics') if modules.get(name) is True]
            clause += ' AND kind IN (' + ','.join('?' for _ in kinds) + ')' if kinds else ' AND 0'
            parameters += tuple(kinds)
            for module, key in (('characters', 'characters'), ('glossary', 'glossary')):
                if not modules.get(module):
                    clause += (f" AND COALESCE(json_type(snapshot,'$.context.{key}'),'null') IN ('null','array')"
                               f" AND COALESCE(json_array_length(snapshot,'$.context.{key}'),0)=0")
            if not modules.get('characters'):
                clause += " AND COALESCE(json_extract(snapshot,'$.context.story_context'),'')=''"
        total = self.conn.execute('SELECT COUNT(*) FROM ai_team_runs WHERE ' + clause, parameters).fetchone()[0]
        rows = [decode(row) for row in self.conn.execute(RUN_SELECT+' WHERE '+clause+' ORDER BY r.created_at DESC,r.id DESC LIMIT ? OFFSET ?', (*parameters, limit, offset))]
        return rows, total

    def queued(self):
        return [decode(row) for row in self.conn.execute(RUN_SELECT+" WHERE r.state='queued' ORDER BY r.created_at,r.id LIMIT 20")]

    def insert(self, table, values):
        if table not in INSERT_FIELDS or set(values) != INSERT_FIELDS[table]:
            raise ValueError('Unknown AI team table or insert fields')
        values = {name: json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',',':')) if name in JSON_FIELDS and value is not None else value for name, value in values.items()}
        self.conn.execute('INSERT INTO ' + table + '(' + ','.join(values) + ') VALUES (' + ','.join('?' for _ in values) + ')', tuple(values.values()))

    def update(self, table, identity, values):
        columns = {
            'ai_team_runs': {'state','revision','next_role','calls_used','tokens_used','tokens_reserved','usage_known','error_code','control_request','lease_owner','lease_until','updated_at'},
            'ai_team_proposals': {'proposed_text','rationale','role','diagnostics','state','revision','accepted_by','accepted_operation_id','execution','updated_at'},
            'ai_team_graphic_proposals': {'actions','rationale','role','diagnostics','state','revision','accepted_by','accepted_operation_id','execution','updated_at'},
            'ai_team_attempts': {'state','request','response','results','usage_tokens','token_reservation','error_code','finished_at'},
            'ai_team_task_intents': {'result'},
        }
        if table not in columns or not values or set(values) - columns[table]:
            raise ValueError('Unsupported AI team update')
        values = {name: json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',',':')) if name in JSON_FIELDS and value is not None else value for name, value in values.items()}
        self.conn.execute('UPDATE ' + table + ' SET ' + ','.join(name + '=?' for name in values) + ' WHERE id=?', (*values.values(), identity))


class AiTeamWork(EditUnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.projects = ProjectsRepository(self.connection)
        self.tasks = TasksRepository(self.connection)
        self.ai_team = AiTeamRepository(self.connection)
        self.graphics = ProjectGraphicsRepository(self.connection)
        from .graphic_image_edits import GraphicImageEditsRepository
        from .ai_assistant_limits import AiAssistantLimitsRepository
        self.image_edits=GraphicImageEditsRepository(self.connection)
        self.assistant_limits=AiAssistantLimitsRepository(self.connection)
        from .graphic_ai_workflow import GraphicAiWorkflowRepository
        from .graphic_analysis_cache import GraphicAnalysisCacheRepository
        self.graphic_workflow=GraphicAiWorkflowRepository(self.connection)
        self.graphic_analysis_cache=GraphicAnalysisCacheRepository(self.connection)
        return self
