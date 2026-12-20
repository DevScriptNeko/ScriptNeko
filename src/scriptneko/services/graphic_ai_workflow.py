"""Durable asset detection, localization and QA on the existing AI-team runner.

Frozen run inputs live in ``ai_team_runs``. Typed per-asset checkpoints reference
the ordinary image-edit queue. Only canonical graphics commands publish content;
provider inference and image preparation always happen outside metadata writers.
"""
from copy import deepcopy
import math
import json
import time
from uuid import NAMESPACE_URL, uuid4, uuid5

from scriptneko.domain.ai_team import bounded_json, digest, identity, integer, operation, revision, unicode_text
from scriptneko.domain.ai_assistant_limits import account_limits, limits
from scriptneko.domain.project_graphics import locale, page_query
from scriptneko.domain.translation import project_prompt,context_references
from scriptneko.languages import LanguagePair,render_prompt_languages
from scriptneko.services.ai_team import author, curated_context, fields, policy
from scriptneko.services.edits import EditError
from scriptneko.sdk import PluginError


WORKFLOW = 'graphics_localization'
ROLES = {'detect':'graphic_detector','quality':'graphic_quality'}
TERMINAL_ITEMS = {'completed','skipped'}
SAFE_ERRORS = {'invalid','input','forbidden','role_forbidden','conflict','cancelled','source_changed',
    'provider_changed','context_changed','response_invalid','response_too_large','budget','uncertain',
    'network','timeout','rate_limit','unavailable','not_found','disabled','too_large','state','capacity'}
LEASE = 600


def defaults():
    return dict(enabled=False,mode='detect_only',
        detector=dict(provider='',model='',instruction='Detect visible text and identify its language precisely.'),
        editor=dict(provider='',model='',instruction='Translate the visible source-language text into the project target language. Preserve artwork, composition, typography and transparency.'),
        quality=dict(provider='',model='',instruction='Check the localized image against the original. Verify meaning, target language, readability, clipping, remaining source text and preserved artwork.'),
        tag_name='Text to localize',min_confidence=0.85,max_assets=100,max_calls=300,
        token_budget=2000000,max_image_jobs=100,preserve_dimensions=True)


def settings(value):
    fields(value,set(defaults()))
    if type(value['enabled']) is not bool or type(value['mode']) is not str or value['mode'] not in {'detect_only','localize'}:
        raise EditError('invalid','Choose detection or image localization explicitly')
    if value['preserve_dimensions'] is not True:
        raise EditError('invalid','Automatic localization preserves original dimensions')
    result=deepcopy(value)
    for name in ('detector','editor','quality'):
        fields(value[name],{'provider','model','instruction'})
        for key,size in (('provider',64),('model',200),('instruction',8000)):
            unicode_text(value[name][key],size,required=key=='instruction')
        if value['enabled'] and (name=='detector' or value['mode']=='localize'):
            if not value[name]['provider'] or not value[name]['model']:
                raise EditError('invalid','Select explicit providers and models for enabled graphics stages')
    unicode_text(value['tag_name'],80,required=True)
    if type(value['min_confidence']) not in (int,float) or not math.isfinite(value['min_confidence']) or not 0.5<=value['min_confidence']<=1:
        raise EditError('invalid','Detection confidence must be between 0.5 and 1')
    integer(value['max_assets'],1,100);integer(value['max_calls'],1,300)
    integer(value['token_budget'],1,100000000);integer(value['max_image_jobs'],0,100)
    if value['mode']=='localize' and value['max_image_jobs']==0:
        raise EditError('invalid','Image localization needs a nonzero image-job budget')
    return result


def project_settings(project):
    return settings(project.metadata['_graphics_ai']) if '_graphics_ai' in project.metadata else defaults()


def marked(run):
    return bool(run and run['kind']=='graphics' and run['source'].get('workflow')==WORKFLOW)


def op(run, item, phase):
    return uuid5(NAMESPACE_URL,f'graphics-workflow:{run["project_id"]}:{run["id"]}:{item["graphic_id"]}:{phase}').hex


def eligible(result, saved,source_locale):
    """A confident positive finding, never an invented negative from a thumbnail."""
    minimum=saved['min_confidence'];selected=source_locale.split('-')[0]
    return (result.get('has_text') is True and result.get('confidence',0)>=minimum
        and any(row['code'].split('-')[0]==selected and row['confidence']>=minimum for row in result.get('languages',[]))
        and any(row['language'].split('-')[0]==selected and row['confidence']>=minimum and row['text'].strip() for row in result.get('fragments',[])))


def quality_passed(result,saved):
    quality=result.get('quality') or {}
    return (result.get('qa_passed') is True and result.get('confidence',0)>=max(0.9,saved['min_confidence'])
        and result.get('scope_coverage')==1 and result.get('truncated') is False
        and all(quality.get(key) is True for key in ('meaning_preserved','readability','target_language','layout_preserved','artwork_preserved'))
        and quality.get('source_remaining') is False and not result.get('uncertainties'))


