"""Selected member access and atomic token limits; every provider is synthetic."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from functools import partial
from types import SimpleNamespace
from threading import Event
import json
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from test_ai_assistant import Provider, answer
from scriptneko.adapters.ai_assistant_runner import AiAssistantRunner
from scriptneko.adapters.persistence.ai_assistant import AiAssistantWork
from scriptneko.domain.ai_assistant_limits import (DEFAULT_ACCOUNT_LIMITS,
    DEFAULT_INSTALLATION_LIMITS, request_reservation, validate_installation)
from scriptneko.services.ai_assistant import AiAssistant
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.projects import ProjectError


class AiAssistantAccessBudgetTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime=fixture.application._get_current_object()
        self.pid,_=fixture.document('Fixture','assistant-budget.json')
        self.provider=Provider()
        self.enabled=True
        self.limit_values=deepcopy(DEFAULT_INSTALLATION_LIMITS)
        self.now=1791806400.
        self.service=AiAssistant(partial(AiAssistantWork,self.runtime.paths.database),self.runtime.project_configuration,
            self.provider,lambda:self.enabled,budget_limits=lambda:self.limit_values,clock=lambda:self.now)
        self.runner=AiAssistantRunner(SimpleNamespace(closing=Event()),self.service,self.provider)

    def body(self):
        return dict(operation_id=uuid4().hex,message='Show the current project status.',provider='fixture',model='',confirm_cost=True)

    def grant(self,enabled=True,**changes):
        self.runtime.projects.assign(1,self.pid,2)
        before=next(row for row in self.runtime.projects.members(1,self.pid) if row['id']==2)
        body=dict(operation_id=uuid4().hex,revision=before['ai_chat_revision'],allow_ai_chat=enabled,
                  limits=before['ai_chat_limits'])|changes
        return self.runtime.projects.set_ai_chat(1,self.pid,2,body),body

    def start(self,uid=1):
        return self.service.start(uid,self.pid,self.body())['turn']

    def test_only_admin_by_default_and_project_scoped_explicit_grant(self):
        self.runtime.projects.assign(1,self.pid,2)
        before=self.runtime.projects.members(1,self.pid)[0]
        self.assertFalse(before['allow_ai_chat'])
        with self.assertRaises(EditError) as denied:
            self.service.configuration_read(2,self.pid)
        self.assertEqual(denied.exception.code,'forbidden')
        _,body=self.grant()
        with self.assertRaises(ProjectError) as denied:
            self.runtime.projects.set_ai_chat(2,self.pid,2,body)
        self.assertEqual(denied.exception.code,'forbidden')
        self.assertTrue(self.service.configuration_read(2,self.pid)['can_chat'])
        self.assertEqual(self.runtime.projects.roles(1,self.pid,2),[])
        other=self.runtime.projects.create(1,dict(folder='Other',name='Other'))['id']
        self.runtime.projects.assign(1,other,2)
        with self.assertRaises(EditError):
            self.service.configuration_read(2,other)

    def test_permissions_cas_receipt_and_revocation_regrant_tombstone(self):
        first,body=self.grant()
        self.assertEqual(self.runtime.projects.set_ai_chat(1,self.pid,2,body),first)
        with self.assertRaises(ProjectError):
            self.runtime.projects.set_ai_chat(1,self.pid,2,body|dict(allow_ai_chat=False))
        with self.assertRaises(ProjectError):
            self.runtime.projects.set_ai_chat(1,self.pid,2,body|dict(operation_id=uuid4().hex))
        self.runtime.projects.assign(1,self.pid,2,remove=True)
        self.runtime.projects.assign(1,self.pid,2)
        current=self.runtime.projects.members(1,self.pid)[0]
        self.assertFalse(current['allow_ai_chat'])
        self.assertGreater(current['ai_chat_revision'],first['ai_chat_revision'])
        # A received old command remains an old receipt and never re-enables.
        self.assertEqual(self.runtime.projects.set_ai_chat(1,self.pid,2,body),first)
        self.assertFalse(self.runtime.projects.members(1,self.pid)[0]['allow_ai_chat'])

    def test_imported_membership_revocation_initializes_local_revision_clock(self):
        with self.runtime.project_work(write=True) as work:
            work.connection.execute('INSERT INTO translator_project_access(user_id,project_id,granted_by) VALUES (2,?,1)',(self.pid,))
            work.commit()
        old=self.runtime.projects.members(1,self.pid)[0]
        self.runtime.projects.assign(1,self.pid,2,remove=True)
        self.runtime.projects.assign(1,self.pid,2)
        current=self.runtime.projects.members(1,self.pid)[0]
        self.assertGreater(current['ai_chat_revision'],old['ai_chat_revision'])
        with self.assertRaises(ProjectError):
            self.runtime.projects.set_ai_chat(1,self.pid,2,dict(operation_id=uuid4().hex,
                revision=old['ai_chat_revision'],allow_ai_chat=True,limits=old['ai_chat_limits']))

    def test_permission_revocation_blocks_queued_and_received_paid_turn(self):
        self.grant()
        turn=self.start(2)
        self.grant(False)
        self.runner.run_once()
        self.assertEqual(self.provider.calls,[])
        with self.service.work() as work:
            self.assertEqual(work.assistant.by_id(turn['id'])['state'],'failed')
        self.grant()
        turn=self.start(2)
        self.provider.responses=[answer('Do not disclose after revocation')]
        self.provider.before_response=lambda:self.grant(False)
        self.runner.run_once()
        with self.service.work() as work:
            saved=work.assistant.by_id(turn['id'])
            self.assertNotEqual(saved['state'],'completed')
            self.assertIsNone(saved['answer'])
            usage=work.assistant_limits.totals(self.now,uid=2)
            self.assertGreater(usage['retained_tokens'],0)

    def test_reported_usage_settles_reservation_and_keeps_admin_bounded(self):
        turn=self.start()
        self.provider.responses=[answer()]
        self.runner.run_once()
        usage=self.service.budget(1,self.pid)
        self.assertEqual(usage['account']['used']['daily_tokens'],12)
        self.assertEqual(usage['account']['used']['daily_calls'],1)
        self.assertEqual(usage['account']['used']['retained_tokens'],0)
        with self.service.work() as work:
            exchange=work.assistant.exchanges(turn['id'])[0]
            reservation=work.assistant_limits.reservation(exchange['id'])
        self.assertEqual(reservation['output_limit'],2048)
        self.assertGreater(reservation['reserved_tokens'],12)
        self.limit_values['account_daily_calls']=1
        self.provider.responses=[answer()]
        second=self.start()
        self.runner.run_once()
        self.assertEqual(len(self.provider.calls),1)
        saved=self.service.read(1,self.pid,second['id'])['turn']
        self.assertEqual(saved['error_code'],'budget_calls')
        self.assertEqual(saved['calls_used'],0)
        self.assertTrue(saved['usage_known'])

    def test_conservative_input_admission_happens_before_generation(self):
        self.limit_values['account_daily_tokens']=1
        turn=self.start()
        self.provider.responses=[answer()]
        self.runner.run_once()
        self.assertEqual(self.provider.calls,[])
        saved=self.service.read(1,self.pid,turn['id'])['turn']
        self.assertEqual(saved['error_code'],'budget_request')
        self.assertEqual((saved['calls_used'],saved['tokens_used'],saved['usage_known']),(0,0,True))
        self.assertEqual(self.service.budget(1,self.pid)['account']['used']['daily_calls'],0)

    def test_unknown_paid_outcome_remains_charged_after_history_clear(self):
        turn=self.start()
        self.provider.responses=[TimeoutError()]
        self.runner.run_once()
        saved=self.service.read(1,self.pid,turn['id'])['turn']
        self.assertEqual((saved['state'],saved['calls_used'],saved['tokens_used'],saved['usage_known']),('uncertain',1,0,False))
        before=self.service.budget(1,self.pid)['account']['used']
        self.assertGreater(before['retained_tokens'],0)
        self.assertEqual(before['daily_calls'],1)
        self.runner.run_once()
        self.assertEqual(len(self.provider.calls),1)
        self.service.cancel(1,self.pid,turn['id'],dict(operation_id=uuid4().hex))
        self.service.clear(1,self.pid,dict(operation_id=uuid4().hex))
        self.assertEqual(self.service.budget(1,self.pid)['account']['used'],before)
        with self.service.work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM ai_assistant_exchanges').fetchone()[0],0)
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM ai_assistant_token_reservations').fetchone()[0],1)

    def test_zero_reported_tokens_preserve_worst_case_and_response_is_still_usable(self):
        turn=self.start()
        owner=uuid4().hex
        self.service.claim(owner)
        exchange=self.service.reserve(turn['id'],owner)
        self.service.capture_request(turn['id'],owner,exchange,'System','User')
        self.service.capture_response(turn['id'],owner,exchange,answer(),0)
        with self.service.work() as work:
            reservation=work.assistant_limits.reservation(exchange['id'])
        self.assertEqual(reservation['state'],'unknown')
        self.assertEqual(reservation['charged_tokens'],reservation['reserved_tokens'])

    def test_request_and_response_receipts_cannot_be_rewritten_or_refunded(self):
        turn=self.start()
        owner=uuid4().hex
        self.service.claim(owner)
        exchange=self.service.reserve(turn['id'],owner)
        self.service.capture_request(turn['id'],owner,exchange,'System','User')
        self.service.capture_request(turn['id'],owner,exchange,'System','User')
        with self.assertRaises(EditError):
            self.service.capture_request(turn['id'],owner,exchange,'System','Fake')
        self.service.capture_response(turn['id'],owner,exchange,answer(),25)
        self.service.capture_response(turn['id'],owner,exchange,answer(),25)
        with self.assertRaises(EditError):
            self.service.capture_response(turn['id'],owner,exchange,answer(),1)
        self.assertEqual(self.service.budget(1,self.pid)['account']['used']['daily_tokens'],25)
        self.assertEqual(self.service.budget(1,self.pid)['account']['used']['daily_calls'],1)

    def test_budget_repository_owns_immutable_settlement_invariant(self):
        with self.service.work(write=True) as work:
            repository=work.assistant_limits
            settled,unknown=uuid4().hex,uuid4().hex
            for exchange in (settled,unknown):
                repository.reserve(exchange,1,self.pid,1000,2048,self.now,DEFAULT_INSTALLATION_LIMITS,DEFAULT_ACCOUNT_LIMITS)
            repository.settle(settled,25)
            repository.settle(settled,25)
            with self.assertRaises(EditError):
                repository.settle(settled,1)
            with self.assertRaises(EditError):
                repository.settle(settled,0)
            repository.settle(unknown,0)
            repository.settle(unknown,0)
            with self.assertRaises(EditError):
                repository.settle(unknown,1)
            self.assertEqual(repository.reservation(settled)['charged_tokens'],25)
            self.assertEqual(repository.reservation(unknown)['charged_tokens'],1000)
            work.commit()

    def test_tag_review_rechecks_chat_grant_inside_canonical_writer(self):
        self.runtime.projects.assign(1,self.pid,2,roles=['translator'])
        self.grant()
        with self.runtime.project_work() as work:
            did=work.connection.execute('SELECT id FROM documents WHERE project_id=?',(self.pid,)).fetchone()[0]
        self.runtime.editing.import_units(Actor(1),self.pid,did,
            [dict(unit_id='a',source_text='Hello.',target_text='Cześć.',speaker='Alice')])
        self.service.tags=self.runtime.dialogue_tags
        tag=self.runtime.dialogue_tags.create(1,self.pid,dict(name='Greeting',color='#a78bfa',operation_id=uuid4().hex))['tag']
        turn=self.service.start(2,self.pid,self.body()|dict(quick_action='recent_dialogues'))['turn']
        entry=turn['facts']['recent_dialogues']['dialogues'][0]
        self.provider.responses=[json.dumps(dict(type='tools',requests=[dict(name='tag_catalog')])),
            answer(tag_suggestions=[dict(document_id=did,entry_id=entry['id'],
                expected_tag_revision=entry['tags_revision'],tag_ids=[tag['id']])])]
        canonical=self.runtime.dialogue_tags
        self.runner.run_once()
        self.assertEqual(self.service.read(2,self.pid,turn['id'])['turn']['state'],'completed')
        original=canonical.work
        def revoked_before_writer(**kwargs):
            if kwargs.get('write'):
                self.grant(False)
            return original(**kwargs)
        with patch.object(canonical,'work',revoked_before_writer):
            with self.assertRaises(EditError) as error:
                self.service.review(2,self.pid,turn['id'],dict(operation_id=uuid4().hex),kind='tags')
            self.assertEqual(error.exception.code,'forbidden')
        self.assertEqual(self.runtime.dialogue_tags.read(1,self.pid,did,entry['id'])['tags'],[])
        with self.runtime.project_work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM ai_team_runs WHERE project_id=?',(self.pid,)).fetchone()[0],0)

    def test_translation_application_rechecks_chat_grant_inside_writer(self):
        self.runtime.projects.assign(1,self.pid,2,roles=['translator'])
        self.grant()
        with self.runtime.project_work() as work:
            did=work.connection.execute('SELECT id FROM documents WHERE project_id=?',(self.pid,)).fetchone()[0]
        self.runtime.editing.import_units(Actor(1),self.pid,did,
            [dict(unit_id='a',source_text='Hello.',target_text='Cześć.',speaker='Alice')])
        self.service.actions=self.runtime.ai_assistant.actions
        turn=self.service.start(2,self.pid,self.body()|dict(quick_action='recent_dialogues'))['turn']
        entry=turn['facts']['recent_dialogues']['dialogues'][0]
        self.provider.responses=[answer(proposals=[dict(entry_id=entry['id'],expected_revision=entry['revision'],target_text='Hej.',rationale='Shorter greeting.')])]
        self.runner.run_once()
        original=self.service.work
        def revoked_before_writer(**kwargs):
            if kwargs.get('write'):
                self.grant(False)
            return original(**kwargs)
        with patch.object(self.service,'work',revoked_before_writer):
            with self.assertRaises(EditError) as error:
                self.service.apply(2,self.pid,turn['id'],dict(operation_id=uuid4().hex,proposal_indexes=[0],confirm=True))
        self.assertEqual(error.exception.code,'forbidden')
        self.assertEqual(fixture.stored_entry(entry['id'])['target_text'],'Cześć.')

    def test_atomic_installation_and_cross_project_account_reservations(self):
        maximum=dict(DEFAULT_INSTALLATION_LIMITS,daily_calls=1,account_daily_calls=1)
        account=dict(DEFAULT_ACCOUNT_LIMITS,daily_calls=1)
        def attempt(_):
            try:
                with self.service.work(write=True) as work:
                    work.assistant_limits.reserve(uuid4().hex,1,self.pid,100,2048,self.now,maximum,account)
                    work.commit()
                return True
            except EditError:
                return False
        with ThreadPoolExecutor(max_workers=2) as executor:
            self.assertEqual(sorted(executor.map(attempt,range(2))),[False,True])
        with self.service.work(write=True) as work:
            with self.assertRaises(EditError):
                work.assistant_limits.reserve(uuid4().hex,1,'b'*32,100,2048,self.now,DEFAULT_INSTALLATION_LIMITS,account)
            work.assistant_limits.reserve(uuid4().hex,2,'b'*32,100,2048,self.now,DEFAULT_INSTALLATION_LIMITS,DEFAULT_ACCOUNT_LIMITS)
            work.commit()
        self.assertEqual(self.service.budget(1,self.pid)['installation']['used']['daily_calls'],2)

    def test_explicit_member_budget_can_be_lower_than_account_budget(self):
        self.grant(limits=dict(daily_tokens=1,daily_calls=1,monthly_tokens=1))
        turn=self.start(2)
        self.provider.responses=[answer()]
        self.runner.run_once()
        self.assertEqual(self.provider.calls,[])
        self.assertEqual(self.service.read(2,self.pid,turn['id'])['turn']['error_code'],'budget_request')

    def test_refused_second_call_preserves_only_the_first_paid_call_and_known_usage(self):
        self.limit_values['account_daily_calls']=1
        turn=self.start()
        self.provider.responses=[json.dumps(dict(type='tools',requests=[dict(name='project_summary')])),answer()]
        self.runner.run_once()
        result=self.service.read(1,self.pid,turn['id'])
        self.assertEqual(len(self.provider.calls),1)
        self.assertEqual((result['turn']['error_code'],result['turn']['calls_used'],result['turn']['tokens_used'],result['turn']['usage_known']),('budget_calls',1,12,True))
        self.assertIsNone(result['exchanges'][1]['request'])
        self.assertEqual(self.service.budget(1,self.pid)['account']['used']['daily_calls'],1)
        self.runner.run_once()
        self.assertEqual(len(self.provider.calls),1)

    def test_remaining_tokens_and_output_limit_change_have_distinct_predispatch_errors(self):
        self.limit_values['account_daily_tokens']=10000
        with self.service.work(write=True) as work:
            exchange=uuid4().hex
            work.assistant_limits.reserve(exchange,1,self.pid,9000,2048,self.now,self.limit_values,
                dict(DEFAULT_ACCOUNT_LIMITS,daily_tokens=10000))
            work.assistant_limits.settle(exchange,9000)
            work.commit()
        turn=self.start()
        self.provider.responses=[answer()]
        self.runner.run_once()
        saved=self.service.read(1,self.pid,turn['id'])['turn']
        self.assertEqual((saved['error_code'],saved['calls_used'],saved['usage_known']),('budget_tokens',0,True))
        self.limit_values['account_daily_tokens']=100000
        second=self.start()
        self.limit_values['max_output_tokens']=1024
        self.runner.run_once()
        saved=self.service.read(1,self.pid,second['id'])['turn']
        self.assertEqual((saved['error_code'],saved['calls_used'],saved['usage_known']),('output_limit_changed',0,True))
        self.assertEqual(self.provider.calls,[])

    def test_local_exchange_preparation_is_not_counted_and_a_refusal_replay_never_dispatches(self):
        self.limit_values['account_daily_tokens']=1
        body=self.body()
        turn=self.service.start(1,self.pid,body)['turn']
        self.provider.responses=[answer()]
        self.runner.run_once()
        again=self.service.start(1,self.pid,body)['turn']
        self.assertEqual((again['id'],again['calls_used'],again['usage_known']),(turn['id'],0,True))
        self.runner.run_once()
        self.assertEqual(self.provider.calls,[])
        with self.service.work() as work:
            exchange=work.assistant.exchanges(turn['id'])[0]
            self.assertIsNone(exchange['request'])
            self.assertEqual(exchange['state'],'failed')
            self.assertIsNone(work.assistant_limits.reservation(exchange['id']))

    def test_recovery_reuses_local_preparation_without_repeating_a_received_call(self):
        turn=self.start()
        owner=uuid4().hex
        self.service.claim(owner)
        # Startup may interrupt a claimed turn before any exchange exists.
        self.service.recover(interrupted=True)
        self.service.claim(owner)
        first=self.service.reserve(turn['id'],owner)
        # Preparing an exchange has not admitted or charged a model request.
        self.service.recover(interrupted=True)
        claimed=self.service.claim(uuid4().hex)
        owner=claimed['turn']['lease_owner']
        self.assertEqual(self.service.reserve(turn['id'],owner),first)
        tools=json.dumps(dict(type='tools',requests=[dict(name='project_summary')]))
        self.service.capture_request(turn['id'],owner,first,'System','User')
        self.service.capture_response(turn['id'],owner,first,tools,12)
        second=self.service.reserve(turn['id'],owner)
        self.service.recover(interrupted=True)
        self.provider.responses=[answer('Recovered final answer')]
        self.runner.run_once()
        saved=self.service.read(1,self.pid,turn['id'])
        self.assertEqual((saved['turn']['state'],saved['turn']['calls_used'],saved['turn']['tokens_used'],saved['turn']['usage_known']),('completed',2,24,True))
        self.assertEqual([row['id'] for row in saved['exchanges']],[first['id'],second['id']])
        self.assertEqual(len(self.provider.calls),1)
        self.assertTrue(self.provider.calls[0]['final'])
        self.assertEqual(self.service.budget(1,self.pid)['account']['used']['daily_calls'],2)

    def test_recovery_retains_an_admitted_unknown_outcome_without_redispatch(self):
        turn=self.start()
        owner=uuid4().hex
        self.service.claim(owner)
        exchange=self.service.reserve(turn['id'],owner)
        self.service.capture_request(turn['id'],owner,exchange,'System','User')
        before=self.service.budget(1,self.pid)['account']['used']
        self.service.recover(interrupted=True)
        self.runner.run_once()
        saved=self.service.read(1,self.pid,turn['id'])
        self.assertEqual((saved['turn']['state'],saved['turn']['calls_used'],saved['turn']['usage_known']),('uncertain',1,False))
        self.assertEqual(saved['exchanges'][0]['state'],'uncertain')
        with self.service.work() as work:
            self.assertEqual(work.assistant_limits.reservation(exchange['id'])['state'],'unknown')
        self.assertEqual(self.service.budget(1,self.pid)['account']['used'],before)
        self.assertEqual(self.provider.calls,[])

    def test_utc_rollover_resets_day_without_resetting_month(self):
        with self.service.work(write=True) as work:
            work.assistant_limits.reserve(uuid4().hex,1,self.pid,100,2048,self.now,DEFAULT_INSTALLATION_LIMITS,DEFAULT_ACCOUNT_LIMITS)
            work.commit()
        self.now+=86400
        usage=self.service.budget(1,self.pid)['account']['used']
        self.assertEqual((usage['daily_tokens'],usage['daily_calls'],usage['monthly_tokens']),(0,0,100))
        self.now+=31*86400
        self.assertEqual(self.service.budget(1,self.pid)['account']['used']['monthly_tokens'],0)

    def test_budget_configuration_and_unicode_reservation_are_strict(self):
        for changes in [dict(max_output_tokens=True),dict(max_output_tokens=0),dict(account_daily_tokens=DEFAULT_INSTALLATION_LIMITS['daily_tokens']+1),dict(daily_calls='200')]:
            with self.assertRaises(EditError):
                validate_installation(dict(DEFAULT_INSTALLATION_LIMITS,**changes))
        self.assertEqual(request_reservation('😀','ż',2048),4+2+4096+2048)

    def test_global_budget_contract_saves_all_seven_fields_with_receipt_and_rejects_invalid_values(self):
        client=self.runtime.app.test_client();fixture.authenticate(client)
        path='/api/v1/settings/global'
        before=client.get(path).json
        self.assertEqual(before['values']['AI_CHAT_LIMITS'],DEFAULT_INSTALLATION_LIMITS)
        for bad in [None,{},dict(DEFAULT_INSTALLATION_LIMITS,max_output_tokens=True),
                    dict(DEFAULT_INSTALLATION_LIMITS,max_output_tokens=8193),
                    dict(DEFAULT_INSTALLATION_LIMITS,account_daily_tokens=DEFAULT_INSTALLATION_LIMITS['daily_tokens']+1)]:
            response=client.patch(path,json=dict(operation_id=uuid4().hex,revision=before['revision'],values={'AI_CHAT_LIMITS':bad}))
            self.assertEqual(response.status_code,400,response.json)
        changed=dict(DEFAULT_INSTALLATION_LIMITS,account_daily_tokens=50000,max_output_tokens=1024)
        command=dict(operation_id=uuid4().hex,revision=before['revision'],values={'AI_CHAT_LIMITS':changed})
        response=client.patch(path,json=command)
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(response.json['values']['AI_CHAT_LIMITS'],changed)
        self.assertTrue(client.patch(path,json=command).json['replayed'])
        self.assertEqual(self.runtime.ai_assistant.installation_limits(),changed)


class AiAssistantMemberHttpTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime=fixture.application._get_current_object()
        self.pid,_=fixture.document('Fixture','assistant-member-http.json')
        self.runtime.projects.assign(1,self.pid,2)
        self.admin=self.runtime.app.test_client();fixture.authenticate(self.admin)
        self.member=self.runtime.app.test_client();fixture.authenticate(self.member,admin=False)
        self.url=f'/api/v1/projects/{self.pid}/members/2/ai-chat'

    def body(self):
        row=self.runtime.projects.members(1,self.pid)[0]
        return dict(operation_id=uuid4().hex,revision=row['ai_chat_revision'],allow_ai_chat=True,limits=row['ai_chat_limits'])

    def test_admin_authorization_and_csrf_precede_command_body(self):
        self.assertEqual(self.member.patch(self.url,data='{broken',content_type='application/json').status_code,403)
        self.assertEqual(self.runtime.app.test_client().patch(self.url,data='{broken',content_type='application/json').status_code,401)
        self.assertEqual(self.admin.patch(self.url,json=self.body(),headers={'X-CSRF-Token':'wrong'}).status_code,403)
        self.assertFalse(self.runtime.projects.members(1,self.pid)[0]['allow_ai_chat'])

    def test_grant_receipt_and_stale_revision(self):
        body=self.body()
        response=self.admin.patch(self.url,json=body)
        self.assertEqual(response.status_code,200,response.json)
        self.assertTrue(response.json['allow_ai_chat'])
        self.assertEqual(self.admin.patch(self.url,json=body).json,response.json)
        self.assertEqual(self.admin.patch(self.url,json=body|dict(operation_id=uuid4().hex)).status_code,409)
        self.assertEqual(self.runtime.ai_assistant.configuration_read(2,self.pid)['can_chat'],True)

    def test_membership_limits_payload_size_and_body_shape(self):
        self.assertEqual(self.admin.patch(self.url,data='x'*16385,content_type='application/json').status_code,413)
        for body in [self.body()|dict(allow_ai_chat=1),self.body()|dict(admin=True),self.body()|dict(revision=True)]:
            self.assertEqual(self.admin.patch(self.url,json=body).status_code,400)
        self.runtime.projects.assign(1,self.pid,2,remove=True)
        self.assertEqual(self.admin.patch(self.url,json=dict(operation_id=uuid4().hex,revision=0,allow_ai_chat=True,limits=DEFAULT_ACCOUNT_LIMITS)).status_code,404)
