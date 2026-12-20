"""Synthetic Madman admission, recovery and canonical-service integration tests."""
from copy import deepcopy
from functools import partial
import json
from threading import Thread
from unittest.mock import patch
from uuid import uuid4
import test_plugin_app as fixture
from scriptneko.adapters.persistence.ai_team import AiTeamWork
from scriptneko.adapters.persistence.project_automation import AutomationRepository
from scriptneko.adapters.project_automation_actions import AutomationActions
from scriptneko.adapters.project_automation_research import GameResearch
from scriptneko.domain.project_automation import DEFAULTS, plan
from scriptneko.services.project_automation import ProjectAutomation
from scriptneko.services.edits import Actor, EditError

class SyntheticActions:
    def __init__(self):self.calls=0;self.mode='normal';self.halted=0
    def describe(self,uid,pid):return dict(providers=[],money={},research={})
    def preflight(self,uid,pid,value):return dict(blockers=[],warnings=[],scope={'files':[]},steps=[{'stage':'context','scope':{}}])
    def advance(self,service,run,step,owner):
        if self.mode=='waiting':return dict(waiting=True)
        if step['data'].get('response'):return dict(result={'recovered':True})
        service.capture_dispatch(run,step,owner,uuid4().hex,100)
        self.calls+=1
        if self.mode=='uncertain':raise TimeoutError('private transport detail never becomes a public error')
        if self.mode=='unexpected_dispatch_failure':raise RuntimeError('Synthetic exception after durable intent')
        if self.mode=='missing_response_capture':return dict(result={'incomplete_evidence':True})
        service.capture_response(run['id'],step['id'],owner,'{"accepted":true}',20)
        if self.mode=='after_response_crash':raise RuntimeError('private crash after durable response')
        return dict(result={'accepted':True})
    def halt(self,run,step):self.halted+=1;return True

class AutomationTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime=fixture.application._get_current_object();self.pid=fixture.project_id();self.now=1000.
        self.port=SyntheticActions();self.work=partial(AiTeamWork,self.runtime.paths.database)
        self.service=ProjectAutomation(self.work,self.port,repository=AutomationRepository,clock=lambda:self.now)
        self.value=deepcopy(DEFAULTS)|{'strict_cost':False,'create_patch':False,'enrich':False}
    def start(self,**changes):
        body=dict(operation_id=uuid4().hex,confirm_cost=True,plan=self.value|changes)
        return body,self.service.start(1,self.pid,body)['run']
    def row(self,rid):return self.service.read(1,self.pid,rid)
    def control(self,rid,action):
        row=self.row(rid)['run'];return self.service.control(1,self.pid,rid,dict(action=action,expected_revision=row['revision'],operation_id=uuid4().hex))
    def test_plan_rejects_zero_unlimited_and_bool_budgets(self):
        for key in ('max_turns','max_tokens','max_cost_micros','max_seconds','max_output_tokens','max_input_bytes','cost_per_turn_micros'):
            for invalid in (0,True,-1):
                with self.assertRaises(EditError):plan(self.value|{key:invalid})
        self.assertTrue(DEFAULTS['strict_cost'])
    def test_duplicate_start_replays_one_parent_and_mismatch_rejected(self):
        body,run=self.start();self.assertEqual(self.service.start(1,self.pid,body)['run']['id'],run['id'])
        with self.assertRaises(EditError)as error:self.service.start(1,self.pid,body|{'plan':self.value|{'max_turns':10}})
        self.assertEqual(error.exception.code,'operation_conflict')
        with self.work()as work:self.assertEqual(work.connection.execute('SELECT COUNT(*)FROM project_automation_runs').fetchone()[0],1)
    def test_full_parent_completion_commits_budget_and_events(self):
        _,run=self.start();self.service.run_once('owner');self.service.run_once('owner')
        result=self.row(run['id']);self.assertEqual(result['run']['state'],'completed');self.assertEqual(self.port.calls,1)
        self.assertEqual(result['run']['turns_used'],1);self.assertEqual(result['run']['tokens_used'],20)
        self.assertEqual(result['run']['tokens_reserved'],0);self.assertEqual(result['run']['cost_committed_micros'],self.value['cost_per_turn_micros'])
        self.assertTrue(any(row['kind']=='dispatch_reserved'for row in result['events']))
    def test_concurrent_dispatches_cannot_exceed_any_parent_cap(self):
        self.port.mode='waiting';_,run=self.start(max_turns=1,max_tokens=100,max_cost_micros=self.value['cost_per_turn_micros']);self.service.run_once('first')
        sid=self.row(run['id'])['steps'][0]['id'];results=[]
        def reserve():
            try:
                with self.work(write=True)as work:self.service.reserve_in_work(work,run['id'],sid,uuid4().hex,100);work.commit()
                results.append('admitted')
            except EditError as error:results.append(error.code)
        workers=[Thread(target=reserve)for _ in range(2)]
        for worker in workers:worker.start()
        for worker in workers:worker.join()
        self.assertCountEqual(results,['admitted','budget']);row=self.row(run['id'])['run']
        self.assertEqual((row['turns_used'],row['tokens_reserved'],row['cost_reserved_micros']),(1,100,self.value['cost_per_turn_micros']))
    def test_unknown_paid_outcome_survives_recovery_and_is_not_retried(self):
        self.port.mode='uncertain';_,run=self.start();self.service.run_once('owner');self.service.recover(interrupted=True)
        row=self.row(run['id'])['run'];self.assertEqual(row['state'],'uncertain');self.assertEqual(row['tokens_reserved'],100)
        self.assertEqual(row['cost_reserved_micros'],self.value['cost_per_turn_micros'])
        with self.assertRaises(EditError)as error:self.control(run['id'],'resume')
        self.assertEqual(error.exception.code,'uncertain');self.assertEqual(self.port.calls,1)
    def test_retained_response_recovery_does_not_repeat_a_billed_call(self):
        self.port.mode='after_response_crash';_,run=self.start(max_turns=1);self.service.run_once('old')
        self.assertEqual(self.row(run['id'])['run']['state'],'needs_input');self.control(run['id'],'resume')
        self.service.run_once('new');self.service.run_once('new');self.assertEqual(self.row(run['id'])['run']['state'],'completed');self.assertEqual(self.port.calls,1)
    def test_pause_stop_and_resume_keep_counters_and_same_identity(self):
        self.port.mode='waiting';_,run=self.start();self.service.run_once('owner');self.control(run['id'],'pause');self.service.run_once('owner')
        self.assertEqual(self.row(run['id'])['run']['state'],'paused');self.control(run['id'],'stop');self.assertEqual(self.row(run['id'])['run']['state'],'stopped')
        self.control(run['id'],'resume');self.port.mode='normal';self.service.run_once('owner');self.service.run_once('owner')
        self.assertEqual(self.row(run['id'])['run']['state'],'completed');self.assertEqual(self.port.calls,1)
    def test_revocation_prevents_dispatch_after_start(self):
        _,run=self.start()
        with self.work(write=True)as work:work.connection.execute('UPDATE translator_users SET is_active=0 WHERE id=1');work.commit()
        self.service.run_once('owner');self.assertEqual(self.port.calls,0)
        with self.work()as work:self.assertEqual(AutomationRepository(work.connection).run(run['id'])['state'],'needs_input')
    def test_strict_mode_requires_verified_provider_bound_even_with_user_price(self):
        self.port.mode='waiting';_,run=self.start(strict_cost=True);self.service.run_once('owner');sid=self.row(run['id'])['steps'][0]['id']
        with self.assertRaises(EditError)as error:
            with self.work(write=True)as work:self.service.reserve_in_work(work,run['id'],sid,uuid4().hex,50)
        self.assertEqual(error.exception.code,'precondition');self.assertEqual(self.row(run['id'])['run']['turns_used'],0)
    def test_parent_budget_preserves_uncertain_reservations_at_restart(self):
        self.port.mode='waiting';_,run=self.start();self.service.run_once('owner');sid=self.row(run['id'])['steps'][0]['id']
        with self.work(write=True)as work:
            repo=AutomationRepository(work.connection);repo.update_run(run['id'],lease_owner='dead',lease_until=900.)
            repo.update_step(sid,state='dispatching',data={'dispatch_id':'d'*32});self.service.reserve_in_work(work,run['id'],sid,'d'*32,100);work.commit()
        self.service.recover();row=self.row(run['id'])['run'];self.assertEqual(row['state'],'uncertain');self.assertEqual(row['tokens_reserved'],100)
    def test_api_rejects_anonymous_member_bad_csrf_and_unbounded_bodies(self):
        self.runtime.project_automation=self.service;url='/api/v1/projects/'+self.pid+'/automation/runs'
        client=self.runtime.app.test_client();self.assertEqual(client.get(url).status_code,401)
        fixture.authenticate(client,admin=False);self.assertEqual(client.get(url).status_code,403)
        fixture.authenticate(client);body=dict(operation_id=uuid4().hex,confirm_cost=True,plan=self.value)
        self.assertEqual(client.post(url,json=body,headers={'X-CSRF-Token':'bad'}).status_code,403)
        response=client.post(url,json=body);self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(client.get(url).json['runs'][0]['id'],response.json['run']['id'])
        self.assertEqual(client.post(url,data=b'x'*40000,content_type='application/json').status_code,413)
    def test_actual_preflight_rejects_unverified_money_guarantees(self):
        actions=AutomationActions(self.runtime)
        result=actions.preflight(1,self.pid,self.value|{'strict_cost':True})
        self.assertIn('verified_cost_bound_missing',{row['code']for row in result['blockers']})
        self.assertFalse(actions.describe(1,self.pid)['money']['strict_cost_available'])
    def test_fixed_host_research_has_two_requests_and_preserves_provenance(self):
        calls=[]
        def transport(path,params):
            calls.append((path,params))
            if len(calls)==1:return {'pages':[{'title':'Example Game (video game)','key':'Example_Game_(video_game)'}]}
            return {'type':'standard','title':'Example Game','extract':'A synthetic adventure game.','content_urls':{'desktop':{'page':'https://en.wikipedia.org/wiki/Example_Game'}}}
        result=GameResearch(transport).lookup('Example Game');self.assertEqual(len(calls),2);self.assertEqual(result['requests'],2)
        self.assertEqual(result['facts'],'A synthetic adventure game.');self.assertEqual(len(result['snapshot_sha256']),64)
        with self.assertRaises(EditError):GameResearch(lambda *_:{'pages':[{'title':'Other title'}]}).lookup('Example Game')

    def test_real_import_context_translation_review_and_qa_complete_with_provider_stub(self):
        from scriptneko.sdk import TranslationResponse
        source=self.runtime.paths.projects/'Fixture'/'madman.json'
        source.write_text(json.dumps({'entries':[{'id':'one','text':'Hello!'},{'id':'two','text':'Welcome!'}]}),encoding='utf8')
        service=self.runtime.project_automation
        desired=deepcopy(DEFAULTS)|dict(strict_cost=False,create_patch=False,enrich=False,include_graphics=False)
        calls=[]
        def generate(provider,request,config):
            calls.append(request);self.assertEqual(request.max_output_tokens,8192);self.assertEqual(config.get('MAX_RETRIES'),0)
            if request.surface=='madman':return TranslationResponse(json.dumps({'glossary':[{'term':'Hello','trans':'Cześć'}],'story_context':'Krótka scena powitania.','characters':[]}),25)
            if 'HOST TRANSLATION CONTRACT:'in request.system:
                lines=[]
                for line in request.user.splitlines():
                    uid,marker,text=line.split('::',2);lines.append(uid+'::'+('Cześć!'if text=='Hello!'else'Witaj!'))
                return TranslationResponse('\n'.join(lines),25)
            payload=json.loads(request.user)
            return TranslationResponse(json.dumps([dict(entry_id=row['entry_id'],target_text=row['candidate_text'],rationale='Synthetic review',issues=[],verdict='accept')for row in payload['entries']]),25)
        preflight=service.preflight(1,self.pid,desired);self.assertEqual(preflight['blockers'],[],preflight)
        with patch.object(self.runtime.plugins,'generate',side_effect=generate):
            run=service.start(1,self.pid,dict(operation_id=uuid4().hex,confirm_cost=True,plan=desired))['run']
            for _ in range(30):
                service.run_once('parent-owner');self.runtime.ai_team_runner.run_once()
                result=service.read(1,self.pid,run['id'])
                if result['run']['state']in {'completed','completed_with_issues','needs_input','budget_exhausted','uncertain'}:break
        self.assertEqual(result['run']['state'],'completed',result)
        self.assertEqual([row['stage']for row in result['steps']],['metadata','synchronize','inventory','context','dialogues','quality'])
        self.assertEqual(result['run']['turns_used'],3);self.assertEqual(len(calls),3)
        configured=self.runtime.project_configuration.read(1,self.pid,admin=True)
        self.assertEqual(configured['glossary'],[{'term':'Hello','trans':'Cześć'}]);self.assertIn('Krótka scena',configured['story_context'])
        with self.work()as work:
            targets=[row[0]for row in work.connection.execute('SELECT target_text FROM translator_editor_entries ORDER BY id')]
        self.assertEqual(targets,['Cześć!','Witaj!'])

    def test_unexpected_exception_after_dispatch_is_uncertain_and_never_retried(self):
        self.port.mode='unexpected_dispatch_failure';_,run=self.start();self.service.run_once('owner')
        stored=self.row(run['id'])['run'];self.assertEqual(stored['state'],'uncertain')
        self.assertEqual(stored['tokens_reserved'],100);self.assertEqual(stored['cost_reserved_micros'],self.value['cost_per_turn_micros'])
        self.assertEqual(self.service.run_once('another'),None);self.assertEqual(self.port.calls,1)

    def test_expanding_scope_over_step_limit_pauses_without_lease_retry_loop(self):
        _,run=self.start()
        with patch.object(self.port,'advance',return_value={'steps':[{'stage':'context'},{'stage':'context'}]}),patch('scriptneko.services.project_automation.MAX_STEPS',2):
            self.service.run_once('owner')
        result=self.row(run['id']);self.assertEqual(result['run']['state'],'needs_input')
        self.assertEqual(result['run']['error_code'],'too_large');self.assertEqual(len(result['steps']),1)
        with self.work()as work:self.assertIsNone(AutomationRepository(work.connection).run(run['id'])['lease_owner'])
        self.assertIsNone(self.service.run_once('later'));self.assertEqual(self.port.calls,0)

    def test_old_worker_cannot_save_response_after_lease_is_replaced(self):
        self.port.mode='waiting';_,run=self.start();self.service.run_once('owner');sid=self.row(run['id'])['steps'][0]['id']
        with self.work(write=True)as work:
            repo=AutomationRepository(work.connection);repo.update_run(run['id'],lease_owner='old',lease_until=2000.)
            repo.update_step(sid,state='dispatching',data={'dispatch_id':'e'*32})
            self.service.reserve_in_work(work,run['id'],sid,'e'*32,100)
            repo.update_run(run['id'],lease_owner='new');work.commit()
        with self.assertRaises(EditError)as error:self.service.capture_response(run['id'],sid,'old','{}',1)
        self.assertEqual(error.exception.code,'conflict')
        with self.work()as work:
            self.assertIsNone(work.connection.execute('SELECT reported_tokens FROM project_automation_dispatches WHERE id=?',('e'*32,)).fetchone()[0])
            self.assertNotIn('response',AutomationRepository(work.connection).step(sid)['data'])
        self.assertEqual(self.row(run['id'])['run']['tokens_reserved'],100)

    def test_malformed_preset_model_and_action_are_validation_errors(self):
        for values in ({'preset':[]},{'preset':{}},{'model':'bad\ud800'}):
            with self.assertRaises(EditError):plan(self.value|values)
        _,run=self.start()
        for action in ([],{},None):
            with self.assertRaises(EditError)as error:self.control_bad_action(run['id'],action)
            self.assertEqual(error.exception.code,'invalid')

    def control_bad_action(self,rid,action):
        return self.service.control(1,self.pid,rid,dict(action=action,expected_revision=0,operation_id=uuid4().hex))

    def test_stop_does_not_clear_unknown_paid_reservation_for_resume(self):
        self.port.mode='uncertain';_,run=self.start();self.service.run_once('owner')
        self.control(run['id'],'stop');self.assertEqual(self.row(run['id'])['run']['state'],'stopped')
        with self.assertRaises(EditError)as error:self.control(run['id'],'resume')
        self.assertEqual(error.exception.code,'uncertain');self.assertEqual(self.port.calls,1)
        self.assertEqual(self.row(run['id'])['run']['tokens_reserved'],100)

    def test_completed_steps_with_unresolved_dispatch_cannot_claim_completion(self):
        self.port.mode='missing_response_capture';_,run=self.start();self.service.run_once('owner');self.service.run_once('owner')
        result=self.row(run['id']);self.assertEqual(result['steps'][0]['state'],'completed')
        self.assertEqual(result['run']['state'],'uncertain');self.assertEqual(result['run']['tokens_reserved'],100)
        self.assertEqual(result['run']['cost_reserved_micros'],self.value['cost_per_turn_micros'])

    def test_research_network_intent_survives_adapter_restart_without_second_lookup(self):
        self.port.mode='waiting';_,started=self.start();self.service.run_once('owner')
        sid=self.row(started['id'])['steps'][0]['id'];calls=[]
        with self.work(write=True)as work:
            repo=AutomationRepository(work.connection)
            repo.update_run(started['id'],scope={'game_title':'Example Game','vndb_id':None},lease_owner='research',lease_until=2000.)
            run=repo.run(started['id']);step=repo.step(sid);work.commit()
        def interrupted(path,params):
            calls.append(path);raise TimeoutError('Synthetic interrupted research')
        actions=AutomationActions(self.runtime,GameResearch(interrupted))
        with self.assertRaises(TimeoutError):actions.research_step(self.service,run,step,'research')
        with self.work()as work:
            repo=AutomationRepository(work.connection);saved=repo.step(sid)
        self.assertTrue(saved['data']['research_started'])
        recovered=AutomationActions(self.runtime,GameResearch(lambda *_:self.fail('Repeated network research')))
        with self.assertRaises(EditError)as error:recovered.research_step(self.service,run,saved,'research')
        self.assertEqual(error.exception.code,'confirmation');self.assertEqual(len(calls),1)

    def graphic_parent(self,maximum):
        import test_graphic_ai_workflow as graphic_fixture
        case=graphic_fixture.GraphicWorkflowTests(methodName='runTest');case.setUp();self.addCleanup(case.doCleanups)
        case.enable('localize');self.port.mode='waiting'
        _,run=self.start(max_turns=maximum,max_tokens=2000000)
        self.service.run_once('parent');sid=self.row(run['id'])['steps'][0]['id']
        case.team.automation=self.service;case.edits.automation=self.service
        body=dict(operation_id=uuid4().hex,config_revision=case.workflow.configuration(1,self.pid)['revision'],scope={'kind':'selected','graphic_ids':[case.gid]},confirm_cost=True)
        child=case.workflow.start(1,self.pid,body,automation=dict(run_id=run['id'],step_id=sid,max_input_bytes=262144,max_output_tokens=8192))['run']
        return case,run,child

    def test_graphic_detection_image_edit_and_qa_share_parent_budget(self):
        case,run,child=self.graphic_parent(3)
        case.step();case.step();case.runner.run_once();case.step();case.step();case.step();case.step()
        detail=case.read(child);self.assertEqual(detail['run']['state'],'completed',detail)
        self.assertEqual((case.analysis.calls,case.editor.calls),(2,1))
        row=self.row(run['id'])['run'];self.assertEqual(row['turns_used'],3);self.assertEqual(row['tokens_reserved'],0)
        self.assertEqual(row['cost_committed_micros'],3*self.value['cost_per_turn_micros'])
        self.assertEqual(case.service.image(case.admin,case.project,case.gid,case.vid,'download')[0],case.red)

    def test_parent_turn_cap_blocks_image_dispatch_before_provider_call(self):
        case,run,child=self.graphic_parent(1)
        case.step();case.step();case.runner.run_once()
        self.assertEqual(case.analysis.calls,1);self.assertEqual(case.editor.calls,0)
        self.assertEqual(self.row(run['id'])['run']['turns_used'],1)
        self.assertEqual(case.service.versions(case.admin,case.project,case.gid)['total'],1)