class GraphicAiWorkflow:
    def __init__(self,team,image_edits,provider,*,clock=time.time):
        self.team,self.work,self.graphics,self.image_edits,self.provider,self.clock=(
            team,team.work,team.graphics_actions.graphics,image_edits,provider,clock)

    def configuration_revision(self,work,project,saved=None,*,default_prompt=None):
        return digest(dict(settings=project_settings(project) if saved is None else saved,
            source_locale=locale(project.metadata.get('source_locale','en')),
            target_locale=self.graphics._default_locale(work,project.id),
            context=project.metadata.get('_configuration'),glossaries=project.metadata.get('_glossaries'),
            default_project_prompt=self.team.configuration_service.global_prompt() if default_prompt is None else default_prompt))

    def configuration(self,uid,pid):
        actor=author(uid)
        with self.work() as work:
            project=policy(work,actor,pid)
            capabilities=self.graphics.authorize_in_work(work,actor,pid)
            saved=project_settings(project)
            source=locale(project.metadata.get('source_locale','en'))
            target=self.graphics._default_locale(work,pid)
            config_revision=self.configuration_revision(work,project,saved)
        return dict(success=True,project_id=pid,revision=config_revision,settings=saved,
            source_locale=source,target_locale=target,can_configure=bool(capabilities['can_purge']),
            can_start=bool(capabilities['can_purge']))

    def configure(self,uid,pid,body):
        actor=author(uid);fields(body,{'revision','operation_id','settings'})
        revision(body['revision']);desired=settings(body['settings'])
        with self.work() as work:
            project=policy(work,actor,pid,admin=True)
            self.graphics.authorize_in_work(work,actor,pid,'edit')
            _,_,receipt=self.team.replay(work.ai_team,actor,'graphics_configure',pid,None,body)
            if receipt:return receipt
            prior=deepcopy(project.metadata)
        if desired['enabled']:
            self.provider.prepare(desired,curated_context(self.team.configuration_service.read(uid,pid,admin=True,respect_modules=True)))
        with self.work(write=True) as work:
            project=policy(work,actor,pid,admin=True)
            self.graphics.authorize_in_work(work,actor,pid,'edit')
            command,fingerprint,receipt=self.team.replay(work.ai_team,actor,'graphics_configure',pid,None,body)
            if receipt:return receipt
            if project.metadata!=prior or body['revision']!=self.configuration_revision(work,project):
                raise EditError('conflict','Graphics AI settings changed')
            project=work.projects.patch(pid,{'_graphics_ai':desired})
            result=dict(success=True,operation_id=command,project_id=pid,revision=self.configuration_revision(work,project,desired),settings=desired,
                source_locale=locale(project.metadata.get('source_locale','en')),
                target_locale=self.graphics._default_locale(work,pid),can_configure=True,can_start=True)
            work.ai_team.record(actor.key,command,fingerprint,result);work.commit()
        return result

    def selected(self,work,actor,pid,scope,saved):
        if type(scope) is not dict or scope.get('kind') not in {'selected','filtered','all'}:
            raise EditError('invalid','Choose selected, filtered or all graphics')
        if scope['kind']=='selected':
            fields(scope,{'kind','graphic_ids'});ids=scope['graphic_ids']
            if type(ids) is not list or not 1<=len(ids)<=saved['max_assets'] or any(type(gid) is not str for gid in ids) or len(set(ids))!=len(ids):
                raise EditError('invalid','Select unique graphics within the configured asset limit')
            for gid in ids:identity(gid)
        else:
            fields(scope,{'kind','filters'} if scope['kind']=='filtered' else {'kind'})
            filters=scope.get('filters',{})
            if type(filters) is not dict or set(filters)-{'q','status','tag_id','assigned_to','category','sort','archived'}:
                raise EditError('invalid','Use canonical graphics filters without pagination or locale overrides')
            query=page_query(filters|dict(limit=saved['max_assets'],offset=0),listing=True)
            query['locale']=self.graphics._default_locale(work,pid)
            ids,total=work.graphics.page(pid,actor,query)
            if total>saved['max_assets']:
                raise EditError('too_large','This scope exceeds the configured asset limit; narrow the selection')
            if not ids:raise EditError('invalid','No active graphics match this scope')
        result=[]
        target=self.graphics._default_locale(work,pid)
        for gid in ids:
            row=self.graphics._asset(work,pid,gid,active=True)
            if not row['current_source_version_id']:
                raise EditError('state','Each selected graphic needs an original version')
            source=work.graphics.version(pid,gid,row['current_source_version_id'])
            localized=work.graphics.localization(pid,gid,target)
            result.append(dict(graphic_id=gid,graphic_revision=row['revision'],tag_revision=row['tag_revision'],
                current_source_version_id=source['id'],source_sha256=source['sha256'],locale=target,
                metadata={key:row[key] for key in ('name','game_path','description','category','source_text','archived','purged')},
                source={key:source[key] for key in ('width','height','locale')},
                localization={key:localized[key] for key in ('revision','target_text','notes','status','current_version_id','approved_version_id')} if localized else None))
        bounded_json(result);return result

    def start(self,uid,pid,body,*,automation=None):
        actor=author(uid);fields(body,{'config_revision','operation_id','scope','confirm_cost'})
        operation(body['operation_id']);revision(body['config_revision'])
        if body['confirm_cost'] is not True:
            raise EditError('confirmation','Approve the selected providers and entire run budgets explicitly')
        with self.work() as work:
            project=policy(work,actor,pid,admin=True)
            self.graphics.authorize_in_work(work,actor,pid,'edit')
            _,_,receipt=self.team.replay(work.ai_team,actor,'graphics_start',pid,None,body)
            if receipt:return receipt
            saved=project_settings(project)
            if not saved['enabled']:raise EditError('disabled','Enable the graphics AI workflow first')
            approved_default_prompt=self.team.configuration_service.global_prompt()
            if body['config_revision']!=self.configuration_revision(work,project,saved,default_prompt=approved_default_prompt):
                raise EditError('conflict','Graphics AI settings or approved project language/context changed')
            metadata=deepcopy(project.metadata);graphics=self.selected(work,actor,pid,body['scope'],saved)
        full_context=self.team.configuration_service.read(uid,pid,admin=True,respect_modules=True)
        if full_context['default_project_prompt']!=approved_default_prompt:
            raise EditError('conflict','Default project instructions changed during workflow preparation')
        context=curated_context(full_context)
        context['prompt']=render_prompt_languages(project_prompt(full_context,full_context['default_project_prompt']),
            LanguagePair.from_metadata(context))
        context['prompt_mode']='custom'
        plan=self.provider.prepare(saved,context)
        if saved['mode']=='localize':
            capability=plan['editor']['image_edit']
            if any(max(row['source']['width'],row['source']['height'])>capability['max_edge']
                or row['source']['width']*row['source']['height']>capability['max_pixels'] for row in graphics):
                raise EditError('input','Selected originals exceed the image editor dimensions; choose a capable editor or use detection only')
            for row in graphics:
                self.preflight_edit_context(row,saved,context)
        snapshot=dict(context=context,provider_plan=plan,settings_revision=digest(saved),graphics=graphics,
            role_order=['graphic_detector']+(['graphic_quality'] if saved['mode']=='localize' else []),prepared_uploads=[])
        bounded_json(snapshot);now=self.clock()
        with self.work(write=True) as work:
            project=policy(work,actor,pid,admin=True)
            self.graphics.authorize_in_work(work,actor,pid,'edit')
            self.team.require_context_modules(work, actor, pid, context)
            command,fingerprint,receipt=self.team.replay(work.ai_team,actor,'graphics_start',pid,None,body)
            if receipt:return receipt
            if (project.metadata!=metadata or self.selected(work,actor,pid,body['scope'],saved)!=graphics
                or body['config_revision']!=self.configuration_revision(work,project,saved)):
                raise EditError('conflict','Selected graphics or context changed while preparing the workflow')
            self.team.capacity(work,pid,internal=True,configuration=saved)
            if work.ai_team.active_graphics([row['graphic_id'] for row in graphics]):
                raise EditError('conflict','Selected graphics already belong to an active AI-team run')
            run=self.team.new_run(pid,None,actor,snapshot,saved,dict(channel='internal',workflow=WORKFLOW,scope=deepcopy(body['scope']),cost_approved=True), 'queued',now,kind='graphics')
            if automation is not None:
                fields(automation,{'run_id','step_id','max_input_bytes','max_output_tokens'})
                if self.team.automation is None:raise EditError('forbidden','Madman parent is unavailable')
                self.team.automation.binding_in_work(work,automation,actor,pid)
                run['source']['automation']=deepcopy(automation)
            work.ai_team.insert('ai_team_runs',run);work.ai_team.select_graphics(run['id'],[row['graphic_id'] for row in graphics])
            for position,row in enumerate(graphics):
                localized=row['localization'] or {}
                protected=bool(localized.get('current_version_id') or localized.get('approved_version_id') or localized.get('target_text') or localized.get('notes') or localized.get('status','not_started') not in ('not_started','todo'))
                work.graphic_workflow.insert(dict(run_id=run['id'],project_id=pid,graphic_id=row['graphic_id'],position=position,
                    source_version_id=row['current_source_version_id'],source_sha256=row['source_sha256'],
                    graphic_revision=row['graphic_revision'],tag_revision=row['tag_revision'],localization_revision=localized.get('revision',0),
                    stage='done' if protected else 'detect',state='skipped' if protected else 'pending',attempt_id=None,
                    analysis_cache_key=None,quality_cache_key=None,image_job_id=None,result={'reason':'existing_localization'} if protected else {},
                    error_code=None,revision=0,created_at=now,updated_at=now))
            result=dict(success=True,operation_id=command,run=self.team.public_run(run));work.ai_team.record(actor.key,command,fingerprint,result);work.commit()
        self.team.notify(pid,run['id']);return result

    def fresh(self,work,run):
        self.team.require_run_modules(work, author(run['actor_id']), run)
        actor=author(run['actor_id']);project=policy(work,actor,run['project_id'],admin=True)
        self.graphics.authorize_in_work(work,actor,project.id,'edit')
        if digest(project_settings(project))!=run['snapshot']['settings_revision']:
            raise EditError('context_changed','Graphics AI configuration changed')
        if work.projects.context_version(project.id)!=run['snapshot']['context'].get('context_version',0):
            raise EditError('context_changed','Project localization context changed')
        if (self.graphics._default_locale(work,project.id)!=run['snapshot']['context']['target_locale']
            or locale(project.metadata.get('source_locale','en'))!=run['snapshot']['context']['source_locale']):
            raise EditError('context_changed','Project language pair changed')
        self.provider.check(run['snapshot']['provider_plan'])

    def fresh_item(self,work,run,item):
        self.fresh(work,run);pid=run['project_id'];actor=author(run['actor_id'])
        asset=self.graphics._asset(work,pid,item['graphic_id'],active=True)
        source=work.graphics.version(pid,item['graphic_id'],item['source_version_id'])
        localized=work.graphics.localization(pid,item['graphic_id'],run['snapshot']['context']['target_locale'])
        if (asset['current_source_version_id']!=item['source_version_id'] or not source['blob_id'] or source['sha256']!=item['source_sha256']):
            raise EditError('source_changed','Graphic original changed or was removed')
        if (asset['revision']!=item['graphic_revision'] or asset['tag_revision']!=item['tag_revision']
            or (localized['revision'] if localized else 0)!=item['localization_revision']):
            raise EditError('conflict','Graphic metadata, tags or localization changed during AI work')
        if localized and (localized['current_version_id'] or localized['approved_version_id'] or localized['target_text'] or localized['notes']
            or localized['status'] not in ('not_started','todo')):
            raise EditError('conflict','Human localization work cannot be overwritten automatically')
        return actor,asset,localized

    def checkpoint(self,work,run,item,**values):
        return work.graphic_workflow.update(item,values|dict(updated_at=self.clock()))

    def read_items(self,work,run):
        return [self.public_item(run,item,compact=True) for item in work.graphic_workflow.items(run['id'])]

    @staticmethod
    def public_item(run,item,*,compact=False):
        result={key:deepcopy(item[key]) for key in ('graphic_id','position','source_version_id','stage','state','analysis_cache_key',
            'quality_cache_key','image_job_id','error_code','revision')}
        result['name']=next(row['metadata']['name'] for row in run['snapshot']['graphics'] if row['graphic_id']==item['graphic_id'])
        result['result']={key:deepcopy(value) for key,value in item['result'].items() if key!='analysis_history'}
        if compact and len(result['result'].get('detected_text',''))>320:
            result['result']['detected_text']=result['result']['detected_text'][:320]
            result['result']['detected_text_truncated']=True
        return result

    def read_item(self,uid,pid,run_id,graphic_id):
        """Full immutable OCR/QA evidence is read only when its asset is opened."""
        from scriptneko.domain.graphic_text_analysis import validate_normalized_analysis,validate_analysis_evidence
        actor=author(uid);identity(run_id);identity(graphic_id)
        with self.work() as work:
            policy(work,actor,pid);self.graphics.authorize_in_work(work,actor,pid)
            run=work.ai_team.run(pid,run_id)
            if not marked(run):raise EditError('not_found','Graphics automation run was not found')
            self.team.require_run_modules(work, actor, run)
            item=work.graphic_workflow.read(run_id,graphic_id)
            if item is None or item['project_id']!=pid:raise EditError('not_found','Graphic was not selected in this run')
            analyses=deepcopy(item['result'].get('analysis_history',{}))
            for stage,key in (('detect','analysis_cache_key'),('quality','quality_cache_key')):
                if item[key] is None:continue
                output=None;published=None
                if stage=='quality':
                    output=work.image_edits.by_id(item['image_job_id']) if item['image_job_id'] else None
                    vid=item['result'].get('localized_version_id') or (output['applied_version_id'] if output else None)
                    if vid:published=work.graphics.version(pid,graphic_id,vid,include_deleted=True)
                    expected=(published['sha256'] if published else output['output_metadata']['sha256'] if output and output['output_metadata'] else None)
                else:expected=item['source_sha256']
                cached=work.graphic_analysis_cache.get(pid,item[key],source_sha256=expected)
                if cached is None:raise EditError('unavailable','Stored graphics analysis is missing its immutable evidence')
                if stage=='detect':reference=dict(kind='project_version',id=item['source_version_id'])
                elif published:reference=dict(kind='project_version',id=published['id'])
                elif (output and output['state'] in {'ready','applied'} and output['output_image'] is not None
                    and output['output_metadata'] and output['output_metadata']['sha256']==cached['source_sha256']):
                    reference=dict(kind='image_job',id=output['id'])
                else:reference=dict(kind='external_missing',source_job_id=item['image_job_id'],sha256=cached['source_sha256'])
                analyses[stage]=dict(result=cached['result'],evidence=cached['evidence'],image_reference=reference)
            if type(analyses) is not dict or set(analyses)-{'detect','quality'}:
                raise EditError('invalid','Stored graphics analysis history is invalid')
            for stage,value in analyses.items():
                fields(value,{'result','evidence','image_reference'})
                normalized=validate_normalized_analysis(value['result']);evidence=validate_analysis_evidence(value['evidence'])
                if (normalized['mode']!=('detect' if stage=='detect' else 'qa') or normalized['width']!=evidence['width'] or normalized['height']!=evidence['height']
                    or normalized['truncated']!=evidence['truncated'] or normalized['scope_coverage']!=evidence['scope_coverage']):
                    raise EditError('invalid','Stored analysis does not match its image scope')
                reference=value['image_reference']
                if type(reference) is not dict or reference.get('kind') not in {'project_version','image_job','external_missing'}:
                    raise EditError('invalid','Stored analysis image reference is invalid')
                if reference['kind']=='project_version':
                    fields(reference,{'kind','id'});identity(reference['id'])
                    version=work.graphics.version(pid,graphic_id,reference['id'],include_deleted=True)
                    if (version['sha256']!=evidence['original_sha256']
                        or stage=='detect' and reference['id']!=item['source_version_id']):
                        raise EditError('invalid','Stored analysis references different image pixels')
                elif reference['kind']=='image_job':
                    fields(reference,{'kind','id'});identity(reference['id'])
                    job=work.image_edits.read(pid,reference['id'])
                    if job is None or job['graphic_id']!=graphic_id or job['source_version_id']!=item['source_version_id']:
                        raise EditError('invalid','Stored quality analysis references a different image job')
                else:
                    fields(reference,{'kind','source_job_id','sha256'});identity(reference['source_job_id'])
                    if reference['sha256']!=evidence['original_sha256']:
                        raise EditError('invalid','Missing image history has inconsistent pixel evidence')
            result=dict(success=True,run_id=run_id,item=self.public_item(run,item),analyses=analyses)
        bounded_json(result,2*1024*1024);return result

    def advance_run(self,work,run,**values):
        saved=values|dict(revision=run['revision']+1,updated_at=self.clock())
        work.ai_team.update('ai_team_runs',run['id'],saved);run.update(saved)

    def reserve_analysis(self,work,run,attempt_id,amount):
        maximum=limits(self.image_edits.budget_limits(),installation=True)
        member=work.projects.ai_chat_member(run['project_id'],run['actor_id'])
        work.assistant_limits.reserve(attempt_id,run['actor_id'],run['project_id'],amount,8192,self.clock(),maximum,
            account_limits(maximum),member['ai_chat_limits'] if member else None)

    def claim(self,owner):
        unicode_text(owner,128,required=True);self.recover()
        with self.work() as work:
            queued=[row for row in work.ai_team.queued() if marked(row)]
        for run in queued:
            try:
                with self.work() as work:
                    self.fresh(work,run);items=work.graphic_workflow.items(run['id'])
                if all(item['state'] in TERMINAL_ITEMS for item in items):
                    with self.work(write=True) as work:
                        current=work.ai_team.by_id(run['id'])
                        if current['state']=='queued' and current['revision']==run['revision']:
                            self.fresh(work,current);self.advance_run(work,current,state='completed');work.commit()
                    self.team.notify(run['project_id'],run['id']);continue
                item=next((value for value in items if value['state'] not in TERMINAL_ITEMS),None)
                if item is None:continue
                if item['stage'] in {'edit','publish'}:
                    self.local_step(run,item);continue
                if item['stage'] not in ROLES:continue
                prepared=self.provider.prepare_call(run,item,item['stage'])
                with self.work(write=True) as work:
                    current=work.ai_team.by_id(run['id']);selected=work.graphic_workflow.read(run['id'],item['graphic_id'])
                    if current['state']!='queued' or current['revision']!=run['revision'] or selected['revision']!=item['revision']:
                        continue
                    self.fresh_item(work,current,selected)
                    prior=work.ai_team.attempt(run['id'],item['attempt_id']) if item['attempt_id'] else None
                    received=bool(prior and prior['state']=='received' and prior['response'] is not None)
                    cached=work.graphic_analysis_cache.get(run['project_id'],prepared['cache_key'],
                        source_sha256=prepared['evidence']['original_sha256']) if not received else None
                    if cached:
                        if cached['evidence']!=prepared['evidence']:
                            raise EditError('conflict','Cached graphic evidence differs from the prepared input')
                        self.apply_analysis(work,current,selected,cached['result'],prepared,cached=True)
                        self.advance_run(work,current);work.commit();self.team.notify(run['project_id'],run['id']);continue
                    amount=integer(prepared['token_reservation'],1,100000000)
                    if not received and (current['calls_used']>=current['settings']['max_calls']
                        or current['tokens_reserved']+amount>current['settings']['token_budget']):
                        raise EditError('budget','Graphics run reached its total call or token budget')
                    attempt=prior if received else dict(id=uuid4().hex,run_id=run['id'],role=ROLES[item['stage']],round=(prior['round']+1 if prior else 1),
                        number=current['calls_used']+1,state='dispatching',request=None,response=None,results=None,
                        usage_tokens=None,token_reservation=amount,error_code=None,started_at=self.clock(),finished_at=None)
                    if not received:
                        self.reserve_analysis(work,current,attempt['id'],amount);work.ai_team.insert('ai_team_attempts',attempt)
                    selected=self.checkpoint(work,current,selected,state='running',attempt_id=attempt['id'])
                    self.advance_run(work,current,state='running',calls_used=current['calls_used']+(0 if received else 1),
                        tokens_reserved=current['tokens_reserved']+(0 if received else amount),lease_owner=owner,lease_until=self.clock()+LEASE)
                    work.commit()
                claimed=dict(run=current|{'provider_plan':deepcopy(current['snapshot']['provider_plan'])},attempt=attempt,
                    entries=[deepcopy(selected)],context=deepcopy(current['snapshot']['context']),
                    roleplan=deepcopy(current['snapshot']['provider_plan']['roles'][attempt['role']]),recovered=received,
                    workflow=dict(item=selected,stage=item['stage'],prepared=prepared))
                self.team.notify(run['project_id'],run['id']);return claimed
            except (EditError,PluginError) as error:
                self.fail_run(run,error.code)
        return None

    def owned(self,work,run_id,attempt_id,owner):
        run,attempt=self.team.owned(work,run_id,attempt_id,owner)
        if not marked(run):raise EditError('invalid','This is not a graphics automation run')
        item=work.graphic_workflow.by_attempt(attempt_id)
        if item is None or item['run_id']!=run_id:raise EditError('conflict','Graphics attempt checkpoint is unavailable')
        return run,attempt,item

    def should_cancel(self,run_id,owner):
        with self.work() as work:
            run=work.ai_team.by_id(run_id)
            if not marked(run) or run['state']!='running' or run['lease_owner']!=owner or run['lease_until']<=self.clock() or run['control_request']:
                return True
            item=next((value for value in work.graphic_workflow.items(run_id) if value['state']=='running'),None)
            if item is None:return True
            try:self.fresh_item(work,run,item)
            except EditError:return True
            return False

    def image_dispatch_gate(self,work,row):
        """The ordinary image queue calls this before its irreversible dispatch."""
        item=work.graphic_workflow.by_image_job(row['id'])
        if item is None:return
        run=work.ai_team.by_id(item['run_id'])
        if not marked(run) or run['source'].get('cost_approved') is not True or row['actor_id']!=run['actor_id'] or row['project_id']!=run['project_id'] or row['graphic_id']!=item['graphic_id']:
            raise EditError('forbidden','Image edit does not belong to an approved graphics run')
        self.fresh_item(work,run,item)
        if row['plan']!=run['snapshot']['provider_plan']['editor']:
            raise EditError('provider_changed','Image editing provider changed after run approval')

    def capture_request(self,run_id,attempt_id,owner,payload):
        fields(payload,{'system','user','graphic_id','stage','cache_key','evidence','version_id'},
            {'comparison_evidence','source_analysis'})
        system,user=payload['system'],payload['user']
        unicode_text(system,512*1024);unicode_text(user,512*1024)
        with self.work() as work:
            run,attempt,item=self.owned(work,run_id,attempt_id,owner)
        prepared=self.provider.prepare_call(run,item,item['stage'])
        if prepared['system']!=system or prepared['user']!=user:
            raise EditError('conflict','Dispatch must use the host-approved exact graphics request')
        request=dict(system=system,user=user,graphic_id=item['graphic_id'],stage=item['stage'],cache_key=prepared['cache_key'],
            evidence=prepared['evidence'],version_id=prepared.get('version_id',item['source_version_id'] if item['stage']=='detect' else item['image_job_id']))
        for key in ('comparison_evidence','source_analysis'):
            if key in prepared:request[key]=deepcopy(prepared[key])
        if payload!=request:raise EditError('conflict','Captured graphics evidence differs from its approved source')
        bounded_json(request)
        with self.work(write=True) as work:
            run,attempt,item=self.owned(work,run_id,attempt_id,owner);self.fresh_item(work,run,item)
            if run['control_request']:raise EditError('cancelled','Graphics automation was stopped before dispatch')
            if attempt['state']!='dispatching' or attempt['request'] is not None:
                raise EditError('conflict','Graphics provider request was already recorded')
            if prepared['token_reservation']>attempt['token_reservation']:
                raise EditError('budget','Prepared graphics request exceeds its reserved token budget')
            automation=run['source'].get('automation')
            if automation:
                if len(system.encode('utf8'))+len(user.encode('utf8'))>automation['max_input_bytes']:
                    raise EditError('budget','Graphics request exceeds Madman input bytes')
                self.team.automation.reserve_in_work(work,automation['run_id'],automation['step_id'],attempt_id,attempt['token_reservation'])
            work.ai_team.update('ai_team_attempts',attempt_id,dict(request=request));work.commit()

    def capture_response(self,run_id,attempt_id,owner,text,tokens):
        unicode_text(text,512*1024);bounded_json(text);integer(tokens,0,1000000000)
        with self.work(write=True) as work:
            run,attempt,item=self.owned(work,run_id,attempt_id,owner)
            if attempt['state']!='dispatching' or attempt['request'] is None:
                raise EditError('conflict','Graphics response does not match a dispatched request')
            work.assistant_limits.settle(attempt_id,tokens)
            if run['source'].get('automation'):
                self.team.automation.settle_in_work(work,attempt_id,tokens)
            work.ai_team.update('ai_team_attempts',attempt_id,dict(state='received',response=text,usage_tokens=tokens or None))
            self.advance_run(work,run,tokens_used=run['tokens_used']+tokens,usage_known=bool(run['usage_known'] and tokens>0));work.commit()
        self.team.notify(run['project_id'],run_id)

    def complete_attempt(self,run_id,attempt_id,owner,result):
        # Public provider parser already enforces strict typed response fields.
        # It is independently revalidated from the exact captured request here.
        with self.work() as work:
            run,attempt,item=self.owned(work,run_id,attempt_id,owner)
            request=deepcopy(attempt['request'])
        result=self.provider.validate_result(result,request,item['stage'])
        with self.work(write=True) as work:
            run,attempt,item=self.owned(work,run_id,attempt_id,owner)
            if attempt['state']!='received':raise EditError('conflict','Save the response before completing its checkpoint')
            self.fresh_item(work,run,item)
            prepared=dict(cache_key=request['cache_key'],evidence=request['evidence'])
            cached=work.graphic_analysis_cache.put(run['project_id'],request['cache_key'],request['evidence']['original_sha256'],result,request['evidence'],self.clock())
            result=cached['result']
            work.ai_team.update('ai_team_attempts',attempt_id,dict(state='completed',results=result,finished_at=self.clock()))
            if run['control_request']!='cancel':
                self.apply_analysis(work,run,item,result,prepared,cached=False)
            state='cancelled' if run['control_request']=='cancel' else 'paused' if run['control_request']=='pause' else 'queued'
            if state=='cancelled':
                self.checkpoint(work,run,item,stage='done',state='skipped',result=item['result']|{'reason':'cancelled'},attempt_id=None)
            self.advance_run(work,run,state=state,control_request=None,lease_owner=None,lease_until=None);work.commit()
        self.team.notify(run['project_id'],run_id)

    def mark_detected(self,work,run,item,result):
        actor,asset,localized=self.fresh_item(work,run,item);pid=run['project_id'];tag_name=run['settings']['tag_name']
        existing=work.connection.execute('SELECT id FROM project_graphic_tags WHERE project_id=? AND name_key=?',(pid,tag_name.casefold())).fetchone()
        tag_id=existing['id'] if existing else self.graphics.create_tag_in_work(work,actor,pid,
            dict(operation_id=op(run,item,'tag-create'),name=tag_name,color='yellow'))['tag']['id']
        tags=[tag['id'] for tag in work.graphics.asset_tags(item['graphic_id'])]
        if tag_id not in tags:
            self.graphics.assign_tags_in_work(work,actor,pid,item['graphic_id'],dict(operation_id=op(run,item,'tag-assign'),
                expected_revision=item['tag_revision'],tag_ids=tags+[tag_id]))
        if localized is None or localized['status']=='not_started':
            self.graphics.localization_in_work(work,actor,pid,item['graphic_id'],run['snapshot']['context']['target_locale'],
                dict(operation_id=op(run,item,'mark-todo'),expected_revision=localized['revision'] if localized else 0,
                    expected_graphic_revision=item['graphic_revision'],expected_source_version_id=item['source_version_id'],
                    expected_version_id=None,expected_review_revision=None,status='todo'))
        selected=work.graphics.localization(pid,item['graphic_id'],run['snapshot']['context']['target_locale'])
        return dict(tag_revision=self.graphics._asset(work,pid,item['graphic_id'])['tag_revision'],
            localization_revision=selected['revision'] if selected else 0)

    def apply_analysis(self,work,run,item,result,prepared,*,cached):
        self.fresh_item(work,run,item)
        summary={key:deepcopy(result.get(key)) for key in ('has_text','languages','confidence','scope_coverage','truncated','uncertainties','quality')}
        values=dict(result=item['result']|{item['stage']:summary,'cache_hit':cached},attempt_id=None,error_code=None)
        if item['stage']=='detect':
            values['analysis_cache_key']=prepared['cache_key']
            if not eligible(result,run['settings'],run['snapshot']['context']['source_locale']):
                values['result']['reason']='no_selected_language_text' if result.get('has_text') is False else 'uncertain_or_other_language'
                values.update(stage='done',state='skipped')
            else:
                values.update(self.mark_detected(work,run,item,result))
                values['result']['detected_text']='\n'.join(row['text'] for row in result['fragments'] if row['language'].split('-')[0]==run['snapshot']['context']['source_locale'].split('-')[0])
                if len(values['result']['detected_text'])>20000:raise EditError('too_large','Detected graphic text exceeds localization capacity')
                values['result']['reason']='detected_ready' if run['settings']['mode']=='localize' else 'detected_text_marked'
                values.update(stage='edit' if run['settings']['mode']=='localize' else 'done',state='pending' if run['settings']['mode']=='localize' else 'completed')
        elif item['stage']=='quality':
            values['quality_cache_key']=prepared['cache_key']
            values.update(stage='publish' if quality_passed(result,run['settings']) else 'done',
                state='pending' if quality_passed(result,run['settings']) else 'skipped')
            if values['state']=='skipped':values['result']['reason']='quality_not_confirmed'
        else:raise EditError('invalid','Provider result does not belong to an analysis stage')
        updated=self.checkpoint(work,run,item,**values)
        if item['stage']=='detect' and not work.graphic_analysis_cache.link_current(run['project_id'],item['graphic_id'],
            item['source_version_id'],updated['graphic_revision'],prepared['cache_key'],self.clock()):
            raise EditError('source_changed','Graphic source changed before its analysis could be linked')

    def edit_body(self,run,item):
        # The host, not a model result, selects provider/model and destination.
        return dict(operation_id=op(run,item,'image-edit'),graphic_id=item['graphic_id'],version_id=item['source_version_id'],
            expected_graphic_revision=item['graphic_revision'],expected_source_version_id=item['source_version_id'],
            provider=run['settings']['editor']['provider'],model=run['settings']['editor']['model'],instruction=run['settings']['editor']['instruction'],
            confirm_cost=True,preserve_dimensions=True)

    @staticmethod
    def base_reference(context,source_text):
        return dict(source_text=source_text,source_locale=context['source_locale'],target_locale=context['target_locale'],
            project_instructions=context['prompt'],glossary=[],characters=[],story_context='',context_truncated=False)

    def preflight_edit_context(self,row,saved,context):
        localized=row['localization'] or {}
        if localized.get('current_version_id') or localized.get('approved_version_id') or localized.get('target_text') or localized.get('notes') or localized.get('status','not_started') not in ('not_started','todo'):
            return
        reference=self.base_reference(context,'')
        value=dict(name=row['metadata']['name'],description=row['metadata']['description'],source_text='',
            source_locale=context['source_locale'],target_locale=context['target_locale'],target_text='',notes='',localization_revision=0,
            input_original_sha256=row['source_sha256'],source_sha256=row['source_sha256'],localization_reference=reference)
        request=self.image_edits.prompt(value,saved['editor']['instruction'])
        # OCR length and Unicode bytes are not knowable before recognition.
        # Reserve the protocol's 20k characters (at least 20k bytes), plus the
        # bounded 4k optional context. Exact UTF-8 is checked before image cost.
        if len(request)+24000>32000 or len(request.encode('utf8'))+24000>64000:
            raise EditError('too_large','Image editing instructions leave insufficient capacity for complete OCR; shorten the project or editor instructions')

    def image_reference(self,run,item):
        context=run['snapshot']['context'];source_text=item['result']['detected_text']
        result=self.base_reference(context,source_text)
        matches=context_references(context,source_text)
        optional=dict(glossary=[],characters=[],story_context='')
        def fits(value):
            raw=json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':'))
            return len(raw)<=4000 and len(raw.encode('utf8'))<=4000
        for key in ('glossary','characters'):
            for row in matches[key]:
                if key=='glossary' and not row['trans'].strip():continue
                if len(optional[key])>=(100 if key=='glossary' else 20):
                    result['context_truncated']=True;continue
                desired=optional|{key:optional[key]+[row]}
                if fits(desired):optional=desired
                else:result['context_truncated']=True
        story=matches['story_context']
        if len(story)<=2000 and fits(optional|{'story_context':story}):optional['story_context']=story
        elif story:result['context_truncated']=True
        result.update(optional)
        return result

    def local_step(self,run,item):
        if item['stage']=='edit' and item['image_job_id'] is None:
            body=self.edit_body(run,item)
            prepared=self.image_edits.prepare_start(run['actor_id'],run['project_id'],body,
                localization_reference=self.image_reference(run,item))
            if prepared.plan!=run['snapshot']['provider_plan']['editor']:
                raise EditError('provider_changed','Configured image editing plugin or model changed')
            with self.work(write=True) as work:
                current=work.ai_team.by_id(run['id']);selected=work.graphic_workflow.read(run['id'],item['graphic_id'])
                if current['state']!='queued' or selected['revision']!=item['revision']:return
                self.fresh_item(work,current,selected)
                jobs=sum(row['image_job_id'] is not None for row in work.graphic_workflow.items(run['id']))
                if jobs>=current['settings']['max_image_jobs'] or current['calls_used']>=current['settings']['max_calls'] or current['tokens_reserved']+prepared.reserved_tokens>current['settings']['token_budget']:
                    raise EditError('budget','Graphics run reached its shared image, call or token budget')
                job=self.image_edits.start_in_work(work,author(run['actor_id']),run['project_id'],body,prepared=prepared)['job']
                self.image_edits.seal_start_in_work(work,author(run['actor_id']),run['project_id'],job['id'])
                self.checkpoint(work,current,selected,state='waiting',image_job_id=job['id'])
                self.advance_run(work,current,calls_used=current['calls_used']+1,tokens_reserved=current['tokens_reserved']+prepared.reserved_tokens);work.commit()
            self.team.notify(run['project_id'],run['id']);return
        if item['stage']=='edit':
            with self.work(write=True) as work:
                current=work.ai_team.by_id(run['id']);selected=work.graphic_workflow.read(run['id'],item['graphic_id'])
                if current['state']!='queued' or selected['revision']!=item['revision']:return
                self.fresh_item(work,current,selected)
                job=self.image_edits.row_in_work(work,author(run['actor_id']),run['project_id'],item['image_job_id'])
                if job['state'] in {'queued','running','received'}:return
                if job['state']!='ready':raise EditError('uncertain' if job['state']=='uncertain' else job['error_code'] or 'state','Image edit requires explicit recovery')
                self.checkpoint(work,current,selected,stage='quality',state='pending',result=selected['result']|{'image_tokens':job['tokens_used']})
                self.advance_run(work,current,tokens_used=current['tokens_used']+job['tokens_used'],usage_known=bool(current['usage_known'] and job['usage_known']));work.commit()
            self.team.notify(run['project_id'],run['id']);return
        if item['stage']=='publish':
            prepared=self.image_edits.prepare_apply(run['actor_id'],run['project_id'],item['image_job_id'])
            with self.work(write=True) as work:
                current=work.ai_team.by_id(run['id']);selected=work.graphic_workflow.read(run['id'],item['graphic_id'])
                if current['state']!='queued' or selected['revision']!=item['revision']:return
                self.fresh_item(work,current,selected);actor=author(run['actor_id'])
                result=self.image_edits.apply_in_work(work,actor,run['project_id'],item['image_job_id'],
                    dict(operation_id=op(run,item,'publish'),confirm=True),prepared=prepared)
                vid=result['version_id']
                for state,expected in (('in_review',0),('approved',1)):
                    self.graphics.review_in_work(work,actor,run['project_id'],item['graphic_id'],vid,
                        dict(operation_id=op(run,item,'review-'+state),expected_revision=expected,expected_source_version_id=item['source_version_id'],state=state))
                self.image_edits.release_applied_in_work(work,actor,run['project_id'],item['image_job_id'])
                self.checkpoint(work,current,selected,stage='done',state='completed',result=selected['result']|{'localized_version_id':vid,'reason':'localized_and_verified'})
                self.advance_run(work,current);work.commit()
            self.team.notify(run['project_id'],run['id'])

    def fail_run(self,run,code):
        code=code if code in SAFE_ERRORS else 'provider'
        with self.work(write=True) as work:
            current=work.ai_team.by_id(run['id'])
            if current is None or current['state']!='queued' or current['revision']!=run['revision']:return
            item=next((value for value in work.graphic_workflow.items(run['id']) if value['state'] not in TERMINAL_ITEMS),None)
            if item is not None:self.checkpoint(work,current,item,state='failed',error_code=code)
            self.advance_run(work,current,state='uncertain' if code=='uncertain' else 'failed',error_code=code,
                lease_owner=None,lease_until=None);work.commit()
        self.team.notify(run['project_id'],run['id'])

    def fail_attempt(self,run_id,attempt_id,owner,code,uncertain=False):
        code=code if code in SAFE_ERRORS else 'provider'
        with self.work(write=True) as work:
            run,attempt,item=self.owned(work,run_id,attempt_id,owner)
            if attempt['state']=='received':
                # Parsing/application failed, but the paid response remains recoverable.
                state='failed'
            else:
                if attempt['request'] is None:
                    self.image_edits.release_unpaid(work,attempt_id);uncertain=False
                else:work.assistant_limits.unknown(attempt_id)
                state='uncertain' if uncertain else 'failed'
                work.ai_team.update('ai_team_attempts',attempt_id,dict(state=state,error_code=code,finished_at=self.clock()))
            self.checkpoint(work,run,item,state='pending' if run['control_request'] else 'failed',error_code=code)
            if run['control_request']:state='cancelled' if run['control_request']=='cancel' else 'paused'
            self.advance_run(work,run,state=state,error_code=code,lease_owner=None,lease_until=None,control_request=None);work.commit()
        self.team.notify(run['project_id'],run_id)

    def recover(self,*,interrupted=False,project_id=None):
        count=0;events=[]
        with self.work(write=True) as work:
            parameters=(self.clock(),);query="SELECT id FROM ai_team_runs WHERE state='running' AND json_extract(source,'$.workflow')=? AND lease_until<=?"
            parameters=(WORKFLOW,self.clock())
            if interrupted:query="SELECT id FROM ai_team_runs WHERE state='running' AND json_extract(source,'$.workflow')=?";parameters=(WORKFLOW,)
            if project_id is not None:identity(project_id);query+=' AND project_id=?';parameters+= (project_id,)
            for row in work.connection.execute(query,parameters).fetchall():
                run=work.ai_team.by_id(row['id']);item=next((value for value in work.graphic_workflow.items(run['id']) if value['state']=='running'),None)
                attempt=work.ai_team.attempt(run['id'],item['attempt_id']) if item and item['attempt_id'] else None
                received=bool(attempt and attempt['state']=='received' and attempt['response'] is not None)
                if attempt and not received:
                    if attempt['request'] is None:self.image_edits.release_unpaid(work,attempt['id'])
                    else:work.assistant_limits.unknown(attempt['id'])
                    work.ai_team.update('ai_team_attempts',attempt['id'],dict(state='uncertain',error_code='uncertain',finished_at=self.clock()))
                if item:self.checkpoint(work,run,item,state='pending')
                state='queued' if received else 'uncertain'
                if run['control_request']:state='cancelled' if run['control_request']=='cancel' else 'paused'
                self.advance_run(work,run,state=state,error_code=None if received else 'uncertain',control_request=None,lease_owner=None,lease_until=None)
                events.append((run['project_id'],run['id']));count+=1
            work.commit()
        for pid,rid in events:self.team.notify(pid,rid)
        return count

    def control(self,uid,pid,run_id,body):
        actor=author(uid);identity(run_id);fields(body,{'action','expected_revision','operation_id','confirm_retry'})
        integer(body['expected_revision'])
        if type(body['action']) is not str or body['action'] not in {'pause','resume','cancel'} or type(body['confirm_retry']) is not bool:
            raise EditError('invalid','Choose pause, resume or cancel')
        with self.work(write=True) as work:
            policy(work,actor,pid,admin=True);self.graphics.authorize_in_work(work,actor,pid,'edit')
            command,fingerprint,receipt=self.team.replay(work.ai_team,actor,'graphics_control',pid,run_id,body)
            if receipt:return receipt
            run=work.ai_team.run(pid,run_id)
            if not marked(run):raise EditError('not_found','Graphics automation run was not found')
            if run['revision']!=body['expected_revision']:raise EditError('conflict','Graphics run changed')
            if run['state'] in {'completed','cancelled','imported'}:raise EditError('state','Graphics run no longer accepts control commands')
            action=body['action']
            if action=='resume':
                if run['state'] not in {'paused','failed','uncertain'}:raise EditError('state','Only stopped graphics runs can resume')
                self.fresh(work,run)
                items=work.graphic_workflow.items(run_id)
                pending=next((item for item in items if item['state'] not in TERMINAL_ITEMS),None)
                previous=work.ai_team.attempt(run_id,pending['attempt_id']) if pending and pending['attempt_id'] else None
                charged=bool(previous and previous['request'] is not None and previous['response'] is None)
                if charged and not body['confirm_retry']:raise EditError('confirmation','A new provider attempt can incur another charge')
                if pending and pending['image_job_id']:
                    job=work.image_edits.by_id(pending['image_job_id'])
                    if job['state'] in {'uncertain','failed','cancelled'}:
                        # Existing image jobs have their own immutable admission receipt.
                        # Never create a replacement job implicitly on run resume.
                        raise EditError('confirmation','Resolve or retire the existing image-edit outcome before starting a new run')
                self.advance_run(work,run,state='queued',error_code=None,control_request=None,lease_owner=None,lease_until=None)
            elif run['state']=='running':
                self.advance_run(work,run,control_request=action)
            else:
                self.advance_run(work,run,state='paused' if action=='pause' else 'cancelled',control_request=None)
            if action=='cancel':
                for item in work.graphic_workflow.items(run_id):
                    if run['state']=='cancelled' and item['state'] not in TERMINAL_ITEMS:
                        self.checkpoint(work,run,item,stage='done',state='skipped',result=item['result']|{'reason':'cancelled'},error_code=None)
                    if not item['image_job_id']:continue
                    job=work.image_edits.by_id(item['image_job_id'])
                    if job and job['state'] in {'queued','running','received'}:
                        work.image_edits.update(job['id'],dict(cancel_requested=1,updated_at=self.clock()))
                        if job['state']=='queued':
                            self.image_edits.release_unpaid(work,job['id']);self.image_edits.clear_private_in_work(work,job)
            result=dict(success=True,operation_id=command,run=self.team.public_run(run));work.ai_team.record(actor.key,command,fingerprint,result);work.commit()
        self.team.notify(pid,run_id);return result
