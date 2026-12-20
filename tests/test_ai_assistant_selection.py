"""Explicit editor selection uses only authorized saved evidence; no provider calls."""
from functools import partial
import json
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
import test_ai_assistant as assistant_fixture
from scriptneko.adapters.persistence.ai_assistant import AiAssistantRepository
from scriptneko.adapters.persistence.ai_assistant_facts import AiAssistantFactsWork
from scriptneko.services.ai_assistant_facts import AiAssistantFacts
from scriptneko.services.edits import Actor, EditError


class AssistantSelectionTests(fixture.AppTestCase):
    body=assistant_fixture.AiAssistantTests.body
    start=assistant_fixture.AiAssistantTests.start
    read=assistant_fixture.AiAssistantTests.read

    def setUp(self):
        assistant_fixture.AiAssistantTests.setUp(self)
        self.service.read_tools=AiAssistantFacts(partial(AiAssistantFactsWork,self.runtime.paths.database),
            lambda uid,pid:self.service.authorize(uid,pid,enabled=True))

    def selection(self):
        return dict(document_id=self.did,entry_id=self.ids[0])

    def test_selected_saved_dialogue_is_first_call_evidence_and_is_not_replaced_by_read_tools(self):
        turn=self.start(message='Is this dialogue okay?',selected_dialogue=self.selection())
        selected=turn['facts']['selected_dialogue']['dialogues'][0]
        self.assertEqual((selected['id'],selected['document_id'],selected['source_text'],selected['target_text']),
            (self.ids[0],self.did,'Hello.','Cześć.'))
        owner=uuid4().hex
        self.service.claim(owner)
        updated=self.service.tool_round(turn['id'],owner,dict(requests=[dict(name='dialogue_details',entry_id=self.ids[1])]))
        self.assertEqual(updated['context']['selected_dialogue'],self.selection())
        self.assertEqual(updated['facts']['selected_dialogue']['dialogues'][0]['id'],self.ids[0])
        self.assertEqual(updated['facts']['dialogue_details']['dialogues'][0]['id'],self.ids[1])
        self.assertEqual(self.provider.calls,[])

    def test_selected_dialogue_can_be_reviewed_in_one_model_call_without_extra_tool_round(self):
        turn=self.start(message='Is the current dialogue okay?',selected_dialogue=self.selection())
        self.provider.responses=[assistant_fixture.answer('The supplied saved dialogue is a greeting.')]
        self.runner.run_once()
        saved=self.read(turn)
        self.assertEqual((saved['state'],saved['calls_used'],saved['usage_known']),('completed',1,True))
        self.assertEqual(self.provider.calls[0]['facts']['selected_dialogue']['dialogues'][0]['id'],self.ids[0])

    def test_selection_rejects_payload_text_wrong_document_cross_project_and_disabled_module(self):
        for selected in (None,{},dict(document_id=self.did,entry_id=True),dict(document_id='x',entry_id=self.ids[0]),
                self.selection()|dict(target_text='Untrusted editor text')):
            with self.subTest(selected=selected),self.assertRaises(EditError) as invalid:
                self.start(selected_dialogue=selected)
            self.assertEqual(invalid.exception.code,'invalid')
        self.runtime.projects.create(1,dict(folder='Other',name='Other'))
        other_pid,other_did=fixture.document('Other','other.json')
        self.runtime.editing.import_units(Actor(1),other_pid,other_did,[dict(unit_id='foreign',source_text='Private other project',target_text='')])
        with self.runtime.edit_work() as work:
            other_entry=work.connection.execute('SELECT id FROM translator_editor_entries WHERE document_id=?',(other_did,)).fetchone()[0]
        for selected in (self.selection()|dict(document_id=other_did),dict(document_id=other_did,entry_id=other_entry)):
            with self.subTest(selected=selected),self.assertRaises(EditError) as absent:
                self.start(selected_dialogue=selected)
            self.assertEqual(absent.exception.code,'not_found')
        state=self.runtime.module_access.read(1,'project',self.pid)
        self.runtime.module_access.update(1,'project',self.pid,dict(operation_id=uuid4().hex,
            revision=state['revision'],modules=state['modules']|dict(dialogues=False)))
        with self.assertRaises(EditError) as denied:
            self.start(selected_dialogue=self.selection())
        self.assertEqual(denied.exception.code,'forbidden')
        self.assertEqual(self.provider.calls,[])

    def test_history_capacity_and_context_boundary_are_distinct_and_unbilled(self):
        original=AiAssistantRepository.capacity
        with patch.object(AiAssistantRepository,'capacity',lambda repository,uid:original(repository,uid)|dict(private_count=500)):
            with self.assertRaises(EditError) as full:
                self.start()
            self.assertEqual(full.exception.code,'history_limit')
        turn=self.start()
        owner=uuid4().hex
        self.service.claim(owner)
        exchange=self.service.reserve(turn['id'],owner)
        self.assertEqual((self.read(turn)['calls_used'],self.read(turn)['usage_known']),(0,True))
        with self.assertRaises(EditError) as large:
            self.service.capture_request(turn['id'],owner,exchange,'System','x'*(384*1024))
        self.assertEqual(large.exception.code,'context_too_large')
        self.service.fail(turn['id'],owner,large.exception.code)
        self.assertEqual((self.read(turn)['calls_used'],self.read(turn)['usage_known']),(0,True))
        self.assertEqual(self.provider.calls,[])

    def test_selected_details_do_not_expose_a_disabled_tasks_module(self):
        snapshot=dict(version=1,project_id=self.pid,folder='Fixture',document_id=self.did,
            entry_id=self.ids[0],file_key='assistant.json',unit_id='a')
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('''INSERT INTO translator_tasks(project_id,title,body,created_by,document_id,entry_id,context_snapshot)
                VALUES (?,'Private linked task','Do not disclose disabled task text',1,?,?,?)''',
                (self.pid,self.did,self.ids[0],json.dumps(snapshot)))
            work.commit()
        state=self.runtime.module_access.read(1,'project',self.pid)
        self.runtime.module_access.update(1,'project',self.pid,dict(operation_id=uuid4().hex,
            revision=state['revision'],modules=state['modules']|dict(tasks=False)))
        turn=self.start(selected_dialogue=self.selection())
        details=turn['facts']['selected_dialogue']
        self.assertEqual(details['tasks'],[])
        self.assertNotIn('tasks',details['counts'])
        self.assertNotIn('Do not disclose',json.dumps(turn))
        self.assertEqual(self.provider.calls,[])
