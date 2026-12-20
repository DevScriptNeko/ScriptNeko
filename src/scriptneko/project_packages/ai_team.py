"""Portable AI-team evidence, explicitly separated from execution authority.

Only typed snapshot references are remapped. Exact sent/received text remains
historical evidence, even when the text contains old numeric row identifiers.
"""
from copy import deepcopy
import re

from scriptneko.domain.ai_team import (
    MAX_ENTRIES, MAX_TEXT, MAX_INPUT_BYTES, MAX_RESPONSE_BYTES, ROLES,
    ROLE_PROMPTS, defaults, digest, settings as team_settings,
)
from .archive import PackageError, json_bytes


TABLES = frozenset({'ai_team_runs', 'ai_team_proposals', 'ai_team_attempts', 'ai_team_task_origins',
    'ai_team_run_graphics','ai_team_graphic_proposals','ai_team_graphic_task_origins','ai_team_graphic_workflow_items'})
RUN_STATES = {'queued', 'running', 'paused', 'uncertain', 'failed',
              'completed', 'cancelled', 'imported'}
PROPOSAL_STATES = {'pending', 'accepted', 'rejected', 'superseded'}
ATTEMPT_STATES = {'dispatching', 'received', 'completed', 'failed', 'uncertain'}
ENTRY_FIELDS = {'id', 'document_id', 'unit_id', 'source_text', 'target_text', 'speaker', 'revision'}
CONTEXT_FIELDS = {'id', 'engine', 'source_locale', 'target_locale', 'prompt_mode', 'prompt',
                  'characters', 'story_context', 'glossary', 'context_version', 'glossary_revision'}
PLAN_FIELDS = {'roles', 'timeout', 'technical_prompt', 'default_project_prompt','role_prompts','image_editors'}
ROLE_FIELDS = {'provider', 'model', 'version', 'implementation_hash'}


def invalid():
    raise PackageError('invalid', 'Invalid portable AI-team content')


def text(value, maximum, *, required=False):
    if (type(value) is not str or len(value) > maximum or '\x00' in value
            or required and not value.strip()):
        invalid()


def integer(value, minimum=0, maximum=9007199254740991):
    if type(value) is not int or not minimum <= value <= maximum:
        invalid()


def identity(value):
    if type(value) is not str or re.fullmatch('[0-9a-f]{32}', value) is None:
        invalid()


def validate_settings(value):
    try:
        team_settings(value)
    except ValueError:
        invalid()


def _upgrade_archived_settings(value, source_schema):
    """Explicit archived-schema migration; current API accepts no old shape."""
    value = deepcopy(value)
    if not 50 <= source_schema <= 56:
        return value
    if (type(value) is not dict or type(value.get('roles')) is not dict
            or set(value['roles']) != {'translator', 'proofreader', 'lore'}):
        invalid()
    if source_schema < 56:
        for role, row in value['roles'].items():
            if type(row) is not dict:
                invalid()
            if 'prompts' not in row:
                row['prompts'] = deepcopy(ROLE_PROMPTS[role])
    value['roles']['coordinator'] = defaults()['roles']['coordinator']
    validate_settings(value)
    return value


def upgrade_archived_metadata(value, source_schema):
    value = deepcopy(value)
    if '_ai_team' in value:
        value['_ai_team'] = _upgrade_archived_settings(value['_ai_team'], source_schema)
    return value


def upgrade_archived_sections(sections, source_schema):
    if 50 <= source_schema <= 56:
        for run in sections.get('ai_team_runs', []):
            run['settings'] = _upgrade_archived_settings(run['settings'], source_schema)
            # Do not add a coordinator provider or stage to historical execution.
            run['snapshot']['settings_revision'] = digest(run['settings'])
    if 50 <= source_schema <= 57:
        archived = set()
        for run in sections.get('ai_team_runs', []):
            if run['state'] == 'awaiting_review':
                run['state'] = 'imported'
                archived.add(run['id'])
        for table in ('ai_team_proposals', 'ai_team_graphic_proposals'):
            for row in sections.get(table, []):
                if 'execution' in row:
                    invalid()
                row['execution'] = None
                if row['run_id'] in archived and row['state'] == 'pending':
                    row['state'] = 'superseded'


