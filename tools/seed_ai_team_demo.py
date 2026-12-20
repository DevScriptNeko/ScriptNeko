"""Offline, idempotent AI-team layout demo. No plugin loads or network calls.

The default previews a separate synthetic project. --apply requires exclusive
ownership of the data directory. Island and other projects are never copied,
translated or claimed; the source identity is only provenance in demo metadata.
"""
import argparse
from contextlib import closing
from copy import deepcopy
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'src')]

from scriptneko.adapters.editing import Editing
from scriptneko.adapters.persistence.ai_team import AiTeamRepository, AiTeamWork
from scriptneko.adapters.persistence.edits import EditUnitOfWork
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork, DocumentsRepository
from scriptneko.adapters.persistence.tasks import TasksWork
from scriptneko.adapters.project_creations import ProjectCreations
from scriptneko.adapters.recipe_store import RecipeStore
from scriptneko.adapters.task_attachment_archives import TaskAttachmentArchive
from scriptneko.bootstrap.locking import DataDirectoryLock
from scriptneko.bootstrap.settings import DataPaths
from scriptneko.domain.ai_team import defaults
from scriptneko.formats.builtins import default_registry
from scriptneko.paths import within
from scriptneko.services.ai_team import AiTeam
from scriptneko.services.edits import Actor, EditService
from scriptneko.services.glossary import Glossary
from scriptneko.services.project_configuration import ProjectConfiguration
from scriptneko.services.projects import ProjectsService
from scriptneko.services.recipes import Recipes, RecipeError
from scriptneko.services.tasks import Tasks

FOLDER = 'ai-team-demo-v2'
RECIPE = dict(schema_version=2,name='ScriptNeko AI team demo',description='Synthetic offline AI-team layout data',
    file_extension='.json',template_type='json',config={'mapping': {
        'records': [{'each': True}], 'id': {'mode': 'field', 'value': {'pointer': '/id'}},
        'sources': [{'pointer': '/source'}], 'targets': ['/target'],
        'speaker': {'pointer': '/speaker'}}})
SCENARIOS = ('escalated','completed','failed','uncertain')
LINES = (
    ('Mika','Good morning! Did you sleep well?','Dzień dobry! Dobrze spałeś?','Dzień dobry! Dobrze się wyspałeś?'),
    ('Ren','Keep the Star Compass safe.','Chroń gwiezdny kompas.','Chroń Gwiezdny Kompas.'),
    ('Narrator','The quiet street smelled of rain.','Cicha ulica pachniała deszczem.','Na cichej ulicy unosił się zapach deszczu.'),
    ('Aya','Wait for me by the old gate.','Poczekaj na mnie przy starej bramie.','Zaczekaj na mnie przy starej bramie.'),
    ('Mika','I still have {coins} coins.','Nadal mam monety.','Nadal mam {coins} monet.'),
)


def plan(paths, source_project_id, recipient):
    if not re.fullmatch('[a-f0-9]{32}',source_project_id) or not paths.database.is_file():
        raise ValueError('An existing canonical project and database are required')
    with closing(sqlite3.connect(paths.database.as_uri()+'?mode=ro',uri=True)) as connection:
        connection.row_factory=sqlite3.Row
        actor=connection.execute('SELECT id,role,is_active FROM translator_users WHERE username=?',(recipient,)).fetchone()
        source=connection.execute('SELECT id,metadata FROM projects WHERE id=?',(source_project_id,)).fetchone()
        if not actor or actor['role']!='admin' or not actor['is_active'] or not source or source['metadata'] is None:
            raise ValueError('An active administrator and active source project are required')
        existing=connection.execute('SELECT id,metadata FROM projects WHERE folder=?',(FOLDER,)).fetchone()
        if existing:
            metadata=json.loads(existing['metadata'] or '{}')
            if metadata.get('demo') is not True or metadata.get('_ai_demo')!={'version':2,'source_project_id':source_project_id,'actor_id':actor['id']}:
                raise ValueError('The reserved demo folder already belongs to other content')
        return dict(applied=False,source_project_id=source_project_id,actor_id=actor['id'],
            project_id=existing['id'] if existing else None,folder=FOLDER,name='Demo — Zespół AI',
            dialogue_count=20,scenarios=list(SCENARIOS),network_calls=0)


