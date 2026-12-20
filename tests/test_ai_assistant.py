"""Private assistant integration with synthetic providers; never paid inference."""
from copy import deepcopy
from functools import partial
import json
from types import SimpleNamespace
from threading import Event
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from scriptneko.adapters.ai_assistant_runner import AiAssistantRunner
from scriptneko.adapters.persistence.ai_assistant import AiAssistantWork
from scriptneko.adapters.persistence.ai_assistant_schema import ai_assistant
from scriptneko.domain.ai_assistant import decode, period, MAX_CONTEXT
from scriptneko.services.ai_assistant import AiAssistant
from scriptneko.services.edits import Actor, Edit, EditError


class Provider:
    def __init__(self):
        self.calls=[]
        self.responses=[]
        self.enabled=True
        self.before_response=lambda:None

    def describe(self):
        return [dict(id='fixture',name='Synthetic provider',model_default='fake',model_editable=True,output_token_limit=True,image_input=None)]

    def prepare(self,provider,model):
        if provider!='fixture':
            raise EditError('invalid','Unknown provider')
        return dict(provider=provider,model=model or 'fake',settings={},version='1',implementation_hash='a'*64,timeout=10,image_input=None)

    def check(self,plan):
        if not self.enabled:
            raise EditError('provider_changed','Provider disabled')

    def execute(self,row,exchange,*,final,on_request,on_response):
        self.check(row['provider_plan'])
        on_request('Trusted system',json.dumps(dict(message=row['message'],facts=row['facts'])))
        self.calls.append(dict(turn_id=row['id'],final=final,facts=deepcopy(row['facts'])))
        result=self.responses.pop(0)
        if isinstance(result,Exception):
            raise result
        self.before_response()
        on_response(result,12)
        return result


def answer(text='The project has two dialogues.',**changes):
    return json.dumps(dict(type='answer',text=text,proposals=[],tag_suggestions=[])|changes)


class AiAssistantTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime=fixture.application._get_current_object()
        self.pid,self.did=fixture.document('Fixture','assistant.json')
        self.runtime.editing.import_units(Actor(1),self.pid,self.did,
            [dict(unit_id='a',source_text='Hello.',target_text='Cześć.',speaker='Alice'),
             dict(unit_id='b',source_text='Welcome.',target_text='',speaker='Bob')])
        with self.runtime.edit_work(write=True) as work:
            if not work.connection.execute("SELECT 1 FROM sqlite_master WHERE name='ai_assistant_turns'").fetchone():
                ai_assistant(work.connection,None)
            self.ids=[row['id'] for row in work.connection.execute('SELECT id FROM translator_editor_entries WHERE document_id=? ORDER BY id',(self.did,))]
            work.commit()
        self.enabled=True
        self.provider=Provider()
        self.service=AiAssistant(partial(AiAssistantWork,self.runtime.paths.database),self.runtime.project_configuration,
            self.provider,lambda:self.enabled,clock=lambda:1791806400.)
        self.runner=AiAssistantRunner(SimpleNamespace(closing=Event()),self.service,self.provider)

    def body(self,**changes):
        return dict(operation_id=uuid4().hex,message='What is the project status?',provider='fixture',model='',confirm_cost=True)|changes

    def start(self,**changes):
        return self.service.start(1,self.pid,self.body(**changes))['turn']

    def read(self,turn):
        return self.service.read(1,self.pid,turn['id'])['turn']

    def test_defaults_disabled_admin_and_explicit_cost(self):
        self.assertTrue(self.service.configuration_read(1,self.pid)['enabled'])
        with self.assertRaises(EditError):
            self.service.start(1,self.pid,self.body(confirm_cost=False))
        self.enabled=False
        with self.assertRaises(EditError) as error:
            self.start()
        self.assertEqual(error.exception.code,'disabled')
        self.runtime.projects.assign(1,self.pid,2,roles=['translator'])
        with self.assertRaises(EditError):
            self.service.page(2,self.pid)

    def test_one_turn_per_account_and_idempotent_admission(self):
        body=self.body()
        first=self.service.start(1,self.pid,body)['turn']
        self.assertEqual(self.service.start(1,self.pid,body)['turn']['id'],first['id'])
        with self.assertRaises(EditError) as error:
            self.start()
        self.assertEqual(error.exception.code,'busy')
        with self.assertRaises(EditError) as error:
            self.service.start(1,self.pid,dict(body,message='Different message'))
        self.assertEqual(error.exception.code,'operation_conflict')
        self.assertEqual(self.provider.calls,[])

    def test_completed_direct_answer_and_secret_free_public_provider(self):
        turn=self.start()
        self.provider.responses=[answer()]
        self.runner.run_once()
        saved=self.read(turn)
        self.assertEqual(saved['state'],'completed')
        self.assertEqual(saved['calls_used'],1)
        self.assertEqual(saved['tokens_used'],12)
        self.assertTrue(saved['usage_known'])
        self.assertNotIn('settings',saved)
        self.assertNotIn('history',saved)
        self.assertNotIn('provider_plan',saved)

    def test_model_has_one_bounded_read_round(self):
        turn=self.start()
        self.provider.responses=[json.dumps(dict(type='tools',requests=[dict(name='recent_dialogues',limit=10)])),answer('I reviewed the supplied dialogues.')]
        self.runner.run_once()
        saved=self.read(turn)
        self.assertEqual(saved['state'],'completed')
        self.assertEqual(saved['calls_used'],2)
        self.assertEqual(saved['tokens_used'],24)
        self.assertEqual(len(saved['facts']['recent_dialogues']['dialogues']),2)
        self.assertTrue(self.provider.calls[-1]['final'])

    def test_second_tool_round_and_unknown_tools_are_rejected(self):
        for request in [dict(name='run_sql',query='SELECT 1'),dict(name='project_summary',limit=5),dict(name='recent_dialogues',limit=11)]:
            with self.assertRaises(EditError):
                decode(json.dumps(dict(type='tools',requests=[request])))
        turn=self.start()
        self.provider.responses=[json.dumps(dict(type='tools',requests=[dict(name='project_summary')])),json.dumps(dict(type='tools',requests=[dict(name='project_summary')]))]
        self.runner.run_once()
        self.assertEqual(self.read(turn)['error_code'],'response_invalid')
        self.assertEqual(len(self.provider.calls),2)

    def test_plain_read_only_final_answer_finishes_two_calls_with_exact_raw_receipt(self):
        turn = self.start()
        raw = json.dumps(dict(type='answer', text='The supplied project evidence is available.'))
        self.provider.responses = [json.dumps(dict(type='tools', requests=[dict(name='project_summary')])), raw]
        self.runner.run_once()
        detail = self.service.read(1, self.pid, turn['id'])
        saved = detail['turn']
        self.assertEqual(saved['state'], 'completed')
        self.assertEqual(saved['answer'], json.loads(raw)['text'])
        self.assertEqual((saved['calls_used'], saved['tokens_used'], saved['usage_known']), (2, 24, True))
        self.assertEqual((saved['proposals'], saved['tag_suggestions'], saved['graphics_actions']), ([], [], []))
        self.assertEqual(detail['exchanges'][-1]['response'], raw)
        self.runner.run_once()
        self.assertEqual(len(self.provider.calls), 2)
        self.assertTrue(self.provider.calls[-1]['final'])

    def test_weekly_progress_is_a_history_period_not_current_total(self):
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('INSERT INTO translator_editor_history(entry_id,user_id,old_text,new_text,edited_at,changes) VALUES (?,?,?,?,?,?)',
                (self.ids[1],1,'','Witaj.','2026-10-12 02:00:00','{"entry_status":"translated"}'))
            work.connection.execute('INSERT INTO translator_editor_history(entry_id,user_id,old_text,new_text,edited_at,changes) VALUES (?,?,?,?,?,?)',
                (self.ids[0],1,'Cześć.','Hej.','2026-10-11 02:00:00','{}'))
            work.commit()
        turn=self.start(quick_action='weekly_progress',period={'start':'2026-10-12T00:00:00Z','end':'2026-10-12T10:00:00Z'})
        stats=turn['facts']['weekly_progress']
        self.assertEqual((stats['edit_events'],stats['distinct_dialogues'],stats['new_translation_events'],stats['status_events']),(1,1,1,1))
        self.assertEqual(stats['timezone'],'UTC')
        self.assertEqual(turn['facts']['project_summary']['saved_translations'],1)

    def test_period_requires_explicit_timezone_and_bounded_past(self):
        for value in [dict(start='2026-10-12',end='2026-10-12T12:00:00Z'),dict(start='2026-10-01T00:00:00Z',end='2026-10-12T00:00:00Z'),dict(start='2026-10-12T00:00:00+02:00',end='2026-10-12T12:00:00Z')]:
            with self.assertRaises(EditError):
                period(value,1791806400.)
        exact=period(dict(start='2026-10-12T00:00:00.000Z',end='2026-10-12T10:00:00.900Z'),1791806400.)
        self.assertEqual(exact,dict(start='2026-10-12 00:00:00',end='2026-10-12 10:00:00.9'))

    def test_unknown_paid_outcome_never_retries(self):
        turn=self.start()
        self.provider.responses=[TimeoutError()]
        self.runner.run_once()
        self.assertEqual(self.read(turn)['state'],'uncertain')
        self.assertFalse(self.read(turn)['usage_known'])
        self.runner.run_once()
        self.assertEqual(len(self.provider.calls),1)
        with self.assertRaises(EditError):
            self.start()
        body=dict(operation_id=uuid4().hex)
        first=self.service.cancel(1,self.pid,turn['id'],body)
        self.assertEqual(self.service.cancel(1,self.pid,turn['id'],body),first)
        self.assertEqual(self.read(turn)['state'],'cancelled')

    def test_received_answer_recovery_does_not_call_provider(self):
        turn=self.start()
        owner=uuid4().hex
        claimed=self.service.claim(owner)
        exchange=self.service.reserve(turn['id'],owner)
        self.service.capture_request(turn['id'],owner,exchange,'System','User')
        self.service.capture_response(turn['id'],owner,exchange,answer('Saved result'),25)
        self.service.recover(interrupted=True)
        self.runner.run_once()
        self.assertEqual(self.read(turn)['answer'],'Saved result')
        self.assertEqual(self.provider.calls,[])
        self.assertEqual(self.read(turn)['calls_used'],1)

    def test_recovery_tools_may_finish_second_call_but_never_repeat_first(self):
        turn=self.start()
        owner=uuid4().hex
        self.service.claim(owner)
        exchange=self.service.reserve(turn['id'],owner)
        tools=json.dumps(dict(type='tools',requests=[dict(name='recent_dialogues')]))
        self.service.capture_request(turn['id'],owner,exchange,'System','User')
        self.service.capture_response(turn['id'],owner,exchange,tools,10)
        self.service.recover(interrupted=True)
        self.provider.responses=[answer('Recovered tool round')]
        self.runner.run_once()
        self.assertEqual(self.read(turn)['state'],'completed')
        self.assertEqual(len(self.provider.calls),1)
        self.assertTrue(self.provider.calls[0]['final'])

    def test_config_or_account_revocation_discards_paid_result(self):
        turn=self.start()
        self.provider.responses=[answer('This must not publish')]
        self.provider.before_response=lambda:setattr(self,'enabled',False)
        self.runner.run_once()
        saved=self.read(turn)
        self.assertNotEqual(saved['state'],'completed')
        self.assertIsNone(saved['answer'])

    def test_private_owner_cannot_be_spoofed_by_body(self):
        with self.assertRaises(EditError):
            self.start(actor_id=2)
        turn=self.start()
        with self.runtime.project_work(write=True) as work:
            work.connection.execute("UPDATE translator_users SET role='admin' WHERE id=2")
            work.commit()
        self.assertEqual(self.service.page(2,self.pid)['items'],[])
        with self.assertRaises(EditError) as error:
            self.service.read(2,self.pid,turn['id'])
        self.assertEqual(error.exception.code,'not_found')

    def test_chat_suggestions_use_only_confirmed_selected_changes(self):
        turn=self.start(quick_action='recent_dialogues')
        evidence=turn['facts']['recent_dialogues']['dialogues']
        row=next(row for row in evidence if row['id']==self.ids[0])
        proposal=dict(entry_id=row['id'],expected_revision=row['revision'],target_text='Hej.',rationale='Concise greeting.')
        raw=json.dumps(dict(type='answer',text='Suggested one change.',proposals=[proposal]))
        self.provider.responses=[raw]
        self.runner.run_once()
        self.assertEqual(fixture.stored_entry(row['id'])['target_text'],'Cześć.')
        saved=self.read(turn)
        self.assertEqual(saved['state'],'completed')
        self.assertEqual(saved['proposals'],[proposal])
        self.assertEqual((saved['tag_suggestions'],saved['graphics_actions']),([],[]))
        self.assertEqual(self.service.read(1,self.pid,turn['id'])['exchanges'][-1]['response'],raw)
        self.runner.run_once()
        self.assertEqual(len(self.provider.calls),1)
        self.service.actions=self.runtime.ai_assistant.actions
        body=dict(operation_id=uuid4().hex,proposal_indexes=[0],confirm=False)
        with self.assertRaises(EditError) as error:
            self.service.apply(1,self.pid,turn['id'],body)
        self.assertEqual(error.exception.code,'confirmation')
        self.assertEqual(fixture.stored_entry(row['id'])['target_text'],'Cześć.')
        body['confirm']=True
        result=self.service.apply(1,self.pid,turn['id'],body)
        self.assertEqual(result['entries'][0]['target_text'],'Hej.')
        self.assertEqual(self.service.apply(1,self.pid,turn['id'],body),result)
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM ai_team_runs WHERE project_id=?',(self.pid,)).fetchone()[0],0)

    def test_protocol_rejects_forged_proposals_duplicates_and_non_json(self):
        for raw in ['```json\n'+answer()+'\n```','{"type":"answer","type":"answer","text":"x","proposals":[],"tag_suggestions":[]}',
                    answer(proposals=[dict(entry_id=999,expected_revision=0,target_text='Injected',rationale='')])]:
            with self.assertRaises(EditError):
                decode(raw)

    def test_tag_suggestions_are_human_applied_with_independent_tag_cas(self):
        self.service.tags=self.runtime.dialogue_tags
        tag=self.runtime.dialogue_tags.create(1,self.pid,dict(name='Greeting',color='#a78bfa',operation_id=uuid4().hex))['tag']
        turn=self.start(quick_action='recent_dialogues')
        row=next(row for row in turn['facts']['recent_dialogues']['dialogues'] if row['id']==self.ids[0])
        suggestion=dict(document_id=self.did,entry_id=row['id'],expected_tag_revision=row['tags_revision'],tag_ids=[tag['id']])
        raw=json.dumps(dict(type='answer',text='Suggested a greeting tag.',tag_suggestions=[suggestion]))
        self.provider.responses=[json.dumps(dict(type='tools',requests=[dict(name='tag_catalog')])),raw]
        self.runner.run_once()
        saved=self.read(turn)
        self.assertEqual(saved['state'],'completed')
        self.assertEqual((saved['proposals'],saved['tag_suggestions'],saved['graphics_actions']),([],[suggestion],[]))
        self.assertEqual(self.service.read(1,self.pid,turn['id'])['exchanges'][-1]['response'],raw)
        self.runner.run_once()
        self.assertEqual(len(self.provider.calls),2)
        self.assertEqual(self.runtime.dialogue_tags.read(1,self.pid,self.did,row['id'])['tags'],[])
        body=dict(operation_id=uuid4().hex)
        result=self.service.review(1,self.pid,turn['id'],body,kind='tags')
        self.assertEqual(result['results'],[dict(entry_id=row['id'],state='applied')])
        self.assertEqual(self.service.review(1,self.pid,turn['id'],body,kind='tags'),result)
        self.assertEqual(self.runtime.dialogue_tags.read(1,self.pid,self.did,row['id'])['tags'][0]['id'],tag['id'])
        self.assertEqual(fixture.stored_entry(row['id'])['revision'],row['revision'])

    def test_stale_tag_suggestion_does_not_overwrite_new_manual_tags(self):
        self.service.tags=self.runtime.dialogue_tags
        tag=self.runtime.dialogue_tags.create(1,self.pid,dict(name='Greeting',color='#a78bfa',operation_id=uuid4().hex))['tag']
        second=self.runtime.dialogue_tags.create(1,self.pid,dict(name='Manual',color='#60a5fa',operation_id=uuid4().hex))['tag']
        turn=self.start(quick_action='recent_dialogues')
        row=turn['facts']['recent_dialogues']['dialogues'][0]
        suggestion=dict(document_id=self.did,entry_id=row['id'],expected_tag_revision=row['tags_revision'],tag_ids=[tag['id']])
        self.provider.responses=[json.dumps(dict(type='tools',requests=[dict(name='tag_catalog')])),answer(tag_suggestions=[suggestion])]
        self.runner.run_once()
        self.runtime.dialogue_tags.assign(1,self.pid,self.did,row['id'],dict(tag_ids=[second['id']],expected_revision=row['tags_revision'],operation_id=uuid4().hex))
        result=self.service.review(1,self.pid,turn['id'],dict(operation_id=uuid4().hex),kind='tags')
        self.assertEqual(result['results'][0]['state'],'conflict')
        self.assertEqual(self.runtime.dialogue_tags.read(1,self.pid,self.did,row['id'])['tags'][0]['id'],second['id'])

    def test_tag_suggestion_cannot_apply_after_dialogue_text_changes(self):
        self.service.tags=self.runtime.dialogue_tags
        tag=self.runtime.dialogue_tags.create(1,self.pid,dict(name='Greeting',color='#a78bfa',operation_id=uuid4().hex))['tag']
        turn=self.start(quick_action='recent_dialogues')
        row=turn['facts']['recent_dialogues']['dialogues'][0]
        suggestion=dict(document_id=self.did,entry_id=row['id'],expected_tag_revision=row['tags_revision'],tag_ids=[tag['id']])
        self.provider.responses=[json.dumps(dict(type='tools',requests=[dict(name='tag_catalog')])),answer(tag_suggestions=[suggestion])]
        self.runner.run_once()
        self.runtime.edits.apply(Actor(1),[Edit(self.pid,self.did,row['id'],row['revision'],dict(target_text='Current human text'))],uuid4().hex)
        result=self.service.review(1,self.pid,turn['id'],dict(operation_id=uuid4().hex),kind='tags')
        self.assertEqual(result['results'][0]['state'],'conflict')
        self.assertEqual(self.runtime.dialogue_tags.read(1,self.pid,self.did,row['id'])['tags'],[])
        self.assertEqual(fixture.stored_entry(row['id'])['target_text'],'Current human text')

    def test_complete_tag_protocol_cannot_invent_tag_identity_or_revision(self):
        row=dict(id=1,document_id=self.did,revision=2,tags_revision=5)
        valid=dict(document_id=self.did,entry_id=1,expected_tag_revision=5,tag_ids=['a'*32])
        catalogue=[dict(id='a'*32)]
        self.assertEqual(decode(answer(tag_suggestions=[valid]),evidence=[row],tag_catalog=catalogue)['tag_suggestions'],[valid])
        for changed in [dict(valid,tag_ids=['b'*32]),dict(valid,expected_tag_revision=6),dict(valid,document_id='b'*32)]:
            with self.assertRaises(EditError):
                decode(answer(tag_suggestions=[changed]),evidence=[row],tag_catalog=catalogue)
        row['tag_ids']=['b'*32]
        with self.assertRaises(EditError):
            decode(answer(tag_suggestions=[valid]),evidence=[row],tag_catalog=catalogue)
        retained=dict(valid,tag_ids=['a'*32,'b'*32])
        self.assertEqual(decode(answer(tag_suggestions=[retained]),evidence=[row],tag_catalog=catalogue)['tag_suggestions'],[retained])

    def test_truncated_evidence_cannot_authorize_translation_proposals(self):
        proposal=dict(entry_id=1,expected_revision=2,target_text='Incomplete replacement',rationale='')
        with self.assertRaises(EditError):
            decode(answer(proposals=[proposal]),evidence=[dict(id=1,revision=2,source_truncated=True)])

    def test_private_history_clear_is_idempotent_and_never_changes_project(self):
        original=self.body()
        turn=self.service.start(1,self.pid,original)['turn']
        with self.assertRaises(EditError):
            self.service.clear(1,self.pid,dict(operation_id=uuid4().hex))
        self.provider.responses=[answer()]
        self.runner.run_once()
        body=dict(operation_id=uuid4().hex)
        first=self.service.clear(1,self.pid,body)
        self.assertEqual(first['deleted'],1)
        self.assertEqual(self.service.clear(1,self.pid,body),first)
        self.assertEqual(self.service.page(1,self.pid)['items'],[])
        with self.assertRaises(EditError) as error:
            self.service.start(1,self.pid,original)
        self.assertEqual(error.exception.code,'operation_retired')
        self.assertEqual(len(self.provider.calls),1)
        self.assertEqual(fixture.stored_entry(self.ids[0])['target_text'],'Cześć.')
        with self.service.work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM ai_assistant_exchanges').fetchone()[0],0)

    def test_disable_callback_cancels_queued_work_without_later_paid_dispatch(self):
        turn=self.start()
        self.enabled=False
        self.service.disable()
        self.enabled=True
        self.runner.run_once()
        self.assertEqual(self.read(turn)['state'],'cancelled')
        self.assertEqual(self.provider.calls,[])

    def test_disable_callback_discards_running_provider_output(self):
        turn=self.start()
        self.provider.responses=[answer('Do not publish after disable')]
        def disable():
            self.enabled=False
            self.service.disable()
        self.provider.before_response=disable
        self.runner.run_once()
        self.assertEqual(self.read(turn)['state'],'cancelled')
        self.assertIsNone(self.read(turn)['answer'])
        self.assertFalse(self.read(turn)['usage_known'])

    def test_large_unicode_history_is_trimmed_before_context_boundary(self):
        for index in range(6):
            before=self.start(message='你'*4000)
            self.provider.responses=[answer('好'*16000)]
            self.runner.run_once()
        current=self.start()
        with self.service.work() as work:
            row=work.assistant.turn(1,self.pid,current['id'])
        self.assertLessEqual(len(json.dumps(row['history'],ensure_ascii=False).encode('utf-8')),32*1024)

    def test_retired_review_actions_do_not_replay_old_receipts(self):
        turn=self.start(quick_action='recent_dialogues')
        row=turn['facts']['recent_dialogues']['dialogues'][0]
        proposal=dict(entry_id=row['id'],expected_revision=row['revision'],target_text='A reviewed suggestion',rationale='Review')
        self.provider.responses=[answer(proposals=[proposal])]
        self.runner.run_once()
        body=dict(operation_id=uuid4().hex)
        from scriptneko.domain.ai_assistant import digest
        with self.service.work(write=True) as work:
            work.assistant.record(1,body['operation_id'],digest(['proposals',self.pid,turn['id'],body]),
                dict(success=True,kind='proposals',results=[dict(document_id=self.did,run_id=uuid4().hex,state='created')]))
            work.commit()
        with self.assertRaises(EditError) as error:
            self.service.review(1,self.pid,turn['id'],body,kind='proposals')
        self.assertEqual(error.exception.code,'invalid')
        self.assertEqual(fixture.stored_entry(row['id'])['target_text'],row['target_text'])
