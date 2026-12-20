"""Offline real SQLite image-edit queue, bytes, authority and paid ledger."""
from hashlib import sha256
from io import BytesIO
from threading import Event
from types import SimpleNamespace
from uuid import uuid4
import json
from pathlib import Path
from jsonschema import Draft202012Validator

from PIL import Image

import test_plugin_app as fixture
import test_project_graphics as graphics_fixture
from scriptneko.sdk import EditableImage,ImageEditCapability,ImageEditResponse,PluginError
from scriptneko.domain.ai_assistant_limits import DEFAULT_INSTALLATION_LIMITS
from scriptneko.services.edits import EditError
from scriptneko.services.graphic_image_edits import GraphicImageEdits
from scriptneko.services.graphic_actions import GraphicsActions
from scriptneko.adapters.graphic_image_edit_runner import GraphicImageEditRunner
from scriptneko.adapters.persistence.graphic_image_edits import GraphicImageEditsRepository
from scriptneko.adapters.persistence.ai_assistant_limits import AiAssistantLimitsRepository


class FakeEditor:
    def __init__(self,data):
        self.data,self.calls,self.failure=data,0,None
        self.plan=dict(provider='fixture',model='image-fixture',version='1.0.0',implementation_hash='f'*64,
            settings={},image_edit=ImageEditCapability(input_token_bound=100,output_token_bound=100).public(),timeout=120)

    def prepare(self,provider,model):
        return dict(self.plan)

    def check(self,plan):
        if self.failure=='changed':
            raise PluginError('Changed fixture provider',code='provider_changed')
        return {}

    def describe(self):
        return [dict(id='fixture',name='Fixture',model_default='image-fixture',capability=self.plan['image_edit'])]

    def execute(self,row,image):
        self.calls+=1
        if self.failure=='network':
            raise PluginError('Unknown outcome',code='uncertain',uncertain=True)
        with Image.open(BytesIO(self.data)) as output:
            width,height=output.size
        return ImageEditResponse(EditableImage(self.data,'image/png',width,height,sha256(self.data).hexdigest()),7)