class DemoTeamRepository(AiTeamRepository):
    """A tool-only queue boundary: it cannot claim another project's paid work."""
    def __init__(self,connection,project_id):
        super().__init__(connection)
        self.project_id=project_id

    def queued(self):
        rows,_=self.page(self.project_id,50,0)
        return [row for row in reversed(rows) if row['state']=='queued']


class DemoTeamWork(AiTeamWork):
    def __init__(self,database,project_id,**options):
        super().__init__(database,**options)
        self.project_id=project_id

    def __enter__(self):
        super().__enter__()
        self.ai_team=DemoTeamRepository(self.connection,self.project_id)
        return self


class DemoTeam(AiTeam):
    def __init__(self,*args,demo_project_id,**options):
        super().__init__(*args,**options)
        self.demo_project_id=demo_project_id

    def recover(self,*,interrupted=False):
        # The demonstration must not recover real interrupted/expired workers.
        return super().recover(interrupted=interrupted,project_id=self.demo_project_id)


def fake_plan(saved,context):
    return dict(roles={role:dict(provider='demo_offline',model='Synthetic layout fixture',version='1',
        implementation_hash=sha256(b'ScriptNeko offline demo v1').hexdigest(),settings={})
        for role,configuration in saved['roles'].items() if configuration['enabled']},
        timeout=10,technical_prompt='Return JSON proposals with exact entry IDs and preserve placeholders.',
        default_project_prompt='Translate from English into Polish with natural dialogue and consistent terminology.',
        role_prompts={role:row['prompts'][context['kind']] for role,row in saved['roles'].items() if row['enabled']})


def operation(*parts):
    return sha256(('ai-layout-demo-v1:'+':'.join(map(str,parts))).encode()).hexdigest()


