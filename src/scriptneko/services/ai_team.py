"""Durable AI decisions and bounded autonomous localization orchestration.

Existing edits and forum commands retain authority over their own content.
No provider call happens inside a database transaction.
"""
from copy import deepcopy
import json
import re
import time
from uuid import NAMESPACE_URL, uuid4, uuid5

from scriptneko.domain.ai_team import (ROLES, PRESETS, MAX_ENTRIES, MAX_GRAPHICS, MAX_TEXT,
    MAX_INPUT_BYTES, MAX_RESPONSE_BYTES, defaults, settings, digest, bounded_json,
    identity, operation, integer, revision, unicode_text, qa)
from scriptneko.sdk import PluginError
from scriptneko.domain.module_access import effective_modules, require_module
from .edits import Actor, Edit, EditError
from .projects import ProjectsService, ProjectError

RUN_FIELDS = ('id','project_id','kind','document_id','actor_id','state','revision','calls_used',
              'tokens_used','tokens_reserved','usage_known','error_code','control_request','created_at','updated_at')
PROPOSAL_FIELDS = ('id','run_id','project_id','document_id','entry_id','base_revision',
    'source_text','target_before','proposed_text','rationale','role','diagnostics','state',
    'revision','accepted_by','accepted_operation_id','execution','created_at','updated_at')
ATTEMPT_FIELDS = ('id','role','round','number','state','request','response','results',
                 'usage_tokens','token_reservation','error_code','started_at','finished_at')
ATTEMPT_SUMMARY_FIELDS = tuple(key for key in ATTEMPT_FIELDS if key not in {'request','response','results'})
LEASE_SECONDS = 600
MAX_PROJECT_BYTES = 512 * 1024 * 1024
MAX_INSTALLATION_BYTES = 2 * 1024 * 1024 * 1024
PROPOSAL_RESERVE_BYTES = 2 * 1024 * 1024
NEW_RUN_BYTES = 2 * 1024 * 1024
FAILURES = {'invalid','input','conflict','locked','forbidden','source_changed',
    'provider_changed','timeout','network','rate_limit','unavailable','provider',
    'uncertain','cancelled','budget','context_changed','response_invalid','response_too_large'}
EXECUTION_FAILURES = FAILURES | {'state', 'not_found', 'gone', 'too_large',
    'role_forbidden', 'precondition', 'operation_conflict', 'confirmation'}


def execution_failure(error):
    """Only host error codes become public reasons, never provider text."""
    return error.code if error.code in EXECUTION_FAILURES else 'invalid'


def fields(value, required, optional=()):
    if type(value) is not dict or set(value) - set(required) - set(optional) or set(required) - set(value):
        raise EditError('invalid', 'Unsupported AI team command fields')
    return value


def author(value):
    actor = value if isinstance(value, Actor) else Actor(integer(value, 1))
    if actor.user_id is None or actor.guest_key or actor.guest_stamp:
        raise EditError('sign_in_required', 'An authenticated account is required')
    integer(actor.user_id, 1)
    return actor


def policy(work, actor, project_id, *, admin=False):
    identity(project_id)
    try:
        project = ProjectsService._project(work.projects, actor.user_id, project_id, admin=admin)
        from scriptneko.domain.module_access import require_module
        require_module(work.connection, actor.user_id, project_id, 'translation', metadata=project.metadata)
        return project
    except ProjectError as error:
        raise EditError(error.code, str(error)) from None


def project_settings(project):
    return settings(project.metadata['_ai_team']) if '_ai_team' in project.metadata else defaults()


def curated_entry(entry):
    value = {key: entry.get(key) for key in ('id','document_id','unit_id','source_text','target_text','speaker','revision')}
    for key in ('source_text','target_text','speaker'):
        value[key] = unicode_text(value[key] or '', MAX_TEXT)
    return value


def curated_context(value):
    # Context is host-owned public project content, never arbitrary metadata.
    return deepcopy({key: value[key] for key in ('id','engine','source_locale','target_locale',
        'prompt_mode','prompt','characters','story_context','glossary','context_version','glossary_revision') if key in value})


