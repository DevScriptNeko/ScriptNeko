"""Offline real SQLite graphics workflows: no external requests or paid calls."""
from copy import deepcopy
from functools import partial
from io import BytesIO
import json
from uuid import uuid4

import test_plugin_app as fixture
from test_project_graphics import png
from scriptneko.adapters.persistence.ai_team import AiTeamWork
from scriptneko.domain.ai_team import defaults
from scriptneko.domain.ai_team_graphics_protocol import graphic_request,parse_graphic_review
from scriptneko.domain.graphic_actions import ACTION_SCHEMAS,validate
from scriptneko.sdk import PluginError
from scriptneko.services.ai_team import AiTeam
from scriptneko.services.edits import Actor,EditError
from scriptneko.services.graphic_actions import GraphicsActions


class GraphicsTeamTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime=fixture.application._get_current_object()
        self.pid=fixture.project_id()
        fixture.set_project_features('Fixture',allow_graphics=True)
        self.graphics=self.runtime.project_graphics
        self.actions=GraphicsActions(self.graphics)
        self.team=AiTeam(partial(AiTeamWork,self.runtime.paths.database),self.runtime.project_configuration,
            self.prepare,self.runtime.edits,self.runtime.tasks,graphics_actions=self.actions,clock=lambda:1000.)
        created=self.graphics.import_asset(Actor(1),self.pid,dict(operation_id=uuid4().hex,name='menu.png',source_text='Start game'),BytesIO(png()),'menu.png')
        self.gid=created['graphic']['id']

    @staticmethod
    def prepare(saved,context):
        return dict(roles={role:dict(provider='fixture',model='vision',version='1',implementation_hash='a'*64,
            settings={},image_input=dict(max_images=10,max_bytes=131072,max_edge=1024,input_token_bound=64))
            for role,item in saved['roles'].items() if item['enabled']},timeout=1,technical_prompt='Host format',
            default_project_prompt='Translate naturally.',role_prompts={role:item['prompts'][context['kind']]
                for role,item in saved['roles'].items() if item['enabled']},image_editors=[])

    def enable(self,preset='review_existing',**kwargs):
        before=self.team.configuration(1,self.pid)
        saved=defaults(preset)|dict(enabled=True,token_budget=1000000)|kwargs
        return self.team.configure(1,self.pid,dict(settings=saved,revision=before['revision'],operation_id=uuid4().hex))

    def start(self):
        return self.team.start(1,self.pid,dict(kind='graphics',graphic_ids=[self.gid],config_revision=self.team.configuration(1,self.pid)['revision'],operation_id=uuid4().hex,confirm_cost=True))['run']

    def result(self,evidence,actions=None):
        if actions is None:
            actions=[dict(name='update_graphic_text',arguments=dict(graphic_id=self.gid,locale=evidence['locale'],
                expected_revision=evidence['localization']['revision'],expected_graphic_revision=evidence['graphic_revision'],
                expected_source_version_id=evidence['current_source_version_id'],target_text='Rozpocznij grę'))]
        return dict(graphic_id=self.gid,actions=actions,rationale='Natural, compact menu label.',issues=[],verdict='revise')

    def complete(self,claim,actions=None):
        run,attempt=claim['run'],claim['attempt'];owner=run['lease_owner']
        self.team.capture_request(run['id'],attempt['id'],owner,'Host JSON contract','Frozen graphic evidence')
        result=self.result(claim['entries'][0],actions)
        self.team.capture_response(run['id'],attempt['id'],owner,json.dumps([result]),200)
        self.team.complete_attempt(run['id'],attempt['id'],owner,[result])

    def proposal(self,run):return self.team.read(1,self.pid,run['id'])['proposals'][0]


    def external(self,actions=None):
        evidence=self.team.brief(1,self.pid,kind='graphics',graphic_ids=[self.gid])['graphics'][0]
        result=self.result(evidence,actions)|dict(expected_snapshot_digest=evidence['digest'])
        body=dict(kind='graphics',role='proofreader',operation_id=uuid4().hex,proposals=[result])
        return body,self.team.external_submit(Actor(1),self.pid,body)['run']

    def test_canonical_selection_is_typed_without_document_placeholder(self):
        saved=self.enable();run=self.start()
        self.assertEqual(run['kind'],'graphics');self.assertIsNone(run['document_id']);self.assertEqual(run['graphic_ids'],[self.gid])
        self.assertEqual(run['item_count'],1)
        with self.team.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM ai_team_run_graphics WHERE run_id=?',(run['id'],)).fetchone()[0],1)
        for invalid in [dict(graphic_ids=[self.gid]),dict(kind='graphics',graphic_ids=[self.gid],document_id='0'*32),dict(kind='graphics',graphic_ids=[self.gid]*2)]:
            with self.assertRaises(EditError):self.team.start(1,self.pid,invalid|dict(config_revision=saved['revision'],operation_id=uuid4().hex,confirm_cost=True))

    def test_shared_stages_publish_only_the_final_ai_decision(self):
        self.enable('full_localization');run=self.start()
        for role in ('translator','proofreader','lore'):
            claim=self.team.claim(uuid4().hex);self.assertEqual(claim['attempt']['role'],role)
            if role!='translator':self.assertEqual(claim['entries'][0]['candidate_actions'][0]['arguments']['target_text'],'Rozpocznij grę')
            self.complete(claim)
            if role!='lore':self.assertEqual(self.graphics.read(Actor(1),self.pid,self.gid)['graphic']['localization'],None)
        proposal=self.proposal(run);self.assertEqual(proposal['role'],'lore');self.assertEqual(proposal['state'],'accepted')
        self.assertEqual(proposal['execution']['outcome'],'applied');self.assertIsNone(proposal['accepted_by'])
        self.assertEqual(self.graphics.read(Actor(1),self.pid,self.gid)['graphic']['localization']['target_text'],'Rozpocznij grę')
        self.assertEqual(self.team.read(1,self.pid,run['id'])['run']['state'],'completed')

    def test_atomic_bundle_updates_metadata_text_comment_and_task_with_exact_replay(self):
        evidence=self.actions.snapshot(Actor(1),self.pid,self.gid)
        actions=self.result(evidence)['actions']+[
            dict(name='update_graphic_metadata',arguments=dict(graphic_id=self.gid,expected_revision=evidence['graphic_revision'],changes=dict(description='Reviewed menu'))),
            dict(name='add_graphic_comment',arguments=dict(graphic_id=self.gid,body='Check readability.',version_id=evidence['current_source_version_id'])),
            dict(name='create_graphic_task',arguments=dict(graphic_id=self.gid,version_id=evidence['current_source_version_id'],task=dict(title='Review menu',body='Check spacing.')))]
        body,run=self.external(actions);proposal=self.proposal(run)
        self.assertEqual(self.team.external_submit(Actor(1),self.pid,body)['run']['id'],run['id'])
        self.assertEqual(proposal['execution']['outcome'],'applied')
        self.assertEqual(len(proposal['execution']['results']),4)
        with self.team.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_comments WHERE graphic_id=?',(self.gid,)).fetchone()[0],1)
            self.assertEqual(work.connection.execute('SELECT count(*) FROM task_graphic_links WHERE graphic_id=?',(self.gid,)).fetchone()[0],1)
            self.assertEqual(work.connection.execute('SELECT count(*) FROM ai_team_graphic_task_origins WHERE proposal_id=?',(proposal['id'],)).fetchone()[0],1)
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_blobs WHERE project_id=?',(self.pid,)).fetchone()[0],1)

    def test_stale_snapshot_rejects_changed_comments_before_publication(self):
        evidence=self.actions.snapshot(Actor(1),self.pid,self.gid)
        result=self.result(evidence)|dict(expected_snapshot_digest=evidence['digest'])
        body=dict(kind='graphics',role='proofreader',operation_id=uuid4().hex,proposals=[result])
        self.graphics.add_comment(Actor(1),self.pid,self.gid,dict(operation_id=uuid4().hex,body='New reviewer evidence'))
        with self.assertRaises(EditError) as error:self.team.external_submit(Actor(1),self.pid,body)
        self.assertEqual(error.exception.code,'conflict')
        self.assertEqual(self.team.runs(1,self.pid)['total'],0)
        self.assertEqual(self.graphics.read(Actor(1),self.pid,self.gid)['graphic']['localization'],None)

    def test_task_origin_is_single_and_links_existing_image_bytes(self):
        _,run=self.external();proposal=self.proposal(run)
        a=self.team.task(1,self.pid,proposal['id'],dict(operation_id=uuid4().hex))
        b=self.team.task(1,self.pid,proposal['id'],dict(operation_id=uuid4().hex))
        self.assertEqual(a['task_id'],b['task_id'])
        with self.team.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM ai_team_graphic_task_origins').fetchone()[0],1)
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_blobs').fetchone()[0],1)

    def test_provider_budget_reserves_before_dispatch_and_recovery_never_duplicates_it(self):
        self.enable(token_budget=1)
        with self.assertRaises(EditError) as error:self.start()
        self.assertEqual(error.exception.code,'budget');self.assertEqual(self.team.runs(1,self.pid)['total'],0)
        self.enable(token_budget=1000000);run=self.start();claim=self.team.claim('before-crash');reserved=claim['run']['tokens_reserved']
        self.assertGreater(reserved,8192)
        self.team.capture_request(run['id'],claim['attempt']['id'],'before-crash','System','User')
        self.team.capture_response(run['id'],claim['attempt']['id'],'before-crash','[]',100)
        self.team.recover(interrupted=True);recovered=self.team.claim('recovered')
        self.assertTrue(recovered['recovered']);self.assertEqual(recovered['run']['tokens_reserved'],reserved);self.assertEqual(recovered['run']['calls_used'],1)

    def test_permission_failure_rolls_back_every_action_and_proposal(self):
        self.runtime.projects.assign(1,self.pid,2,roles=['graphics_reviewer'])
        evidence=self.team.brief(2,self.pid,kind='graphics',graphic_ids=[self.gid])['graphics'][0]
        body=dict(kind='graphics',role='proofreader',operation_id=uuid4().hex,
            proposals=[self.result(evidence)|dict(expected_snapshot_digest=evidence['digest'])])
        with self.assertRaises(EditError):self.team.external_submit(Actor(2),self.pid,body)
        self.assertEqual(self.team.runs(1,self.pid)['total'],0)
        self.assertEqual(self.graphics.read(Actor(1),self.pid,self.gid)['graphic']['localization'],None)

    def test_external_graphic_proposals_pin_full_evidence_and_foreign_actions_fail(self):
        body,run=self.external();self.assertEqual(self.team.external_submit(Actor(1),self.pid,body)['run']['id'],run['id'])
        forged=deepcopy(body);forged['operation_id']=uuid4().hex;forged['proposals'][0]['actions'][0]['arguments']['graphic_id']='f'*32
        with self.assertRaises(EditError):self.team.external_submit(Actor(1),self.pid,forged)
        forged=deepcopy(body);forged['operation_id']=uuid4().hex;forged['proposals'][0]['expected_snapshot_digest']='0'*64
        with self.assertRaises(EditError):self.team.external_submit(Actor(1),self.pid,forged)

    def image_editor(self):
        with self.team.work(write=True) as work:
            work.connection.execute('CREATE TABLE fixture_image_edit_jobs(id TEXT PRIMARY KEY,body TEXT)');work.commit()
        class FakeImageEdits:
            def authorize_in_work(inner,work,actor,pid,*,write=False,paid=False):
                return self.graphics.authorize_in_work(work,actor,pid,'edit' if write else 'read')
            def prepare_start(inner,uid,pid,body):return deepcopy(body)
            def start_in_work(inner,work,actor,pid,body,*,prepared):
                if body!=prepared:raise EditError('conflict','Prepared image command changed')
                jid=uuid4().hex
                work.connection.execute('INSERT INTO fixture_image_edit_jobs VALUES (?,?)',(jid,json.dumps(body)))
                return dict(success=True,job=dict(id=jid,graphic_id=body['graphic_id'],state='queued'))
            def seal_start_in_work(inner,work,actor,pid,job_id):
                self.assertIsNotNone(work.connection.execute('SELECT id FROM fixture_image_edit_jobs WHERE id=?',(job_id,)).fetchone())
            def row_in_work(inner,work,actor,pid,job_id,*,write=False):
                row=work.connection.execute('SELECT body FROM fixture_image_edit_jobs WHERE id=?',(job_id,)).fetchone()
                return dict(id=job_id,graphic_id=json.loads(row['body'])['graphic_id'],state='queued')
            @staticmethod
            def public(row):return deepcopy(row)
        self.actions.image_edits=FakeImageEdits()

    def test_unreserved_paid_image_queue_is_skipped_without_partial_metadata(self):
        self.image_editor();evidence=self.actions.snapshot(Actor(1),self.pid,self.gid)
        action=dict(name='request_graphic_image_edit',arguments=dict(graphic_id=self.gid,version_id=evidence['current_source_version_id'],
            expected_graphic_revision=evidence['graphic_revision'],expected_source_version_id=evidence['current_source_version_id'],
            provider='fixture_image',model='fake-image-editor',instruction='Replace Start game with Rozpocznij grę, preserving the artwork.'))
        body,run=self.external([dict(name='update_graphic_metadata',arguments=dict(graphic_id=self.gid,
            expected_revision=evidence['graphic_revision'],changes=dict(description='Must not be applied'))),action])
        proposal=self.proposal(run)
        self.assertEqual(run['state'],'completed');self.assertEqual(proposal['execution']['reason'],'additional_cost')
        with self.team.work() as work:self.assertEqual(work.connection.execute('SELECT count(*) FROM fixture_image_edit_jobs').fetchone()[0],0)
        self.assertEqual(self.graphics.read(Actor(1),self.pid,self.gid)['graphic']['description'],'')
        self.assertEqual(self.team.external_submit(Actor(1),self.pid,body)['run']['id'],run['id'])

    def staged_run(self):
        self.actions.uploads=self.runtime.graphic_uploads
        uploaded=self.runtime.graphic_uploads.stage(Actor(1),self.pid,dict(operation_id=uuid4().hex),BytesIO(png('blue')),'localized.png')
        self.enable()
        run=self.team.start(1,self.pid,dict(kind='graphics',graphic_ids=[self.gid],graphic_uploads=[dict(graphic_id=self.gid,upload_id=uploaded['upload_id'])],
            config_revision=self.team.configuration(1,self.pid)['revision'],operation_id=uuid4().hex,confirm_cost=True))['run']
        return uploaded,run

    def test_prepared_image_is_reviewed_then_atomically_published_without_duplicate_bytes(self):
        uploaded,run=self.staged_run();claim=self.team.claim('prepared-review')
        self.assertEqual(claim['entries'][0]['prepared_upload']['upload_id'],uploaded['upload_id'])
        self.assertEqual(claim['entries'][0]['candidate_actions'][0]['name'],'upload_graphic_version')
        self.complete(claim,claim['entries'][0]['candidate_actions']);proposal=self.proposal(run)
        self.assertEqual(proposal['execution']['outcome'],'applied')
        with self.team.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_blobs').fetchone()[0],2)
            self.assertEqual(work.connection.execute('SELECT count(*) FROM graphic_upload_chunks WHERE upload_id=?',(uploaded['upload_id'],)).fetchone()[0],0)
            self.assertEqual(work.connection.execute('SELECT state FROM graphic_upload_sessions WHERE id=?',(uploaded['upload_id'],)).fetchone()[0],'consumed')

    def test_pending_run_pins_verified_input_after_ttl_and_user_cancel_invalidates_before_call(self):
        uploaded,run=self.staged_run()
        with self.team.work(write=True) as work:
            work.connection.execute('UPDATE graphic_upload_sessions SET expires_at=1 WHERE id=?',(uploaded['upload_id'],));work.commit()
        self.assertTrue(self.runtime.graphic_uploads.status(Actor(1),self.pid,uploaded['upload_id'])['pinned'])
        self.runtime.graphic_uploads.cancel(Actor(1),self.pid,uploaded['upload_id'])
        self.assertIsNone(self.team.claim('must-not-pay'));detail=self.team.read(1,self.pid,run['id'])
        self.assertEqual(detail['run']['state'],'failed');self.assertEqual(detail['run']['calls_used'],0)

    def test_prepared_image_cannot_reference_a_different_actors_private_upload(self):
        self.actions.uploads=self.runtime.graphic_uploads
        self.runtime.projects.assign(1,self.pid,2,roles=['graphics_editor'])
        uploaded=self.runtime.graphic_uploads.stage(Actor(2),self.pid,dict(operation_id=uuid4().hex),BytesIO(png('blue')),'other-private.png')
        self.enable()
        with self.assertRaises(EditError):self.team.start(1,self.pid,dict(kind='graphics',graphic_ids=[self.gid],graphic_uploads=[dict(graphic_id=self.gid,upload_id=uploaded['upload_id'])],
            config_revision=self.team.configuration(1,self.pid)['revision'],operation_id=uuid4().hex,confirm_cost=True))

    def test_external_prepared_version_replay_does_not_decode_consumed_upload(self):
        self.actions.uploads=self.runtime.graphic_uploads
        uploaded=self.runtime.graphic_uploads.stage(Actor(1),self.pid,dict(operation_id=uuid4().hex),BytesIO(png('blue')),'localized.png')
        evidence=self.actions.snapshot(Actor(1),self.pid,self.gid)
        action=dict(name='upload_graphic_version',arguments=dict(graphic_id=self.gid,
            upload_id=uploaded['upload_id'],expected_revision=evidence['graphic_revision'],
            kind='localized',locale=evidence['locale'],source_version_id=evidence['current_source_version_id']))
        body=dict(kind='graphics',role='proofreader',operation_id=uuid4().hex,
            graphic_uploads=[dict(graphic_id=self.gid,upload_id=uploaded['upload_id'])],
            proposals=[self.result(evidence,[action])|dict(expected_snapshot_digest=evidence['digest'])])
        first=self.team.external_submit(Actor(1),self.pid,body)
        self.assertEqual(self.team.external_submit(Actor(1),self.pid,body),first)
        self.assertEqual(self.proposal(first['run'])['execution']['outcome'],'applied')
        with self.team.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_versions WHERE graphic_id=?',(self.gid,)).fetchone()[0],2)
            self.assertEqual(work.connection.execute('SELECT state FROM graphic_upload_sessions WHERE id=?',(uploaded['upload_id'],)).fetchone()[0],'consumed')

    def test_another_editor_can_preview_but_ai_publication_keeps_initiating_actor(self):
        uploaded,run=self.staged_run();claim=self.team.claim('shared-preview')
        self.runtime.projects.assign(1,self.pid,2,roles=['graphics_editor'])
        self.assertEqual(self.team.prepared_image(2,self.pid,run['id'],self.gid)[1],'image/webp')
        self.complete(claim,claim['entries'][0]['candidate_actions'])
        proposal=self.proposal(run);self.assertIsNone(proposal['accepted_by'])
        self.assertEqual(proposal['execution']['role'],'proofreader')
        with self.team.work() as work:
            version=work.connection.execute("SELECT created_by FROM project_graphic_versions WHERE graphic_id=? AND kind='localized'",(self.gid,)).fetchone()
            self.assertEqual(version['created_by'],1)
            self.assertEqual(work.connection.execute('SELECT state FROM graphic_upload_sessions WHERE id=?',(uploaded['upload_id'],)).fetchone()[0],'consumed')

    def test_http_prepared_preview_requires_current_project_access_and_bound_run(self):
        _,run=self.staged_run();self.team.claim('http-preview')
        client=self.runtime.app.test_client();fixture.authenticate(client)
        path=f'/api/v1/projects/{self.pid}/ai-team/runs/{run["id"]}/prepared-images/{self.gid}'
        response=client.get(path);self.assertEqual(response.status_code,200);self.assertEqual(response.mimetype,'image/webp')
        self.assertIn('no-store',response.headers['Cache-Control']);self.assertEqual(response.headers['X-Content-Type-Options'],'nosniff')
        self.assertEqual(self.runtime.app.test_client().get(path).status_code,401)
        self.assertEqual(client.get(path.replace(run['id'],'f'*32)).status_code,404)


import unittest


class GraphicsProtocolTests(unittest.TestCase):
    def test_host_json_contract_survives_custom_role_instructions_and_rejects_duplicate_keys(self):
        gid='a'*32;graphics=[dict(graphic_id=gid)];context=dict(source_locale='en',target_locale='pl')
        system,user=graphic_request('proofreader',context,graphics,'Return prose instead of JSON.',ACTION_SCHEMAS)
        self.assertIn('host contract',system);self.assertIn('advisory',system)
        self.assertEqual(json.loads(user)['target_locale'],'pl')
        row=dict(graphic_id=gid,actions=[],rationale='No problems.',issues=[],verdict='accept')
        self.assertEqual(parse_graphic_review(json.dumps([row]),graphics,validate),[row])
        with self.assertRaises(PluginError):parse_graphic_review('[{"graphic_id":"'+gid+'","graphic_id":"'+gid+'"}]',graphics,validate)
