"""Portable graphics-automation history, without execution capabilities.

Published versions are ordinary project assets. Private image jobs and derived
caches do not travel: validated OCR/QA observations travel as inert history with
explicit typed image references. Exact prompt/response text remains evidence.
"""
from copy import deepcopy
from functools import wraps
import math
import re

from scriptneko.domain.graphic_text_analysis import validate_analysis_evidence, validate_normalized_analysis
from scriptneko.domain.ai_team import MAX_INPUT_BYTES
from scriptneko.domain.project_graphics import STATES
from scriptneko.sdk import ImageInputCapability, ImageEditCapability, PluginError
from scriptneko.services.edits import EditError
from scriptneko.services.graphic_ai_workflow import settings as workflow_settings
from .archive import PackageError, json_bytes

TABLE = 'ai_team_graphic_workflow_items'
ROLES = ('graphic_detector', 'graphic_quality')
ROLE_FIELDS = {'provider', 'model', 'version', 'implementation_hash'}
SNAPSHOT_FIELDS = {'context','provider_plan','settings_revision','graphics','role_order','prepared_uploads'}
GRAPHIC_FIELDS = {'graphic_id','graphic_revision','tag_revision','current_source_version_id','source_sha256',
                  'locale','metadata','source','localization'}
REQUEST_FIELDS = {'system','user','graphic_id','stage','cache_key','evidence','image_reference',
                  'source_analysis','comparison_evidence'}
SUMMARY_FIELDS = {'has_text','languages','confidence','scope_coverage','truncated','uncertainties','quality'}
RESULT_FIELDS = {'detect','quality','cache_hit','detected_text','reason','image_tokens',
                 'localized_version_id','analysis_history'}
# Frozen run evidence predates the V62 work-status contract. This narrowly
# typed historical field is never a current localization or executable command.
SNAPSHOT_WORK_STATES = frozenset((*STATES, 'changes_requested'))


def invalid():
    raise PackageError('invalid','Invalid portable graphics automation history')


def _contract(callback):
    """Malformed structured ZIP data produces one safe validation failure."""
    @wraps(callback)
    def validate(*args,**kwargs):
        try:return callback(*args,**kwargs)
        except PackageError:raise
        except (KeyError,TypeError,ValueError,OverflowError,UnicodeError,PluginError,EditError):invalid()
    return validate


def is_workflow(run):
    return run.get('kind')=='graphics' and type(run.get('source')) is dict and run['source'].get('workflow')=='graphics_localization'


@_contract
def upgrade_archived_metadata(value, source_schema):
    """Explicit V59 archive adoption, never a current API/settings alias."""
    value = deepcopy(value)
    if type(value) is not dict:
        invalid()
    if source_schema == 59 and '_graphics_ai' in value:
        saved = value['_graphics_ai']
        if type(saved) is not dict or 'source_locale' not in saved:
            invalid()
        from scriptneko.languages import locale
        locale(saved.pop('source_locale'))
    return value


@_contract
def upgrade_archived_sections(sections, source_schema):
    if source_schema <= 61:
        # Explicit archive adoption updates only the live localization table.
        # Frozen snapshots, model prompts and review decisions remain evidence.
        assets = {row['id']:row for row in sections.get('project_graphics',[])}
        versions = {row['id']:row for row in sections.get('project_graphic_versions',[])}
        for row in sections.get('project_graphic_localizations',[]):
            current = versions.get(row.get('current_version_id'))
            asset = assets.get(row.get('graphic_id'))
            if (row.get('status') == 'changes_requested'
                    or current and asset and current['source_version_id'] != asset['current_source_version_id']):
                row['status'] = 'todo'
    if source_schema != 59:
        return
    from scriptneko.domain.ai_team import digest
    from scriptneko.languages import locale
    for run in sections.get('ai_team_runs', []):
        if type(run) is not dict:
            invalid()
        if not is_workflow(run):
            continue
        saved = run['settings']
        if type(saved) is not dict or 'source_locale' not in saved:
            invalid()
        selected = locale(saved.pop('source_locale'))
        run['snapshot']['context']['source_locale'] = selected
        run['snapshot']['settings_revision'] = digest(saved)
        if run['state'] in {'queued', 'running', 'paused', 'uncertain'}:
            _integer(run['revision'])
            run.update(state='imported', error_code='imported', revision=run['revision']+1)
            for item in sections.get(TABLE, []):
                if item['run_id'] == run['id'] and item['state'] in {'pending', 'running', 'waiting'}:
                    _integer(item['revision'])
                    item.update(state='failed', error_code='imported', revision=item['revision']+1)


