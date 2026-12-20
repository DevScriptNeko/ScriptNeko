"""Current module ceilings cover AI tools, cached context and opaque history.

All accounts, archives, requests and provider responses are disposable fixtures.
No external model or tunnel is invoked.
"""

from functools import partial
import json
from uuid import uuid4

import test_plugin_app as fixture
import test_ai_assistant as assistant_fixture
from scriptneko.adapters.persistence.ai_assistant_facts import AiAssistantFactsWork
from scriptneko.domain.module_access import MODULES
from scriptneko.services.ai_assistant_facts import AiAssistantFacts
from scriptneko.services.edits import EditError


class AssistantModuleTests(fixture.AppTestCase):
    setUp=assistant_fixture.AiAssistantTests.setUp
    body=assistant_fixture.AiAssistantTests.body
    start=assistant_fixture.AiAssistantTests.start

    def change(self, **changes):
        state=self.runtime.module_access.read(1,'project',self.pid)
        return self.runtime.module_access.update(1,'project',self.pid,
            dict(operation_id=uuid4().hex,revision=state['revision'],modules=state['modules']|changes))

    def stored(self, turn):
        with self.service.work() as work:
            return work.assistant.turn(1,self.pid,turn['id'])

    def test_disabled_modules_supply_no_context_or_facts_and_do_not_disable_chat(self):
        self.change(**dict.fromkeys(('dialogues','tasks','translation','characters','glossary','statistics'),False))
        turn=self.start(quick_action='recent_dialogues')
        self.assertIn('unavailable',turn['facts']['recent_dialogues'])
        self.assertIn('unavailable',turn['facts']['project_summary'])
        row=self.stored(turn)
        self.assertEqual(row['context']['characters'],[])
        self.assertEqual(row['context']['glossary'],[])
        self.assertEqual(row['context']['story_context'],'')
        self.assertEqual(row['context']['prompt'],'')
        self.assertEqual(row['context']['default_project_prompt'],'')
        self.assertEqual(row['context']['_module_scope']['modules'],[])
        self.assertEqual(self.runner.available_tools(row),[])
        self.provider.responses=[assistant_fixture.answer('These modules are unavailable.')]
        self.runner.run_once()
        self.assertEqual(self.service.read(1,self.pid,turn['id'])['turn']['state'],'completed')
        self.assertEqual(len(self.provider.calls),1)

    def test_revocation_hides_old_answers_exchanges_replay_and_future_prompt_history(self):
        body=self.body()
        turn=self.service.start(1,self.pid,body)['turn']
        self.provider.responses=[assistant_fixture.answer('PRIVATE TASK DISCUSSION')]
        self.runner.run_once()
        self.assertEqual(self.service.page(1,self.pid)['total'],1)
        self.change(tasks=False)
        self.assertEqual(self.service.page(1,self.pid)['items'],[])
        self.assertEqual(self.service.page(1,self.pid)['total'],0)
        with self.assertRaises(EditError) as denied:
            self.service.read(1,self.pid,turn['id'])
        self.assertEqual(denied.exception.code,'forbidden')
        with self.assertRaises(EditError):
            self.service.start(1,self.pid,body)
        next_turn=self.start()
        self.assertEqual(self.stored(next_turn)['history'],[])
        self.assertNotIn('tasks',self.stored(next_turn)['context']['_module_scope']['modules'])

    def test_revoked_queued_context_never_reaches_a_provider(self):
        turn=self.start()
        self.change(glossary=False)
        self.provider.responses=[assistant_fixture.answer('MUST NOT RUN')]
        self.assertIsNone(self.runner.run_once())
        self.assertEqual(self.provider.calls,[])
        self.assertEqual(self.stored(turn)['state'],'failed')
        self.assertEqual(self.stored(turn)['error_code'],'forbidden')

    def test_revocation_after_exchange_reservation_blocks_dispatch_and_token_charge(self):
        turn=self.start()
        owner=uuid4().hex
        self.service.claim(owner)
        exchange=self.service.reserve(turn['id'],owner)
        self.change(characters=False)
        with self.assertRaises(EditError) as denied:
            self.service.capture_request(turn['id'],owner,exchange,'System','CACHED PRIVATE CHARACTER')
        self.assertEqual(denied.exception.code,'forbidden')
        with self.service.work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM ai_assistant_token_reservations WHERE exchange_id=?',(exchange['id'],)).fetchone()[0],0)
        self.assertTrue(self.service.should_cancel(turn['id'],owner))

    def test_revocation_during_inference_discards_response_before_publication(self):
        turn=self.start()
        self.provider.responses=[assistant_fixture.answer('CACHED SECRET')]
        self.provider.before_response=lambda:self.change(statistics=False)
        self.runner.run_once()
        self.assertIsNone(self.stored(turn)['answer'])
        self.assertNotEqual(self.stored(turn)['state'],'completed')
        self.assertEqual(self.service.page(1,self.pid)['items'],[])

    def test_direct_fact_reads_enforce_primary_modules_and_redact_disabled_secondary_records(self):
        facts=AiAssistantFacts(partial(AiAssistantFactsWork,self.runtime.paths.database),self.service.authorize)
        with self.runtime.edit_work(write=True) as work:
            context=json.dumps(dict(version=1,project_id=self.pid,folder='Fixture',document_id=self.did,
                entry_id=self.ids[0],file_key='assistant.json',unit_id='a'))
            tid=work.connection.execute("INSERT INTO translator_tasks(project_id,title,body,created_by,entry_id,document_id,context_snapshot) VALUES (?,'PRIVATE TASK','Secret',1,?,?,?)",(self.pid,self.ids[0],self.did,context)).lastrowid
            work.commit()
        self.change(tasks=False)
        details=facts.read(1,self.pid,dict(name='dialogue_details',entry_id=self.ids[0]))
        self.assertEqual(details['tasks'],[])
        self.assertNotIn('tasks',details['counts'])
        for request in (dict(name='list_tasks'),dict(name='task_details',task_id=tid),dict(name='recent_activity')):
            with self.subTest(request=request),self.assertRaises(EditError):
                facts.read(1,self.pid,request)
        self.change(tasks=True,dialogues=False)
        details=facts.read(1,self.pid,dict(name='task_details',task_id=tid))
        self.assertNotIn('entry_id',details['task'])
        self.assertNotIn('document_id',details['task'])

    def test_account_ceiling_limits_even_an_explicitly_approved_ai_member(self):
        self.runtime.projects.assign(1,self.pid,2)
        member=next(item for item in self.runtime.projects.members(1,self.pid) if item['id']==2)
        self.runtime.projects.set_ai_chat(1,self.pid,2,dict(operation_id=uuid4().hex,revision=member['ai_chat_revision'],allow_ai_chat=True,limits=member['ai_chat_limits']))
        state=self.runtime.module_access.read(1,'account',2)
        self.runtime.module_access.update(1,'account',2,dict(operation_id=uuid4().hex,revision=state['revision'],modules=state['modules']|dict(tasks=False,glossary=False)))
        turn=self.service.start(2,self.pid,self.body())['turn']
        with self.service.work() as work:
            row=work.assistant.turn(2,self.pid,turn['id'])
        self.assertNotIn('tasks',row['context']['_module_scope']['modules'])
        self.assertEqual(row['context']['glossary'],[])
        result=self.service.facts(2,self.pid,[dict(name='list_tasks'),dict(name='glossary')],row['context'],None)
        self.assertTrue(all(value.get('unavailable') for value in result.values()))

    def test_module_enable_mid_turn_does_not_expand_frozen_tool_authority(self):
        self.change(tasks=False)
        turn=self.start()
        row=self.stored(turn)
        self.change(tasks=True)
        self.assertNotIn('list_tasks',self.runner.available_tools(row))
        result=self.service.facts(1,self.pid,[dict(name='list_tasks')],row['context'],None)
        self.assertIn('unavailable',result['list_tasks'])

    def test_malformed_scope_fails_closed_and_legacy_answers_are_conservatively_hidden(self):
        turn=self.start()
        row=self.stored(turn)
        from scriptneko.services.ai_scope import row_allowed
        with self.service.work() as work:
            for malformed in (None,{},dict(version=True,modules=[]),dict(version=1,modules=['tasks','tasks']),dict(version=1,modules=list(MODULES))):
                candidate={**row,'context':{**row['context'],'_module_scope':malformed}}
                self.assertFalse(row_allowed(work.connection,1,self.pid,candidate))
        with self.service.work(write=True) as work:
            context=dict(row['context']);context.pop('_module_scope')
            work.connection.execute('UPDATE ai_assistant_turns SET context=? WHERE id=?',(json.dumps(context),turn['id']))
            work.commit()
        self.change(tasks=False)
        self.assertEqual(self.service.page(1,self.pid)['items'],[])
        with self.assertRaises(EditError):
            self.service.read(1,self.pid,turn['id'])