class GraphicImageEditTests(fixture.AppTestCase):
    def setUp(self):
        graphics_fixture.GraphicsTests.setUp(self)
        self.created=graphics_fixture.GraphicsTests.create(self)
        self.gid,self.vid=self.created['graphic']['id'],self.created['version']['id']
        self.editor=FakeEditor(self.blue)
        self.edits=GraphicImageEdits(self.service.work,self.service,self.editor,
            lambda:dict(DEFAULT_INSTALLATION_LIMITS),clock=lambda:1000.)
        self.runner=GraphicImageEditRunner(SimpleNamespace(closing=Event()),self.edits,self.editor)
        self.actions=GraphicsActions(self.service,image_edits=self.edits)

    def body(self,**changes):
        asset=self.service.read(self.admin,self.project,self.gid)['graphic']
        return dict(operation_id=uuid4().hex,graphic_id=self.gid,version_id=self.vid,
            expected_graphic_revision=asset['revision'],expected_source_version_id=asset['current_source_version_id'],
            provider='fixture',model='image-fixture',instruction='Replace Play with Rozpocznij grę.',confirm_cost=True)|changes

    def ready(self):
        job=self.edits.start(1,self.project,self.body())['job']
        self.runner.run_once()
        return self.edits.read(1,self.project,job['id'])['job']

    def test_http_configuration_quote_and_private_preview_are_scoped(self):
        self.runtime.graphic_image_edits=self.edits
        client=self.runtime.app.test_client();fixture.authenticate(client)
        prefix='/api/v1/projects/'+self.project+'/graphics/image-edits'
        response=client.get(prefix+'/config');self.assertEqual(response.status_code,200,response.json)
        schema=json.loads((Path(__file__).parents[1]/'schemas/graphic-image-edits.openapi.json').read_text(encoding='utf8'))
        Draft202012Validator(schema|{'$ref':'#/components/schemas/Configuration'}).validate(response.json)
        self.assertEqual(response.json['providers'][0]['id'],'fixture');self.assertTrue(response.json['can_start'])
        response=client.post(prefix+'/quote',json=self.body());self.assertEqual(response.status_code,200,response.json)
        Draft202012Validator(schema|{'$ref':'#/components/schemas/Quote'}).validate(response.json)
        self.assertGreater(response.json['reserved_tokens'],0)
        self.assertEqual(self.edits.page(1,self.project)['total'],0);self.assertEqual(self.editor.calls,0)
        response=client.post(prefix,json=self.body());self.assertEqual(response.status_code,200,response.json)
        Draft202012Validator(schema|{'$ref':'#/components/schemas/Started'}).validate(response.json)
        job=response.json['job'];self.runner.run_once();response=client.get(prefix+'/'+job['id']+'/preview')
        self.assertEqual(response.status_code,200);self.assertEqual(response.mimetype,'image/webp');self.assertIn('no-store',response.headers['Cache-Control'])
        self.assertIn('sandbox',response.headers['Content-Security-Policy'])
        response=client.get(prefix+'?graphic_id='+self.gid);self.assertEqual(response.status_code,200)
        Draft202012Validator(schema|{'$ref':'#/components/schemas/Page'}).validate(response.json)
        fixture.authenticate(client,admin=False);response=client.get(prefix+'/'+job['id']+'/preview')
        self.assertEqual(response.status_code,403);self.assertFalse(response.json['success'])
        response=client.post(prefix,json=dict(unrecognized=True));self.assertEqual(response.status_code,403)

    def test_explicit_cost_and_graphics_role_are_required_before_any_dispatch(self):
        with self.assertRaises(EditError) as error:self.edits.start(1,self.project,self.body(confirm_cost=False))
        self.assertEqual(error.exception.code,'confirmation')
        with self.assertRaises(EditError):self.edits.start(2,self.project,self.body())
        self.assertEqual(self.editor.calls,0)

    def test_queue_image_preview_approval_exact_replay_preserves_original(self):
        job=self.ready();self.assertEqual(job['state'],'ready');self.assertEqual(self.editor.calls,1)
        data,mime,_=self.edits.preview(1,self.project,job['id']);self.assertTrue(data);self.assertEqual(mime,'image/webp')
        command=dict(operation_id=uuid4().hex,confirm=True)
        result=self.edits.apply(1,self.project,job['id'],command)
        self.assertEqual(self.edits.apply(1,self.project,job['id'],command),result)
        version=self.service.version(self.admin,self.project,self.gid,result['version_id'])['version']
        self.assertEqual(version['review_state'],'draft');self.assertEqual(version['locale'],'pl')
        self.assertEqual(self.service.image(self.admin,self.project,self.gid,self.vid,'download')[0],self.red)
        self.assertEqual(self.service.versions(self.admin,self.project,self.gid)['total'],2)
        with self.service.work() as work:
            ledger=AiAssistantLimitsRepository(work.connection).reservation(job['id'])
            self.assertEqual(ledger['charged_tokens'],7);self.assertEqual(ledger['state'],'settled')
        self.assertEqual(self.editor.calls,1)

    def test_old_admission_retry_cannot_rebase_metadata_changed_after_commit(self):
        command=self.body();job=self.edits.start(1,self.project,command)['job']
        self.service.update(self.admin,self.project,self.gid,dict(operation_id=uuid4().hex,expected_revision=command['expected_graphic_revision'],description='Another editor changed context'))
        self.assertEqual(self.edits.start(1,self.project,command)['job']['id'],job['id'])
        self.runner.run_once();self.assertEqual(self.editor.calls,0)
        self.assertEqual(self.edits.read(1,self.project,job['id'])['job']['state'],'failed')
        with self.service.work() as work:self.assertEqual(AiAssistantLimitsRepository(work.connection).reservation(job['id'])['charged_tokens'],0)

    def test_ready_output_conflict_never_adds_version_or_success_receipt(self):
        job=self.ready()
        self.service.update(self.admin,self.project,self.gid,dict(operation_id=uuid4().hex,expected_revision=job['graphic_revision'],description='New source instructions'))
        with self.assertRaises(EditError) as error:self.edits.apply(1,self.project,job['id'],dict(operation_id=uuid4().hex,confirm=True))
        self.assertEqual(error.exception.code,'conflict')
        self.assertEqual(self.service.versions(self.admin,self.project,self.gid)['total'],1)

    def test_uncertain_paid_call_is_retained_and_never_automatically_retried(self):
        self.editor.failure='network';job=self.edits.start(1,self.project,self.body())['job']
        self.runner.run_once();self.runner.run_once();self.edits.recover(interrupted=True)
        self.assertEqual(self.editor.calls,1);self.assertFalse(self.edits.has_work())
        self.assertEqual(self.edits.read(1,self.project,job['id'])['job']['state'],'uncertain')
        with self.service.work() as work:
            ledger=AiAssistantLimitsRepository(work.connection).reservation(job['id'])
            self.assertEqual(ledger['state'],'unknown');self.assertGreater(ledger['charged_tokens'],0)

    def test_received_restart_finishes_local_processing_without_second_paid_call(self):
        job=self.edits.start(1,self.project,self.body())['job'];claimed=self.edits.claim('owner')
        data=bytes(claimed['input_image']);image=EditableImage(data,'image/png',claimed['input_width'],claimed['input_height'],sha256(data).hexdigest())
        self.edits.begin_dispatch(job['id'],'owner')
        response=self.editor.execute(claimed,image);self.edits.capture(job['id'],'owner',response)
        self.edits.recover(interrupted=True);self.runner.run_once()
        self.assertEqual(self.edits.read(1,self.project,job['id'])['job']['state'],'ready')
        self.assertEqual(self.editor.calls,1)

    def test_retiring_private_output_preserves_paid_ledger_and_canonical_version(self):
        job=self.ready();applied=self.edits.apply(1,self.project,job['id'],dict(operation_id=uuid4().hex,confirm=True))
        command=dict(operation_id=uuid4().hex,confirm=True)
        result=self.edits.retire(1,self.project,job['id'],command)
        self.assertEqual(self.edits.retire(1,self.project,job['id'],command),result)
        with self.service.work() as work:
            saved=GraphicImageEditsRepository(work.connection).by_id(job['id'])
            self.assertIsNone(saved['output_image']);self.assertEqual(saved['input_image'],b'')
            self.assertEqual(AiAssistantLimitsRepository(work.connection).reservation(job['id'])['charged_tokens'],7)
        self.assertTrue(self.service.image(self.admin,self.project,self.gid,applied['version_id'],'download')[0])

    def test_withdrawal_preserves_applied_job_history_but_blocks_new_image_edit_selection(self):
        job=self.ready();applied=self.edits.apply(1,self.project,job['id'],dict(operation_id=uuid4().hex,confirm=True))
        before=self.edits.output_image(1,self.project,job['id'])
        with self.service.work(write=True) as work:
            self.edits.release_applied_in_work(work,self.admin,self.project,job['id'])
            work.commit()
        detail=self.service.read(self.admin,self.project,self.gid)['graphic']
        self.service.delete_version(self.admin,self.project,self.gid,applied['version_id'],dict(operation_id=uuid4().hex,
            expected_revision=detail['revision'],expected_review_revision=0,
            expected_localization_revision=detail['localization']['revision']))
        self.assertEqual(self.edits.output_image(1,self.project,job['id']),before)
        self.assertEqual(self.edits.preview(1,self.project,job['id'])[1],'image/webp')
        with self.assertRaises(EditError) as rejected:
            self.edits.prepare_start(1,self.project,self.body(version_id=applied['version_id']))
        self.assertEqual(rejected.exception.code,'gone')

    def test_atomic_approved_enqueue_and_metadata_seal_current_host_context(self):
        body=self.body();args={key:value for key,value in body.items() if key not in ('operation_id','confirm_cost')}
        actions=[dict(name='request_graphic_image_edit',arguments=args),dict(name='update_graphic_metadata',
            arguments=dict(graphic_id=self.gid,expected_revision=body['expected_graphic_revision'],changes=dict(description='Approved new art direction')))]
        snapshot=self.actions.snapshot(self.admin,self.project,self.gid);op=uuid4().hex
        prepared=self.actions.prepare_batch(self.admin,self.project,actions,op,confirm_cost=True)
        with self.service.work(write=True) as work:
            result=self.actions.apply_batch_in_work(work,self.admin,self.project,actions,op,snapshots=[snapshot],prepared_by_index=prepared)
            work.commit()
        job_id=result['results'][0]['job']['id'];self.runner.run_once()
        self.assertEqual(self.edits.read(1,self.project,job_id)['job']['state'],'ready')
        with self.service.work() as work:
            saved=GraphicImageEditsRepository(work.connection).by_id(job_id)
            self.assertIn('Approved new art direction',saved['request'])
            self.assertEqual(saved['graphic_revision'],body['expected_graphic_revision']+1)