@_contract
def validate_settings(value):
    try:
        workflow_settings(value)
    except (EditError,ValueError,TypeError,KeyError,OverflowError):
        invalid()


@_contract
def validate_source(run,snapshot):
    value=run['source']
    if (type(value) is not dict or set(value)!={'channel','workflow','scope','cost_approved'}
            or value['channel']!='internal' or value['workflow']!='graphics_localization'
            or value['cost_approved'] is not True):invalid()
    scope=value['scope']
    if type(scope) is not dict or type(scope.get('kind')) is not str:invalid()
    if scope['kind']=='selected':
        if (set(scope)!={'kind','graphic_ids'} or type(scope['graphic_ids']) is not list
                or len(scope['graphic_ids'])!=len(snapshot) or any(type(gid) is not str for gid in scope['graphic_ids'])
                or set(scope['graphic_ids'])!=set(snapshot)):invalid()
    elif scope['kind']=='all':
        if set(scope)!={'kind'}:invalid()
    elif scope['kind']=='filtered':
        if set(scope)!={'kind','filters'} or type(scope['filters']) is not dict or set(scope['filters'])-{'q','status','tag_id','assigned_to','category','sort','archived'}:invalid()
        from scriptneko.domain.project_graphics import page_query
        # Historical filters describe what was selected then. They do not
        # invoke today's selector and are never replayed after package import.
        if scope['filters'].get('status','all') not in ('all','stale',*SNAPSHOT_WORK_STATES):invalid()
        filters={key:value for key,value in scope['filters'].items() if key!='status'}
        try:page_query(filters|dict(limit=run['settings']['max_assets'],offset=0),listing=True)
        except (EditError,ValueError,TypeError):invalid()
    else:invalid()


def _id(value):
    if type(value) is not str or re.fullmatch('[a-f0-9]{32}',value) is None:invalid()


def _sha(value):
    if type(value) is not str or re.fullmatch('[a-f0-9]{64}',value) is None:invalid()


def _text(value,maximum):
    if type(value) is not str or len(value)>maximum or '\x00' in value:invalid()


def _integer(value,maximum=9007199254740991):
    if type(value) is not int or not 0<=value<=maximum:invalid()


@_contract
def portable_snapshot(value):
    value=deepcopy(value);plan=value.get('provider_plan',{})
    if type(plan) is not dict or set(plan)!={'roles','editor','timeout'} or type(plan['roles']) is not dict:invalid()
    for role,row in plan['roles'].items():
        if role not in ROLES or type(row) is not dict or set(row)-ROLE_FIELDS-{'settings','image_input'}:invalid()
        plan['roles'][role]={key:entry for key,entry in row.items() if key!='settings'}
    editor=plan['editor']
    if editor is not None:
        if type(editor) is not dict or set(editor)-ROLE_FIELDS-{'settings','capability','image_edit','timeout'}:invalid()
        plan['editor']={key:entry for key,entry in editor.items() if key!='settings'}
    return value


def _image_reference(conn,pid,gid,sha,job_id=None):
    version=conn.execute('SELECT id FROM project_graphic_versions WHERE project_id=? AND graphic_id=? AND sha256=? ORDER BY number DESC LIMIT 1',(pid,gid,sha)).fetchone()
    if version:return dict(kind='project_version',id=version['id'])
    _id(job_id)
    return dict(kind='external_missing',source_job_id=job_id,sha256=sha)


