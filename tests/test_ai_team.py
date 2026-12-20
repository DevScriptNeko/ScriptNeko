"""Synthetic AI workflow tests: no public providers or live projects are used."""
from copy import deepcopy
from contextlib import contextmanager
from functools import partial
from threading import Thread
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from scriptneko.adapters.persistence.ai_team import AiTeamWork, INSERT_FIELDS
from scriptneko.adapters.persistence.ai_team_schema import ai_team
from scriptneko.adapters.persistence.edits import EditsRepository
from scriptneko.domain.ai_team import defaults, digest, settings, qa, MAX_RESPONSE_BYTES
from scriptneko.services.ai_team import AiTeam
from scriptneko.services.edits import Actor, Edit, EditError


class AiTeamTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.project,self.document = fixture.document('Fixture','team.json')
        self.runtime.editing.import_units(Actor(1),self.project,self.document,
            [dict(unit_id='one',source_text='Hello {name}!',target_text='Cześć {name}!'),
             dict(unit_id='two',source_text='Welcome!',target_text='Witaj!')])
        with self.runtime.edit_work(write=True) as work:
            if not work.connection.execute("SELECT 1 FROM sqlite_master WHERE name='ai_team_runs'").fetchone():
                ai_team(work.connection,None)
            self.ids = [row['id'] for row in work.connection.execute('SELECT id FROM translator_editor_entries WHERE document_id=? ORDER BY id',(self.document,))]
            work.commit()
        self.now = 10000.
        self.plans = []
        self.team = AiTeam(partial(AiTeamWork,self.runtime.paths.database),self.runtime.project_configuration,
            self.prepare,self.runtime.edits,self.runtime.tasks,clock=lambda:self.now)

    def prepare(self,saved,context):
        self.plans.append(deepcopy(saved))
        return dict(roles={role:dict(provider='fixture',model='fake',version='1',implementation_hash='a'*64,settings={'model':'fake'})
                          for role,row in saved['roles'].items() if row['enabled']},timeout=10,
                    technical_prompt='Return exact IDs.',default_project_prompt='Translate naturally.')

    def enable(self, **changes):
        before = self.team.configuration(1,self.project)
        desired = defaults() | {'enabled':True} | changes
        return self.team.configure(1,self.project,dict(revision=before['revision'],settings=desired,operation_id=uuid4().hex))

    def start(self,ids=None):
        saved = self.team.configuration(1,self.project)
        return self.team.start(1,self.project,dict(kind='dialogues',document_id=self.document,entry_ids=ids or self.ids,
            config_revision=saved['revision'],operation_id=uuid4().hex,confirm_cost=True))['run']

    def submit(self,uid=1,**changes):
        body = dict(kind='dialogues',document_id=self.document,role='proofreader',operation_id=uuid4().hex,
            proposals=[dict(entry_id=self.ids[0],expected_revision=fixture.stored_entry(self.ids[0])['revision'],
                            target_text='Witaj {name}!',rationale='A natural greeting.')]) | changes
        return body,self.team.external_submit(Actor(uid),self.project,body)

    def proposal(self,run):
        return self.team.read(1,self.project,run['id'])['proposals'][0]


    def complete(self,claimed,*,request=True):
        run,attempt = claimed['run'],claimed['attempt']
        owner = run['lease_owner']
        if request:
            self.team.capture_request(run['id'],attempt['id'],owner,'Trusted system','Literal source data')
        self.team.capture_response(run['id'],attempt['id'],owner,'Cached fixture response',20)
        results = [dict(entry_id=entry['id'],target_text=entry['target_text']+'!',rationale='Reviewed',issues=[],verdict='revise') for entry in claimed['entries']]
        self.team.complete_attempt(run['id'],attempt['id'],owner,results)

    def test_defaults_presets_and_strict_settings(self):
        saved = self.team.configuration(1,self.project)
        self.assertFalse(saved['settings']['enabled'])
        self.assertEqual(saved['settings']['preset'],'review_existing')
        self.assertEqual({row['id'] for row in saved['presets']},{'fast_translation','review_existing','full_localization'})
        self.assertTrue(saved['can_start'])
        for invalid in [defaults()|{'auto_accept':True},defaults()|{'max_rounds':4},defaults()|{'max_calls':True},defaults()|{'preset':'full'}]:
            with self.assertRaises(EditError):
                settings(invalid)
        self.assertTrue(any(row['code']=='format_tokens_changed' for row in qa('Hello {name}','Witaj')))

    def test_configuration_cas_and_replay(self):
        before = self.team.configuration(1,self.project)
        body = dict(revision=before['revision'],settings=defaults()|{'enabled':True},operation_id=uuid4().hex)
        one = self.team.configure(1,self.project,body)
        self.assertEqual(self.team.configure(1,self.project,body),one)
        self.assertEqual(len(self.plans),1)
        with self.assertRaises(EditError) as error:
            self.team.configure(1,self.project,dict(body,operation_id=uuid4().hex))
        self.assertEqual(error.exception.code,'conflict')
        with self.assertRaises(EditError) as error:
            self.team.configure(1,self.project,dict(body,settings=defaults()))
        self.assertEqual(error.exception.code,'operation_conflict')

    def test_member_can_submit_but_cannot_pay_or_configure(self):
        self.runtime.projects.assign(1,self.project,2,roles=['translator'])
        self.assertFalse(self.team.configuration(2,self.project)['can_start'])
        body,result = self.submit(2)
        self.assertEqual(result['run']['source'],{'channel':'external'})
        self.assertEqual(self.team.external_submit(Actor(2),self.project,body),result)
        self.assertEqual(fixture.stored_entry(self.ids[0])['target_text'],'Witaj {name}!')
        with self.assertRaises(EditError):
            self.team.configure(2,self.project,dict(revision=digest(defaults()),settings=defaults(),operation_id=uuid4().hex))
        with self.assertRaises(EditError):
            self.team.external_submit(Actor(),self.project,body)

    def test_external_decision_is_atomic_canonical_edit_and_replay(self):
        body,result = self.submit()
        proposal = self.proposal(result['run'])
        self.assertEqual(fixture.stored_entry(self.ids[0])['target_text'],'Witaj {name}!')
        self.assertEqual(fixture.stored_entry(self.ids[0])['entry_status'],'edited')
        self.assertEqual(self.team.external_submit(Actor(1),self.project,body),result)
        self.assertIsNone(proposal['accepted_by'])
        with self.team.work() as work:
            op=proposal['execution']['operation_id']
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_history WHERE entry_id=? AND operation_id=?',(self.ids[0],op)).fetchone()[0],1)
            self.assertEqual(work.connection.execute("SELECT COUNT(*) FROM edit_outbox WHERE json_extract(payload,'$.operation_id')=?",(op,)).fetchone()[0],1)
            self.assertEqual(work.ai_team.run(self.project,result['run']['id'])['state'],'completed')

    def test_stale_external_decision_cannot_overwrite_browser_edit(self):
        body,result = self.submit()
        before = fixture.stored_entry(self.ids[0])
        self.runtime.edits.apply(Actor(1),[Edit(self.project,self.document,self.ids[0],before['revision'],{'target_text':'Human text'})],uuid4().hex)
        self.assertTrue(self.proposal(result['run'])['stale'])
        stale=dict(body,operation_id=uuid4().hex)
        with self.assertRaises(EditError) as error:
            self.team.external_submit(Actor(1),self.project,stale)
        self.assertEqual(error.exception.code,'conflict')
        self.assertEqual(fixture.stored_entry(self.ids[0])['target_text'],'Human text')
        self.assertEqual(self.team.runs(1,self.project)['total'],1)

    def test_locked_external_decision_rolls_back_everything(self):
        body=dict(kind='dialogues',document_id=self.document,role='proofreader',operation_id=uuid4().hex,
            proposals=[dict(entry_id=self.ids[0],expected_revision=fixture.stored_entry(self.ids[0])['revision'],
                target_text='Witaj {name}!',rationale='Reviewed')])
        with self.team.work(write=True) as work:
            work.connection.execute('UPDATE translator_editor_entries SET is_locked=1 WHERE id=?',(self.ids[0],))
            work.commit()
        with self.assertRaises(EditError) as error:
            self.team.external_submit(Actor(1),self.project,body)
        self.assertEqual(error.exception.code,'locked')
        self.assertEqual(self.team.runs(1,self.project)['total'],0)
        self.assertEqual(fixture.stored_entry(self.ids[0])['target_text'],'Cześć {name}!')

    def test_start_requires_confirmation_and_has_document_exclusivity(self):
        self.enable()
        saved = self.team.configuration(1,self.project)
        body = dict(kind='dialogues',document_id=self.document,entry_ids=self.ids,config_revision=saved['revision'],operation_id=uuid4().hex,confirm_cost=False)
        with self.assertRaises(EditError) as error:
            self.team.start(1,self.project,body)
        self.assertEqual(error.exception.code,'confirmation')
        body['confirm_cost']=True
        first = self.team.start(1,self.project,body)
        self.assertEqual(self.team.start(1,self.project,body),first)
        with self.assertRaises(EditError) as error:
            self.team.start(1,self.project,dict(body,operation_id=uuid4().hex))
        self.assertEqual(error.exception.code,'conflict')

    def test_claim_response_and_completion_publishes_final_ai_decisions(self):
        self.enable()
        run = self.start()
        claimed = self.team.claim('fixture-owner')
        self.assertEqual(claimed['run']['calls_used'],1)
        self.assertEqual(claimed['attempt']['role'],'proofreader')
        self.assertIsNone(self.team.claim('other-owner'))
        self.complete(claimed)
        detail = self.team.read(1,self.project,run['id'])
        self.assertEqual(detail['run']['state'],'completed')
        self.assertEqual(detail['run']['tokens_used'],20)
        self.assertEqual(len(detail['proposals']),2)
        self.assertNotIn('request',detail['attempts'][0])
        self.assertTrue(detail['attempts'][0]['has_request'])
        exchange=self.team.read_attempt(1,self.project,run['id'],detail['attempts'][0]['id'])
        self.assertEqual(exchange['attempt']['request'],dict(system='Trusted system',user='Literal source data'))
        self.assertEqual(fixture.stored_entry(self.ids[0])['target_text'],'Cześć {name}!!')

    def test_response_must_be_durable_before_results(self):
        self.enable()
        self.start()
        claimed = self.team.claim('owner')
        with self.assertRaises(EditError):
            self.team.complete_attempt(claimed['run']['id'],claimed['attempt']['id'],'owner',
                [dict(entry_id=entry['id'],target_text='text',rationale='') for entry in claimed['entries']])
        self.assertFalse(self.team.read(1,self.project,claimed['run']['id'])['proposals'])

    def test_paid_response_survives_late_dialogue_conflict(self):
        self.enable()
        run = self.start()
        claimed = self.team.claim('owner')
        self.team.capture_response(run['id'],claimed['attempt']['id'],'owner','Cached paid output',0)
        before = fixture.stored_entry(self.ids[0])
        self.runtime.edits.apply(Actor(1),[Edit(self.project,self.document,self.ids[0],before['revision'],{'target_text':'User changed it'})],uuid4().hex)
        with self.assertRaises(EditError) as error:
            self.team.complete_attempt(run['id'],claimed['attempt']['id'],'owner',
                [dict(entry_id=entry['id'],target_text='text',rationale='') for entry in claimed['entries']])
        self.assertEqual(error.exception.code,'conflict')
        self.team.fail_attempt(run['id'],claimed['attempt']['id'],'owner','conflict')
        detail = self.team.read(1,self.project,run['id'])
        self.assertTrue(detail['attempts'][0]['has_response'])
        self.assertEqual(self.team.read_attempt(1,self.project,run['id'],detail['attempts'][0]['id'])['attempt']['response'],'Cached paid output')
        self.assertFalse(detail['run']['usage_known'])
        self.assertFalse(detail['proposals'])

    def test_restart_and_timeout_are_not_automatically_billed_again(self):
        self.enable()
        run = self.start()
        self.team.claim('owner')
        self.assertEqual(self.team.recover(interrupted=True),1)
        self.assertIsNone(self.team.claim('next-owner'))
        current = self.team.read(1,self.project,run['id'])['run']
        body = dict(action='resume',expected_revision=current['revision'],operation_id=uuid4().hex,confirm_retry=False)
        with self.assertRaises(EditError) as error:
            self.team.control(1,self.project,run['id'],body)
        self.assertEqual(error.exception.code,'confirmation')
        self.team.control(1,self.project,run['id'],dict(body,confirm_retry=True))
        next_claim = self.team.claim('next-owner')
        self.assertEqual(next_claim['run']['calls_used'],2)
        self.assertEqual(next_claim['attempt']['round'],2)

    def test_cancel_during_provider_call_preserves_raw_response_without_proposals(self):
        self.enable()
        run = self.start()
        claimed = self.team.claim('owner')
        self.team.capture_request(run['id'],claimed['attempt']['id'],'owner','Trusted system','Literal source data')
        self.team.control(1,self.project,run['id'],dict(action='cancel',expected_revision=claimed['run']['revision'],operation_id=uuid4().hex,confirm_retry=False))
        self.assertTrue(self.team.should_cancel(run['id'],'owner'))
        self.complete(claimed,request=False)
        detail = self.team.read(1,self.project,run['id'])
        self.assertEqual(detail['run']['state'],'cancelled')
        self.assertEqual(self.team.read_attempt(1,self.project,run['id'],detail['attempts'][0]['id'])['attempt']['response'],'Cached fixture response')
        self.assertFalse(detail['proposals'])

    def test_task_intent_recovers_without_duplicate_tasks_and_records_ai_origin(self):
        _,result = self.submit()
        proposal = self.proposal(result['run'])
        body = dict(operation_id=uuid4().hex)
        original = self.runtime.tasks.mutate
        def interrupted(*args,**kwargs):
            original(*args,**kwargs)
            raise RuntimeError('simulated lost response')
        with patch.object(self.runtime.tasks,'mutate',side_effect=interrupted):
            with self.assertRaises(RuntimeError):
                self.team.task(1,self.project,proposal['id'],body)
        saved = self.team.task(1,self.project,proposal['id'],body)
        self.assertEqual(self.team.task(1,self.project,proposal['id'],body),saved)
        with self.team.work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_tasks WHERE project_id=?',(self.project,)).fetchone()[0],1)
            origin = work.connection.execute('SELECT * FROM ai_team_task_origins WHERE task_id=?',(saved['task_id'],)).fetchone()
            self.assertEqual(origin['role'],'proofreader')
            self.assertEqual(origin['proposal_id'],proposal['id'])

    def test_strict_ids_provenance_and_unicode_byte_limits(self):
        for changes in [dict(proposals=[dict(entry_id=True,expected_revision=0,target_text='x',rationale='')]),dict(actor_id=2),dict(role='unknown_role')]:
            with self.assertRaises(EditError):
                self.submit(**changes)
        body,_ = self.submit()
        other = dict(body,operation_id=uuid4().hex,proposals=[dict(body['proposals'][0],target_text='\ud800')])
        with self.assertRaises(EditError):
            self.team.external_submit(Actor(1),self.project,other)
        self.enable()
        run = self.start()
        claimed = self.team.claim('owner')
        with self.assertRaises(EditError):
            self.team.capture_response(run['id'],claimed['attempt']['id'],'owner','界'*(MAX_RESPONSE_BYTES//2),0)

    def test_revoked_owner_and_context_change_stop_dispatch(self):
        self.enable()
        run = self.start()
        with self.team.work(write=True) as work:
            work.projects.patch(self.project,{'info_text':'Changed project context'})
            work.commit()
        self.assertIsNone(self.team.claim('owner'))
        self.assertEqual(self.team.read(1,self.project,run['id'])['run']['state'],'failed')

    def test_concurrent_external_replay_has_one_canonical_edit(self):
        body=dict(kind='dialogues',document_id=self.document,role='proofreader',operation_id=uuid4().hex,
            proposals=[dict(entry_id=self.ids[0],expected_revision=fixture.stored_entry(self.ids[0])['revision'],
                target_text='Witaj {name}!',rationale='Reviewed')])
        before=fixture.stored_entry(self.ids[0])
        receipts,errors = [],[]
        def accept():
            try:
                with self.runtime.app.app_context():
                    receipts.append(self.team.external_submit(Actor(1),self.project,body))
            except EditError as error:
                errors.append(error.code)
        threads = [Thread(target=accept) for _ in range(2)]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        self.assertEqual(len(receipts),2)
        self.assertEqual(receipts[0],receipts[1])
        self.assertEqual(errors,[])
        self.assertEqual(fixture.stored_entry(self.ids[0])['revision'],before['revision']+1)
        self.assertEqual(self.team.runs(1,self.project)['total'],1)

    def test_brief_is_bounded_read_only_project_content(self):
        self.runtime.projects.assign(1,self.project,2,roles=['translator'])
        with self.team.work() as work:
            before = tuple(work.connection.iterdump())
        brief = self.team.brief(2,self.project,kind='dialogues',document_id=self.document,entry_ids=self.ids)
        self.assertEqual([row['id'] for row in brief['entries']],self.ids)
        self.assertIn('default_project_prompt',brief['context'])
        self.assertNotIn('folder',brief['context'])
        self.assertNotIn('last_edited_ip',brief['entries'][0])
        with self.team.work() as work:
            self.assertEqual(tuple(work.connection.iterdump()),before)
        self.runtime.projects.assign(1,self.project,2,remove=True)
        with self.assertRaises(EditError):
            self.team.brief(2,self.project,kind='dialogues',document_id=self.document,entry_ids=self.ids)

    def test_call_and_retry_budgets_stop_additional_dispatches(self):
        desired = defaults('full_localization') | {'enabled':True,'max_calls':1,'max_rounds':1}
        self.enable(**desired)
        run = self.start()
        claimed = self.team.claim('owner')
        self.complete(claimed)
        self.assertIsNone(self.team.claim('second-owner'))
        detail = self.team.read(1,self.project,run['id'])
        self.assertEqual(detail['run']['calls_used'],1)
        self.assertEqual(detail['run']['state'],'failed')
        self.assertEqual(len(detail['attempts']),1)
        self.assertEqual(detail['run']['error_code'],'budget')

    def test_token_budget_cannot_be_bypassed_by_confirmed_retry(self):
        desired=defaults('full_localization')|dict(enabled=True,token_budget=1,max_calls=6)
        self.enable(**desired)
        run=self.start();claim=self.team.claim('first');self.complete(claim)
        detail=self.team.read(1,self.project,run['id'])
        self.assertEqual(detail['run']['state'],'failed');self.assertEqual(detail['run']['error_code'],'budget')
        with self.assertRaises(EditError) as error:
            self.team.control(1,self.project,run['id'],dict(action='resume',expected_revision=detail['run']['revision'],
                operation_id=uuid4().hex,confirm_retry=True))
        self.assertEqual(error.exception.code,'conflict')
        self.assertIsNone(self.team.claim('must-not-pay'))
        self.assertEqual(self.team.read(1,self.project,run['id'])['run']['calls_used'],1)
        self.assertEqual(fixture.stored_entry(self.ids[0])['target_text'],'Cześć {name}!')

    def test_retained_history_has_no_lifetime_run_limit(self):
        _,first = self.submit()
        with self.team.work(write=True) as work:
            run = {key:value for key,value in work.ai_team.run(self.project,first['run']['id']).items() if key in INSERT_FIELDS['ai_team_runs']}
            for _ in range(200):
                work.ai_team.insert('ai_team_runs',dict(run,id=uuid4().hex,state='completed'))
            work.commit()
        _,next_run = self.submit()
        self.assertEqual(next_run['run']['state'],'completed')
        self.assertEqual(self.team.runs(1,self.project)['total'],202)

    def test_internal_active_capacity_prevents_run_flood(self):
        documents=[]
        for index in range(4):
            _,did=fixture.document('Fixture',f'capacity-{index}.json')
            self.runtime.editing.import_units(Actor(1),self.project,did,[dict(unit_id='one',source_text='Hello',target_text='Cześć')])
            with self.team.work() as work:
                eid=work.connection.execute('SELECT id FROM translator_editor_entries WHERE document_id=?',(did,)).fetchone()[0]
            documents.append((did,eid))
        self.enable()
        saved=self.team.configuration(1,self.project)
        for did,eid in documents[:3]:
            self.team.start(1,self.project,dict(kind='dialogues',document_id=did,entry_ids=[eid],
                config_revision=saved['revision'],operation_id=uuid4().hex,confirm_cost=True))
        did,eid=documents[3]
        with self.assertRaises(EditError) as error:
            self.team.start(1,self.project,dict(kind='dialogues',document_id=did,entry_ids=[eid],
                config_revision=saved['revision'],operation_id=uuid4().hex,confirm_cost=True))
        self.assertEqual(error.exception.code,'too_large')
        self.assertEqual(self.team.runs(1,self.project)['total'],3)

    def test_retained_storage_bytes_are_counted_before_admitting_more_proposals(self):
        with patch('scriptneko.services.ai_team.MAX_PROJECT_BYTES',2*1024*1024):
            self.submit()
            with self.assertRaises(EditError) as error:
                self.submit()
            self.assertEqual(error.exception.code,'too_large')
        self.assertEqual(self.team.runs(1,self.project)['total'],1)

    def test_internal_admission_reserves_response_and_proposal_storage(self):
        self.enable(max_calls=1)
        with patch('scriptneko.services.ai_team.MAX_PROJECT_BYTES',4*1024*1024):
            with self.assertRaises(EditError) as error:
                self.start()
            self.assertEqual(error.exception.code,'too_large')
        self.assertEqual(self.team.runs(1,self.project)['total'],0)

    def test_progress_notifications_follow_the_committed_closed_writer(self):
        self.enable()
        original = self.team.work
        active,events = [],[]
        @contextmanager
        def tracked(*,write=False):
            active.append(write)
            try:
                with original(write=write) as work:
                    yield work
            finally:
                active.pop()
        def observer(pid,run_id):
            with original() as work:
                run = work.ai_team.run(pid,run_id)
            events.append(dict(active=list(active),state=run['state'],revision=run['revision'],tokens=run['tokens_used']))
        self.team.work,self.team.changed = tracked,observer
        self.start()
        claimed = self.team.claim('owner')
        self.complete(claimed)
        self.assertEqual([event['state'] for event in events],['queued','running','running','running','completed'])
        self.assertTrue(all(not event['active'] for event in events))
        self.assertEqual(events[1]['revision'],1)
        self.assertEqual(events[3]['tokens'],20)

    def test_received_response_recovers_locally_without_another_reserved_call(self):
        self.enable(max_calls=1,max_rounds=1)
        run = self.start()
        first = self.team.claim('original-owner')
        self.team.capture_request(run['id'],first['attempt']['id'],'original-owner','System','Input')
        self.team.capture_response(run['id'],first['attempt']['id'],'original-owner','Saved response',30)
        self.assertEqual(self.team.recover(interrupted=True),1)
        second = self.team.claim('recovery-owner')
        self.assertTrue(second['recovered'])
        self.assertEqual(second['attempt']['id'],first['attempt']['id'])
        self.assertEqual(second['attempt']['response'],'Saved response')
        self.assertEqual(second['run']['calls_used'],1)
        self.team.complete_attempt(run['id'],second['attempt']['id'],'recovery-owner',
            [dict(entry_id=row['id'],target_text=row['target_text'],rationale='Recovered locally.') for row in second['entries']])
        detail = self.team.read(1,self.project,run['id'])
        self.assertEqual(len(detail['attempts']),1)
        self.assertEqual(detail['run']['tokens_used'],30)
        self.assertEqual(detail['run']['state'],'completed')

    def test_paused_unknown_provider_response_requires_explicit_cost_confirmation(self):
        self.enable()
        run = self.start()
        claim = self.team.claim('owner')
        self.team.capture_request(run['id'],claim['attempt']['id'],'owner','System','Input')
        self.team.control(1,self.project,run['id'],dict(action='pause',expected_revision=claim['run']['revision'],
            operation_id=uuid4().hex,confirm_retry=False))
        self.team.fail_attempt(run['id'],claim['attempt']['id'],'owner','timeout',uncertain=True)
        current = self.team.read(1,self.project,run['id'])['run']
        self.assertEqual(current['state'],'paused')
        command = dict(action='resume',expected_revision=current['revision'],operation_id=uuid4().hex,confirm_retry=False)
        with self.assertRaises(EditError) as error:
            self.team.control(1,self.project,run['id'],command)
        self.assertEqual(error.exception.code,'confirmation')
        self.assertEqual(self.team.read(1,self.project,run['id'])['run']['calls_used'],1)
        self.team.control(1,self.project,run['id'],dict(command,confirm_retry=True))
        retry = self.team.claim('confirmed-owner')
        self.assertFalse(retry['recovered'])
        self.assertEqual(retry['run']['calls_used'],2)

    def test_expired_claim_cannot_publish_a_late_response(self):
        self.enable()
        run = self.start()
        claim = self.team.claim('owner')
        self.now += 601
        with self.assertRaises(EditError) as error:
            self.team.capture_response(run['id'],claim['attempt']['id'],'owner','Late provider response',123)
        self.assertEqual(error.exception.code,'conflict')
        detail = self.team.read(1,self.project,run['id'])
        self.assertFalse(detail['attempts'][0]['has_response'])
        self.assertIsNone(self.team.read_attempt(1,self.project,run['id'],detail['attempts'][0]['id'])['attempt']['response'])
        self.assertEqual(detail['run']['tokens_used'],0)
        self.assertEqual(self.team.recover(),1)
        self.assertEqual(self.team.read(1,self.project,run['id'])['run']['state'],'uncertain')

    def test_task_transport_operation_cannot_poison_canonical_task_intent(self):
        operation_id = uuid4().hex
        original = self.runtime.tasks.mutate(Actor(1),self.project,'create',dict(
            command_version=2,title='Existing ordinary task',operation_id=operation_id))
        _,result = self.submit()
        proposal = self.proposal(result['run'])
        created = self.team.task(1,self.project,proposal['id'],dict(operation_id=operation_id))
        self.assertNotEqual(created['task_id'],original['task_id'])
        self.assertEqual(self.team.task(1,self.project,proposal['id'],dict(operation_id=operation_id)),created)
        with self.team.work() as work:
            intent = work.ai_team.intent(proposal['id'])
            self.assertEqual(intent['operation_id'],operation_id)
            self.assertEqual(intent['payload']['operation_id'],'ai_team_task_'+intent['id'])
            self.assertIsNotNone(intent['result'])

    def test_paused_received_recovery_does_not_need_another_call_or_round(self):
        self.enable(max_calls=1,max_rounds=1)
        run = self.start()
        claimed = self.team.claim('original-owner')
        self.team.capture_request(run['id'],claimed['attempt']['id'],'original-owner','System','Input')
        self.team.control(1,self.project,run['id'],dict(action='pause',expected_revision=claimed['run']['revision'],
            operation_id=uuid4().hex,confirm_retry=False))
        self.team.capture_response(run['id'],claimed['attempt']['id'],'original-owner','Cached received response',7)
        self.team.recover(interrupted=True)
        current = self.team.read(1,self.project,run['id'])['run']
        self.assertEqual(current['state'],'paused')
        resumed = self.team.control(1,self.project,run['id'],dict(action='resume',expected_revision=current['revision'],
            operation_id=uuid4().hex,confirm_retry=False))
        self.assertEqual(resumed['run']['calls_used'],1)
        recovery = self.team.claim('recovery-owner')
        self.assertTrue(recovery['recovered'])
        self.assertEqual(recovery['attempt']['id'],claimed['attempt']['id'])
        self.assertEqual(recovery['attempt']['round'],1)

    def test_readonly_project_member_can_read_but_cannot_submit_decisions(self):
        self.runtime.projects.assign(1,self.project,2,roles=['translator'])
        _,other = self.submit(1)
        old_body, own = self.submit(2)
        original = EditsRepository.authorize
        def readonly(repo,actor,pid,surface):
            checked = original(repo,actor,pid,surface)
            return dict(admin=False,max_status=0) if actor.user_id == 2 else checked
        with patch.object(EditsRepository,'authorize',readonly):
            detail = self.team.read(2,self.project,other['run']['id'])
            self.assertEqual(detail['proposals'][0]['execution']['outcome'],'applied')
            self.assertNotIn('can_accept',detail['proposals'][0])
            self.assertNotIn('can_decide',detail['proposals'][0])
            with self.assertRaises(EditError) as error:
                self.submit(2)
            self.assertEqual(error.exception.code,'forbidden')
            with self.assertRaises(EditError) as replay:
                self.team.external_submit(Actor(2),self.project,old_body)
            self.assertEqual(replay.exception.code,'forbidden')
            self.assertEqual(self.team.read(2,self.project,own['run']['id'])['run']['state'],'completed')
        self.assertEqual(self.team.runs(1,self.project)['total'],2)
