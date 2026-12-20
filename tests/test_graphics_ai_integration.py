"""Canonical SQLite graphics facts, approval, budgets and private image journals."""
from copy import deepcopy
from functools import partial
from io import BytesIO
import json
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from jsonschema import Draft202012Validator

import test_plugin_app as fixture
import test_project_graphics as graphics_fixture
import test_ai_assistant as assistant_fixture
from scriptneko.adapters.persistence.ai_assistant import AiAssistantWork
from scriptneko.adapters.ai_assistant_runner import AiAssistantRunner
from scriptneko.services.ai_assistant import AiAssistant
from scriptneko.services.graphics_ai import GraphicsAI
from scriptneko.services.edits import Actor,EditError
from scriptneko.services.mcp_graphics import McpGraphics
from scriptneko.services.mcp_workspace import MCPWorkspaceError
from scriptneko.services.project_graphics import ProjectGraphics
from scriptneko.adapters.persistence.project_graphics import ProjectGraphicsRepository
from scriptneko.adapters.persistence.mcp_mutation_work import guarded_work
from scriptneko.sdk import ImageInputCapability
from scriptneko.adapters.provider_images import prepare_provider_image


class VisionProvider(assistant_fixture.Provider):
    def prepare(self,provider,model):
        return super().prepare(provider,model)|dict(image_input=ImageInputCapability(input_token_bound=32768).public())