EXECUTION_RESOURCES = dict(graphic='project_graphics', comment='project_graphic_comments',
    tag='project_graphic_tags', task='translator_tasks', version='project_graphic_versions')


def execution(value, row, sections):
    """Autonomous audit data is closed and carries no import execution authority."""
    if value is None:
        return
    from scriptneko.domain.graphic_actions import ACTION_NAMES
    if (type(value) is not dict or set(value) != {'decision','outcome','reason','role','operation_id','result_revision','results'}
            or value['decision'] not in {'accept','revise','escalate'}
            or value['outcome'] not in {'applied','unchanged','skipped'} or value['role'] != row['role']):
        invalid()
    if value['reason'] is not None:
        text(value['reason'], 64, required=True)
        if re.fullmatch('[a-z][a-z0-9_]{0,63}', value['reason']) is None:
            invalid()
    if value['operation_id'] is not None:
        text(value['operation_id'], 128, required=True)
        if re.fullmatch('[A-Za-z0-9_-]{16,128}', value['operation_id']) is None:
            invalid()
    if value['result_revision'] is not None:
        integer(value['result_revision'])
    if (value['outcome'] == 'skipped' and (value['operation_id'] is not None or value['result_revision'] is not None or value['results'])
            or value['outcome'] == 'applied' and value['operation_id'] is None):
        invalid()
    if row['state'] not in {'accepted','rejected','superseded'} or row['accepted_by'] is not None:
        invalid()
    refs = value['results']
    if type(refs) is not list or len(refs) > 10 or len(json_bytes(value)) > MAX_RESPONSE_BYTES:
        invalid()
    for ref in refs:
        if type(ref) is not dict or set(ref) != {'action','resource','id','revision'} or ref['action'] not in ACTION_NAMES or ref['resource'] not in EXECUTION_RESOURCES:
            invalid()
        if ref['revision'] is not None:
            integer(ref['revision'])
        if ref['id'] is not None:
            if ref['resource'] == 'task':
                integer(ref['id'], 1)
            else:
                identity(ref['id'])
            if ref['id'] not in {item['id'] for item in sections[EXECUTION_RESOURCES[ref['resource']]]}:
                invalid()


def portable_execution(value, conn, project_id):
    """Deleted result resources remain evidence without dangling portable IDs."""
    value = deepcopy(value)
    if value is not None:
        for ref in value['results']:
            table = EXECUTION_RESOURCES[ref['resource']]
            if ref['id'] is not None and not conn.execute('SELECT 1 FROM '+table+' WHERE id=? AND project_id=?', (ref['id'], project_id)).fetchone():
                ref['id'] = None
    return value


def portable_snapshot(value,*,workflow=False):
    if workflow:
        from .graphic_ai_workflow import portable_snapshot as portable_workflow
        return portable_workflow(value)
    value = deepcopy(value)
    plan = value.get('provider_plan') if isinstance(value, dict) else None
    if not isinstance(plan, dict) or set(plan) - PLAN_FIELDS or not isinstance(plan.get('roles'), dict):
        invalid()
    for role, settings in plan['roles'].items():
        if (role not in ROLES or not isinstance(settings, dict)
                or set(settings) - ROLE_FIELDS - {'settings','image_input'}):
            invalid()
        # Plugin installation settings are not portable project configuration.
        # Keep provider/model/version evidence, without arbitrary schema-owned
        # settings that a destination codec cannot classify as secret/nonsecret.
        plan['roles'][role] = {key: item for key, item in settings.items() if key in ROLE_FIELDS|{'image_input'}}
    return value


def diagnostics(value):
    if type(value) is not list or len(value) > 50:
        invalid()
    for item in value:
        if (type(item) is dict and {'code', 'severity'} <= set(item)
              and not set(item) - {'code', 'severity', 'message'}
              and type(item['severity']) is str
              and item['severity'] in {'info', 'warning', 'error'}):
            text(item['code'], 100, required=True)
            if 'message' in item:
                text(item['message'], 500, required=True)
        else:
            invalid()


