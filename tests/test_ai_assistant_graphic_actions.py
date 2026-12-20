"""Offline chat approvals use the canonical graphics writer and real SQLite."""
from functools import partial
from io import BytesIO
import json
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

from jsonschema import Draft202012Validator

import test_plugin_app as fixture
import test_graphics_ai_integration as assistant_graphics_fixture
from test_graphic_image_edits import FakeEditor
from scriptneko.adapters.graphic_image_edit_runner import GraphicImageEditRunner
from scriptneko.adapters.persistence.ai_assistant import AiAssistantWork
from scriptneko.domain.ai_assistant_limits import DEFAULT_INSTALLATION_LIMITS
from scriptneko.services.graphic_actions import GraphicsActions
from scriptneko.services.graphic_image_edits import GraphicImageEdits
from scriptneko.services.edits import EditError
from test_ai_assistant import answer


class AssistantGraphicActionTests(fixture.AppTestCase):
    setUp=assistant_graphics_fixture.GraphicsAssistantIntegrationTests.setUp
    body=assistant_graphics_fixture.GraphicsAssistantIntegrationTests.body

    def setup_editor(self):
        self.editor=FakeEditor(self.blue)
        self.edits=GraphicImageEdits(partial(AiAssistantWork,self.runtime.paths.database),self.graphics_service,
            self.editor,lambda:dict(DEFAULT_INSTALLATION_LIMITS),clock=self.service.clock)
        self.facts.actions=GraphicsActions(self.graphics_service,self.runtime.graphic_uploads,self.edits)
        self.facts.image_edits=self.edits
        self.image_runner=GraphicImageEditRunner(SimpleNamespace(closing=Event()),self.edits,self.editor)

    def complete(self,actions,*,upload_id=None):
        requests=[dict(name='graphic_details',graphic_id=self.gid)]
        if self.facts.image_edits:requests.append(dict(name='graphic_image_edit_configuration'))
        extra=dict(graphic_upload=dict(upload_id=upload_id)) if upload_id else {}
        turn=self.service.start(1,self.project,self.body(**extra))['turn']
        self.provider.responses=[json.dumps(dict(type='tools',requests=requests)),answer('Review the concrete actions.',graphics_actions=actions)]
        self.runner.run_once();row=self.service.read(1,self.project,turn['id'])['turn']
        if row['state']!='completed':
            from scriptneko.domain.ai_assistant_graphics import validate_actions
            validate_actions(actions,self.service.graphics_evidence(row['facts']),row['facts'])
        self.assertEqual(row['state'],'completed',row['error_code'])
        return row

    def action(self,action_name,**args):
        if action_name in ('update_graphic_metadata','upload_graphic_version'):
            args['expected_revision']=self.created['graphic']['revision']
        if action_name=='update_graphic_metadata':
            args=dict(graphic_id=args['graphic_id'],expected_revision=args['expected_revision'],
                changes={key:value for key,value in args.items() if key not in ('graphic_id','expected_revision')})
        return dict(name=action_name,arguments=args,rationale='Approved project-local change')

    def image_action(self):
        current=self.graphics_service.read(self.admin,self.project,self.gid)['graphic']
        return self.action('request_graphic_image_edit',graphic_id=self.gid,version_id=self.vid,
            expected_graphic_revision=current['revision'],expected_source_version_id=self.vid,
            provider='fixture',model='image-fixture',instruction='Replace Play with Start. Preserve artwork.',preserve_dimensions=True)

    def test_metadata_comment_task_bundle_is_atomic_and_idempotent(self):
        row=self.complete([
            self.action('update_graphic_metadata',graphic_id=self.gid,expected_revision=0,description='Approved context'),
            self.action('add_graphic_comment',graphic_id=self.gid,version_id=self.vid,body='Review the small print.'),
            self.action('create_graphic_task',graphic_id=self.gid,version_id=self.vid,task=dict(title='Review the label',body='Check readability',category='other'))])
        body=dict(operation_id=uuid4().hex,action_indexes=[0,1,2],confirm=True)
        result=self.service.apply_graphics(1,self.project,row['id'],body)
        self.assertEqual(self.service.apply_graphics(1,self.project,row['id'],body),result)
        self.assertEqual(len(result['results']),3)
        self.assertEqual(self.graphics_service.read(self.admin,self.project,self.gid)['graphic']['description'],'Approved context')
        self.assertEqual(self.graphics_service.comments(self.admin,self.project,self.gid)['total'],1)
        self.assertEqual(len(self.graphics_service.task_links(self.admin,self.project,self.gid)['tasks']),1)
        self.assertEqual(len(self.provider.calls),2)

    def test_new_comment_after_evidence_conflicts_without_any_partial_metadata_write(self):
        row=self.complete([self.action('update_graphic_metadata',graphic_id=self.gid,expected_revision=0,name='Approved name')])
        self.graphics_service.add_comment(self.admin,self.project,self.gid,dict(operation_id=uuid4().hex,body='A newer human instruction'))
        op=uuid4().hex;self.events.clear()
        with self.assertRaises(EditError) as error:self.service.apply_graphics(1,self.project,row['id'],dict(operation_id=op,action_indexes=[0],confirm=True))
        self.assertEqual(error.exception.code,'conflict');self.assertEqual(self.events,[])
        self.assertNotEqual(self.graphics_service.read(self.admin,self.project,self.gid)['graphic']['name'],'Approved name')
        with self.service.work() as work:self.assertIsNone(work.assistant.operation(1,op))

    def test_image_request_and_metadata_enqueue_atomically_then_pixels_need_second_approval(self):
        self.setup_editor();row=self.complete([self.image_action(),self.action('update_graphic_metadata',graphic_id=self.gid,expected_revision=0,description='Approved editor context')])
        op=uuid4().hex;body=dict(operation_id=op,action_indexes=[0,1],confirm=True)
        with self.assertRaises(EditError) as error:self.service.apply_graphics(1,self.project,row['id'],body)
        self.assertEqual(error.exception.code,'confirmation');self.assertEqual(self.editor.calls,0)
        self.assertEqual(self.graphics_service.read(self.admin,self.project,self.gid)['graphic']['description'],'')
        body['confirm_cost']=True;result=self.service.apply_graphics(1,self.project,row['id'],body)
        self.assertEqual(self.editor.calls,0)
        job=result['results'][0]['job'];self.assertEqual(job['state'],'queued')
        self.assertEqual(self.service.apply_graphics(1,self.project,row['id'],body),result)
        self.image_runner.run_once();ready=self.edits.read(1,self.project,job['id'])['job']
        self.assertEqual(ready['state'],'ready');self.assertEqual(self.editor.calls,1)
        self.assertEqual(self.graphics_service.versions(self.admin,self.project,self.gid)['total'],1)
        approval=dict(operation_id=uuid4().hex,confirm=True)
        receipt=self.service.apply_graphic_image_edit(1,self.project,row['id'],job['id'],approval)
        self.assertEqual(self.service.apply_graphic_image_edit(1,self.project,row['id'],job['id'],approval),receipt)
        self.assertEqual(self.graphics_service.versions(self.admin,self.project,self.gid)['total'],2)
        self.assertEqual(self.graphics_service.image(self.admin,self.project,self.gid,self.vid,'download')[0],self.red)
        self.assertEqual(self.editor.calls,1)
        schema=json.loads((fixture.ROOT/'schemas/ai-assistant.openapi.json').read_text(encoding='utf8'))
        for name,value in [('GraphicsApplyResult',result),('ImageEditApplyResult',receipt),('Turn',self.service.read(1,self.project,row['id'])['turn'])]:
            Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':schema['components']}).validate(value)

    def test_image_budget_refusal_rolls_back_metadata_and_enqueue(self):
        self.setup_editor();row=self.complete([self.image_action(),self.action('update_graphic_metadata',graphic_id=self.gid,expected_revision=0,name='Should not be written')])
        self.edits.budget_limits=lambda:dict(DEFAULT_INSTALLATION_LIMITS,daily_tokens=1)
        with self.assertRaises(EditError):self.service.apply_graphics(1,self.project,row['id'],dict(operation_id=uuid4().hex,action_indexes=[0,1],confirm=True,confirm_cost=True))
        self.assertNotEqual(self.graphics_service.read(self.admin,self.project,self.gid)['graphic']['name'],'Should not be written')
        self.assertEqual(self.editor.calls,0)
        with self.service.work() as work:self.assertEqual(work.connection.execute('SELECT count(*) FROM graphic_image_edits').fetchone()[0],0)

    def test_image_job_not_bound_to_private_turn_cannot_be_applied(self):
        self.setup_editor();row=self.complete([])
        other=self.edits.start(1,self.project,self.image_action()['arguments']|dict(operation_id=uuid4().hex,confirm_cost=True))['job']
        self.image_runner.run_once()
        with self.assertRaises(EditError) as error:self.service.apply_graphic_image_edit(1,self.project,row['id'],other['id'],dict(operation_id=uuid4().hex,confirm=True))
        self.assertEqual(error.exception.code,'not_found');self.assertEqual(self.graphics_service.versions(self.admin,self.project,self.gid)['total'],1)

    def test_verified_upload_is_bound_to_actor_project_and_human_version_approval(self):
        self.setup_editor()
        staged=self.runtime.graphic_uploads.stage(self.admin,self.project,dict(operation_id=uuid4().hex),BytesIO(self.blue),'localized.png')
        row=self.complete([self.action('upload_graphic_version',graphic_id=self.gid,upload_id=staged['upload_id'],expected_revision=0,
            kind='localized',locale='pl',source_version_id=self.vid)],upload_id=staged['upload_id'])
        self.assertNotIn('data',row['facts']['selected_graphic_upload']['upload'])
        self.assertEqual(self.graphics_service.versions(self.admin,self.project,self.gid)['total'],1)
        body=dict(operation_id=uuid4().hex,action_indexes=[0],confirm=True)
        result=self.service.apply_graphics(1,self.project,row['id'],body)
        self.assertEqual(self.service.apply_graphics(1,self.project,row['id'],body),result)
        self.assertEqual(self.runtime.graphic_uploads.status(self.admin,self.project,staged['upload_id'])['state'],'consumed')
        self.assertEqual(self.graphics_service.versions(self.admin,self.project,self.gid)['total'],2)
        with self.assertRaises(EditError):self.facts.read(2,self.project,dict(name='graphic_upload_details',upload_id=staged['upload_id']))
        self.assertEqual(self.editor.calls,0)

    def test_comment_tag_review_and_archive_actions_use_one_frozen_snapshot(self):
        comment=self.graphics_service.add_comment(self.admin,self.project,self.gid,dict(operation_id=uuid4().hex,body='Check wording',version_id=self.vid))['comment']
        tag=self.graphics_service.create_tag(self.admin,self.project,dict(operation_id=uuid4().hex,name='Menu',color='purple'))['tag']
        asset=self.graphics_service.read(self.admin,self.project,self.gid)['graphic']
        localized=self.graphics_service.upload_version(self.admin,self.project,self.gid,dict(operation_id=uuid4().hex,
            expected_revision=asset['revision'],kind='localized',locale='pl',source_version_id=self.vid),BytesIO(self.blue),'menu-pl.png')['version']
        asset=self.graphics_service.read(self.admin,self.project,self.gid)['graphic']
        row=self.complete([
            self.action('edit_graphic_comment',graphic_id=self.gid,comment_id=comment['id'],expected_revision=comment['revision'],body='Approved wording review'),
            self.action('assign_graphic_tags',graphic_id=self.gid,expected_revision=0,tag_ids=[tag['id']]),
            self.action('review_graphic_version',graphic_id=self.gid,version_id=localized['id'],expected_revision=localized['review_revision'],expected_source_version_id=self.vid,state='in_review',reason='Ready for review'),
            self.action('archive_graphic',graphic_id=self.gid,expected_revision=asset['revision'],archived=True)])
        body=dict(operation_id=uuid4().hex,action_indexes=[0,1,2,3],confirm=True)
        receipt=self.service.apply_graphics(1,self.project,row['id'],body)
        self.assertEqual(self.service.apply_graphics(1,self.project,row['id'],body),receipt)
        self.assertEqual(len(receipt['results']),4)
        current=self.graphics_service.read(self.admin,self.project,self.gid)['graphic']
        self.assertTrue(current['archived']);self.assertEqual([value['id'] for value in current['tags']],[tag['id']])
        self.assertEqual(self.graphics_service.comments(self.admin,self.project,self.gid)['comments'][0]['body'],'Approved wording review')
        self.assertEqual(self.graphics_service.version(self.admin,self.project,self.gid,localized['id'])['version']['review_state'],'in_review')

    def test_first_graphic_and_tag_can_be_imported_from_private_upload_with_no_existing_assets(self):
        self.setup_editor()
        created=self.runtime.projects.create(1,dict(name='EmptyGraphics',folder='EmptyGraphics',allow_graphics=True));pid=created['id']
        staged=self.runtime.graphic_uploads.stage(self.admin,pid,dict(operation_id=uuid4().hex),BytesIO(self.blue),'first.png')
        actions=[self.action('create_graphic_tag',name='Interface',color='purple'),self.action('import_graphic',upload_id=staged['upload_id'],name='First menu',game_path='ui/first.png',source_text='Start')]
        turn=self.service.start(1,pid,self.body(graphic_upload=dict(upload_id=staged['upload_id'])))['turn']
        self.provider.responses=[json.dumps(dict(type='tools',requests=[dict(name='graphic_tag_catalog',limit=10)])),answer('Import the prepared first asset.',graphics_actions=actions)]
        self.runner.run_once();row=self.service.read(1,pid,turn['id'])['turn'];self.assertEqual(row['state'],'completed',row['error_code'])
        receipt=self.service.apply_graphics(1,pid,row['id'],dict(operation_id=uuid4().hex,action_indexes=[0,1],confirm=True))
        self.assertEqual(len(receipt['results']),2);self.assertEqual(self.graphics_service.page(self.admin,pid)['total'],1)
        self.assertEqual(self.graphics_service.tags(self.admin,pid)['total'],1);self.assertEqual(self.editor.calls,0)