def seed_demo(data_dir, source_project_id, recipient='admin', *, apply=False):
    paths=DataPaths.select(data_dir,environ={})
    preview=plan(paths,source_project_id,recipient)
    if not apply:
        return preview
    with DataDirectoryLock(paths.root):
        preview=plan(paths,source_project_id,recipient)
        project_work=partial(ProjectsUnitOfWork,paths.database)
        project_creations=ProjectCreations(paths.projects,project_work,lambda *_:None)
        projects=ProjectsService(project_work,project_creations)
        store=RecipeStore(paths.templates,default_registry())
        recipes=Recipes(project_work,store,store.registry,lambda:None)
        try:
            saved_recipe=store.get(RECIPE['name'])
            if saved_recipe['template']!=RECIPE:
                raise ValueError('The reserved demo recipe already contains other content')
        except RecipeError as error:
            if error.code!='not_found':
                raise
            recipes.execute(preview['actor_id'],dict(recipe=deepcopy(RECIPE),revision=None,operation_id=operation('recipe')))
        pid=preview['project_id']
        if pid is None:
            pid=projects.create(preview['actor_id'],dict(folder=FOLDER,name=preview['name'],templates=[RECIPE['name']],
                engine='',demo=True,_ai_demo={'version':2,'source_project_id':source_project_id,'actor_id':preview['actor_id']}))['id']
        edit_work=partial(EditUnitOfWork,paths.database)
        edits=EditService(edit_work)
        editing=Editing(edit_work,edits,lambda *_:None)
        configuration=ProjectConfiguration(project_work,lambda *_:None,lambda *_:[],lambda:'Translate naturally.',lambda *_:None,Glossary(project_work))
        tasks=Tasks(partial(TasksWork,paths.database),archives=TaskAttachmentArchive())
        team=DemoTeam(partial(DemoTeamWork,paths.database,pid),configuration,fake_plan,edits,tasks,demo_project_id=pid)
        actor=Actor(preview['actor_id'])
        saved=team.configuration(actor.user_id,pid)
        desired=defaults() | dict(enabled=True,preset='full_localization')
        desired['roles']={role:row|dict(enabled=True,provider='demo_offline',model='Synthetic layout fixture') for role,row in desired['roles'].items()}
        if saved['settings']!=desired:
            team.configure(actor.user_id,pid,dict(settings=desired,revision=saved['revision'],operation_id=operation(pid,'configuration')))
        runs=[]
        for ordinal,scenario in enumerate(SCENARIOS,1):
            file_key=f'{ordinal:02d}-{scenario}.json'
            raw=[dict(id=f'{scenario}-{i+1}',speaker=person,source=source,target=target) for i,(person,source,target,_) in enumerate(LINES)]
            file_path=within(paths.projects,FOLDER,file_key)
            content=(json.dumps(raw,ensure_ascii=False,indent=2)+'\n').encode()
            if file_path.exists():
                if file_path.is_symlink() or file_path.is_junction():
                    raise ValueError('A demo file cannot be a link')
                # A user may have reviewed/exported demo translations. The tool
                # preserves their source files and never refills target text.
            else:
                with file_path.open('xb') as stream:
                    stream.write(content)
            with project_work(write=True) as work:
                document_id=DocumentsRepository(work.connection).ensure(pid,file_key)
                work.commit()
            editing.import_units(actor,pid,document_id,[dict(unit_id=row['id'],speaker=row['speaker'],source_text=row['source'],target_text=row['target'],order=i) for i,row in enumerate(raw)])
            entries=editing.entries(pid,document_id)
            with team.work() as work:
                existing=[row for row in work.ai_team.page(pid,50,0)[0] if row['document_id']==document_id]
            if len(existing)>1:
                raise ValueError('The demo document has additional user runs; no content will be replaced')
            if existing:
                run=team.public_run(existing[0])
            else:
                saved=team.configuration(actor.user_id,pid)
                run=team.start(actor.user_id,pid,dict(kind='dialogues',document_id=document_id,entry_ids=[row['id'] for row in entries],
                    config_revision=saved['revision'],operation_id=operation(pid,scenario,'start'),confirm_cost=True))['run']
            # All dispatches below are synthetic local captures. No production
            # provider object exists and no model callback can be reached.
            while run['state'] in {'queued','running'}:
                owner='offline-demo-'+uuid4().hex
                claimed=team.claim(owner)
                if claimed is None or claimed['run']['id']!=run['id']:
                    raise ValueError('Unexpected demo queue state; no other project can be claimed')
                attempt=claimed['attempt']; rid=run['id']
                team.capture_request(rid,attempt['id'],owner,'[DEMO, OFFLINE] '+claimed['run']['snapshot']['provider_plan']['default_project_prompt'],
                    json.dumps([dict(entry_id=row['id'],speaker=row['speaker'],source=row['source_text'],translation=row.get('candidate_text','')) for row in claimed['entries']],ensure_ascii=False))
                if scenario in {'failed','uncertain'}:
                    team.fail_attempt(rid,attempt['id'],owner,'response_invalid' if scenario=='failed' else 'uncertain',uncertain=scenario=='uncertain')
                else:
                    proposals=[dict(entry_id=row['id'],target_text=LINES[index][3],rationale='[DEMO] Improved natural wording and consistent terminology.',
                        issues=['[DEMO] Unresolved character context.'] if scenario=='escalated' and index==4 else [],verdict='escalate' if scenario=='escalated' and index==4 else 'revise') for index,row in enumerate(claimed['entries'])]
                    team.capture_response(rid,attempt['id'],owner,json.dumps({'proposals':proposals},ensure_ascii=False),420+attempt['number']*30)
                    team.complete_attempt(rid,attempt['id'],owner,proposals)
                run=team.read(actor.user_id,pid,rid)['run']
            if scenario=='escalated':
                detail=team.read(actor.user_id,pid,run['id'])
                if detail['proposals']:
                    proposal=detail['proposals'][-1]
                    team.task(actor,pid,proposal['id'],dict(operation_id=operation(pid,'placeholder-task')))
            runs.append(dict(id=run['id'],scenario=scenario,state=run['state'],document_id=document_id))
        return preview | dict(applied=True,project_id=pid,runs=runs,network_calls=0,
            url=f'/editor/{FOLDER}/?project_id={pid}#tab=translator')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir',required=True)
    parser.add_argument('--project-id',required=True,help='Existing project ID used only for provenance')
    parser.add_argument('--recipient',default='admin',help='Existing administrator account')
    parser.add_argument('--apply',action='store_true',help='Seed only while the server is stopped')
    args=parser.parse_args(argv)
    try:
        print(json.dumps(seed_demo(args.data_dir,args.project_id,args.recipient,apply=args.apply),ensure_ascii=False,indent=2))
    except (ValueError,RuntimeError,sqlite3.Error) as error:
        parser.error(str(error))


if __name__=='__main__':
    main()