def validate_snapshot(run, source, documents, live_entries):
    snapshot = run['snapshot']
    graphics=run['kind']=='graphics'
    selected='graphics' if graphics else 'entries'
    if (type(snapshot) is not dict or set(snapshot) !=
            ({selected, 'context', 'provider_plan', 'role_order', 'settings_revision'}|({'prepared_uploads'} if graphics else set()))
            or len(json_bytes(snapshot)) > MAX_INPUT_BYTES
            or type(snapshot[selected]) is not list
            or not 1 <= len(snapshot[selected]) <= (5 if graphics else MAX_ENTRIES)):
        invalid()
    entries = {}
    for graphic in snapshot.get('graphics',[]):
        if type(graphic) is not dict or graphic.get('graphic_id') in entries:invalid()
        identity(graphic.get('graphic_id'));integer(graphic.get('graphic_revision'))
        entries[graphic['graphic_id']]=graphic
    if graphics:
        prepared=snapshot['prepared_uploads']
        if type(prepared) is not list or len(prepared)>len(entries):invalid()
        found=set()
        for upload in prepared:
            if type(upload) is not dict or set(upload)!={'graphic_id','upload_id','filename','sha256','mime','width','height','size'} or upload['graphic_id'] not in entries or upload['graphic_id'] in found:invalid()
            found.add(upload['graphic_id']);identity(upload['upload_id']);text(upload['filename'],255,required=True)
            if type(upload['sha256']) is not str or not re.fullmatch('[a-f0-9]{64}',upload['sha256']) or upload['mime'] not in {'image/png','image/jpeg'}:invalid()
            integer(upload['width'],1,8192);integer(upload['height'],1,8192);integer(upload['size'],1,32*1024*1024)
    for entry in snapshot.get('entries',[]):
        if type(entry) is not dict or set(entry) != ENTRY_FIELDS:
            invalid()
        integer(entry['id'], 1)
        integer(entry['revision'])
        if entry['id'] in entries or entry['document_id'] != run['document_id']:
            invalid()
        for field in ('source_text', 'target_text', 'speaker'):
            text(entry[field], MAX_TEXT)
        text(entry['unit_id'], 1024, required=True)
        live = live_entries.get(entry['id'])
        if live is not None and live['document_id'] != run['document_id']:
            invalid()
        entries[entry['id']] = entry
    context = snapshot['context']
    if (type(context) is not dict or set(context) - CONTEXT_FIELDS
            or not {'id', 'source_locale', 'target_locale'} <= set(context)
            or context['id'] != source['project_id'] or (not graphics and run['document_id'] not in documents)):
        invalid()
    from scriptneko.languages import LanguagePair
    try:
        LanguagePair.from_metadata(context)
    except (ValueError, TypeError):
        invalid()
    for field, maximum in (('engine', 128), ('prompt', 1000000), ('story_context', 100000)):
        if field in context:
            text(context[field], maximum)
    if 'context_version' in context:
        integer(context['context_version'])
    if 'glossary_revision' in context and (type(context['glossary_revision']) is not str
            or re.fullmatch('[a-f0-9]{64}', context['glossary_revision']) is None):
        invalid()
    if 'prompt_mode' in context and context['prompt_mode'] not in {'default', 'custom'}:
        invalid()
    if 'characters' in context:
        from scriptneko.services.characters import validate_characters
        try:
            validate_characters(context['characters'])
        except ValueError:
            invalid()
    if 'glossary' in context:
        if type(context['glossary']) is not list or len(context['glossary']) > 10000:
            invalid()
        for term in context['glossary']:
            if type(term) is not dict or set(term) != {'term', 'trans'}:
                invalid()
            text(term['term'], 100000)
            text(term['trans'], 100000)
    plan = snapshot['provider_plan']
    if (type(plan) is not dict or set(plan) - PLAN_FIELDS
            or type(plan.get('roles')) is not dict or set(plan['roles']) - set(ROLES)):
        invalid()
    for roleplan in plan['roles'].values():
        if type(roleplan) is not dict or set(roleplan)-ROLE_FIELDS-{'image_input'} or not ROLE_FIELDS<=set(roleplan):
            invalid()
        text(roleplan['provider'], 64, required=True)
        text(roleplan['model'], 200)
        text(roleplan['version'], 128, required=True)
        if (re.fullmatch('[a-z][a-z0-9_-]{0,63}', roleplan['provider']) is None
                or type(roleplan['implementation_hash']) is not str
                or re.fullmatch('[0-9a-f]{64}', roleplan['implementation_hash']) is None):
            invalid()
        if 'image_input' in roleplan:
            capability=roleplan['image_input']
            from scriptneko.sdk import ImageInputCapability
            try:
                value=ImageInputCapability(**{key:capability[key] for key in ('max_images','max_bytes','max_edge','input_token_bound')})
                if value.public()!=capability:invalid()
            except (ValueError,TypeError,KeyError):invalid()
        if graphics and 'image_input' not in roleplan:invalid()
    expected=PLAN_FIELDS if graphics else PLAN_FIELDS-{'image_editors'}
    if plan['roles'] and set(plan) != expected:
        invalid()
    if 'image_editors' in plan:
        if type(plan['image_editors']) is not list or len(plan['image_editors'])>100:invalid()
        for editor in plan['image_editors']:
            if type(editor) is not dict or set(editor)-{'id','name','model_default','capability'} or not {'id','model_default','capability'}<=set(editor):invalid()
            text(editor['id'],64,required=True);text(editor['model_default'],256,required=True)
    if 'timeout' in plan and (type(plan['timeout']) not in (float, int) or not 0 < plan['timeout'] <= 120):
        invalid()
    for field in ('technical_prompt', 'default_project_prompt'):
        if field in plan:
            text(plan[field], MAX_INPUT_BYTES)
    prompts=plan.get('role_prompts')
    if type(prompts) is not dict or set(prompts)!=set(plan['roles']):invalid()
    for value in prompts.values():text(value,16000,required=True)
    order = snapshot['role_order']
    if (type(order) is not list or any(type(role) is not str for role in order)
            or len(set(order)) != len(order) or set(order) != set(plan['roles'])
            or order != [role for role in ROLES if role in plan['roles']]
            or type(snapshot['settings_revision']) is not str
            or re.fullmatch('[a-f0-9]{64}', snapshot['settings_revision']) is None):
        invalid()
    return entries