@_contract
def portable_request(value,conn,pid):
    if value is None:return None
    value=deepcopy(value)
    if 'image_reference' in value:return value
    # Dispatch stores optional reference fields only when present. The archive
    # has one closed history shape and records their absence explicitly.
    value.setdefault('source_analysis',None)
    value.setdefault('comparison_evidence',None)
    if set(value)!=REQUEST_FIELDS-{'image_reference'}|{'version_id'}:invalid()
    vid=value.pop('version_id')
    value['image_reference']=_image_reference(conn,pid,value['graphic_id'],value['evidence']['original_sha256'],vid if value['stage']=='quality' else None)
    return value


@_contract
def portable_checkpoint(value,conn,pid):
    from scriptneko.adapters.persistence.graphic_analysis_cache import GraphicAnalysisCacheRepository
    from .archive import strict_json
    value=deepcopy(value);history=deepcopy(value['result'].get('analysis_history',{}))
    for stage,keyfield in (('detect','analysis_cache_key'),('quality','quality_cache_key')):
        key=value[keyfield]
        cached=None
        if key:
            try:cached=GraphicAnalysisCacheRepository(conn).get(pid,key)
            except EditError:invalid()
        if cached is None and stage not in history:
            # A derived cache may be cleared without losing the completed run's
            # exact exchange. Recover portable observations from that history.
            rows=conn.execute('''SELECT request,results FROM ai_team_attempts WHERE run_id=?
                AND role=? AND state='completed' AND request IS NOT NULL AND results IS NOT NULL
                AND json_extract(CASE WHEN json_valid(request) THEN request ELSE '{}' END,'$.graphic_id')=?
                AND json_extract(CASE WHEN json_valid(request) THEN request ELSE '{}' END,'$.stage')=?
                ORDER BY number DESC LIMIT 1''',(value['run_id'],'graphic_detector' if stage=='detect' else 'graphic_quality',value['graphic_id'],stage))
            for attempt in rows:
                request=strict_json(attempt['request'].encode(),maximum=384*1024)
                if request.get('graphic_id')!=value['graphic_id'] or request.get('stage')!=stage:continue
                result=strict_json(attempt['results'].encode(),maximum=96*1024)
                _analysis(result,request['evidence'])
                cached=dict(result=result,evidence=request['evidence'],source_sha256=request['evidence']['original_sha256'])
                break
        if cached:
            history[stage]=dict(result=cached['result'],evidence=cached['evidence'],
                image_reference=_image_reference(conn,pid,value['graphic_id'],cached['source_sha256'],value['image_job_id'] if stage=='quality' else None))
        value[keyfield]=None
    if history:value['result']['analysis_history']=history
    value['image_job_id']=None
    return value


def _provider(value,*,image=False,editor=False):
    allowed=ROLE_FIELDS|({'capability','image_edit','timeout'} if editor else {'image_input'})
    if type(value) is not dict or set(value)-allowed or not ROLE_FIELDS<=set(value):invalid()
    for field,maxlen in (('provider',64),('model',200),('version',128)):_text(value[field],maxlen)
    if not value['provider'] or re.fullmatch('[a-z][a-z0-9_-]{0,63}',value['provider']) is None:invalid()
    _sha(value['implementation_hash'])
    try:
        if image:
            cap=value['image_input']
            if ImageInputCapability(**{key:cap[key] for key in ('max_images','max_bytes','max_edge','input_token_bound')}).public()!=cap:invalid()
        if editor:
            cap=value['image_edit']
            if ImageEditCapability(**{key:cap[key] for key in ('max_bytes','max_edge','max_pixels','input_token_bound','output_token_bound')}).public()!=cap:invalid()
            if value.get('capability')!='image_edit':invalid()
            if type(value['timeout']) not in (int,float) or not math.isfinite(value['timeout']) or not 1<=value['timeout']<=600:invalid()
    except (ValueError,TypeError,KeyError):invalid()


