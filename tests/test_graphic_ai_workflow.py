"""Offline durable asset pipeline: real SQLite, canonical writes, fake models."""
from copy import deepcopy
from functools import partial
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from uuid import uuid4
from jsonschema import Draft202012Validator

import test_plugin_app as fixture
import test_project_graphics as graphics_fixture
import test_graphic_image_edits as image_fixture
from scriptneko.adapters.graphic_analysis_images import prepare_analysis_images
from scriptneko.adapters.persistence.ai_team import AiTeamWork
from scriptneko.domain.graphic_text_analysis import (build_analysis_request,parse_analysis_response,
    analysis_cache_key,validate_normalized_analysis)
from scriptneko.sdk import ImageInputCapability,PluginError
from scriptneko.services.ai_team import AiTeam
from scriptneko.services.edits import Actor,EditError
from scriptneko.services.graphic_ai_workflow import GraphicAiWorkflow,defaults


class FakeAnalysis:
    def __init__(self,edits):
        self.edits=edits;self.workflow=None;self.calls=0;self.failure=None;self.negative=False;self.qa_pass=True
        self.plan=dict(provider='fixture',model='vision-fixture',version='1.0.0',implementation_hash='a'*64,
            settings={},image_input=ImageInputCapability(max_images=10,max_bytes=131072,max_edge=1024,input_token_bound=64).public())

    def prepare(self,saved,context):
        return dict(roles={'graphic_detector':deepcopy(self.plan),'graphic_quality':deepcopy(self.plan)},
            editor=deepcopy(self.edits.provider.plan),timeout=1)

    def check(self,plan):
        if self.failure=='changed':raise PluginError('Changed fake model',code='provider_changed')

    def describe(self):
        return dict(providers=[dict(id='fixture',name='Fixture vision',model_default='vision-fixture',model_editable=True,
            output_token_limit=True,image_input=self.plan['image_input'])],image_editors=self.edits.provider.describe())

    def prepare_call(self,run,item,stage):
        with self.workflow.work() as work:
            raw,_=work.graphics.image_bytes(run['project_id'],item['graphic_id'],item['source_version_id'])
            source=work.graphic_analysis_cache.get(run['project_id'],item['analysis_cache_key']) if stage=='quality' else None
            output=bytes(work.image_edits.by_id(item['image_job_id'])['output_image']) if stage=='quality' else None
        original=prepare_analysis_images(raw,self.plan['image_input'],max_tiles=5 if stage=='quality' else 10)
        current=prepare_analysis_images(output,self.plan['image_input'],max_tiles=5) if output else original
        mode='qa' if stage=='quality' else 'detect';instruction=run['settings']['quality' if stage=='quality' else 'detector']['instruction']
        system,user=build_analysis_request(current.evidence,instruction,mode=mode,
            expected_language=run['snapshot']['context']['source_locale'],target_locale=run['snapshot']['context']['target_locale'],
            source_analysis=source['result'] if source else None,comparison_evidence=original.evidence if output else None)
        key=analysis_cache_key(current.evidence['original_sha256'],self.plan,instruction,mode=mode,
            expected_language=run['snapshot']['context']['source_locale'],target_locale=run['snapshot']['context']['target_locale'],
            preprocessing_evidence=current.evidence,comparison_evidence=original.evidence if output else None,
            context=run['snapshot']['context'])
        prepared=dict(system=system,user=user,images=current.images+(original.images if output else ()),
            evidence=current.evidence,cache_key=key,token_reservation=10000,version_id=item['image_job_id'] if output else item['source_version_id'])
        if output:prepared.update(comparison_evidence=original.evidence,source_analysis=source['result'])
        return prepared

    def response(self,prepared,stage):
        if stage=='detect' and self.negative:
            return dict(has_text=False,languages=[],fragments=[],confidence=0.99,uncertainties=[],quality=None)
        context=json.loads(prepared['user']);language=context['target_locale'] if stage=='quality' else context['expected_language']
        content=('Rozpocznij grę' if language=='pl' else 'Spiel starten') if stage=='quality' else ('開始' if language=='ja' else 'Start game')
        return dict(has_text=True,languages=[dict(code=language,confidence=0.99)],
            fragments=[dict(text=content,language=language,
                tile_index=0,pixel_box=[0,0,4,4],confidence=0.99)],confidence=0.99,uncertainties=[],
            quality=None if stage=='detect' else dict(meaning_preserved=True,target_language=True,readability=self.qa_pass,
                layout_preserved=True,artwork_preserved=True,source_remaining=False))

    def execute(self,claim,on_request,on_response):
        prepared=claim['workflow']['prepared'];item=claim['workflow']['item'];stage=claim['workflow']['stage']
        payload={key:deepcopy(prepared[key]) for key in ('system','user','cache_key','evidence','version_id')}
        payload.update(graphic_id=item['graphic_id'],stage=stage)
        for key in ('comparison_evidence','source_analysis'):
            if key in prepared:payload[key]=deepcopy(prepared[key])
        on_request(payload);self.calls+=1
        if self.failure=='network':raise PluginError('Fake uncertain response',code='uncertain',uncertain=True)
        raw=json.dumps(self.response(prepared,stage));on_response(raw,25)
        return parse_analysis_response(raw,prepared['evidence'],mode='qa' if stage=='quality' else 'detect',
            comparison_evidence=prepared.get('comparison_evidence'))

    def parse_saved(self,claim):
        request=claim['attempt']['request']
        return parse_analysis_response(claim['attempt']['response'],request['evidence'],
            mode='qa' if claim['workflow']['stage']=='quality' else 'detect',comparison_evidence=request.get('comparison_evidence'))

    def validate_result(self,result,request,stage):
        return validate_normalized_analysis(result)


