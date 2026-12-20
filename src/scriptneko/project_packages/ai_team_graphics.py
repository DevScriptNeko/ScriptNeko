"""Closed typed historical graphics proposals; import never resumes AI work."""
from copy import deepcopy

from scriptneko.domain.ai_team import digest
from scriptneko.domain.graphic_actions import validate as validate_action
from scriptneko.domain.ai_team_graphics_protocol import validate_graphic_results
from scriptneko.services.edits import EditError
from .archive import PackageError,json_bytes

EVIDENCE_FIELDS={'graphic_id','locale','graphic_revision','tag_revision','current_source_version_id','source_sha256',
    'metadata','localization','tags','comments','comments_total','comments_digest','task_links',
    'tag_catalog','tag_catalog_total','tag_catalog_digest','versions','digest'}
REFERENCES={'graphic_id':'project_graphics','version_id':'project_graphic_versions','current_source_version_id':'project_graphic_versions',
    'source_version_id':'project_graphic_versions','expected_source_version_id':'project_graphic_versions',
    'current_version_id':'project_graphic_versions','approved_version_id':'project_graphic_versions',
    'comment_id':'project_graphic_comments','task_id':'translator_tasks'}


def invalid():raise PackageError('invalid','Invalid portable AI graphics evidence')


def results(value,graphics):
    try:return validate_graphic_results(value,graphics,validate_action)
    except EditError:invalid()


def validate_evidence(value,sections):
    if type(value) is not dict or set(value)!=EVIDENCE_FIELDS or len(json_bytes(value))>512*1024:invalid()
    if value['digest']!=digest({key:item for key,item in value.items() if key!='digest'}):invalid()
    assets={row['id']:row for row in sections['project_graphics']}
    versions={row['id']:row for row in sections['project_graphic_versions']}
    comments={row['id']:row for row in sections['project_graphic_comments']}
    tags={row['id']:row for row in sections['project_graphic_tags']}
    gid=value['graphic_id']
    if gid not in assets:invalid()
    if type(value['metadata']) is not dict or set(value['metadata'])!={'name','game_path','description','category','source_text','assigned_to','archived','purged'}:invalid()
    localized=value['localization']
    if type(localized) is not dict or set(localized)!={'locale','revision','target_text','notes','status','current_version_id','approved_version_id'}:invalid()
    for vid in (value['current_source_version_id'],localized['current_version_id'],localized['approved_version_id']):
        if vid is not None and (vid not in versions or versions[vid]['graphic_id']!=gid):invalid()
    for row in value['versions']:
        if type(row) is not dict or set(row)!={'id','sha256','kind','locale','source_version_id','review_state','review_revision','purged'}:invalid()
        if row['id'] not in versions or versions[row['id']]['graphic_id']!=gid or row['sha256']!=versions[row['id']]['sha256']:invalid()
        if row['source_version_id'] is not None and row['source_version_id'] not in versions:invalid()
    for row in value['comments']:
        if type(row) is not dict or set(row)!={'id','revision','version_id','body','user_id','body_truncated'}:invalid()
        if row['id'] not in comments or comments[row['id']]['graphic_id']!=gid:invalid()
    for row in value['tags']+value['tag_catalog']:
        if type(row) is not dict or set(row)-{'id','name','color','revision'} or not {'id','name','color'}<=set(row):invalid()
        if row['id'] not in tags:invalid()
    for row in value['task_links']:
        if type(row) is not dict or set(row)!={'id','task_id','version_id','comment_id','revision'}:invalid()
        if type(row['task_id']) is not int or not 0<row['task_id']<=9007199254740991:invalid()
        if row['version_id'] is not None and row['version_id'] not in versions:invalid()
        if row['comment_id'] is not None and row['comment_id'] not in comments:invalid()


def validate_sections(sections,source,runs,snapshots):
    from .graphic_ai_workflow import is_workflow
    for run in runs.values():
        if run['kind']=='graphics' and not is_workflow(run):
            for evidence in snapshots[run['id']].values():validate_evidence(evidence,sections)
    selected=set()
    for row in sections.get('ai_team_run_graphics',[]):
        run=runs.get(row['run_id']);key=(row['run_id'],row['graphic_id'])
        if key in selected or not run or run['kind']!='graphics' or row['graphic_id'] not in snapshots[run['id']]:invalid()
        selected.add(key)
    expected={(run['id'],gid) for run in runs.values() if run['kind']=='graphics' for gid in snapshots[run['id']]}
    if selected!=expected:invalid()
    proposals={};unique=set()
    for row in sections.get('ai_team_graphic_proposals',[]):
        run=runs.get(row['run_id']);key=(row['run_id'],row['graphic_id'])
        if not run or run['kind']!='graphics' or key in unique or row['graphic_id'] not in snapshots[run['id']]:invalid()
        unique.add(key)
        frozen=snapshots[run['id']][row['graphic_id']]
        if row['project_id']!=source['project_id'] or row['evidence']!=frozen or row['base_revision']!=frozen['graphic_revision']:invalid()
        from .ai_team import identity,integer,text,diagnostics,execution,PROPOSAL_STATES,ROLES
        identity(row['id']);integer(row['revision']);text(row['rationale'],8000);diagnostics(row['diagnostics'])
        execution(row['execution'],row,sections)
        if row['state'] not in PROPOSAL_STATES or row['role'] not in ROLES:invalid()
        upload=next((item for item in run['snapshot']['prepared_uploads'] if item['graphic_id']==row['graphic_id']),None)
        results([dict(graphic_id=row['graphic_id'],actions=row['actions'],rationale=row['rationale'],issues=[],verdict='revise')],[frozen|({'prepared_upload':upload} if upload else {})])
        proposals[row['id']]=row
    return proposals


def remap_actions(actions,maps):
    values=deepcopy(actions)
    for action in values:
        args=action['arguments']
        for field,table in REFERENCES.items():
            if args.get(field) is not None:
                args[field]=maps[table][args[field]]
        if 'tag_ids' in args:args['tag_ids']=[maps['project_graphic_tags'][gid] for gid in args['tag_ids']]
    return values


def remap_evidence(evidence,maps):
    value=deepcopy(evidence)
    for field,table in REFERENCES.items():
        if value.get(field) is not None:value[field]=maps[table][value[field]]
    for field in ('current_version_id','approved_version_id'):
        if value['localization'][field] is not None:value['localization'][field]=maps['project_graphic_versions'][value['localization'][field]]
    for row in value['versions']:
        row['id']=maps['project_graphic_versions'][row['id']]
        if row['source_version_id'] is not None:row['source_version_id']=maps['project_graphic_versions'][row['source_version_id']]
    for row in value['comments']:
        row['id']=maps['project_graphic_comments'][row['id']]
        if row['version_id'] is not None:row['version_id']=maps['project_graphic_versions'][row['version_id']]
    for row in value['tags']+value['tag_catalog']:row['id']=maps['project_graphic_tags'][row['id']]
    for row in value['task_links']:
        row['id']=maps['task_graphic_links'][row['id']]
        for field in ('task_id','version_id','comment_id'):
            if row[field] is not None:row[field]=maps[REFERENCES[field]][row[field]]
    value['digest']=digest({key:item for key,item in value.items() if key!='digest'})
    return value