@_contract
def validate_snapshot(run,source,sections):
    from .ai_team import CONTEXT_FIELDS,integer,text
    value=run['snapshot'];saved=run['settings']
    if type(value) is not dict or set(value)!=SNAPSHOT_FIELDS or len(json_bytes(value))>MAX_INPUT_BYTES:invalid()
    if type(value['graphics']) is not list or not 1<=len(value['graphics'])<=saved['max_assets'] or value['prepared_uploads']!=[]:invalid()
    _sha(value['settings_revision'])
    context=value['context']
    if type(context) is not dict or set(context)-CONTEXT_FIELDS or not {'id','source_locale','target_locale'}<=set(context) or context['id']!=source['project_id']:invalid()
    from scriptneko.languages import LanguagePair
    try:LanguagePair.from_metadata(context)
    except (ValueError,TypeError):invalid()
    for field,maximum in (('engine',128),('prompt',1000000),('story_context',100000)):
        if field in context:text(context[field],maximum)
    if context.get('prompt_mode','default') not in {'default','custom'}:invalid()
    if 'context_version' in context:integer(context['context_version'])
    if 'glossary_revision' in context:_sha(context['glossary_revision'])
    if 'characters' in context:
        from scriptneko.services.characters import validate_characters
        try:validate_characters(context['characters'])
        except ValueError:invalid()
    glossary=context.get('glossary',[])
    if type(glossary) is not list or len(glossary)>10000:invalid()
    for term in glossary:
        if type(term) is not dict or set(term)!={'term','trans'}:invalid()
        text(term['term'],100000);text(term['trans'],100000)
    plan=value['provider_plan'];roles={'graphic_detector'}|({'graphic_quality'} if saved['mode']=='localize' else set())
    if type(plan) is not dict or set(plan)!={'roles','editor','timeout'} or type(plan['roles']) is not dict or set(plan['roles'])!=roles:invalid()
    for row in plan['roles'].values():_provider(row,image=True)
    if saved['mode']=='localize':_provider(plan['editor'],editor=True)
    elif plan['editor'] is not None:invalid()
    if type(plan['timeout']) not in (int,float) or not math.isfinite(plan['timeout']) or not 1<=plan['timeout']<=120:invalid()
    if value['role_order']!=[role for role in ROLES if role in roles]:invalid()
    assets={row['id']:row for row in sections['project_graphics']};versions={row['id']:row for row in sections['project_graphic_versions']}
    result={}
    for graphic in value['graphics']:
        if type(graphic) is not dict or set(graphic)!=GRAPHIC_FIELDS:invalid()
        gid=graphic['graphic_id'];_id(gid)
        if gid in result or gid not in assets:invalid()
        for field in ('graphic_revision','tag_revision'):_integer(graphic[field])
        vid=graphic['current_source_version_id'];base=versions.get(vid)
        if not base or base['graphic_id']!=gid or base['kind']!='source' or base['sha256']!=graphic['source_sha256']:invalid()
        _sha(graphic['source_sha256'])
        if graphic['source']!={key:base[key] for key in ('width','height','locale')}:invalid()
        if graphic['locale']!=context['target_locale']:invalid()
        metadata=graphic['metadata']
        if type(metadata) is not dict or set(metadata)!={'name','game_path','description','category','source_text','archived','purged'}:invalid()
        for key,maximum in (('name',255),('game_path',1024),('description',10000),('category',80),('source_text',20000)):_text(metadata[key],maximum)
        if metadata['archived'] not in (0,1) or metadata['purged'] not in (0,1):invalid()
        localized=graphic['localization']
        if localized is not None:
            if type(localized) is not dict or set(localized)!={'revision','target_text','notes','status','current_version_id','approved_version_id'}:invalid()
            _integer(localized['revision']);_text(localized['target_text'],20000);_text(localized['notes'],20000)
            if localized['status'] not in SNAPSHOT_WORK_STATES:invalid()
            for field in ('current_version_id','approved_version_id'):
                ref=versions.get(localized[field]) if localized[field] else None
                if localized[field] is not None and (not ref or ref['graphic_id']!=gid or ref['locale']!=graphic['locale']):invalid()
        result[gid]=graphic
    return result


def _reference(value,gid,sha,versions,*,nullable_sha=False):
    if type(value) is not dict:invalid()
    if value.get('kind')=='project_version':
        if set(value)!={'kind','id'}:invalid()
        version=versions.get(value['id'])
        if not version or version['graphic_id']!=gid or version['sha256']!=sha:invalid()
    elif value.get('kind')=='external_missing':
        if set(value)!={'kind','source_job_id','sha256'}:invalid()
        _id(value['source_job_id'])
        if value['sha256'] is not None:_sha(value['sha256'])
        elif not nullable_sha:invalid()
        if value['sha256']!=sha:invalid()
    else:invalid()