def results(value, entry_ids):
    if type(value) is not list or len(value) != len(entry_ids) or len(json_bytes(value)) > MAX_RESPONSE_BYTES:
        invalid()
    found = set()
    for row in value:
        if (type(row) is not dict or not {'entry_id', 'target_text', 'rationale'} <= set(row)
                or set(row) - {'entry_id', 'target_text', 'rationale', 'issues', 'verdict'}):
            invalid()
        integer(row['entry_id'], 1)
        if row['entry_id'] not in entry_ids or row['entry_id'] in found:
            invalid()
        found.add(row['entry_id'])
        text(row['target_text'], MAX_TEXT)
        text(row['rationale'], 8000)
        if 'issues' in row:
            if type(row['issues']) is not list or len(row['issues']) > 20:
                invalid()
            for issue in row['issues']:
                text(issue, 500, required=True)
        if 'verdict' in row and row['verdict'] not in {'accept', 'revise', 'escalate'}:
            invalid()


def validate_sections(sections, source):
    documents = {row['id']: row for row in sections['documents']}
    live_entries = {row['id']: row for row in sections['translator_editor_entries']}
    runs, snapshots = {}, {}
    for run in sections.get('ai_team_runs', []):
        identity(run['id'])
        if (run['project_id'] != source['project_id'] or run['state'] not in RUN_STATES
            or run['kind'] not in {'dialogues','graphics'} or (run['kind']=='graphics')!=(run['document_id'] is None)):
            invalid()
        from . import graphic_ai_workflow as workflow_contract
        if workflow_contract.is_workflow(run):
            workflow_contract.validate_settings(run['settings'])
            for field,maximum in (('next_role',len(workflow_contract.ROLES)),('calls_used',run['settings']['max_calls']),('tokens_used',20000000000),('revision',9007199254740991)):
                integer(run[field],0,maximum)
            if run['usage_known'] not in (0,1):invalid()
            integer(run['tokens_reserved'])
            snapshots[run['id']]=workflow_contract.validate_snapshot(run,source,sections)
            workflow_contract.validate_source(run,snapshots[run['id']])
            runs[run['id']]=run
            continue
        validate_settings(run['settings'])
        for field, maximum in (('next_role', len(ROLES)), ('calls_used', 20), ('tokens_used', 20000000000),
                               ('revision', 9007199254740991)):
            integer(run[field], 0, maximum)
        if run['usage_known'] not in (0, 1):
            invalid()
        integer(run['tokens_reserved'])
        provenance = run['source']
        if (type(provenance) is not dict or set(provenance) - {'channel', 'client_name'}
                or provenance.get('channel') not in {'internal', 'external', 'mcp', 'ai_assistant'}):
            invalid()
        if 'client_name' in provenance:
            text(provenance['client_name'], 200, required=True)
        snapshots[run['id']] = validate_snapshot(run, source, documents, live_entries)
        if run['next_role'] > len(run['snapshot']['role_order']):
            invalid()
        runs[run['id']] = run
    from . import ai_team_graphics as graphics_contract
    graphic_proposals=graphics_contract.validate_sections(sections,source,runs,snapshots)
    proposals, unique = {}, set()
    for row in sections.get('ai_team_proposals', []):
        identity(row['id'])
        if row['run_id'] not in runs or row['state'] not in PROPOSAL_STATES or row['role'] not in ROLES:
            invalid()
        run, entries = runs[row['run_id']], snapshots[row['run_id']]
        key = row['run_id'], row['entry_id']
        if (key in unique or row['entry_id'] not in entries or row['entry_id'] not in live_entries
                or row['document_id'] != run['document_id'] or row['project_id'] != run['project_id']
                or row['base_revision'] != entries[row['entry_id']]['revision']
                or row['source_text'] != entries[row['entry_id']]['source_text']
                or row['target_before'] != entries[row['entry_id']]['target_text']):
            invalid()
        unique.add(key)
        for field in ('base_revision', 'revision'):
            integer(row[field])
        for field in ('source_text', 'target_before', 'proposed_text'):
            text(row[field], MAX_TEXT)
        text(row['rationale'], 8000)
        diagnostics(row['diagnostics'])
        execution(row['execution'], row, sections)
        proposals[row['id']] = row
    numbers = set()
    for row in sections.get('ai_team_attempts', []):
        identity(row['id'])
        if row['run_id'] not in runs or row['state'] not in ATTEMPT_STATES:
            invalid()
        if workflow_contract.is_workflow(runs[row['run_id']]):
            workflow_contract.validate_attempt(row,runs[row['run_id']],snapshots[row['run_id']],sections)
            key=row['run_id'],row['number']
            if key in numbers:invalid()
            numbers.add(key)
            continue
        if row['role'] not in ROLES:invalid()
        integer(row['round'], 1, 3)
        integer(row['number'], 1, 20)
        integer(row['token_reservation'])
        key = row['run_id'], row['number']
        if key in numbers:
            invalid()
        numbers.add(key)
        if row['usage_tokens'] is not None:
            integer(row['usage_tokens'], 0, 1000000000)
        if row['request'] is not None:
            request = row['request']
            if type(request) is not dict or set(request) != {'system', 'user'} or len(json_bytes(request)) > MAX_INPUT_BYTES:
                invalid()
            for value in request.values():
                text(value, MAX_INPUT_BYTES)
        if row['response'] is not None:
            text(row['response'], MAX_RESPONSE_BYTES)
            if len(row['response'].encode('utf-8')) > MAX_RESPONSE_BYTES:
                invalid()
        if row['results'] is not None:
            if runs[row['run_id']]['kind']=='graphics':
                uploads={value['graphic_id']:value for value in runs[row['run_id']]['snapshot']['prepared_uploads']}
                selected=[graphic|({'prepared_upload':uploads[gid]} if gid in uploads else {}) for gid,graphic in snapshots[row['run_id']].items()]
                graphics_contract.results(row['results'],selected)
            else:results(row['results'], set(snapshots[row['run_id']]))
        if row['state'] == 'completed' and (row['results'] is None or row['response'] is None or row['request'] is None):
            invalid()
    tasks = {row['id']: row for row in sections['translator_tasks']}
    for row in sections.get('ai_team_task_origins', []):
        if row['run_id'] not in runs or row['proposal_id'] not in proposals or row['task_id'] not in tasks or row['role'] not in ROLES:
            invalid()
        proposal, task = proposals[row['proposal_id']], tasks[row['task_id']]
        if (proposal['run_id'] != row['run_id'] or task['document_id'] != proposal['document_id']
                or task['entry_id'] != proposal['entry_id']):
            invalid()
        text(row['provider'], 64)
        text(row['model'], 200)
    for row in sections.get('ai_team_graphic_task_origins',[]):
        proposal=graphic_proposals.get(row['proposal_id']);run=runs.get(row['run_id']);task=tasks.get(row['task_id'])
        if not proposal or not run or not task or proposal['run_id']!=run['id'] or row['role'] not in ROLES:invalid()
        if not any(link['graphic_id']==proposal['graphic_id'] and link['task_id']==row['task_id'] for link in sections['task_graphic_links']):invalid()
        text(row['provider'],64);text(row['model'],200)
    for name in TABLES:
        for row in sections.get(name, []):
            for field in ('created_at', 'updated_at', 'started_at', 'finished_at'):
                if field in row and row[field] is not None and (type(row[field]) not in (float, int) or row[field] < 0):
                    invalid()
            if row.get('error_code') is not None:
                text(row['error_code'], 64)
    from . import graphic_ai_workflow as workflow_contract
    workflow_contract.validate_checkpoints(sections,source,runs,snapshots)