class GraphicWorkflowTests(fixture.AppTestCase):
    def setUp(self):
        image_fixture.GraphicImageEditTests.setUp(self)
        self.team=AiTeam(partial(AiTeamWork,self.runtime.paths.database),self.runtime.project_configuration,
            lambda *args:None,self.runtime.edits,self.runtime.tasks,graphics_actions=self.actions,clock=lambda:1000.)
        self.analysis=FakeAnalysis(self.edits)
        self.workflow=GraphicAiWorkflow(self.team,self.edits,self.analysis,clock=lambda:1000.)
        self.analysis.workflow=self.workflow;self.team.graphics_workflow=self.workflow
        self.edits.workflow_gate=self.workflow.image_dispatch_gate

    def enable(self,mode='detect_only',**changes):
        before=self.workflow.configuration(1,self.project);desired=defaults()|dict(enabled=True,mode=mode)|changes
        desired['detector'].update(provider='fixture',model='vision-fixture')
        desired['quality'].update(provider='fixture',model='vision-fixture')
        desired['editor'].update(provider='fixture',model='image-fixture')
        return self.workflow.configure(1,self.project,dict(operation_id=uuid4().hex,revision=before['revision'],settings=desired))

    def start(self,scope=None,**changes):
        body=dict(operation_id=uuid4().hex,config_revision=self.workflow.configuration(1,self.project)['revision'],
            scope=scope or dict(kind='selected',graphic_ids=[self.gid]),confirm_cost=True)|changes
        return self.workflow.start(1,self.project,body)['run']

    def execute_claim(self,claim):
        run,attempt=claim['run'],claim['attempt'];owner=run['lease_owner']
        result=self.analysis.parse_saved(claim) if claim['recovered'] else self.analysis.execute(claim,
            lambda payload:self.workflow.capture_request(run['id'],attempt['id'],owner,payload),
            lambda text,tokens:self.workflow.capture_response(run['id'],attempt['id'],owner,text,tokens))
        self.workflow.complete_attempt(run['id'],attempt['id'],owner,result)

    def step(self):
        claim=self.team.claim(uuid4().hex)
        if claim:self.execute_claim(claim)
        return claim

    def read(self,run):return self.team.read(1,self.project,run['id'])

    def test_detection_marks_tag_and_todo_without_paid_image_call_and_cache_reuses(self):
        self.enable();run=self.start();self.step();self.step()
        detail=self.read(run);self.assertEqual(detail['run']['state'],'completed')
        self.assertEqual(detail['graphics_workflow']['items'][0]['state'],'completed')
        asset=self.service.read(self.admin,self.project,self.gid)['graphic']
        self.assertEqual(asset['tags'][0]['name'],'Text to localize');self.assertEqual(asset['localization']['status'],'todo')
        self.assertEqual(self.editor.calls,0);self.assertEqual(self.analysis.calls,1)
        summary=detail['attempts'][0];self.assertNotIn('response',summary);self.assertTrue(summary['has_response'])
        self.assertEqual(summary['graphic_id'],self.gid);self.assertEqual(summary['stage'],'detect')
        raw=self.team.read_attempt(1,self.project,run['id'],summary['id'])
        self.assertIn('Start game',raw['attempt']['response'])
        full=self.workflow.read_item(1,self.project,run['id'],self.gid)
        self.assertEqual(full['analyses']['detect']['result']['fragments'][0]['text'],'Start game')
        self.assertEqual(full['analyses']['detect']['image_reference'],dict(kind='project_version',id=self.vid))
        with self.assertRaises(EditError):self.team.read_attempt(1,self.project,run['id'],'a'*32)
        rerun=self.start();self.step();self.step()
        self.assertEqual(self.read(rerun)['run']['state'],'completed');self.assertEqual(self.analysis.calls,1)
        with self.team.work() as work:self.assertIsNotNone(work.graphic_analysis_cache.current(self.project,self.gid))

    def test_localization_auto_publishes_verified_version_and_preserves_original(self):
        self.enable('localize');run=self.start();self.step();self.step()
        self.runner.run_once();self.step();self.step();self.step();self.step()
        detail=self.read(run);self.assertEqual(detail['run']['state'],'completed',detail)
        self.assertEqual(detail['run']['calls_used'],3);self.assertEqual(self.analysis.calls,2);self.assertEqual(self.editor.calls,1)
        item=detail['graphics_workflow']['items'][0]
        self.assertEqual(item['state'],'completed');self.assertEqual(item['result']['reason'],'localized_and_verified')
        asset=self.service.read(self.admin,self.project,self.gid)['graphic'];self.assertEqual(asset['localization']['status'],'approved')
        self.assertEqual(self.service.image(self.admin,self.project,self.gid,self.vid,'download')[0],self.red)
        self.assertEqual(self.service.versions(self.admin,self.project,self.gid)['total'],2)
        with self.team.work() as work:
            job=work.image_edits.by_id(item['image_job_id']);self.assertEqual(job['state'],'applied')
            self.assertEqual(job['input_image'],b'');self.assertIsNone(job['raw_output']);self.assertIsNone(job['output_image'])
            self.assertEqual(work.assistant_limits.reservation(job['id'])['charged_tokens'],7)
        preview=self.edits.preview(1,self.project,item['image_job_id']);self.assertTrue(preview[0])
        self.assertFalse(self.edits.read(1,self.project,item['image_job_id'])['job']['output_available'])
        full=self.workflow.read_item(1,self.project,run['id'],self.gid)
        self.assertEqual(full['analyses']['quality']['result']['fragments'][0]['text'],'Rozpocznij grę')
        self.assertEqual(full['analyses']['quality']['image_reference'],dict(kind='project_version',id=item['result']['localized_version_id']))
        self.step();self.runner.run_once();self.assertEqual(self.editor.calls,1)

    def test_failed_quality_retains_generated_private_result_without_publication(self):
        self.analysis.qa_pass=False;self.enable('localize');run=self.start();self.step();self.step();self.runner.run_once()
        self.step();self.step();self.step()
        detail=self.read(run);self.assertEqual(detail['run']['state'],'completed')
        self.assertEqual(detail['graphics_workflow']['items'][0]['result']['reason'],'quality_not_confirmed')
        self.assertEqual(self.service.versions(self.admin,self.project,self.gid)['total'],1)
        self.assertEqual(self.editor.calls,1)

    def test_completed_analysis_and_private_output_remain_readable_after_version_withdrawal(self):
        self.enable('localize');run=self.start();self.step();self.step()
        self.runner.run_once();self.step();self.step();self.step();self.step()
        before=self.workflow.read_item(1,self.project,run['id'],self.gid)
        graphic=self.service.read(self.admin,self.project,self.gid)['graphic']
        version=graphic['localization']['current_version_id']
        descriptor=self.service.version(self.admin,self.project,self.gid,version)['version']
        self.service.delete_version(self.admin,self.project,self.gid,version,dict(operation_id=uuid4().hex,
            expected_revision=graphic['revision'],expected_review_revision=descriptor['review_revision'],
            expected_localization_revision=graphic['localization']['revision']))
        after=self.workflow.read_item(1,self.project,run['id'],self.gid)
        self.assertEqual(after,before)
        self.assertEqual(self.service.versions(self.admin,self.project,self.gid)['total'],1)
        self.assertTrue(self.edits.preview(1,self.project,before['item']['image_job_id'])[0])

    def test_received_recovery_parses_without_new_call_or_reservation(self):
        self.enable();run=self.start();claim=self.team.claim('before-crash');owner='before-crash'
        self.analysis.execute(claim,lambda payload:self.workflow.capture_request(run['id'],claim['attempt']['id'],owner,payload),
            lambda text,tokens:self.workflow.capture_response(run['id'],claim['attempt']['id'],owner,text,tokens))
        self.team.recover(interrupted=True);recovered=self.team.claim('restarted')
        self.assertTrue(recovered['recovered']);self.execute_claim(recovered);self.step()
        self.assertEqual(self.analysis.calls,1);self.assertEqual(self.read(run)['run']['calls_used'],1)
        with self.team.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM ai_assistant_token_reservations').fetchone()[0],1)

    def test_uncertain_call_does_not_repeat_automatically_or_without_confirmation(self):
        self.analysis.failure='network';self.enable();run=self.start();claim=self.team.claim('first')
        with self.assertRaises(PluginError):self.execute_claim(claim)
        self.team.fail_attempt(run['id'],claim['attempt']['id'],'first','uncertain',uncertain=True)
        self.step();self.assertEqual(self.analysis.calls,1)
        current=self.read(run)['run']
        with self.assertRaises(EditError) as error:
            self.team.control(1,self.project,run['id'],dict(action='resume',expected_revision=current['revision'],operation_id=uuid4().hex,confirm_retry=False))
        self.assertEqual(error.exception.code,'confirmation')

    def test_cancel_discards_received_result_and_prevents_next_provider_call(self):
        self.enable('localize');run=self.start();claim=self.team.claim('first')
        result=self.analysis.execute(claim,lambda payload:self.workflow.capture_request(run['id'],claim['attempt']['id'],'first',payload),
            lambda text,tokens:self.workflow.capture_response(run['id'],claim['attempt']['id'],'first',text,tokens))
        current=self.read(run)['run'];self.team.control(1,self.project,run['id'],dict(action='cancel',expected_revision=current['revision'],operation_id=uuid4().hex,confirm_retry=False))
        self.workflow.complete_attempt(run['id'],claim['attempt']['id'],'first',result);self.step()
        self.assertEqual(self.read(run)['run']['state'],'cancelled');self.assertEqual(self.editor.calls,0)
        self.assertEqual(self.service.read(self.admin,self.project,self.gid)['graphic']['tags'],[])

    def test_changed_original_or_human_work_cannot_be_overwritten(self):
        self.enable('localize');run=self.start();self.step()
        asset=self.service.read(self.admin,self.project,self.gid)['graphic']
        self.service.update(self.admin,self.project,self.gid,dict(operation_id=uuid4().hex,expected_revision=asset['revision'],description='Human review'))
        self.step();self.assertEqual(self.read(run)['run']['state'],'failed');self.assertEqual(self.editor.calls,0)

    def test_existing_localization_is_skipped_even_when_explicitly_selected(self):
        asset=self.service.read(self.admin,self.project,self.gid)['graphic']
        self.service.localization(self.admin,self.project,self.gid,'pl',dict(operation_id=uuid4().hex,expected_revision=0,
            expected_graphic_revision=asset['revision'],expected_source_version_id=self.vid,target_text='Manual localization'))
        self.enable('localize');run=self.start();self.step()
        self.assertEqual(self.read(run)['graphics_workflow']['items'][0]['result']['reason'],'existing_localization')
        self.assertEqual(self.analysis.calls,0);self.assertEqual(self.editor.calls,0)

    def test_total_call_budget_spans_detection_and_image_jobs(self):
        self.enable('localize',max_calls=1);run=self.start();self.step();self.step()
        self.assertEqual(self.read(run)['run']['error_code'],'budget');self.assertEqual(self.editor.calls,0)
        self.assertEqual(self.edits.page(1,self.project)['total'],0)

    def test_frozen_filtered_scope_cannot_silently_truncate_or_cross_projects(self):
        self.enable(max_assets=1)
        self.service.import_asset(self.admin,self.project,dict(operation_id=uuid4().hex,name='second.png'),BytesIO(self.red),'second.png')
        with self.assertRaises(EditError) as error:self.start(dict(kind='all'))
        self.assertEqual(error.exception.code,'too_large')
        run=self.start(dict(kind='filtered',filters=dict(q='second',status='not_started',archived=False)))
        self.assertEqual(run['item_count'],1)
        with self.assertRaises(EditError):self.start(dict(kind='selected',graphic_ids=['a'*32]))
        self.assertEqual(self.analysis.calls,0)

    def test_revoked_authority_blocks_response_publication(self):
        self.enable();run=self.start();claim=self.team.claim('first')
        result=self.analysis.execute(claim,lambda payload:self.workflow.capture_request(run['id'],claim['attempt']['id'],'first',payload),
            lambda text,tokens:self.workflow.capture_response(run['id'],claim['attempt']['id'],'first',text,tokens))
        with self.team.work(write=True) as work:
            work.connection.execute('UPDATE translator_users SET is_active=0 WHERE id=1');work.commit()
        with self.assertRaises(EditError):self.workflow.complete_attempt(run['id'],claim['attempt']['id'],'first',result)
        with self.team.work() as work:self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_tag_assignments').fetchone()[0],0)

    def test_pause_after_response_resumes_without_another_detection_call(self):
        self.enable('localize');run=self.start();claim=self.team.claim('first')
        result=self.analysis.execute(claim,lambda payload:self.workflow.capture_request(run['id'],claim['attempt']['id'],'first',payload),
            lambda text,tokens:self.workflow.capture_response(run['id'],claim['attempt']['id'],'first',text,tokens))
        current=self.read(run)['run'];self.team.control(1,self.project,run['id'],dict(action='pause',expected_revision=current['revision'],operation_id=uuid4().hex,confirm_retry=False))
        self.workflow.complete_attempt(run['id'],claim['attempt']['id'],'first',result)
        self.assertEqual(self.read(run)['run']['state'],'paused');self.step();self.assertEqual(self.editor.calls,0)
        current=self.read(run)['run'];self.team.control(1,self.project,run['id'],dict(action='resume',expected_revision=current['revision'],operation_id=uuid4().hex,confirm_retry=False))
        self.step();self.runner.run_once();self.step();self.step();self.step();self.step()
        self.assertEqual(self.read(run)['run']['state'],'completed');self.assertEqual(self.analysis.calls,2)

    def test_cancelling_an_unstarted_image_job_releases_its_reservation(self):
        self.enable('localize');run=self.start();self.step();self.step()
        current=self.read(run)['run'];self.team.control(1,self.project,run['id'],dict(action='cancel',expected_revision=current['revision'],operation_id=uuid4().hex,confirm_retry=False))
        self.runner.run_once();self.assertEqual(self.editor.calls,0)
        with self.team.work() as work:
            item=work.graphic_workflow.items(run['id'])[0];job=work.image_edits.by_id(item['image_job_id'])
            self.assertEqual(job['state'],'cancelled');self.assertEqual(work.assistant_limits.reservation(job['id'])['charged_tokens'],0)

    def test_checkpoint_compound_identity_cannot_reference_another_asset_version(self):
        import sqlite3
        self.enable();run=self.start()
        other=self.service.import_asset(self.admin,self.project,dict(operation_id=uuid4().hex,name='another.png'),BytesIO(self.red),'another.png')
        with self.team.work(write=True) as work:
            with self.assertRaises(sqlite3.IntegrityError):
                work.connection.execute('UPDATE ai_team_graphic_workflow_items SET source_version_id=? WHERE run_id=?',
                    (other['version']['id'],run['id']))

    def test_start_and_configuration_replay_recheck_current_authority(self):
        self.enable();command=dict(operation_id=uuid4().hex,config_revision=self.workflow.configuration(1,self.project)['revision'],
            scope=dict(kind='selected',graphic_ids=[self.gid]),confirm_cost=True)
        first=self.workflow.start(1,self.project,command);self.assertEqual(self.workflow.start(1,self.project,command),first)
        self.assertEqual(first['operation_id'],command['operation_id'])
        with self.team.work(write=True) as work:
            work.connection.execute('UPDATE translator_users SET is_active=0 WHERE id=1');work.commit()
        with self.assertRaises(EditError):self.workflow.start(1,self.project,command)

    def test_project_target_change_invalidates_displayed_cost_configuration(self):
        configured=self.enable('localize')
        with self.team.work(write=True) as work:
            work.projects.patch(self.project,{'target_locale':'de'});work.commit()
        with self.assertRaises(EditError) as error:
            self.start(config_revision=configured['revision'])
        self.assertEqual(error.exception.code,'conflict')
        self.assertEqual(self.analysis.calls,0);self.assertEqual(self.editor.calls,0)

    def test_long_ocr_is_preserved_as_reference_instead_of_user_instruction(self):
        self.enable('localize');run=self.start();self.step()
        recognized='\nStart game\n'+'The player returns home. '*500+'\n'
        with self.team.work(write=True) as work:
            item=work.graphic_workflow.items(run['id'])[0]
            work.graphic_workflow.update(item,{'result':item['result']|{'detected_text':recognized}});work.commit()
        self.step()
        with self.team.work() as work:
            item=work.graphic_workflow.items(run['id'])[0];job=work.image_edits.by_id(item['image_job_id'])
            self.assertEqual(job['context']['localization_reference']['source_text'],recognized)
            request=json.loads(job['request'].split('REFERENCE DATA:\n',1)[1])
            self.assertEqual(request['source_text'],recognized)
            self.assertNotIn('source_text',request['localization_reference'])
            self.assertEqual(job['body']['instruction'],defaults()['editor']['instruction'])
        self.assertEqual(self.editor.calls,0)

    def test_exact_unicode_ocr_capacity_failure_does_not_pay_for_image_edit(self):
        self.enable('localize');run=self.start();self.step();recognized='📝'*20000
        with self.team.work(write=True) as work:
            item=work.graphic_workflow.items(run['id'])[0]
            work.graphic_workflow.update(item,{'result':item['result']|{'detected_text':recognized}});work.commit()
        self.step();self.assertEqual(self.read(run)['run']['error_code'],'too_large')
        self.assertEqual(self.edits.page(1,self.project)['total'],0);self.assertEqual(self.editor.calls,0)
        self.assertEqual(self.workflow.read_item(1,self.project,run['id'],self.gid)['item']['result']['detected_text'],recognized)

    def test_oversized_fixed_editor_context_fails_before_detection_cost(self):
        self.enable('localize')
        with self.team.work(write=True) as work:
            project=work.projects.get(self.project)
            configuration=deepcopy(project.metadata['_configuration']);configuration['prompt']='Project instruction. '*700
            work.projects.patch(self.project,{'prompt_mode':'custom','_configuration':configuration});work.commit()
        with self.assertRaises(EditError) as error:self.start()
        self.assertEqual(error.exception.code,'too_large');self.assertEqual(self.analysis.calls,0);self.assertEqual(self.editor.calls,0)

    def test_http_lazy_logs_and_asset_evidence_follow_published_schema(self):
        self.runtime.ai_team=self.team;self.runtime.graphic_ai_workflow=self.workflow;self.runtime.graphic_ai_provider=self.analysis
        schema=json.loads((Path(__file__).parents[1]/'schemas/ai-team.openapi.json').read_text(encoding='utf8'))
        def validate(name,result):Draft202012Validator(schema|{'$ref':'#/components/schemas/'+name}).validate(result)
        client=self.runtime.app.test_client();fixture.authenticate(client)
        prefix='/api/v1/projects/'+self.project+'/ai-team'
        configured=self.enable();response=client.get(prefix+'/graphics/config')
        self.assertEqual(response.status_code,200,response.json);validate('GraphicsWorkflowConfiguration',response.json)
        response=client.post(prefix+'/graphics/runs',json=dict(config_revision=configured['revision'],operation_id=uuid4().hex,
            scope=dict(kind='selected',graphic_ids=[self.gid]),confirm_cost=True))
        self.assertEqual(response.status_code,200,response.json);validate('GraphicsWorkflowRunResult',response.json)
        run=response.json['run'];self.step();self.step()
        response=client.get(prefix+'/runs/'+run['id']);self.assertEqual(response.status_code,200,response.json)
        validate('Detail',response.json);summary=response.json['attempts'][0]
        self.assertNotIn('request',summary);self.assertNotIn('response',summary);self.assertNotIn('results',summary)
        response=client.get(prefix+'/runs/'+run['id']+'/attempts/'+summary['id'])
        self.assertEqual(response.status_code,200,response.json);validate('AttemptDetail',response.json)
        response=client.get(prefix+'/runs/'+run['id']+'/graphics/'+self.gid)
        self.assertEqual(response.status_code,200,response.json);validate('GraphicsWorkflowAssetDetail',response.json)
        self.assertEqual(response.json['analyses']['detect']['result']['fragments'][0]['text'],'Start game')
        response=client.get(prefix+'/runs?kind=graphics');self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(response.json['total'],1)
        self.assertEqual(client.get(prefix+'/runs/'+run['id']+'/attempts/'+'a'*32).status_code,404)
        self.assertEqual(client.get(prefix+'/runs/'+run['id']+'/graphics/'+'a'*32).status_code,404)

    def test_graphics_settings_reject_source_or_target_language_overrides(self):
        configured=self.enable();self.assertNotIn('source_locale',configured['settings']);self.assertNotIn('target_locale',configured['settings'])
        for key in ('source_locale','target_locale'):
            with self.assertRaises(EditError) as error:
                self.workflow.configure(1,self.project,dict(operation_id=uuid4().hex,revision=configured['revision'],
                    settings=configured['settings']|{key:'ja'}))
            self.assertEqual(error.exception.code,'invalid')
        self.assertEqual(self.analysis.calls,0);self.assertEqual(self.editor.calls,0)

    def test_project_language_pair_controls_detection_edit_quality_and_published_locale(self):
        with self.team.work(write=True) as work:
            project=work.projects.get(self.project);configuration=deepcopy(project.metadata['_configuration'])
            configuration['prompt']='Translate [source_language] to [target_language] faithfully.'
            work.projects.patch(self.project,dict(source_locale='ja',target_locale='de',prompt_mode='custom',_configuration=configuration));work.commit()
        configured=self.enable('localize');self.assertEqual((configured['source_locale'],configured['target_locale']),('ja','de'))
        run=self.start();self.step();self.step()
        with self.team.work() as work:
            stored=work.ai_team.by_id(run['id']);item=work.graphic_workflow.items(run['id'])[0];job=work.image_edits.by_id(item['image_job_id'])
            self.assertNotIn('source_locale',stored['settings']);self.assertEqual(stored['snapshot']['context']['source_locale'],'ja')
            self.assertIn('Translate ja to de',stored['snapshot']['context']['prompt'])
            sent=json.loads(job['request'].split('REFERENCE DATA:\n',1)[1])
            self.assertEqual((sent['source_locale'],sent['target_locale']),('ja','de'))
            self.assertEqual(work.graphics.version(self.project,self.gid,self.vid)['locale'],'en')
        self.runner.run_once();self.step();self.step();self.step();self.step()
        detail=self.read(run);self.assertEqual(detail['run']['state'],'completed')
        self.assertEqual((detail['graphics_workflow']['source_locale'],detail['graphics_workflow']['target_locale']),('ja','de'))
        asset=self.service.read(self.admin,self.project,self.gid,selected_locale='de')['graphic']
        self.assertEqual(asset['localization']['locale'],'de');self.assertEqual(asset['localization']['status'],'approved')

    def test_project_source_change_invalidates_displayed_cost_configuration(self):
        configured=self.enable('localize')
        with self.team.work(write=True) as work:
            work.projects.patch(self.project,{'source_locale':'ja'});work.commit()
        with self.assertRaises(EditError) as error:self.start(config_revision=configured['revision'])
        self.assertEqual(error.exception.code,'conflict');self.assertEqual(self.analysis.calls,0);self.assertEqual(self.editor.calls,0)

    def test_project_source_change_stops_an_admitted_run_before_model_dispatch(self):
        self.enable('localize');run=self.start()
        with self.team.work(write=True) as work:
            work.projects.patch(self.project,{'source_locale':'ja'});work.commit()
        self.step();detail=self.read(run)
        self.assertEqual(detail['run']['state'],'failed');self.assertEqual(detail['run']['error_code'],'context_changed')
        self.assertEqual(detail['graphics_workflow']['source_locale'],'en')
        self.assertEqual(self.analysis.calls,0);self.assertEqual(self.editor.calls,0)