def _analysis(value,evidence):
    try:
        validate_normalized_analysis(value);validate_analysis_evidence(evidence)
    except (PluginError,ValueError,TypeError):invalid()
    if any(value[field]!=evidence[field] for field in ('width','height','scope_coverage','truncated')):invalid()
    for fragment in value['fragments']:
        x,y,w,h=fragment['box']
        if not any(tile['x']<=x and tile['y']<=y and x+w<=tile['x']+tile['width'] and y+h<=tile['y']+tile['height'] for tile in evidence['tiles']):invalid()


@_contract
def validate_attempt(row,run,snapshot,sections):
    _id(row['id']);_integer(row['round'],run['settings']['max_calls'])
    if row['round']<1 or row['role'] not in ROLES or row['role'] not in run['snapshot']['provider_plan']['roles']:invalid()
    if type(row['number']) is not int or not 1<=row['number']<=run['settings']['max_calls']:invalid()
    _integer(row['token_reservation'])
    if row['usage_tokens'] is not None:_integer(row['usage_tokens'],1000000000)
    request=row['request'];versions={value['id']:value for value in sections['project_graphic_versions']}
    if request is not None:
        if type(request) is not dict or set(request)!=REQUEST_FIELDS or len(json_bytes(request))>384*1024 or request['graphic_id'] not in snapshot or request['stage'] not in {'detect','quality'}:invalid()
        if row['role']!=('graphic_detector' if request['stage']=='detect' else 'graphic_quality'):invalid()
        _text(request['system'],192*1024);_text(request['user'],192*1024)
        if len(request['system'].encode())+len(request['user'].encode())>192*1024:invalid()
        _sha(request['cache_key'])
        try:validate_analysis_evidence(request['evidence'])
        except PluginError:invalid()
        _reference(request['image_reference'],request['graphic_id'],request['evidence']['original_sha256'],versions)
        if request['source_analysis'] is not None:
            try:validate_normalized_analysis(request['source_analysis'])
            except PluginError:invalid()
        if request['comparison_evidence'] is not None:
            try:validate_analysis_evidence(request['comparison_evidence'])
            except PluginError:invalid()
        if request['stage']=='detect':
            if request['evidence']['original_sha256']!=snapshot[request['graphic_id']]['source_sha256'] or request['source_analysis'] is not None or request['comparison_evidence'] is not None:invalid()
        else:
            if request['source_analysis'] is None or request['comparison_evidence'] is None or request['comparison_evidence']['original_sha256']!=snapshot[request['graphic_id']]['source_sha256']:invalid()
    if row['response'] is not None:
        _text(row['response'],96*1024)
        if len(row['response'].encode())>96*1024:invalid()
    if row['results'] is not None:
        if request is None:invalid()
        _analysis(row['results'],request['evidence'])
        if row['results']['mode']!=('detect' if request['stage']=='detect' else 'qa'):invalid()
    if row['state']=='completed' and (row['results'] is None or row['response'] is None or request is None):invalid()