def remap_json(table, field, value, maps, project_id):
    value = deepcopy(value)
    from . import graphic_ai_workflow as workflow_contract
    if table==workflow_contract.TABLE and field=='result':
        return workflow_contract.remap_result(value,maps)
    if table=='ai_team_runs' and field=='source' and value.get('workflow')=='graphics_localization':
        if value['scope']['kind']=='selected':value['scope']['graphic_ids']=[maps['project_graphics'][gid] for gid in value['scope']['graphic_ids']]
        return value
    if table=='ai_team_runs' and field=='snapshot' and set(value['provider_plan'])=={'roles','editor','timeout'}:
        return workflow_contract.remap_snapshot(value,maps,project_id)
    if table=='ai_team_attempts' and field=='request' and 'image_reference' in value:
        return workflow_contract.remap_request(value,maps)
    if table=='ai_team_attempts' and field=='results' and type(value) is dict:
        return value
    if table in {'ai_team_proposals','ai_team_graphic_proposals'} and field == 'execution':
        for ref in value['results']:
            if ref['id'] is not None:
                ref['id'] = maps[EXECUTION_RESOURCES[ref['resource']]][ref['id']]
    elif table == 'ai_team_runs' and field == 'snapshot':
        value['context']['id'] = project_id
        for entry in value.get('entries',[]):
            entry['id'] = maps['translator_editor_entries'][entry['id']]
            entry['document_id'] = maps['documents'][entry['document_id']]
        for character in value['context'].get('characters', []):
            character['id'] = maps['characters'][character['id']]
        if 'graphics' in value:
            from .ai_team_graphics import remap_evidence
            value['graphics']=[remap_evidence(item,maps) for item in value['graphics']]
            for upload in value['prepared_uploads']:upload['graphic_id']=maps['project_graphics'][upload['graphic_id']]
    elif table == 'ai_team_attempts' and field == 'results':
        for row in value:
            if 'graphic_id' in row:
                from .ai_team_graphics import remap_actions
                row['graphic_id']=maps['project_graphics'][row['graphic_id']]
                row['actions']=remap_actions(row['actions'],maps)
            else:row['entry_id'] = maps['translator_editor_entries'][row['entry_id']]
    elif table=='ai_team_graphic_proposals':
        from .ai_team_graphics import remap_evidence,remap_actions
        if field=='evidence':value=remap_evidence(value,maps)
        elif field=='actions':value=remap_actions(value,maps)
    return value