class AiTeam:
    def __init__(self, work_factory, configuration, provider_plan, edits, tasks, changed=lambda *args: None, *, clock=time.time, graphics_actions=None):
        self.work, self.configuration_service, self.provider_plan = work_factory, configuration, provider_plan
        self.edits, self.tasks, self.changed, self.clock = edits, tasks, changed, clock
        self.graphics_actions = graphics_actions
        self.graphics_workflow = None
        self.automation = None

    @staticmethod
    def is_graphic_workflow(run):
        return bool(run and run['kind']=='graphics' and run['source'].get('workflow')=='graphics_localization')

    def workflow_for(self,run_id):
        if self.graphics_workflow is None:
            return None
        identity(run_id)
        with self.work() as work:
            run=work.ai_team.by_id(run_id)
        return self.graphics_workflow if self.is_graphic_workflow(run) else None

    def prepare_plan(self, saved, context, kind='dialogues'):
        try:
            return self.provider_plan(saved,context | {'kind':kind})
        except PluginError:
            raise EditError('invalid','Choose enabled providers and valid models for the AI team') from None

    def authorize(self, uid, pid, *, admin=False):
        actor = author(uid)
        with self.work() as work:
            policy(work,actor,pid,admin=admin)
            editor_policy = work.edits.authorize(actor,pid,'review', module=None)
        return dict(can_configure=bool(editor_policy['admin']),can_start=bool(editor_policy['admin']),
                    can_edit=editor_policy['max_status'] >= 1)

    @staticmethod
    def require_kind(work, actor, pid, kind):
        if kind not in {'dialogues', 'graphics'}:
            raise EditError('invalid', 'Unknown AI source module')
        require_module(work.connection, actor.user_id, pid, kind)
        if kind == 'graphics':
            work.graphics.authorize(actor, pid)
        else:
            work.edits.authorize(actor, pid, 'review')

    @staticmethod
    def require_context_modules(work, actor, pid, context):
        modules = effective_modules(work.connection, actor.user_id, pid)
        if (not modules['characters'] and (context.get('characters') or context.get('story_context'))
                or not modules['glossary'] and context.get('glossary')):
            raise EditError('forbidden', 'Saved AI context includes a module no longer available')
        return modules

    def require_run_modules(self, work, actor, run):
        policy(work, actor, run['project_id'])
        self.require_kind(work, actor, run['project_id'], run['kind'])
        return self.require_context_modules(work, actor, run['project_id'], run['snapshot'].get('context', {}))

    def notify(self, project_id, run_id):
        try:
            self.changed(project_id, run_id)
        except Exception:
            pass  # committed durable state remains discoverable by bounded reads

    def release_graphic_inputs(self,work,run):
        if run['kind']=='graphics' and self.graphics_actions.uploads is not None:
            self.graphics_actions.uploads.release_run_in_work(work,run['project_id'],run['id'])

    @staticmethod
    def replay(repo, actor, action, project_id, target, body, *, source=None):
        op = operation(body['operation_id'])
        fingerprint = digest([action,project_id,target,body,source])
        receipt = repo.receipt(actor.key, op)
        if receipt:
            if receipt['fingerprint'] != fingerprint:
                raise EditError('operation_conflict', 'AI team operation was already used for another command')
            return op, fingerprint, receipt['result']
        return op, fingerprint, None

    def configuration(self, uid, pid):
        actor = author(uid)
        with self.work() as work:
            project=policy(work,actor,pid)
            saved = project_settings(project)
            editor_policy = work.edits.authorize(actor,pid,'review', module=None)
            modules = effective_modules(work.connection, actor.user_id, pid, metadata=project.metadata)
        return dict(success=True, project_id=pid, revision=digest(saved), settings=saved, presets=deepcopy(list(PRESETS)),
                    can_configure=bool(editor_policy['admin']),can_start=bool(editor_policy['admin']),
                    graphics_available=modules['graphics'] and self.graphics_actions is not None)

    def configure(self, uid, pid, body):
        actor = author(uid)
        fields(body, {'revision','operation_id','settings'})
        desired = settings(body['settings'])
        revision(body['revision'])
        with self.work() as work:
            project = policy(work, actor, pid, admin=True)
            _, _, receipt = self.replay(work.ai_team,actor,'configure',pid,None,body)
            if receipt:
                return receipt
            original_metadata = deepcopy(project.metadata)
        if desired['enabled']:
            context = self.configuration_service.read(actor.user_id, pid, admin=True, respect_modules=True)
            self.prepare_plan(desired, curated_context(context))
        with self.work(write=True) as work:
            project = policy(work, actor, pid, admin=True)
            op, fingerprint, receipt = self.replay(work.ai_team, actor, 'configure', pid, None, body)
            if receipt:
                return receipt
            if project.metadata != original_metadata or body['revision'] != digest(project_settings(project)):
                raise EditError('conflict', 'AI team configuration changed; reload it before saving')
            work.projects.patch(pid, {'_ai_team':desired})
            result = dict(success=True, project_id=pid, revision=digest(desired), settings=desired,
                presets=deepcopy(list(PRESETS)),can_configure=True,can_start=True,
                graphics_available=project.metadata.get('allow_graphics') is True and self.graphics_actions is not None)
            work.ai_team.record(actor.key, op, fingerprint, result)
            work.commit()
        return result

    @staticmethod
    def selected(work, pid, document_id, ids, *, allow_locked=False):
        if type(document_id) is not str or not re.fullmatch(r'(?:[a-f0-9]{32}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})', document_id):
            raise EditError('invalid', 'Canonical document identity required')
        if type(ids) is not list or not 1 <= len(ids) <= MAX_ENTRIES or any(type(item) is not int for item in ids) or len(set(ids)) != len(ids):
            raise EditError('invalid', 'Select 1–50 unique dialogue identities')
        rows = []
        for entry_id in ids:
            integer(entry_id, 1)
            row = work.edits.entry(entry_id)
            if not row or (row['project_id'], row['document_id']) != (pid, document_id):
                raise EditError('not_found', 'Dialogue does not belong to this document')
            if row['is_locked'] and not allow_locked:
                raise EditError('locked', 'Unlock selected dialogue before starting AI work')
            rows.append(curated_entry(row))
        bounded_json(rows)
        return rows

    def selected_graphics(self, work, actor, pid, ids):
        if self.graphics_actions is None:
            raise EditError('unavailable','Graphics workflow is unavailable')
        if type(ids) is not list or not 1<=len(ids)<=MAX_GRAPHICS or any(type(gid) is not str for gid in ids) or len(set(ids))!=len(ids):
            raise EditError('invalid','Select 1–5 unique graphic identities')
        result=[]
        for gid in ids:
            identity(gid)
            row=self.graphics_actions.snapshot_in_work(work,actor,pid,gid)
            if row['metadata']['archived'] or row['metadata']['purged'] or not row['current_source_version_id']:
                raise EditError('state','Select an active graphic with an original version')
            result.append(row)
        bounded_json(result)
        return result

    def prepared_graphic_uploads(self,actor,pid,ids,values):
        if type(values) is not list or len(values)>MAX_GRAPHICS:
            raise EditError('invalid','Supply at most one prepared version per selected graphic')
        result=[];seen=set()
        for value in values:
            fields(value,{'graphic_id','upload_id'})
            gid=identity(value['graphic_id']);uid=identity(value['upload_id'])
            if gid not in ids or gid in seen or uid in {row['upload_id'] for row in result}:
                raise EditError('invalid','Prepared versions must match unique selected graphics')
            if self.graphics_actions is None or self.graphics_actions.uploads is None:
                raise EditError('unavailable','Private prepared graphics are unavailable')
            image=self.graphics_actions.uploads.prepare(actor,pid,uid)
            if image.content is None or image.actor_id!=actor.user_id or image.project_id!=pid:
                raise EditError('conflict','Prepared graphic must be your verified unconsumed upload')
            result.append(dict(graphic_id=gid,**{field:getattr(image,field) for field in
                ('upload_id','filename','sha256','mime','width','height','size')}));seen.add(gid)
        return result

    @staticmethod
    def check_uploads(work,actor,pid,uploads):
        for value in uploads:
            current=work.connection.execute('SELECT state,sha256,filename,mime,width,height,total_bytes FROM graphic_upload_sessions WHERE id=? AND actor_id=? AND project_id=?',
                (value['upload_id'],actor.user_id,pid)).fetchone()
            if (current is None or current['state']!='ready' or any(current[field]!=value[field] for field in ('sha256','filename','mime','width','height'))
                or current['total_bytes']!=value['size']):
                raise EditError('conflict','A prepared graphic changed, expired or was cancelled')

    def brief(self, uid, pid, *, kind, document_id=None, entry_ids=None, graphic_ids=None):
        """Bounded project reference for external proposal authors, without secrets."""
        actor = author(uid)
        if kind not in ('dialogues','graphics'):
            raise EditError('invalid','Choose a dialogue or graphics brief explicitly')
        if kind=='graphics':
            if document_id is not None or entry_ids is not None:
                raise EditError('invalid','Graphics briefs accept graphic identities only')
            with self.work() as work:
                policy(work,actor,pid)
                self.require_kind(work, actor, pid, kind)
                graphics=self.selected_graphics(work,actor,pid,graphic_ids)
            configured=self.configuration_service.read(actor.user_id,pid,respect_modules=True)
            context=curated_context(configured);context['default_project_prompt']=configured['default_project_prompt']
            result=dict(success=True,kind=kind,project_id=pid,graphics=graphics,context=context)
            bounded_json(result,MAX_RESPONSE_BYTES)
            with self.work() as work:
                policy(work, actor, pid)
                self.require_kind(work, actor, pid, kind)
                self.require_context_modules(work, actor, pid, context)
                if self.selected_graphics(work,actor,pid,graphic_ids)!=graphics:
                    raise EditError('conflict','Graphic context changed; request a fresh brief')
            return result
        if graphic_ids is not None:
            raise EditError('invalid','Dialogue briefs accept document and entry identities only')
        with self.work() as work:
            project = policy(work,actor,pid)
            self.require_kind(work, actor, pid, kind)
            metadata = deepcopy(project.metadata)
            entries = self.selected(work,pid,document_id,entry_ids,allow_locked=True)
        configured = self.configuration_service.read(actor.user_id,pid,respect_modules=True)
        context = curated_context(configured)
        context['default_project_prompt'] = configured['default_project_prompt']
        result = dict(success=True,kind=kind,project_id=pid,document_id=document_id,entries=entries,context=context)
        bounded_json(result,MAX_RESPONSE_BYTES)
        with self.work() as work:
            project = policy(work,actor,pid)
            self.require_kind(work, actor, pid, kind)
            self.require_context_modules(work, actor, pid, context)
            if project.metadata != metadata or self.selected(work,pid,document_id,entry_ids,allow_locked=True) != entries:
                raise EditError('conflict','Dialogue context changed; request a fresh brief')
        return result

    @staticmethod
    def new_run(pid, document_id, actor, snapshot, saved, source, state, now, *, kind='dialogues'):
        return dict(id=uuid4().hex,project_id=pid,kind=kind,document_id=document_id,actor_id=actor.user_id,
            state=state,revision=0,snapshot=snapshot,settings=saved,source=source,next_role=0,
            calls_used=0,tokens_used=0,tokens_reserved=0,usage_known=True,error_code=None,control_request=None,
            lease_owner=None,lease_until=None,created_at=now,updated_at=now)

    @staticmethod
    def public_run(row):
        result = {key: row[key] for key in RUN_FIELDS}
        result['settings'] = deepcopy(row['settings'])
        result['source'] = deepcopy(row['source'])
        result['item_count'] = len(row['snapshot']['graphics' if row['kind']=='graphics' else 'entries'])
        result['entry_keys'] = [entry['unit_id'] for entry in row['snapshot'].get('entries', [])]
        result['graphic_ids'] = [value['graphic_id'] for value in row['snapshot'].get('graphics',[])]
        result['actor_username'] = row.get('actor_username')
        result['roles'] = {role:{key:plan[key] for key in ('provider','model')}
            for role,plan in row['snapshot']['provider_plan'].get('roles',{}).items()}
        if AiTeam.is_graphic_workflow(row):
            result['workflow']='graphics_localization'
            result['mode']=row['settings']['mode']
            editor=row['snapshot']['provider_plan'].get('editor')
            if editor is not None:
                result['roles']['graphic_editor']={key:editor[key] for key in ('provider','model')}
        return result

    def public_proposal(self, work, row):
        if row['kind']=='graphics':
            result={key:deepcopy(value) for key,value in row.items() if key!='accepted_operation_id'}
            run=work.ai_team.run(row['project_id'],row['run_id'])
            result['stale'] = False
            if row['execution'] is None:
                try:
                    self.graphics_actions.check_snapshot_in_work(work,author(run['actor_id']),row['project_id'],row['evidence'])
                except EditError:
                    result['stale']=True
            result['graphic_name']=row['evidence']['metadata']['name']
            origin=work.connection.execute('SELECT task_id FROM ai_team_graphic_task_origins WHERE proposal_id=?',(row['id'],)).fetchone()
            result['task_id']=origin['task_id'] if origin else None
            result['prepared_upload']=next((deepcopy(value) for value in run['snapshot'].get('prepared_uploads',[]) if value['graphic_id']==row['graphic_id']),None)
            return result
        result = {key: deepcopy(row[key]) for key in PROPOSAL_FIELDS}
        result['kind']='dialogues'
        result['accepted_username'] = row.get('accepted_username')
        run = work.ai_team.run(row['project_id'], row['run_id'])
        frozen = next((entry for entry in run['snapshot'].get('entries', [])
                       if entry['id'] == row['entry_id']), None)
        if frozen is None:
            raise EditError('invalid', 'AI dialogue evidence is missing its frozen entry identity')
        result.update(unit_id=frozen['unit_id'], speaker=frozen['speaker'],
                      execution=deepcopy(row['execution']))
        current = work.edits.entry(row['entry_id'])
        valid = current and (current['project_id'],current['document_id']) == (row['project_id'],row['document_id'])
        result_revision = (row['execution']['result_revision'] if row['execution'] is not None
                           and row['execution']['result_revision'] is not None else row['base_revision'])
        result.update(current_entry_revision=current['revision'] if valid else None,
            current_text=current['target_text'] if valid else None,
            stale=not bool(valid and current['revision'] == result_revision and (current['source_text'] or '') == row['source_text']))
        return result

    @staticmethod
    def capacity(work,pid,*,internal=False,run=None,configuration=None):
        """Reserve bounded future payload before admitting any provider execution."""
        scope = " FROM ai_team_runs WHERE state IN ('queued','running','paused','uncertain')"
        parameters = ()
        if run is not None:
            scope += ' AND id!=?'
            parameters = (run['id'],)
        if (work.ai_team.conn.execute('SELECT COUNT(*)'+scope,parameters).fetchone()[0] >= 20
            or work.ai_team.conn.execute('SELECT COUNT(*)'+scope+' AND project_id=?',(*parameters,pid)).fetchone()[0] >= 3):
            raise EditError('too_large','AI team pending-run capacity reached')
        expressions = (
            ("ai_team_runs r",('r.snapshot','r.settings','r.source'),'r.project_id'),
            ("ai_team_proposals p",('p.source_text','p.target_before','p.proposed_text','p.rationale','p.diagnostics','p.execution'),'p.project_id'),
            ("ai_team_graphic_proposals p",('p.evidence','p.actions','p.rationale','p.diagnostics','p.execution'),'p.project_id'),
            ("ai_team_attempts a JOIN ai_team_runs r ON r.id=a.run_id",('a.request','a.response','a.results'),'r.project_id'),
            ("ai_team_graphic_workflow_items i",('i.result',),'i.project_id'),
            ("graphic_analysis_cache c",('c.result','c.evidence'),'c.project_id'),
        )
        total,project = 0,0
        for tables,columns,project_column in expressions:
            # All SQL identifiers are this frozen source allowlist; user values are parameters.
            expression = '+'.join("length(CAST(COALESCE("+column+",'') AS BLOB))" for column in columns)
            total += work.ai_team.conn.execute('SELECT COALESCE(SUM('+expression+'),0) FROM '+tables).fetchone()[0]
            project += work.ai_team.conn.execute('SELECT COALESCE(SUM('+expression+'),0) FROM '+tables+' WHERE '+project_column+'=?',(pid,)).fetchone()[0]
        query = """SELECT id,project_id,settings,calls_used,state,
            EXISTS(SELECT 1 FROM ai_team_attempts a WHERE a.run_id=r.id AND a.state='received') AS received
            ,COALESCE((SELECT SUM(length(CAST(COALESCE(a.request,'') AS BLOB))+
                length(CAST(COALESCE(a.response,'') AS BLOB))+length(CAST(COALESCE(a.results,'') AS BLOB)))
                FROM ai_team_attempts a WHERE a.run_id=r.id AND a.state IN ('dispatching','received')),0) AS unfinished_bytes
            ,COALESCE((SELECT SUM(length(CAST(p.source_text AS BLOB))+length(CAST(p.target_before AS BLOB))+
                length(CAST(p.proposed_text AS BLOB))+length(CAST(p.rationale AS BLOB))+length(CAST(p.diagnostics AS BLOB)))
                FROM ai_team_proposals p WHERE p.run_id=r.id),0) AS proposal_bytes FROM ai_team_runs r"""
        reserved = [dict(row) for row in work.ai_team.conn.execute(query+" WHERE state IN ('queued','running','paused','uncertain') AND json_extract(source,'$.channel')='internal'")]
        def remaining(row):
            configured = json.loads(row['settings'])
            calls = max(0,configured['max_calls']-row['calls_used'])
            current = max(0,3*MAX_RESPONSE_BYTES-row['unfinished_bytes']) if row['state'] == 'running' or row['received'] else 0
            return calls*3*MAX_RESPONSE_BYTES+current+max(0,PROPOSAL_RESERVE_BYTES-row['proposal_bytes'])
        for row in reserved:
            if run is not None and row['id'] == run['id']:
                continue
            amount = remaining(row)
            total += amount
            if row['project_id'] == pid:
                project += amount
        required = NEW_RUN_BYTES if run is None else 0
        if internal:
            if run is None:
                configured = configuration if configuration is not None else project_settings(work.projects.get(pid))
                required += configured['max_calls']*3*MAX_RESPONSE_BYTES+PROPOSAL_RESERVE_BYTES
            else:
                current = dict(work.ai_team.conn.execute(query+' WHERE r.id=?',(run['id'],)).fetchone())
                required += remaining(current)
        if project+required > MAX_PROJECT_BYTES or total+required > MAX_INSTALLATION_BYTES:
            raise EditError('too_large','AI team retained data and reserved work exceed storage capacity')

    def start(self, uid, pid, body, *, automation=None):
        actor = author(uid)
        if type(body) is not dict or body.get('kind') not in ('dialogues','graphics'):
            raise EditError('invalid','Choose a dialogue or graphics workflow explicitly')
        kind=body['kind']
        selection={'document_id','entry_ids'} if kind=='dialogues' else {'graphic_ids'}
        fields(body, {'kind','config_revision','operation_id','confirm_cost'} | selection,{'graphic_uploads'} if kind=='graphics' else ())
        if body['confirm_cost'] is not True:
            raise EditError('confirmation', 'Explicit confirmation of provider calls is required')
        operation(body['operation_id'])
        revision(body['config_revision'])
        with self.work() as work:
            project = policy(work, actor, pid, admin=True)
            self.require_kind(work, actor, pid, kind)
            _, _, receipt = self.replay(work.ai_team, actor, 'start', pid, None, body)
            if receipt:
                return receipt
            saved = project_settings(project)
            if not saved['enabled']:
                raise EditError('invalid', 'Enable the project AI team first')
            if body['config_revision'] != digest(saved):
                raise EditError('conflict', 'AI team settings changed')
            original_metadata = deepcopy(project.metadata)
            entries = (self.selected(work,pid,body['document_id'],body['entry_ids']) if kind=='dialogues'
                else self.selected_graphics(work,actor,pid,body['graphic_ids']))
        context = curated_context(self.configuration_service.read(actor.user_id, pid, admin=True, respect_modules=True))
        uploads=self.prepared_graphic_uploads(actor,pid,body['graphic_ids'],body.get('graphic_uploads',[])) if kind=='graphics' else []
        plan = self.prepare_plan(saved, context,kind)
        snapshot = dict(context=context,provider_plan=plan,
            role_order=[role for role in ROLES if saved['roles'][role]['enabled']],settings_revision=digest(saved))
        snapshot['entries' if kind=='dialogues' else 'graphics']=entries
        if kind=='graphics':
            snapshot['prepared_uploads']=uploads
            prepared={value['graphic_id'] for value in uploads}
            count=sum(1+(item['graphic_id'] in prepared or bool(item['localization'] and item['localization'].get('current_version_id')
                and item['localization']['current_version_id']!=item['current_source_version_id'])) for item in entries)
            for role in snapshot['role_order']:
                capability=plan['roles'][role].get('image_input')
                if not capability or count>capability['max_images']:
                    raise EditError('input','Choose vision models supporting all selected original and localized images')
        bounded_json(snapshot, MAX_INPUT_BYTES)
        now = self.clock()
        with self.work(write=True) as work:
            project = policy(work, actor, pid, admin=True)
            self.require_kind(work, actor, pid, kind)
            self.require_context_modules(work, actor, pid, context)
            op, fingerprint, receipt = self.replay(work.ai_team, actor, 'start', pid, None, body)
            if receipt:
                return receipt
            current=(self.selected(work,pid,body['document_id'],body['entry_ids']) if kind=='dialogues'
                else self.selected_graphics(work,actor,pid,body['graphic_ids']))
            if project.metadata != original_metadata or current != entries:
                raise EditError('conflict', 'Project context or dialogue changed during preparation')
            self.capacity(work,pid,internal=True)
            if (work.ai_team.active(body['document_id']) if kind=='dialogues' else work.ai_team.active_graphics(body['graphic_ids'])):
                raise EditError('conflict', 'Finish or cancel the active AI team run for this document')
            source = dict(channel='internal')
            if automation is not None:
                fields(automation, {'run_id','step_id','max_input_bytes','max_output_tokens'})
                if self.automation is None:raise EditError('forbidden','Madman parent is unavailable')
                self.automation.binding_in_work(work,automation,actor,pid)
                source['automation']=deepcopy(automation)
            row = self.new_run(pid,body.get('document_id'),actor,snapshot,saved,source, 'queued',now,kind=kind)
            if kind=='graphics' and saved['token_budget']:
                required=self.graphic_reservation(work,row,snapshot['role_order'][0])
                if required>saved['token_budget']:
                    raise EditError('budget',f'This graphics request requires a token reservation of at least {required}; increase the workflow token limit or select fewer assets')
            work.ai_team.insert('ai_team_runs', row)
            if kind=='graphics':
                work.ai_team.select_graphics(row['id'],body['graphic_ids'])
                self.check_uploads(work,actor,pid,uploads)
                work.connection.executemany('INSERT INTO ai_team_graphic_uploads(run_id,graphic_id,upload_id) VALUES (?,?,?)',
                    [(row['id'],value['graphic_id'],value['upload_id']) for value in uploads])
            result = dict(success=True,run=self.public_run(work.ai_team.run(pid,row['id'])))
            work.ai_team.record(actor.key,op,fingerprint,result)
            work.commit()
        self.notify(pid,row['id'])
        return result

    def runs(self, uid, pid, limit=20, offset=0, *, kind=None):
        actor = author(uid)
        integer(limit,1,50)
        integer(offset,0,1000000)
        if kind is not None and (type(kind) is not str or kind not in {'dialogues','graphics'}):
            raise EditError('invalid','Choose a dialogue or graphics run history')
        with self.work() as work:
            project = policy(work,actor,pid)
            modules = effective_modules(work.connection, actor.user_id, pid, metadata=project.metadata)
            if kind is not None:
                self.require_kind(work, actor, pid, kind)
            rows,total = work.ai_team.page(pid,limit,offset,kind=kind, modules=modules)
            for row in rows:
                self.require_run_modules(work, actor, row)
            return dict(success=True,items=[self.public_run(row) | {'demo':project.metadata.get('demo') is True} for row in rows],total=total,limit=limit,offset=offset)

    def read(self, uid, pid, run_id):
        actor = author(uid)
        identity(run_id)
        with self.work() as work:
            project = policy(work,actor,pid)
            row = work.ai_team.run(pid,run_id)
            if row is None:
                raise EditError('not_found', 'AI team run not found')
            self.require_run_modules(work, actor, row)
            result = dict(success=True,run=self.public_run(row) | {'demo':project.metadata.get('demo') is True},
                entries=[{key: deepcopy(entry[key]) for key in
                    ('id','unit_id','speaker','source_text','target_text','revision')}
                    for entry in row['snapshot'].get('entries', [])],
                proposals=[self.public_proposal(work,item) for item in self.ordered_proposals(work, row)],
                attempts=[self.attempt_summary(work,row,item) for item in work.ai_team.attempts(run_id)])
            if self.is_graphic_workflow(row):
                result['graphics_workflow']=dict(items=self.graphics_workflow.read_items(work,row),
                    mode=row['settings']['mode'],source_locale=row['snapshot']['context']['source_locale'],
                    target_locale=row['snapshot']['context']['target_locale'])
            return result

    @staticmethod
    def attempt_summary(work,run,item):
        result={key:deepcopy(item[key]) for key in ATTEMPT_SUMMARY_FIELDS}
        result.update(has_request=item['request'] is not None,has_response=item['response'] is not None,
            has_results=item['results'] is not None)
        if AiTeam.is_graphic_workflow(run):
            request=item['request']
            checkpoint=work.graphic_workflow.by_attempt(item['id']) if request is None else None
            if request is not None:
                result.update(graphic_id=request['graphic_id'],stage=request['stage'])
            elif checkpoint is not None:
                result.update(graphic_id=checkpoint['graphic_id'],stage=checkpoint['stage'])
        return result

    def read_attempt(self,uid,pid,run_id,attempt_id):
        actor=author(uid);identity(run_id);identity(attempt_id)
        with self.work() as work:
            policy(work,actor,pid)
            run=work.ai_team.run(pid,run_id)
            if run is None:raise EditError('not_found','AI-team run was not found')
            self.require_run_modules(work, actor, run)
            item=work.ai_team.attempt(run_id,attempt_id)
            if item is None:raise EditError('not_found','AI-team attempt was not found in this run')
            result=dict(success=True,run_id=run_id,attempt={key:deepcopy(item[key]) for key in ATTEMPT_FIELDS})
        bounded_json(result,4*MAX_RESPONSE_BYTES)
        return result

    @staticmethod
    def ordered_proposals(work, run):
        """Keep selected dialogue/asset order, rather than random UUID ordering."""
        graphics = run['kind'] == 'graphics'
        key = 'graphic_id' if graphics else 'entry_id'
        frozen_key = 'graphic_id' if graphics else 'id'
        rows = run['snapshot']['graphics' if graphics else 'entries']
        positions = {row[frozen_key]: index for index, row in enumerate(rows)}
        return sorted(work.ai_team.proposals(run['id']), key=lambda row: positions.get(row[key], len(rows)))

    def control(self, uid, pid, run_id, body):
        workflow=self.workflow_for(run_id)
        if workflow is not None:
            with self.work() as work:
                run = work.ai_team.run(pid, run_id)
                if run is None:
                    raise EditError('not_found', 'AI team run not found')
                self.require_run_modules(work, author(uid), run)
            return workflow.control(uid,pid,run_id,body)
        actor = author(uid)
        identity(run_id)
        fields(body, {'action','expected_revision','operation_id','confirm_retry'})
        integer(body['expected_revision'])
        if type(body['action']) is not str or body['action'] not in {'pause','resume','cancel'} or type(body['confirm_retry']) is not bool:
            raise EditError('invalid', 'Invalid AI team control command')
        with self.work(write=True) as work:
            policy(work,actor,pid,admin=True)
            run = work.ai_team.run(pid,run_id)
            if run:
                self.require_run_modules(work, actor, run)
            op, fingerprint, receipt = self.replay(work.ai_team,actor,'control',pid,run_id,body)
            if receipt:
                return receipt
            run = work.ai_team.run(pid,run_id)
            if not run:
                raise EditError('not_found', 'AI team run not found')
            if run['revision'] != body['expected_revision']:
                raise EditError('conflict', 'AI team run changed')
            action,state = body['action'],run['state']
            if state in {'completed','cancelled','imported'}:
                raise EditError('conflict', 'Run no longer accepts execution commands')
            update = dict(revision=run['revision']+1,updated_at=self.clock())
            if action == 'resume':
                if state == 'running':
                    raise EditError('conflict', 'Wait for the current provider call')
                if state not in {'paused','uncertain','failed'}:
                    raise EditError('conflict', 'Run is not paused or failed')
                attempts = work.ai_team.attempts(run_id)
                last_attempt = attempts[-1] if attempts else None
                unknown_call = bool(last_attempt and last_attempt['state'] in {'dispatching','uncertain','failed'}
                    and last_attempt['request'] is not None and last_attempt['response'] is None)
                received = bool(last_attempt and last_attempt['state'] == 'received')
                publication_ready = run['next_role'] >= len(run['snapshot']['role_order'])
                if (state in {'uncertain','failed'} or unknown_call) and not received and not body['confirm_retry']:
                    raise EditError('confirmation', 'Retry may incur another charge; explicit confirmation required')
                if not received and not publication_ready and run['calls_used'] >= run['settings']['max_calls']:
                    raise EditError('conflict', 'Run reached the provider-call budget')
                if (not received and not publication_ready and run['settings']['token_budget']
                        and run['tokens_used'] >= run['settings']['token_budget']):
                    raise EditError('conflict', 'Run reached its token budget')
                order = run['snapshot']['role_order']
                if run['next_role'] < len(order):
                    stage = order[run['next_role']]
                    if not received and sum(item['role'] == stage for item in attempts) >= run['settings']['max_rounds']:
                        raise EditError('conflict','Run reached the failed-stage retry limit')
                self.capacity(work,pid,internal=True,run=run)
                update.update(state='queued',control_request=None,error_code=None,lease_owner=None,lease_until=None)
            elif state == 'running':
                update['control_request'] = action
            else:
                update.update(state='paused' if action == 'pause' else 'cancelled',control_request=None)
            work.ai_team.update('ai_team_runs',run_id,update)
            run.update(update)
            if run['state']=='cancelled':self.release_graphic_inputs(work,run)
            result = dict(success=True,run=self.public_run(run))
            work.ai_team.record(actor.key,op,fingerprint,result)
            work.commit()
        self.notify(pid,run_id)
        return result

    def prepared_image(self,uid,pid,run_id,graphic_id):
        actor=author(uid);identity(run_id);identity(graphic_id)
        with self.work() as work:
            policy(work,actor,pid)
            run=work.ai_team.run(pid,run_id)
            if not run or run['kind']!='graphics' or not any(value['graphic_id']==graphic_id for value in run['snapshot']['prepared_uploads']):
                raise EditError('not_found','Prepared image does not belong to this graphics workflow')
            self.require_run_modules(work, actor, run)
        return self.graphics_actions.uploads.preview_for_team_run(actor,pid,run_id,graphic_id)

    def external_submit(self, actor, pid, body, *, source=None):
        actor = author(actor)
        if type(body) is not dict or body.get('kind') not in ('dialogues','graphics'):
            raise EditError('invalid','Choose a dialogue or graphics proposal explicitly')
        if body['kind']=='graphics':
            return self.external_graphics(actor,pid,body,source=source)
        fields(body, {'kind','document_id','role','operation_id','proposals'})
        if body['role'] not in ROLES:
            raise EditError('invalid', 'Unknown AI role')
        if type(body['proposals']) is not list or not 1 <= len(body['proposals']) <= MAX_ENTRIES:
            raise EditError('invalid', 'Supply 1–50 proposals')
        ids = []
        for item in body['proposals']:
            fields(item, {'entry_id','expected_revision','target_text','rationale'})
            integer(item['entry_id'],1)
            integer(item['expected_revision'])
            unicode_text(item['target_text'],MAX_TEXT)
            unicode_text(item['rationale'],8000)
            ids.append(item['entry_id'])
        bounded_json(body)
        # Source is supplied by the authenticated adapter, never the JSON body.
        source = deepcopy(source or dict(channel='external'))
        if type(source) is not dict or set(source) - {'channel','client_name'} or 'channel' not in source:
            raise EditError('invalid', 'Invalid host provenance')
        for value in source.values():
            unicode_text(value,200,required=True)
        with self.work(write=True) as work:
            project = policy(work,actor,pid)
            if work.edits.authorize(actor, pid, 'mcp')['max_status'] < 1:
                raise EditError('forbidden', 'A dialogue editing role is required for AI decisions')
            op,fingerprint,receipt = self.replay(work.ai_team,actor,'external_submit',pid,None,body,source=source)
            if receipt:
                work.commit()
                return receipt
            self.capacity(work,pid)
            entries = self.selected(work,pid,body['document_id'],ids)
            if any(entry['revision'] != item['expected_revision'] for entry,item in zip(entries,body['proposals'])):
                raise EditError('conflict', 'Dialogue revision changed')
            saved = project_settings(project)
            snapshot = dict(entries=entries,context=dict(id=pid,source_locale=project.metadata.get('source_locale','en'),
                target_locale=project.metadata.get('target_locale','pl')),provider_plan=dict(roles={},role_prompts={}),role_order=[],settings_revision=digest(saved))
            now = self.clock()
            run = self.new_run(pid,body['document_id'],actor,snapshot,saved,source,'completed',now)
            work.ai_team.insert('ai_team_runs',run)
            for entry,item in zip(entries,body['proposals']):
                self.store_proposal(work,run,entry,dict(entry_id=entry['id'],target_text=item['target_text'],rationale=item['rationale']),body['role'],now)
            self.finalize_in_work(work, run, body['proposals'], body['role'])
            result = dict(success=True,run=self.public_run(work.ai_team.run(pid,run['id'])))
            work.ai_team.record(actor.key,op,fingerprint,result)
            work.commit()
        self.edits.publish()
        self.notify(pid,run['id'])
        return result

    def external_graphics(self,actor,pid,body,*,source=None):
        from scriptneko.domain.ai_team_graphics_protocol import validate_graphic_results
        fields(body,{'kind','role','operation_id','proposals'},{'graphic_uploads'})
        if body['role'] not in ROLES or type(body['proposals']) is not list or not 1<=len(body['proposals'])<=MAX_GRAPHICS:
            raise EditError('invalid','Supply 1–5 graphic proposals for a known role')
        ids=[];values=[]
        for item in body['proposals']:
            fields(item,{'graphic_id','expected_snapshot_digest','actions','rationale','issues','verdict'})
            identity(item['graphic_id']);revision(item['expected_snapshot_digest'])
            ids.append(item['graphic_id'])
            values.append({key:value for key,value in item.items() if key!='expected_snapshot_digest'})
        bounded_json(body)
        source=deepcopy(source or dict(channel='external'))
        if type(source) is not dict or set(source)-{'channel','client_name'} or 'channel' not in source:
            raise EditError('invalid','Invalid host provenance')
        for value in source.values():unicode_text(value,200,required=True)
        with self.work() as work:
            policy(work, actor, pid)
            work.graphics.authorize(actor, pid)
            for value in values:
                if type(value['actions']) is not list or len(value['actions']) > 10:
                    raise EditError('invalid', 'Invalid graphic action count')
                for action in value['actions']:
                    self.graphics_actions.authorize_in_work(work, actor, pid, action)
            _, _, receipt = self.replay(work.ai_team, actor, 'external_graphics', pid, None, body, source=source)
        if receipt:
            return self.confirm_graphic_replay(actor, pid, body, source)
        uploads=self.prepared_graphic_uploads(actor,pid,ids,body.get('graphic_uploads',[]))
        with self.work() as work:
            project=policy(work,actor,pid)
            _,_,receipt=self.replay(work.ai_team,actor,'external_graphics',pid,None,body,source=source)
            if not receipt:
                graphics=self.selected_graphics(work,actor,pid,ids)
                if any(row['digest']!=item['expected_snapshot_digest'] for row,item in zip(graphics,body['proposals'])):
                    raise EditError('conflict','Graphic context changed; request a fresh brief')
                known={row['graphic_id']:row for row in uploads}
                validation=[graphic|({'prepared_upload':known[graphic['graphic_id']]} if graphic['graphic_id'] in known else {}) for graphic in graphics]
                values=validate_graphic_results(values,validation,self.graphics_actions.validate)
                for value in values:
                    for action in value['actions']:
                        self.graphics_actions.authorize_in_work(work,actor,pid,action)
                saved=project_settings(project)
        if receipt:
            return self.confirm_graphic_replay(actor, pid, body, source)
        snapshot=dict(graphics=graphics,prepared_uploads=uploads,context=dict(id=pid,source_locale=project.metadata.get('source_locale','en'),
            target_locale=project.metadata.get('target_locale','pl')),provider_plan=dict(roles={},role_prompts={}),role_order=[],settings_revision=digest(saved))
        now=self.clock()
        run=self.new_run(pid,None,actor,snapshot,saved,source,'completed',now,kind='graphics')
        prepared=self.prepare_graphic_execution(run,values)
        with self.work(write=True) as work:
            current_project=policy(work,actor,pid)
            work.graphics.authorize(actor, pid)
            for value in values:
                for action in value['actions']:
                    self.graphics_actions.authorize_in_work(work, actor, pid, action)
            op,fingerprint,receipt=self.replay(work.ai_team,actor,'external_graphics',pid,None,body,source=source)
            if receipt:
                work.commit()
                return receipt
            if project_settings(current_project)!=saved or self.selected_graphics(work,actor,pid,ids)!=graphics:
                raise EditError('conflict','Graphic context changed during preparation')
            self.capacity(work,pid)
            work.ai_team.insert('ai_team_runs',run);work.ai_team.select_graphics(run['id'],ids)
            self.check_uploads(work,actor,pid,uploads)
            work.connection.executemany('INSERT INTO ai_team_graphic_uploads(run_id,graphic_id,upload_id) VALUES (?,?,?)',
                [(run['id'],value['graphic_id'],value['upload_id']) for value in uploads])
            for graphic,value in zip(graphics,values):self.store_graphic_proposal(work,run,graphic,value,body['role'],now)
            self.finalize_in_work(work,run,values,body['role'],prepared=prepared)
            self.release_graphic_inputs(work,run)
            result=dict(success=True,run=self.public_run(work.ai_team.run(pid,run['id'])))
            work.ai_team.record(actor.key,op,fingerprint,result);work.commit()
        self.notify(pid,run['id'])
        return result

    def confirm_graphic_replay(self, actor, pid, body, source):
        """A mutation receipt also traverses the current guarded commit boundary."""
        with self.work(write=True) as work:
            policy(work, actor, pid)
            work.graphics.authorize(actor, pid)
            for value in body['proposals']:
                for action in value['actions']:
                    self.graphics_actions.authorize_in_work(work, actor, pid, action)
            _, _, receipt = self.replay(work.ai_team, actor, 'external_graphics', pid, None, body, source=source)
            if receipt is None:
                raise EditError('conflict', 'The replayed AI operation changed during authorization')
            work.commit()
            return receipt

    @staticmethod
    def store_proposal(work,run,entry,result,role,now):
        diagnostics = qa(entry['source_text'],result['target_text'])
        diagnostics.extend(dict(code='model_review',severity='warning',message=issue) for issue in result.get('issues',[]))
        bounded_json(diagnostics,32768)
        existing = next((row for row in work.ai_team.proposals(run['id']) if row['entry_id'] == entry['id']),None)
        data = dict(proposed_text=result['target_text'],rationale=result.get('rationale',''),role=role,
            diagnostics=diagnostics,state='pending',updated_at=now)
        if existing:
            if existing['state'] != 'pending':
                raise EditError('conflict', 'Cannot rewrite an already decided proposal')
            work.ai_team.update('ai_team_proposals',existing['id'],data | dict(revision=existing['revision']+1))
        else:
            work.ai_team.insert('ai_team_proposals',dict(id=uuid4().hex,run_id=run['id'],project_id=run['project_id'],
                document_id=run['document_id'],entry_id=entry['id'],base_revision=entry['revision'],source_text=entry['source_text'],
                target_before=entry['target_text'],revision=0,accepted_by=None,accepted_operation_id=None,
                execution=None,created_at=now,**data))

    @staticmethod
    def store_graphic_proposal(work,run,graphic,result,role,now):
        diagnostics=[dict(code='model_review',severity='warning',message=issue) for issue in result['issues']]
        existing=next((row for row in work.ai_team.proposals(run['id']) if row['graphic_id']==graphic['graphic_id']),None)
        prepared=next((row for row in run['snapshot']['prepared_uploads'] if row['graphic_id']==graphic['graphic_id']),None)
        actions=(AiTeam.graphic_candidates(graphic,existing,prepared) if result['verdict']=='accept' and not result['actions'] else result['actions'])
        data=dict(actions=actions,rationale=result['rationale'],role=role,diagnostics=diagnostics,state='pending',updated_at=now)
        if existing:
            if existing['state']!='pending':raise EditError('conflict','Cannot replace a decided graphic proposal')
            work.ai_team.update('ai_team_graphic_proposals',existing['id'],data | dict(revision=existing['revision']+1))
        else:
            work.ai_team.insert('ai_team_graphic_proposals',dict(id=uuid4().hex,run_id=run['id'],project_id=run['project_id'],
                graphic_id=graphic['graphic_id'],base_revision=graphic['graphic_revision'],evidence=graphic,revision=0,
                accepted_by=None,accepted_operation_id=None,execution=None,created_at=now,**data))

    @staticmethod
    def graphic_candidates(graphic,prior,prepared):
        if prior:return deepcopy(prior['actions'])
        if prepared:return [dict(name='upload_graphic_version',arguments=dict(graphic_id=graphic['graphic_id'],
            upload_id=prepared['upload_id'],expected_revision=graphic['graphic_revision'],kind='localized',locale=graphic['locale'],
            source_version_id=graphic['current_source_version_id']))]
        return []

    @staticmethod
    def execution_operation(run, proposal):
        """Host-owned stable command identity, including post-response recovery."""
        return uuid5(NAMESPACE_URL, f'ai-team-execution:{run["id"]}:{proposal["id"]}').hex

    @staticmethod
    def graphic_execution_results(actions, results):
        """Portable closed references; complete content stays in canonical data."""
        references = []
        for action, result in zip(actions, results):
            name, args = action['name'], action['arguments']
            if name in {'add_graphic_comment', 'edit_graphic_comment'}:
                row, resource = result['comment'], 'comment'
                rid, clock = row['id'], row['revision']
            elif name == 'create_graphic_tag':
                row, resource = result['tag'], 'tag'
                rid, clock = row['id'], row['revision']
            elif name in {'create_graphic_task', 'link_graphic_task'}:
                resource, rid, clock = 'task', result['link']['task_id'], None
            elif name in {'upload_graphic_version', 'apply_graphic_image_edit', 'review_graphic_version'}:
                row, resource = result['version'], 'version'
                rid, clock = row['id'], row.get('review_revision')
            else:
                resource, rid = 'graphic', args['graphic_id']
                clock = result.get('graphic', {}).get('revision')
                if name == 'assign_graphic_tags':
                    clock = result['tag_revision']
            references.append(dict(action=name, resource=resource, id=rid, revision=clock))
        return references

    def prepare_graphic_execution(self, run, results):
        """Decode retained images outside a writer; never admit a new paid job.

        The initiating actor owns the already-selected private upload. Its
        immutable input binding and current authority are checked again by the
        shared GraphicsActions transaction before any bytes are published.
        """
        if run['kind'] != 'graphics':
            return {}
        actor = author(run['actor_id'])
        with self.work() as work:
            proposals = {row['graphic_id']: row for row in work.ai_team.proposals(run['id'])}
        graphics = {row['graphic_id']: row for row in run['snapshot']['graphics']}
        uploads = {row['graphic_id']: row for row in run['snapshot']['prepared_uploads']}
        prepared = {}
        for result in results:
            gid = result['graphic_id']
            actions = result['actions']
            if result['verdict'] == 'accept' and not actions:
                actions = self.graphic_candidates(graphics[gid], proposals.get(gid), uploads.get(gid))
            if result['verdict'] == 'escalate' or any(action['name'] == 'request_graphic_image_edit' for action in actions):
                continue
            # A prospective proposal may not have been inserted yet. Preparation
            # is restricted to the initiating actor's own retained upload, while
            # publication below validates the exact frozen run input/action.
            values = {}
            try:
                for index, action in enumerate(actions):
                    item = self.graphics_actions.prepare(actor, run['project_id'], action, confirm_cost=False)
                    if item is not None:
                        values[index] = item
            except EditError as error:
                prepared[gid] = dict(error=execution_failure(error), values={})
            else:
                prepared[gid] = dict(error=None, values=values)
        return prepared

    def finalize_in_work(self, work, run, results, role, *, prepared=None):
        """Apply only complete final-role results in the same durable transaction.

        Model decisions cannot override account authorization, frozen content,
        technical QA, editor locks or command validators. Individual rejected
        items retain their final evidence and a typed reason, without a human
        approval queue. Each canonical aggregate is an atomic savepoint.
        """
        actor = author(run['actor_id'])
        graphics = run['kind'] == 'graphics'
        key = 'graphic_id' if graphics else 'entry_id'
        decisions = {value[key]: value for value in results}
        table = 'ai_team_graphic_proposals' if graphics else 'ai_team_proposals'
        for proposal in self.ordered_proposals(work, run):
            if proposal['state'] != 'pending' or proposal['execution'] is not None:
                raise EditError('conflict', 'An AI result already has an execution outcome')
            result = decisions[proposal[key]]
            decision = result.get('verdict', 'revise')
            execution = dict(decision=decision, outcome='skipped', reason=None, role=role,
                             operation_id=None, result_revision=None, results=[])
            if decision == 'escalate':
                execution['reason'] = 'model_escalation'
            elif not graphics and any(value['code'] in {
                    'empty_translation', 'format_tokens_changed', 'line_breaks_changed',
                    'character_limit_exceeded'} for value in proposal['diagnostics']):
                execution['reason'] = 'technical_qa'
            elif graphics and any(action['name'] == 'request_graphic_image_edit' for action in proposal['actions']):
                # Team-start consent bounds text/vision stages. It does not
                # approve a provider/model selected later by untrusted output.
                execution['reason'] = 'additional_cost'
            elif graphics and (prepared or {}).get(proposal['graphic_id'], {}).get('error'):
                execution['reason'] = prepared[proposal['graphic_id']]['error']
            else:
                op = self.execution_operation(run, proposal)
                try:
                    with work.savepoint('ai_team_item_execution'):
                        if graphics:
                            self.graphics_actions.check_snapshot_in_work(work, actor, run['project_id'], proposal['evidence'])
                            if proposal['actions']:
                                saved = self.graphics_actions.apply_batch_in_work(work, actor, run['project_id'],
                                    proposal['actions'], op, snapshots=[proposal['evidence']],
                                    prepared_by_index=(prepared or {}).get(proposal['graphic_id'], {}).get('values', {}))
                                execution.update(outcome='applied', operation_id=op,
                                    results=self.graphic_execution_results(proposal['actions'], saved['results']))
                                plan = run['snapshot']['provider_plan'].get('roles', {}).get(role, {})
                                for action, value in zip(proposal['actions'], saved['results']):
                                    if action['name'] == 'create_graphic_task':
                                        work.ai_team.insert('ai_team_graphic_task_origins', dict(
                                            task_id=value['link']['task_id'], run_id=run['id'], proposal_id=proposal['id'],
                                            role=role, provider=plan.get('provider', ''), model=plan.get('model', '')))
                            else:
                                execution['outcome'] = 'unchanged'
                        else:
                            current = work.edits.entry(proposal['entry_id'])
                            if (not current or (current['project_id'], current['document_id']) !=
                                    (run['project_id'], proposal['document_id']) or
                                    current['revision'] != proposal['base_revision'] or
                                    (current['source_text'] or '') != proposal['source_text']):
                                raise EditError('conflict', 'Dialogue changed since the frozen AI input')
                            if current['is_locked']:
                                raise EditError('locked', 'Dialogue is now locked')
                            surface = 'ai' if run['source']['channel'] == 'internal' else 'mcp'
                            authority = work.edits.authorize(actor, run['project_id'], surface)
                            if authority['max_status'] < 1:
                                raise EditError('forbidden', 'A current dialogue editing role is required')
                            if (current['target_text'] or '') == proposal['proposed_text']:
                                execution.update(outcome='unchanged', result_revision=current['revision'])
                            else:
                                status = ('edited' if role != 'translator' and authority['max_status'] >= 2 else 'translated')
                                saved = self.edits.apply_in_work(work, actor, [Edit(run['project_id'],
                                    proposal['document_id'], proposal['entry_id'], proposal['base_revision'],
                                    dict(target_text=proposal['proposed_text'], entry_status=status))], op, surface=surface)['entries'][0]
                                execution.update(outcome='applied', operation_id=op, result_revision=saved['revision'])
                        bounded_json(execution, MAX_RESPONSE_BYTES)
                except EditError as error:
                    execution.update(outcome='skipped', reason=execution_failure(error), operation_id=None,
                                     result_revision=None, results=[])
            work.ai_team.update(table, proposal['id'], dict(
                state='rejected' if execution['outcome'] == 'skipped' else 'accepted',
                revision=proposal['revision'] + 1, accepted_by=None,
                accepted_operation_id=execution['operation_id'], execution=execution, updated_at=self.clock()))

    def task(self, uid, pid, proposal_id, body):
        actor = author(uid)
        identity(proposal_id)
        fields(body, {'operation_id'})
        operation(body['operation_id'])
        with self.work() as work:
            policy(work,actor,pid)
            selected=work.ai_team.proposal(pid,proposal_id)
            require_module(work.connection, actor.user_id, pid, 'tasks')
            if selected:
                self.require_run_modules(work, actor, work.ai_team.run(pid, selected['run_id']))
        if selected and selected['kind']=='graphics':
            return self.graphic_task(actor,pid,proposal_id,body)
        with self.work(write=True) as work:
            policy(work,actor,pid)
            op,fingerprint,receipt = self.replay(work.ai_team,actor,'task',pid,proposal_id,body)
            if receipt:
                return receipt
            proposal = work.ai_team.proposal(pid,proposal_id)
            if not proposal:
                raise EditError('not_found', 'AI team proposal not found')
            intent = work.ai_team.intent(proposal_id)
            if intent is not None and (intent['actor_id'] != actor.user_id or intent['operation_id'] != op):
                if intent['result'] is not None:
                    return intent['result']
                raise EditError('conflict', 'Another task command for this proposal is unfinished')
            if intent is None:
                intent_id = uuid4().hex
                payload = dict(command_version=2,operation_id='ai_team_task_' + intent_id,title='AI review · ' + proposal['role'],
                    body='Source:\n' + proposal['source_text'] + '\n\nProposal:\n' + proposal['proposed_text'] + '\n\n' + proposal['rationale'],
                    category='proofreading',document_id=proposal['document_id'],entry_id=proposal['entry_id'])
                if len(payload['body']) > 16000:
                    raise EditError('too_large', 'Proposal exceeds the task-description limit')
                intent = dict(id=intent_id,proposal_id=proposal_id,project_id=pid,actor_id=actor.user_id,
                    operation_id=op,payload=payload,result=None,created_at=self.clock())
                work.ai_team.insert('ai_team_task_intents',intent)
            run = work.ai_team.run(pid,proposal['run_id'])
            work.commit()
        # Canonical Tasks owns receipts, notifications, context and its transaction.
        saved = self.tasks.mutate(actor,pid,'create',intent['payload'])
        result = dict(success=True,task_id=saved['task_id'],proposal_id=proposal_id,operation_id=op)
        with self.work(write=True) as work:
            policy(work,actor,pid)
            current = work.ai_team.intent(proposal_id)
            if current is None or current['id'] != intent['id']:
                raise EditError('conflict', 'AI task intent changed')
            if current['result'] is None:
                plan = run['snapshot']['provider_plan'].get('roles',{}).get(proposal['role'],{})
                work.ai_team.insert('ai_team_task_origins',dict(task_id=saved['task_id'],run_id=run['id'],proposal_id=proposal_id,
                    role=proposal['role'],provider=plan.get('provider',''),model=plan.get('model','')))
                work.ai_team.update('ai_team_task_intents',intent['id'],dict(result=result))
                work.ai_team.record(actor.key,op,fingerprint,result)
                work.commit()
            else:
                result = current['result']
        return result

    def graphic_task(self,actor,pid,proposal_id,body):
        with self.work(write=True) as work:
            policy(work,actor,pid)
            require_module(work.connection, actor.user_id, pid, 'tasks')
            selected = work.ai_team.proposal(pid, proposal_id)
            if selected:
                self.require_run_modules(work, actor, work.ai_team.run(pid, selected['run_id']))
            op,fingerprint,receipt=self.replay(work.ai_team,actor,'graphic_task',pid,proposal_id,body)
            if receipt:return receipt
            proposal=work.ai_team.proposal(pid,proposal_id)
            if not proposal or proposal['kind']!='graphics':raise EditError('not_found','Graphic proposal not found')
            prior=work.connection.execute('SELECT task_id FROM ai_team_graphic_task_origins WHERE proposal_id=?',(proposal_id,)).fetchone()
            if prior:
                return dict(success=True,task_id=prior['task_id'],proposal_id=proposal_id,operation_id=op)
            evidence=proposal['evidence']
            content=proposal['rationale']+'\n\n'+json.dumps(proposal['actions'],ensure_ascii=False,indent=2)
            if len(content)>16000:raise EditError('too_large','Graphic proposal exceeds task description capacity')
            version=(evidence['localization'] or {}).get('current_version_id') or evidence['current_source_version_id']
            action=dict(name='create_graphic_task',arguments=dict(graphic_id=proposal['graphic_id'],version_id=version,
                task=dict(title='AI graphics review · '+evidence['metadata']['name'],body=content,category='proofreading')))
            action_op=uuid5(NAMESPACE_URL,f'ai-team-graphic-task:{actor.key}:{pid}:{proposal_id}:{op}').hex
            saved=self.graphics_actions.apply_in_work(work,actor,pid,action,action_op)
            task_id=saved['link']['task_id']
            run=work.ai_team.run(pid,proposal['run_id'])
            plan=run['snapshot']['provider_plan'].get('roles',{}).get(proposal['role'],{})
            work.ai_team.insert('ai_team_graphic_task_origins',dict(task_id=task_id,run_id=run['id'],proposal_id=proposal_id,
                role=proposal['role'],provider=plan.get('provider',''),model=plan.get('model','')))
            result=dict(success=True,task_id=task_id,proposal_id=proposal_id,operation_id=op)
            work.ai_team.record(actor.key,op,fingerprint,result)
            work.commit()
        return result

    def recover(self, *, interrupted=False, project_id=None):
        """Only expired claims become uncertain; no automatic second paid call."""
        if project_id is not None:
            identity(project_id)
        now,count = self.clock(),0
        if self.graphics_workflow is not None:
            count += self.graphics_workflow.recover(interrupted=interrupted,project_id=project_id)
        events = []
        with self.work(write=True) as work:
            query="SELECT id FROM ai_team_runs WHERE state='running' AND COALESCE(json_extract(source,'$.workflow'),'')!='graphics_localization' AND (?=1 OR lease_until<=?)"
            parameters=(bool(interrupted),now)
            if project_id is not None:
                query += ' AND project_id=?'
                parameters += (project_id,)
            rows = work.ai_team.conn.execute(query,parameters).fetchall()
            for row in rows:
                run = work.ai_team.by_id(row['id'])
                attempts = work.ai_team.attempts(run['id'])
                last_attempt = attempts[-1] if attempts else None
                received = bool(last_attempt and last_attempt['state'] == 'received' and last_attempt['response'] is not None)
                if not received:
                    work.ai_team.conn.execute("UPDATE ai_team_attempts SET state='uncertain',error_code='uncertain',finished_at=? WHERE run_id=? AND state='dispatching'",(now,run['id']))
                state = 'queued' if received else 'uncertain'
                if run['control_request']:
                    state = 'cancelled' if run['control_request'] == 'cancel' else 'paused'
                work.ai_team.update('ai_team_runs',run['id'],dict(state=state,error_code=None if received else 'uncertain',lease_owner=None,lease_until=None,
                    control_request=None,revision=run['revision']+1,updated_at=now))
                if state=='cancelled':self.release_graphic_inputs(work,run)
                count += 1
                events.append((run['project_id'],run['id']))
            work.commit()
        for pid,run_id in events:
            self.notify(pid,run_id)
        return count

    def claim(self, owner):
        unicode_text(owner,128,required=True)
        self.recover()
        if self.graphics_workflow is not None:
            claimed=self.graphics_workflow.claim(owner)
            if claimed is not None:
                return claimed
        now = self.clock()
        claimed,events = None,[]
        # A pause after the final response defers publication, not a paid call.
        # Resume can decode retained images and commit the saved final decision
        # locally, with the same operation identities as uninterrupted execution.
        completed_inputs = {}
        with self.work() as work:
            local = [row for row in work.ai_team.queued() if not self.is_graphic_workflow(row)
                     and row['next_role'] >= len(row['snapshot']['role_order'])]
            completed = [(row, work.ai_team.attempts(row['id'])) for row in local]
        for row, attempts in completed:
            with self.work() as work:
                try:
                    self.require_run_modules(work, author(row['actor_id']), row)
                except EditError:
                    continue
            final = next((item for item in reversed(attempts) if item['state'] == 'completed'
                          and row['snapshot']['role_order'] and item['role'] == row['snapshot']['role_order'][-1]), None)
            if final is not None:
                completed_inputs[row['id']] = (final, self.prepare_graphic_execution(row, final['results']))
        with self.work(write=True) as work:
            for run in work.ai_team.queued():
                if self.is_graphic_workflow(run):
                    continue
                try:
                    self.fresh(work,run)
                except EditError as error:
                    work.ai_team.update('ai_team_runs',run['id'],dict(state='failed',error_code=error.code,
                        revision=run['revision']+1,updated_at=now))
                    self.release_graphic_inputs(work,run)
                    events.append((run['project_id'],run['id']))
                    continue
                order = run['snapshot']['role_order']
                if run['next_role'] >= len(order):
                    final, prepared = completed_inputs.get(run['id'], (None, {}))
                    if final is None:
                        state, code = 'failed', 'response_invalid'
                    else:
                        self.finalize_in_work(work, run, final['results'], final['role'], prepared=prepared)
                        state, code = 'completed', None
                    work.ai_team.update('ai_team_runs',run['id'],dict(state=state,error_code=code,
                        revision=run['revision']+1,updated_at=now))
                    self.release_graphic_inputs(work, run)
                    events.append((run['project_id'],run['id']))
                    continue
                role = order[run['next_role']]
                attempts = work.ai_team.attempts(run['id'])
                prior = [item for item in attempts if item['role'] == role]
                received = next((item for item in reversed(prior) if item['state'] == 'received' and item['response'] is not None),None)
                if received is None and run['calls_used'] >= run['settings']['max_calls']:
                    work.ai_team.update('ai_team_runs',run['id'],dict(state='failed',error_code='budget',revision=run['revision']+1,updated_at=now))
                    self.release_graphic_inputs(work, run)
                    events.append((run['project_id'],run['id']))
                    continue
                if (received is None and run['settings']['token_budget']
                        and run['tokens_used'] >= run['settings']['token_budget']):
                    work.ai_team.update('ai_team_runs', run['id'], dict(state='failed', error_code='budget',
                        revision=run['revision']+1, updated_at=now))
                    self.release_graphic_inputs(work, run)
                    events.append((run['project_id'], run['id']))
                    continue
                if received is None and len(prior) >= run['settings']['max_rounds']:
                    work.ai_team.update('ai_team_runs',run['id'],dict(state='failed',error_code='budget',revision=run['revision']+1,updated_at=now))
                    events.append((run['project_id'],run['id']))
                    continue
                reservation=0
                if received is None and run['kind']=='graphics':
                    try:
                        reservation=self.graphic_reservation(work,run,role)
                    except (EditError,PluginError):
                        work.ai_team.update('ai_team_runs',run['id'],dict(state='failed',error_code='input',revision=run['revision']+1,updated_at=now))
                        self.release_graphic_inputs(work,run)
                        events.append((run['project_id'],run['id']));continue
                    if run['settings']['token_budget'] and run['tokens_reserved']+reservation>run['settings']['token_budget']:
                        state='failed'
                        work.ai_team.update('ai_team_runs',run['id'],dict(state=state,error_code='budget',revision=run['revision']+1,updated_at=now))
                        if state=='failed':self.release_graphic_inputs(work,run)
                        events.append((run['project_id'],run['id']))
                        continue
                attempt = received or dict(id=uuid4().hex,run_id=run['id'],role=role,round=len(prior)+1,number=run['calls_used']+1,
                    state='dispatching',request=None,response=None,results=None,usage_tokens=None,token_reservation=reservation,error_code=None,started_at=now,finished_at=None)
                if received is None:
                    work.ai_team.insert('ai_team_attempts',attempt)
                update = dict(state='running',calls_used=run['calls_used']+(0 if received else 1),revision=run['revision']+1,
                    tokens_reserved=run['tokens_reserved']+reservation,lease_owner=owner,lease_until=now+LEASE_SECONDS,updated_at=now)
                work.ai_team.update('ai_team_runs',run['id'],update)
                run.update(update)
                entries = deepcopy(run['snapshot']['graphics' if run['kind']=='graphics' else 'entries'])
                if run['kind']=='graphics':
                    proposals={row['graphic_id']:row for row in work.ai_team.proposals(run['id'])}
                    uploads={row['graphic_id']:row for row in run['snapshot']['prepared_uploads']}
                    for graphic in entries:
                        graphic['candidate_actions']=self.graphic_candidates(graphic,proposals.get(graphic['graphic_id']),uploads.get(graphic['graphic_id']))
                        if graphic['graphic_id'] in uploads:graphic['prepared_upload']=deepcopy(uploads[graphic['graphic_id']])
                else:
                    proposals = {row['entry_id']:row for row in work.ai_team.proposals(run['id'])}
                    for entry in entries:
                        entry['candidate_text'] = proposals.get(entry['id'],{}).get('proposed_text',entry['target_text'])
                claimed = dict(run=run | {'provider_plan':deepcopy(run['snapshot']['provider_plan'])},attempt=attempt,
                    entries=entries,context=deepcopy(run['snapshot']['context']),
                    roleplan=deepcopy(run['snapshot']['provider_plan']['roles'][role]),recovered=received is not None)
                if role == 'coordinator':
                    claimed['run']['review_evidence'] = self.coordinator_evidence(run, attempts)
                events.append((run['project_id'],run['id']))
                break
            work.commit()
        for pid,run_id in events:
            self.notify(pid,run_id)
        if completed_inputs:
            self.edits.publish()
        return claimed

    @staticmethod
    def coordinator_evidence(run, attempts):
        from scriptneko.domain.ai_team_protocol import prior_role_evidence
        return prior_role_evidence(attempts, run['snapshot']['role_order'], run['kind'])

    @staticmethod
    def graphic_reservation(work,run,role):
        from scriptneko.domain.ai_team_graphics_protocol import graphic_request,GRAPHIC_OUTPUT_TOKENS
        from scriptneko.domain.graphic_actions import ACTION_SCHEMAS
        from scriptneko.domain.translation import project_prompt
        graphics=deepcopy(run['snapshot']['graphics'])
        uploads={row['graphic_id']:row for row in run['snapshot']['prepared_uploads']}
        prior={row['graphic_id']:row for row in work.ai_team.proposals(run['id'])}
        count=0
        for graphic in graphics:
            graphic['candidate_actions']=AiTeam.graphic_candidates(graphic,prior.get(graphic['graphic_id']),uploads.get(graphic['graphic_id']))
            if graphic['graphic_id'] in uploads:graphic['prepared_upload']=deepcopy(uploads[graphic['graphic_id']])
            current=(graphic['localization'] or {}).get('current_version_id')
            count+=1+(graphic['graphic_id'] in uploads or bool(current and current!=graphic['current_source_version_id']))
        plan=run['snapshot']['provider_plan'];capability=plan['roles'][role]['image_input']
        if count>capability['max_images']:raise EditError('input','Selected graphics exceed registered image capacity')
        schemas={key:value for key,value in ACTION_SCHEMAS.items() if key not in {'import_graphic','purge_graphic'}}
        system,user=graphic_request(role,run['snapshot']['context'],graphics,plan['role_prompts'][role],schemas,plan['image_editors'],
            project_prompt(run['snapshot']['context'],plan['default_project_prompt']),
            AiTeam.coordinator_evidence(run, work.ai_team.attempts(run['id'])) if role == 'coordinator' else None)
        # UTF-8 bytes conservatively bound text tokens. The metadata overhead
        # bounds each image index/hash/dimensions appended by the provider.
        return len(system.encode())+len(user.encode())+count*(capability['input_token_bound']+512)+GRAPHIC_OUTPUT_TOKENS

    def fresh(self, work, run):
        self.require_run_modules(work, author(run['actor_id']), run)
        if self.is_graphic_workflow(run):
            return self.graphics_workflow.fresh(work,run)
        project = policy(work,author(run['actor_id']),run['project_id'],admin=True)
        if digest(project_settings(project)) != run['snapshot']['settings_revision']:
            raise EditError('context_changed','AI team configuration changed')
        if work.projects.context_version(project.id) != run['snapshot']['context'].get('context_version',0):
            raise EditError('context_changed','Project translation context changed')
        if run['kind']=='graphics':
            self.check_uploads(work,author(run['actor_id']),run['project_id'],run['snapshot']['prepared_uploads'])
            for graphic in run['snapshot']['graphics']:
                self.graphics_actions.check_snapshot_in_work(work,author(run['actor_id']),run['project_id'],graphic)
            return
        for entry in run['snapshot']['entries']:
            current = work.edits.entry(entry['id'])
            if (not current or (current['project_id'],current['document_id']) != (run['project_id'],run['document_id'])
                or current['revision'] != entry['revision'] or (current['source_text'] or '') != entry['source_text']):
                raise EditError('conflict','Dialogue changed since the run snapshot')
            if current['is_locked']:
                raise EditError('locked','Dialogue is now locked')

    def owned(self,work,run_id,attempt_id,owner):
        identity(run_id)
        identity(attempt_id)
        run = work.ai_team.by_id(run_id)
        attempt = work.ai_team.attempt(run_id,attempt_id)
        if (not run or not attempt or run['state'] != 'running' or run['lease_owner'] != owner
            or run['lease_until'] is None or run['lease_until'] <= self.clock()):
            raise EditError('conflict','AI team lease is no longer owned')
        return run,attempt

    def should_cancel(self, run_id, owner):
        workflow=self.workflow_for(run_id)
        if workflow is not None:
            return workflow.should_cancel(run_id,owner)
        with self.work() as work:
            run = work.ai_team.by_id(run_id)
            if not run or run['state'] != 'running' or run['lease_owner'] != owner or run['lease_until'] <= self.clock() or bool(run['control_request']):
                return True
            try:
                self.fresh(work,run)
            except EditError:
                return True
            return False

    def capture_request(self, run_id, attempt_id, owner, system, user):
        value = dict(system=unicode_text(system,MAX_RESPONSE_BYTES),user=unicode_text(user,MAX_RESPONSE_BYTES))
        bounded_json(value,MAX_INPUT_BYTES)
        with self.work(write=True) as work:
            run,attempt = self.owned(work,run_id,attempt_id,owner)
            self.fresh(work,run)
            if run['control_request']:
                raise EditError('cancelled','AI team dispatch was cancelled')
            if attempt['request'] is not None or attempt['state'] != 'dispatching':
                raise EditError('conflict','Provider request already recorded')
            if run['kind']=='graphics':
                from scriptneko.domain.ai_team_graphics_protocol import GRAPHIC_OUTPUT_TOKENS
                prepared={row['graphic_id'] for row in run['snapshot']['prepared_uploads']}
                count=sum(1+(graphic['graphic_id'] in prepared or bool((graphic['localization'] or {}).get('current_version_id') and graphic['localization']['current_version_id']!=graphic['current_source_version_id'])) for graphic in run['snapshot']['graphics'])
                bound=run['snapshot']['provider_plan']['roles'][attempt['role']]['image_input']['input_token_bound']
                required=len(system.encode())+len(user.encode())+count*bound+GRAPHIC_OUTPUT_TOKENS
                if required>attempt['token_reservation']:
                    raise EditError('budget','Image request exceeds its reserved token bound')
            automation=run['source'].get('automation')
            roleplan=run['snapshot']['provider_plan']['roles'][attempt['role']]
            maximum=automation['max_output_tokens'] if automation else roleplan.get('max_output_tokens')
            if maximum and run['kind']=='dialogues':
                amount=len(system.encode('utf8'))+len(user.encode('utf8'))+4096+maximum
                if automation and len(system.encode('utf8'))+len(user.encode('utf8'))>automation['max_input_bytes']:
                    raise EditError('budget','Madman request exceeds its exact input byte cap')
                if run['settings']['token_budget'] and run['tokens_reserved']+amount>run['settings']['token_budget']:
                    raise EditError('budget','AI team request exceeds its token admission budget')
                work.ai_team.update('ai_team_runs',run_id,dict(tokens_reserved=run['tokens_reserved']+amount))
                work.ai_team.update('ai_team_attempts',attempt_id,dict(token_reservation=amount))
                if automation:
                    self.automation.reserve_in_work(work,automation['run_id'],automation['step_id'],attempt_id,amount)
            work.ai_team.update('ai_team_attempts',attempt_id,dict(request=value))
            work.commit()
        self.notify(run['project_id'],run_id)

    def capture_response(self, run_id, attempt_id, owner, text, tokens):
        workflow=self.workflow_for(run_id)
        if workflow is not None:
            return workflow.capture_response(run_id,attempt_id,owner,text,tokens)
        unicode_text(text,MAX_RESPONSE_BYTES)
        if len(text.encode('utf-8')) > MAX_RESPONSE_BYTES:
            raise EditError('too_large','Provider response exceeds limit')
        integer(tokens,0,1000000000)
        with self.work(write=True) as work:
            run,attempt = self.owned(work,run_id,attempt_id,owner)
            if attempt['state'] != 'dispatching':
                raise EditError('conflict','Provider response already recorded')
            if run['source'].get('automation') and self.automation is not None:
                self.automation.settle_in_work(work,attempt_id,tokens)
            work.ai_team.update('ai_team_attempts',attempt_id,dict(state='received',response=text,usage_tokens=tokens or None))
            work.ai_team.update('ai_team_runs',run_id,dict(tokens_used=run['tokens_used']+tokens,
                usage_known=bool(run['usage_known'] and tokens > 0),updated_at=self.clock()))
            work.commit()
        self.notify(run['project_id'],run_id)

    def complete_attempt(self, run_id, attempt_id, owner, results):
        workflow=self.workflow_for(run_id)
        if workflow is not None:
            return workflow.complete_attempt(run_id,attempt_id,owner,results)
        with self.work() as work:
            run,_=self.owned(work,run_id,attempt_id,owner)
            self.fresh(work, run)
        graphics=run['kind']=='graphics'
        if graphics:
            from scriptneko.domain.ai_team_graphics_protocol import validate_graphic_results
            uploads={row['graphic_id']:row for row in run['snapshot']['prepared_uploads']}
            validation=[graphic|({'prepared_upload':uploads[graphic['graphic_id']]} if graphic['graphic_id'] in uploads else {}) for graphic in run['snapshot']['graphics']]
            results=validate_graphic_results(results,validation,self.graphics_actions.validate)
        if type(results) is not list or not 1 <= len(results) <= MAX_ENTRIES:
            raise EditError('invalid','Provider must return bounded proposals')
        seen = set()
        for item in results:
            if graphics:
                seen.add(item['graphic_id'])
                continue
            fields(item,{'entry_id','target_text','rationale'}, {'issues','verdict'})
            integer(item['entry_id'],1)
            if item['entry_id'] in seen:
                raise EditError('invalid','Duplicate provider dialogue identity')
            seen.add(item['entry_id'])
            unicode_text(item['target_text'],MAX_TEXT)
            unicode_text(item['rationale'],8000)
            if 'issues' in item and (type(item['issues']) is not list or len(item['issues']) > 20
                or any(type(issue) is not str or not issue.strip() or len(issue) > 500 for issue in item['issues'])):
                raise EditError('invalid','Invalid provider diagnostics')
            if item.get('verdict','revise') not in {'accept','revise','escalate'}:
                raise EditError('invalid','Invalid provider verdict')
        bounded_json(results,MAX_RESPONSE_BYTES)
        prepared = (self.prepare_graphic_execution(run, results)
                    if run['next_role'] + 1 == len(run['snapshot']['role_order']) else {})
        with self.work(write=True) as work:
            run,attempt = self.owned(work,run_id,attempt_id,owner)
            if attempt['state'] != 'received':
                raise EditError('conflict','Persist the provider response before parsing')
            # Account revocation and canonical entry clocks are rechecked after the paid call.
            self.fresh(work,run)
            entries = ({graphic['graphic_id']:graphic for graphic in run['snapshot']['graphics']} if graphics
                else {entry['id']:entry for entry in run['snapshot']['entries']})
            if seen != set(entries):
                raise EditError('invalid','Provider must return exactly the selected dialogue identities')
            if not graphics:
                prior = {item['entry_id']: item['proposed_text'] for item in work.ai_team.proposals(run_id)}
                if any(item.get('verdict') == 'accept' and item['target_text'] !=
                       prior.get(item['entry_id'], entries[item['entry_id']]['target_text']) for item in results):
                    raise EditError('invalid', 'An accepted AI candidate cannot change its frozen text')
            now = self.clock()
            work.ai_team.update('ai_team_attempts',attempt_id,dict(state='completed',results=results,finished_at=now))
            if run['control_request'] != 'cancel':
                for item in results:
                    if graphics:
                        self.store_graphic_proposal(work,run,entries[item['graphic_id']],item,attempt['role'],now)
                    else:
                        self.store_proposal(work,run,entries[item['entry_id']],item,attempt['role'],now)
            next_role = run['next_role']+1
            state = 'queued' if next_role < len(run['snapshot']['role_order']) else 'completed'
            if run['control_request']:
                state = 'cancelled' if run['control_request'] == 'cancel' else 'paused'
            if state == 'queued' and run['settings']['token_budget'] and run['tokens_used'] >= run['settings']['token_budget']:
                state = 'failed'
            if state == 'completed':
                self.finalize_in_work(work, run, results, attempt['role'], prepared=prepared)
            work.ai_team.update('ai_team_runs',run_id,dict(state=state,next_role=next_role,revision=run['revision']+1,
                error_code='budget' if state=='failed' else None,
                lease_owner=None,lease_until=None,control_request=None,updated_at=now))
            if state in {'cancelled','failed','completed'}:self.release_graphic_inputs(work,run)
            work.commit()
        self.edits.publish()
        self.notify(run['project_id'],run_id)

    def fail_attempt(self, run_id, attempt_id, owner, code, uncertain=False):
        workflow=self.workflow_for(run_id)
        if workflow is not None:
            return workflow.fail_attempt(run_id,attempt_id,owner,code,uncertain)
        code = code if code in FAILURES else 'provider'
        with self.work(write=True) as work:
            run,attempt = self.owned(work,run_id,attempt_id,owner)
            now = self.clock()
            state = 'uncertain' if uncertain else 'failed'
            if run['control_request']:
                state = 'cancelled' if run['control_request'] == 'cancel' else 'paused'
            work.ai_team.update('ai_team_attempts',attempt_id,dict(state='uncertain' if uncertain else 'failed',error_code=code,finished_at=now))
            work.ai_team.update('ai_team_runs',run_id,dict(state=state,error_code=code,revision=run['revision']+1,
                lease_owner=None,lease_until=None,control_request=None,updated_at=now))
            if state in {'cancelled','failed'}:self.release_graphic_inputs(work,run)
            work.commit()
        self.notify(run['project_id'],run_id)