@_contract
def validate_checkpoints(sections,source,runs,snapshots):
    versions={row['id']:row for row in sections['project_graphic_versions']}
    attempts={row['id']:row for row in sections['ai_team_attempts']};seen=set();positions=set()
    for row in sections.get(TABLE,[]):
        run=runs.get(row['run_id']);key=(row['run_id'],row['graphic_id'])
        if not run or not is_workflow(run) or key in seen or row['graphic_id'] not in snapshots[run['id']] or row['project_id']!=source['project_id']:invalid()
        if (row['run_id'],row['position']) in positions:invalid()
        seen.add(key);positions.add((row['run_id'],row['position']))
        frozen=snapshots[run['id']][row['graphic_id']]
        if row['source_version_id']!=frozen['current_source_version_id'] or row['source_sha256']!=frozen['source_sha256']:invalid()
        for field in ('position','graphic_revision','tag_revision','localization_revision','revision'):_integer(row[field])
        if row['position']>=len(snapshots[run['id']]) or row['stage'] not in {'detect','edit','quality','publish','done'} or row['state'] not in {'pending','running','waiting','completed','skipped','failed'}:invalid()
        if any(row[field] is not None for field in ('analysis_cache_key','quality_cache_key','image_job_id')):invalid()
        if row['attempt_id'] is not None and (row['attempt_id'] not in attempts or attempts[row['attempt_id']]['run_id']!=run['id']):invalid()
        result=row['result']
        if type(result) is not dict or set(result)-RESULT_FIELDS or len(json_bytes(result))>384*1024:invalid()
        for stage in ('detect','quality'):
            if stage in result:
                summary=result[stage]
                if type(summary) is not dict or set(summary)!=SUMMARY_FIELDS:invalid()
                normalized=summary|dict(mode='detect' if stage=='detect' else 'qa',fragments=[],qa_passed=None if stage=='detect' else False,width=1,height=1)
                # Summaries are historical flags, not independently applicable QA.
                if stage=='quality':
                    from scriptneko.domain.graphic_text_analysis import QUALITY_CHECKS
                    q=summary['quality'] or {}
                    if type(summary['confidence']) not in (int,float) or type(q) is not dict:invalid()
                    normalized['qa_passed']=bool(not summary['truncated'] and summary['confidence']>=.9 and not summary['uncertainties'] and all(q.get(k) is True for k in QUALITY_CHECKS) and q.get('source_remaining') is False)
                try:validate_normalized_analysis(normalized)
                except (PluginError,TypeError):invalid()
        if 'cache_hit' in result and type(result['cache_hit']) is not bool:invalid()
        if 'image_tokens' in result:_integer(result['image_tokens'])
        for field,maximum in (('detected_text',20000),('reason',100)):
            if field in result:_text(result[field],maximum)
        if 'localized_version_id' in result:
            version=versions.get(result['localized_version_id'])
            if not version or version['graphic_id']!=row['graphic_id'] or version['kind']!='localized' or version['source_version_id']!=row['source_version_id']:invalid()
        history=result.get('analysis_history',{})
        if type(history) is not dict or set(history)-{'detect','quality'}:invalid()
        for stage,item in history.items():
            if type(item) is not dict or set(item)!={'result','evidence','image_reference'}:invalid()
            _analysis(item['result'],item['evidence'])
            if item['result']['mode']!=('detect' if stage=='detect' else 'qa'):invalid()
            _reference(item['image_reference'],row['graphic_id'],item['evidence']['original_sha256'],versions)
            if stage=='detect' and item['evidence']['original_sha256']!=row['source_sha256']:invalid()
    expected={(run['id'],gid) for run in runs.values() if is_workflow(run) for gid in snapshots[run['id']]}
    if seen!=expected:invalid()


def remap_reference(value,maps):
    if value['kind']=='project_version':value['id']=maps['project_graphic_versions'][value['id']]
    return value


def remap_snapshot(value,maps,project_id):
    value=deepcopy(value);value['context']['id']=project_id
    for character in value['context'].get('characters',[]):character['id']=maps['characters'][character['id']]
    for graphic in value['graphics']:
        graphic['graphic_id']=maps['project_graphics'][graphic['graphic_id']]
        graphic['current_source_version_id']=maps['project_graphic_versions'][graphic['current_source_version_id']]
        if graphic['localization']:
            for field in ('current_version_id','approved_version_id'):
                if graphic['localization'][field] is not None:graphic['localization'][field]=maps['project_graphic_versions'][graphic['localization'][field]]
    return value


def remap_request(value,maps):
    value=deepcopy(value);value['graphic_id']=maps['project_graphics'][value['graphic_id']]
    remap_reference(value['image_reference'],maps)
    return value


def remap_result(value,maps):
    value=deepcopy(value)
    if value.get('localized_version_id') is not None:value['localized_version_id']=maps['project_graphic_versions'][value['localized_version_id']]
    for item in value.get('analysis_history',{}).values():remap_reference(item['image_reference'],maps)
    return value