class GraphicsAssistantIntegrationTests(fixture.AppTestCase):
    def setUp(self):
        graphics_fixture.GraphicsTests.setUp(self)
        self.graphics_service=self.service
        self.created=graphics_fixture.GraphicsTests.create(self)
        self.gid=self.created['graphic']['id'];self.vid=self.created['version']['id']
        self.facts=GraphicsAI(self.graphics_service,prepare_provider_image)
        self.provider=VisionProvider()
        self.service=AiAssistant(partial(AiAssistantWork,self.runtime.paths.database),self.runtime.project_configuration,
            self.provider,lambda:True,graphics=self.facts,clock=lambda:1791806400.)
        self.runner=AiAssistantRunner(SimpleNamespace(closing=Event()),self.service,self.provider)

    def body(self,**changes):
        return dict(operation_id=uuid4().hex,message='Review the menu graphic',provider='fixture',model='fake',confirm_cost=True)|changes

    def proposal(self):
        saved=self.facts.read(1,self.project,dict(name='graphic_details',graphic_id=self.gid))['graphic']
        return dict(name='update_graphic_text',arguments=dict(graphic_id=self.gid,locale='pl',expected_revision=saved['localization']['revision'],expected_graphic_revision=saved['revision'],expected_source_version_id=saved['current_source_version_id'],target_text='Rozpocznij grę'),rationale='Natural menu wording')

    def completed(self):
        turn=self.service.start(1,self.project,self.body(graphic_image=dict(graphic_id=self.gid,version_id=self.vid)))['turn']
        self.provider.responses=[assistant_fixture.answer(graphics_actions=[self.proposal()])]
        self.runner.run_once()
        result=self.service.read(1,self.project,turn['id'])
        self.assertEqual(result['turn']['state'],'completed',result['turn']['error_code'])
        return result

    def test_image_is_exact_selected_version_private_restartable_and_budgeted(self):
        result=self.completed();turn=result['turn']
        self.assertEqual(turn['facts']['selected_graphic']['image_evidence']['version_id'],self.vid)
        self.assertNotIn('data',turn['facts']['selected_graphic']['image_evidence'])
        with self.service.work() as work:
            saved=work.assistant.turn(1,self.project,turn['id'])
            image=self.facts.image(saved['context']['_graphic_image'])
            self.assertTrue(image.data.startswith(b'\xff\xd8'))
            reservation=work.connection.execute('SELECT reserved_tokens FROM ai_assistant_token_reservations WHERE exchange_id=?',(result['exchanges'][0]['id'],)).fetchone()
            self.assertGreaterEqual(reservation['reserved_tokens'],32768+2048+4096)
        self.assertNotIn(saved['context']['_graphic_image']['data'],json.dumps(result))
        self.assertEqual(turn['graphics_actions'][0]['arguments']['target_text'],'Rozpocznij grę')
        schema=json.loads((fixture.ROOT/'schemas/ai-assistant.openapi.json').read_text(encoding='utf8'))
        reference={'$ref':'#/components/schemas/Turn',**{key:schema[key] for key in ('components',)}}
        Draft202012Validator(reference).validate(turn)

    def test_approved_text_write_is_atomic_idempotent_and_preserves_original_image(self):
        result=self.completed();turn=result['turn'];op=uuid4().hex
        command=dict(operation_id=op,action_indexes=[0],confirm=True)
        receipt=self.service.apply_graphics(1,self.project,turn['id'],command)
        self.assertEqual(self.service.apply_graphics(1,self.project,turn['id'],command),receipt)
        current=self.graphics_service.read(self.admin,self.project,self.gid)['graphic']
        self.assertEqual(current['localization']['target_text'],'Rozpocznij grę')
        self.assertEqual(self.graphics_service.image(self.admin,self.project,self.gid,self.vid,'download')[0],self.red)
        self.assertEqual(current['localization']['status'],'not_started')
        with self.service.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_activity WHERE graphic_id=? AND action=?',(self.gid,'localization_text_updated')).fetchone()[0],1)
        with self.assertRaises(EditError):self.service.apply_graphics(1,self.project,turn['id'],dict(command,operation_id=uuid4().hex))

    def test_source_or_manual_text_change_conflicts_without_private_success_receipt(self):
        result=self.completed();turn=result['turn']
        self.graphics_service.localization(self.admin,self.project,self.gid,'pl',dict(operation_id=uuid4().hex,expected_revision=0,target_text='Ręczne tłumaczenie'))
        op=uuid4().hex
        with self.assertRaises(EditError) as error:self.service.apply_graphics(1,self.project,turn['id'],dict(operation_id=op,action_indexes=[0],confirm=True))
        self.assertEqual(error.exception.code,'conflict')
        with self.service.work() as work:self.assertIsNone(work.assistant.operation(1,op))
        self.assertEqual(self.graphics_service.read(self.admin,self.project,self.gid)['graphic']['localization']['target_text'],'Ręczne tłumaczenie')

    def test_disabled_graphics_cannot_leak_history_replay_or_next_paid_dispatch(self):
        body=self.body(graphic_image=dict(graphic_id=self.gid,version_id=self.vid))
        turn=self.service.start(1,self.project,body)['turn']
        fixture.set_project_features('Fixture',allow_graphics=False)
        self.assertEqual(self.service.page(1,self.project)['total'],0)
        with self.assertRaises(EditError):self.service.read(1,self.project,turn['id'])
        with self.assertRaises(EditError):self.service.start(1,self.project,body)
        self.provider.responses=[assistant_fixture.answer()]
        self.runner.run_once()
        self.assertEqual(self.provider.calls,[])
        with self.service.work() as work:self.assertEqual(work.assistant.turn(1,self.project,turn['id'])['state'],'failed')

    def test_actual_tool_round_reads_graphic_comments_and_versions_without_writes(self):
        self.graphics_service.add_comment(self.admin,self.project,self.gid,dict(operation_id=uuid4().hex,body='Keep the logo original.',version_id=self.vid))
        turn=self.service.start(1,self.project,self.body())['turn']
        self.provider.responses=[json.dumps(dict(type='tools',requests=[dict(name='graphic_details',graphic_id=self.gid)])),assistant_fixture.answer('The project comment says to keep the logo original.')]
        self.runner.run_once();saved=self.service.read(1,self.project,turn['id'])['turn']
        self.assertEqual(saved['state'],'completed',saved['error_code'])
        self.assertEqual(saved['facts']['graphic_details']['comments'][0]['body'],'Keep the logo original.')
        self.assertEqual(saved['facts']['graphic_details']['versions'][0]['id'],self.vid)

    def test_unknown_image_call_keeps_reservation_after_erasing_private_history(self):
        turn=self.service.start(1,self.project,self.body(graphic_image=dict(graphic_id=self.gid,version_id=self.vid)))['turn']
        self.provider.responses=[TimeoutError('Synthetic lost response')];self.runner.run_once()
        usage=self.service.budget(1,self.project)['account']['used'];self.assertGreaterEqual(usage['retained_tokens'],32768)
        self.service.cancel(1,self.project,turn['id'],dict(operation_id=uuid4().hex))
        self.service.clear(1,self.project,dict(operation_id=uuid4().hex))
        self.assertEqual(self.service.budget(1,self.project)['account']['used']['retained_tokens'],usage['retained_tokens'])

    def test_ai_chat_grant_does_not_grant_graphic_edit_authority(self):
        self.runtime.projects.assign(1,self.project,2,roles=['translator'])
        member=next(row for row in self.runtime.projects.members(1,self.project) if row['id']==2)
        self.runtime.projects.set_ai_chat(1,self.project,2,dict(operation_id=uuid4().hex,revision=member['ai_chat_revision'],allow_ai_chat=True,limits=member['ai_chat_limits']))
        self.assertTrue(self.service.configuration_read(2,self.project)['supports_graphics'])
        self.assertFalse(self.service.configuration_read(2,self.project)['graphics_capabilities']['can_edit'])
        turn=self.service.start(2,self.project,self.body(graphic_image=dict(graphic_id=self.gid,version_id=self.vid)))['turn']
        self.provider.responses=[assistant_fixture.answer(graphics_actions=[self.proposal()])];self.runner.run_once()
        with self.assertRaises(EditError) as error:self.service.apply_graphics(2,self.project,turn['id'],dict(operation_id=uuid4().hex,action_indexes=[0],confirm=True))
        self.assertEqual(error.exception.code,'role_forbidden')
        self.assertIsNone(self.graphics_service.read(self.admin,self.project,self.gid)['graphic']['localization'])

    def test_multiselect_conflict_rolls_back_first_localization_and_all_receipts(self):
        other=self.graphics_service.import_asset(self.admin,self.project,dict(operation_id=uuid4().hex,name='Another menu',source_text='Load game'),BytesIO(self.red),'other.png')['graphic']
        second=other['id']
        value=self.facts.read(1,self.project,dict(name='graphic_details',graphic_id=second))['graphic']
        second_proposal=dict(name='update_graphic_text',arguments=dict(graphic_id=second,locale='pl',expected_revision=0,expected_graphic_revision=value['revision'],expected_source_version_id=value['current_source_version_id'],target_text='Wczytaj grę'),rationale='Menu localization')
        turn=self.service.start(1,self.project,self.body())['turn']
        self.provider.responses=[json.dumps(dict(type='tools',requests=[dict(name='list_graphics',limit=10)])),assistant_fixture.answer(graphics_actions=[self.proposal(),second_proposal])]
        self.runner.run_once();self.assertEqual(self.service.read(1,self.project,turn['id'])['turn']['state'],'completed')
        self.graphics_service.localization(self.admin,self.project,second,'pl',dict(operation_id=uuid4().hex,expected_revision=0,target_text='A newer human version'))
        self.events.clear();op=uuid4().hex
        with self.assertRaises(EditError) as error:self.service.apply_graphics(1,self.project,turn['id'],dict(operation_id=op,action_indexes=[0,1],confirm=True))
        self.assertEqual(error.exception.code,'conflict');self.assertEqual(self.events,[])
        self.assertIsNone(self.graphics_service.read(self.admin,self.project,self.gid)['graphic']['localization'])
        with self.service.work() as work:
            self.assertIsNone(work.assistant.operation(1,op))
            self.assertEqual(work.connection.execute("SELECT count(*) FROM project_graphic_activity WHERE graphic_id=? AND action='localization_text_updated'",(self.gid,)).fetchone()[0],0)

    def test_mcp_write_uses_canonical_graphic_roles_source_cas_and_exact_replay(self):
        principal=SimpleNamespace(user_id=1,project_ids=(self.project,),scopes=('scriptneko:read','scriptneko:write'))
        mcp=McpGraphics(self.graphics_service,lambda *_:self.graphics_service,lambda value:value,prepare_image=prepare_provider_image)
        original=self.graphics_service.read(self.admin,self.project,self.gid)['graphic']
        command=dict(project_id=self.project,graphic_id=self.gid,operation_id=uuid4().hex,locale='pl',expected_revision=0,
                     expected_graphic_revision=original['revision'],expected_source_version_id=self.vid,target_text='Uruchom grę')
        receipt=mcp.invoke('update_graphic_text',command,principal)
        self.assertEqual(mcp.invoke('update_graphic_text',command,principal),receipt)
        self.assertEqual(receipt['revision'],1)
        comment=dict(project_id=self.project,graphic_id=self.gid,operation_id=uuid4().hex,body='Check the small text',version_id=self.vid)
        receipt=mcp.invoke('add_graphic_comment',comment,principal)
        self.assertEqual(mcp.invoke('add_graphic_comment',comment,principal),receipt)
        self.assertEqual(self.graphics_service.comments(self.admin,self.project,self.gid)['total'],1)

    def test_model_capability_http_is_authorized_bounded_secret_free_and_unpaid(self):
        self.runtime.ai_assistant=self.service
        client=self.runtime.app.test_client();fixture.authenticate(client)
        base='/api/v1/projects/'+self.project+'/ai-assistant/model'
        value=client.get(base+'?provider=fixture&model=fake')
        self.assertEqual(value.status_code,200,value.json)
        self.assertEqual(value.json['image_input']['input_token_bound'],32768)
        self.assertNotIn('settings',value.json)
        self.assertEqual(value.headers['Cache-Control'],'no-store')
        for query in ('?provider=fixture&provider=fixture','?provider=fixture&actor_id=2','?provider=fixture&model='+'x'*201,''):
            self.assertEqual(client.get(base+query).status_code,400)
        anonymous=self.runtime.app.test_client();self.assertEqual(anonymous.get(base+'?provider=fixture').status_code,401)
        self.assertEqual(self.provider.calls,[])
        self.assertEqual(self.service.budget(1,self.project)['account']['used']['daily_tokens'],0)

    def test_mcp_graphic_task_creates_normal_task_with_exact_version_comment_and_replay(self):
        comment=self.graphics_service.add_comment(self.admin,self.project,self.gid,dict(operation_id=uuid4().hex,body='Localize the menu',version_id=self.vid))['comment']
        principal=SimpleNamespace(user_id=1,project_ids=(self.project,),scopes=('scriptneko:read','scriptneko:write'))
        mcp=McpGraphics(self.graphics_service,lambda *_:self.graphics_service,lambda value:value,prepare_image=prepare_provider_image)
        command=dict(project_id=self.project,graphic_id=self.gid,operation_id=uuid4().hex,version_id=self.vid,comment_id=comment['id'],
                     task=dict(title='Localize menu graphic',body='Keep the original dimensions',category='translation',assigned_to=2,labels=['menu'],priority='high'))
        receipt=mcp.invoke('create_graphic_task',command,principal)
        self.assertEqual(mcp.invoke('create_graphic_task',command,principal),receipt)
        spec=next(item for item in mcp.tools if item['name']=='create_graphic_task')
        Draft202012Validator(spec['inputSchema']).validate(command)
        Draft202012Validator(spec['outputSchema']).validate(receipt)
        link=self.graphics_service.task_links(self.admin,self.project,self.gid)['tasks'][0]
        self.assertEqual(link['task_id'],receipt['task_id'])
        self.assertEqual(link['version_id'],self.vid);self.assertEqual(link['comment_id'],comment['id'])
        with self.graphics_service.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM translator_tasks').fetchone()[0],1)
            task=work.tasks.get(self.project,receipt['task_id'])
            self.assertEqual(task['title'],'Localize menu graphic');self.assertEqual(task['kind'],'task')
            self.assertEqual(task['assigned_to'],2)
        with self.assertRaises(MCPWorkspaceError) as error:
            mcp.invoke('create_graphic_task',dict(command,task=dict(title='Changed intent')),principal)
        self.assertEqual(error.exception.code,'operation_conflict')

    def test_mcp_graphic_task_cannot_expand_scope_or_forge_context(self):
        principal=SimpleNamespace(user_id=1,project_ids=(self.project,),scopes=('scriptneko:read','scriptneko:write'))
        mcp=McpGraphics(self.graphics_service,lambda *_:self.graphics_service,lambda value:value,prepare_image=prepare_provider_image)
        command=dict(project_id=self.project,graphic_id=self.gid,operation_id=uuid4().hex,task=dict(title='Denied task'))
        reader=SimpleNamespace(user_id=1,project_ids=(self.project,),scopes=('scriptneko:read',))
        cases=[(command,reader,'insufficient_scope'),(dict(command,project_id=uuid4().hex),principal,'forbidden'),
               (dict(command,version_id=uuid4().hex),principal,'not_found'),(dict(command,comment_id=uuid4().hex),principal,'not_found'),
               (dict(command,task=dict(title='Denied',actor_id=2)),principal,'invalid'),
               (dict(command,task=dict(title='Denied',entry_id=1)),principal,'invalid')]
        for body,actor,code in cases:
            with self.subTest(code=code,fields=tuple(body)),self.assertRaises(MCPWorkspaceError) as error:
                mcp.invoke('create_graphic_task',body,actor)
            self.assertEqual(error.exception.code,code)
        fixture.set_project_features('Fixture',allow_graphics=False)
        with self.assertRaises(MCPWorkspaceError):mcp.invoke('create_graphic_task',command,principal)
        with self.graphics_service.work() as work:
            for table in ('translator_tasks','task_operations','task_graphic_links'):
                self.assertEqual(work.connection.execute('SELECT count(*) FROM '+table).fetchone()[0],0,table)

    def test_mcp_graphic_task_rolls_back_full_command_on_link_failure_and_commit_deadline(self):
        principal=SimpleNamespace(user_id=1,project_ids=(self.project,),scopes=('scriptneko:read','scriptneko:write'))
        original=ProjectGraphicsRepository.activity
        def fail(repo,actor,pid,gid,action,changes,version_id=None):
            if action=='task_linked':raise RuntimeError('Synthetic failure after task insertion')
            return original(repo,actor,pid,gid,action,changes,version_id)
        checked=[]
        oauth=SimpleNamespace(authorize_in_work=lambda *args,**kwargs:checked.append(kwargs['required_scope']))
        def factory(current,pid,deadline):
            self.assertIs(current,principal);self.assertEqual(pid,self.project)
            return ProjectGraphics(guarded_work(self.graphics_service.work,oauth,current,pid,deadline=deadline),
                self.graphics_service.images,tasks=self.graphics_service.tasks_service,changed=self.events.append)
        mcp=McpGraphics(self.graphics_service,factory,lambda value:value,prepare_image=prepare_provider_image)
        command=dict(project_id=self.project,graphic_id=self.gid,operation_id=uuid4().hex,task=dict(title='Must roll back',assigned_to=2))
        self.events.clear()
        with patch.object(ProjectGraphicsRepository,'activity',fail),self.assertRaises(MCPWorkspaceError) as error:
            mcp.invoke('create_graphic_task',command,principal)
        self.assertEqual(error.exception.code,'unavailable')
        with patch('scriptneko.services.mcp_graphics.monotonic',return_value=10.),patch('scriptneko.adapters.persistence.mcp_mutation_work.time.monotonic',side_effect=[10.,10.,100.]),self.assertRaises(MCPWorkspaceError) as error:
            mcp.invoke('create_graphic_task',command,principal,deadline=50.)
        self.assertEqual(error.exception.code,'timeout');self.assertEqual(self.events,[])
        self.assertEqual(checked,['scriptneko:write']*3)
        with self.graphics_service.work() as work:
            for table in ('translator_tasks','task_operations','task_graphic_links','translator_editor_notifications'):
                self.assertEqual(work.connection.execute('SELECT count(*) FROM '+table).fetchone()[0],0,table)
            self.assertIsNone(work.graphics.receipt(1,command['operation_id'],None))
