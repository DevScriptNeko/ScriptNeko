"""Disposable project data, literal searches and atomic confirmed chat edits."""
from functools import partial
import json
from uuid import uuid4

import test_plugin_app as fixture
from scriptneko.adapters.persistence.ai_assistant_facts import AiAssistantFactsWork
from scriptneko.adapters.persistence.ai_assistant import AiAssistantWork
from scriptneko.services.ai_assistant_facts import AiAssistantFacts
from scriptneko.domain.ai_assistant_tools import validate_request
from scriptneko.services.ai_assistant_changes import AiAssistantChanges
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.projects import ProjectError


class AssistantProjectToolsTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.pid, self.did = fixture.document('Fixture', 'chat-facts.json')
        self.runtime.editing.import_units(Actor(1), self.pid, self.did,
            [dict(unit_id='a', source_text='Hello.', target_text='Cześć.', speaker='Alice'),
             dict(unit_id='b', source_text='100% _ SQL \' OR 1=1 --', target_text='', speaker='Bob')])
        with self.runtime.edit_work(write=True) as work:
            self.ids = [r['id'] for r in work.connection.execute('SELECT id FROM translator_editor_entries WHERE document_id=? ORDER BY id', (self.did,))]
            work.connection.execute("INSERT INTO translator_comments(kind,entry_id,user_id,comment_text) VALUES ('editor',?,1,'Check the style')", (self.ids[0],))
            self.tid = work.connection.execute('''INSERT INTO translator_tasks(project_id,title,body,created_by,document_id,entry_id,context_snapshot)
                VALUES (?,'Style review','Consider a warmer greeting',1,?,?,?)''', (self.pid,self.did,self.ids[0],json.dumps(dict(version=1,project_id=self.pid,folder='Fixture',document_id=self.did,entry_id=self.ids[0],file_key='chat-facts.json',unit_id='a')))).lastrowid
            for i in range(12):
                work.connection.execute('INSERT INTO translator_task_comments(task_id,user_id,body) VALUES (?,1,?)', (self.tid,f'Reply {i}'))
            work.connection.execute("INSERT INTO task_activity(task_id,user_id,username,action,revision,changes) VALUES (?,1,'admin','created',0,'{}')", (self.tid,))
            work.connection.execute("INSERT INTO task_attachments(task_id,user_id,filename,size,sha256,content) VALUES (?,1,'notes.zip',3,?,?)", (self.tid,'a'*64,b'zip'))
            work.commit()
        self.enabled = True
        def authorize(uid,pid):
            if not self.enabled:
                raise EditError('forbidden','Chat grant revoked')
            try:
                self.runtime.projects.get(uid,pid)
            except ProjectError as error:
                raise EditError(error.code,str(error)) from None
        self.facts = AiAssistantFacts(partial(AiAssistantFactsWork,self.runtime.paths.database),authorize)
        self.actions = AiAssistantChanges(self.runtime.edits)

    def read(self,name,**args):
        return self.facts.read(1,self.pid,dict(name=name,**args))

    def test_document_search_uses_literal_names_and_project_scope(self):
        _, literal = fixture.document('Fixture', "100%_' OR 1=1 --.json")
        self.runtime.projects.create(1, dict(folder='OtherFiles', name='Other files', templates=['fixture']))
        fixture.document('OtherFiles', 'chat-facts-secret.json')
        for query in ('%', "' OR 1=1 --"):
            result = self.read('list_documents', q=query)
            self.assertEqual([row['id'] for row in result['documents']], [literal])
        result = self.read('list_documents', q='CHAT-FACTS')
        self.assertEqual([row['id'] for row in result['documents']], [self.did])
        self.assertEqual(result['documents'][0]['dialogue_count'], 2)
        self.assertFalse(result['documents'][0]['file_key_truncated'])

    def test_document_list_is_bounded_and_includes_empty_documents(self):
        for index in range(12):
            fixture.document('Fixture', f'empty-{index:02}.json')
        result = self.read('list_documents')
        self.assertEqual((len(result['documents']), result['total'], result['truncated']), (10, 13, True))
        empty = self.read('list_documents', q='empty-11.json', limit=1)
        self.assertEqual((empty['total'], empty['documents'][0]['dialogue_count']), (1, 0))
        for item in (dict(name='list_documents', limit=11), dict(name='list_documents', limit=0),
                     dict(name='list_documents', project_id=self.pid), dict(name='list_documents', q='x'*201)):
            with self.subTest(item=item), self.assertRaises(EditError):
                validate_request(item)

    def test_document_list_respects_current_dialogue_module_access(self):
        state = self.runtime.module_access.read(1, 'project', self.pid)
        self.runtime.module_access.update(1, 'project', self.pid,
            dict(operation_id=uuid4().hex, revision=state['revision'], modules=state['modules'] | {'dialogues': False}))
        with self.assertRaises(EditError) as denied:
            self.read('list_documents')
        self.assertEqual(denied.exception.code, 'forbidden')

    def test_dialogue_search_is_literal_and_scoped(self):
        for q in ["' OR 1=1 --",'%','_']:
            result = self.read('search_dialogues',q=q)
            self.assertEqual([r['id'] for r in result['dialogues']],[self.ids[1]])
        self.assertEqual(self.read('search_dialogues',entry_ids=[self.ids[0]])['total'],1)
        with self.assertRaises(EditError):
            self.facts.read(1,'a'*32,dict(name='dialogue_details',entry_id=self.ids[0]))

    def test_dialogue_details_include_project_discussion_without_private_fields(self):
        result = self.read('dialogue_details',entry_id=self.ids[0])
        self.assertEqual(result['comments'][0]['text'],'Check the style')
        self.assertEqual(result['tasks'][0]['id'],self.tid)
        self.assertTrue(result['history'])
        encoded=json.dumps(result)
        for private in ['ip_address','last_edited_ip','password','api_key','content','sha256']:
            self.assertNotIn('"'+private+'"',encoded)

    def test_task_replies_are_bounded_paginated_and_attachment_bytes_excluded(self):
        page = self.read('task_details',task_id=self.tid)
        self.assertEqual((len(page['replies']),page['counts']['replies'],page['next_replies_offset']),(10,12,10))
        self.assertEqual(self.read('task_details',task_id=self.tid,replies_offset=10)['replies'][0]['text'],'Reply 10')
        self.assertEqual(page['attachments'][0]['filename'],'notes.zip')
        self.assertNotIn('content',page['attachments'][0])
        self.assertNotIn('sha256',page['attachments'][0])
        listed=self.read('list_tasks',q='warmer')['tasks'][0]
        self.assertEqual(listed['id'],self.tid)
        self.assertEqual([reply['text'] for reply in listed['recent_replies']],['Reply 11','Reply 10'])
        self.assertTrue(listed['replies_truncated'])

    def test_fact_validation_rejects_authority_and_unbounded_input(self):
        for item in [dict(name='run_sql',q='SELECT 1'),dict(name='list_tasks',limit=11),dict(name='dialogue_details',entry_id=True),
                     dict(name='task_details',task_id=self.tid,replies_offset=1001),dict(name='search_dialogues',entry_ids=[1,1]),
                     dict(name='list_tasks',project_id=self.pid),dict(name='search_dialogues',q='x'*201)]:
            with self.subTest(item=item),self.assertRaises(EditError):
                validate_request(item)
        self.enabled=False
        with self.assertRaises(EditError):
            self.read('list_tasks')

    def test_real_other_project_id_does_not_cross_dialogue_or_task_scope(self):
        other=self.runtime.projects.create(1,dict(folder='OtherFacts',name='Other facts',templates=['fixture']))['id']
        for item in (dict(name='dialogue_details',entry_id=self.ids[0]),dict(name='task_details',task_id=self.tid)):
            with self.assertRaises(EditError) as error:
                self.facts.read(1,other,item)
            self.assertEqual(error.exception.code,'not_found')
        self.assertEqual(self.facts.read(1,other,dict(name='search_dialogues',entry_ids=self.ids))['total'],0)

    def test_grant_revoked_during_fact_read_blocks_disclosure(self):
        checks=[]
        def authorize(*args):
            checks.append(args)
            if len(checks)>1:
                raise EditError('forbidden','Revoked while reading')
        facts=AiAssistantFacts(partial(AiAssistantFactsWork,self.runtime.paths.database),authorize)
        with self.assertRaises(EditError):
            facts.read(1,self.pid,dict(name='list_tasks'))
        self.assertEqual(len(checks),2)

    def test_truncated_and_nul_evidence_is_marked(self):
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE translator_editor_entries SET source_text=? WHERE id=?', ('A'*2001,self.ids[0]))
            work.connection.execute('UPDATE translator_editor_entries SET source_text=? WHERE id=?', ('A\x00B',self.ids[1]))
            work.commit()
        values=self.read('search_dialogues')['dialogues']
        self.assertTrue(all(r['source_truncated'] for r in values))
        self.assertEqual(len(values[0]['source_text']),2000)

    def test_activity_uses_host_period_and_contains_actual_events(self):
        result=self.read('recent_activity',limit=3)
        self.assertTrue(result['dialogue_events'])
        self.assertEqual(result['task_events'][0]['task_id'],self.tid)
        interval=dict(start='1900-01-01 00:00:00',end='1900-01-02 00:00:00')
        empty=self.facts.read(1,self.pid,dict(name='recent_activity'),interval=interval)
        self.assertEqual(empty['dialogue_events'],[])
        self.assertEqual(empty['task_events'],[])

    def insert_turn(self):
        tid=uuid4().hex
        evidence=self.read('search_dialogues')['dialogues']
        row=dict(id=tid,project_id=self.pid,actor_id=1,operation_id=uuid4().hex,fingerprint='a'*64,message='Improve greeting',state='completed',
            provider_plan=dict(provider='fixture',model='fake'),context={},history=[],facts=dict(search_dialogues=dict(dialogues=evidence)),
            answer='A warmer greeting.',proposals=[dict(entry_id=r['id'],expected_revision=r['revision'],target_text='Witaj!',rationale='Warm') for r in evidence],
            graphics_actions=[],tag_suggestions=[],calls_used=0,tokens_used=0,usage_known=True,error_code=None,lease_owner=None,lease_until=None,review_result=None,created_at=1,updated_at=1)
        with AiAssistantWork(self.runtime.paths.database,write=True) as work:
            work.assistant.insert(row)
            work.commit()
        return tid

    def apply(self,tid,body,uid=1):
        with AiAssistantWork(self.runtime.paths.database,write=True) as work:
            result=self.actions.apply_in_work(work,uid,self.pid,tid,body)
            work.commit()
        return result

    def test_confirmed_edits_and_receipt_are_atomic_and_exactly_replayed(self):
        tid=self.insert_turn()
        with AiAssistantWork(self.runtime.paths.database,write=True) as work:
            work.assistant.update(tid,dict(review_result={'tags':{'success':True,'results':[]}}))
            work.commit()
        body=dict(operation_id=uuid4().hex,proposal_indexes=[0,1],confirm=True)
        result=self.apply(tid,body)
        self.assertEqual(len(result['entries']),2)
        self.assertEqual(self.apply(tid,body),result)
        with AiAssistantWork(self.runtime.paths.database) as work:
            self.assertTrue(work.assistant.turn(1,self.pid,tid)['review_result']['tags']['success'])
        with self.runtime.edit_work() as work:
            rows=[work.edits.entry(eid) for eid in self.ids]
            self.assertTrue(all(row['target_text']=='Witaj!' for row in rows))
            self.assertTrue(all(row['last_edited_by']==1 for row in rows))
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_history WHERE operation_id=?',(result['edit_operation_id'],)).fetchone()[0],2)
        with self.assertRaises(EditError):
            self.apply(tid,dict(body,proposal_indexes=[0]))

    def test_locked_conflict_never_applies_other_selected_entry(self):
        tid=self.insert_turn()
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE translator_editor_entries SET is_locked=1 WHERE id=?',(self.ids[1],))
            work.commit()
        with self.assertRaises(EditError) as error:
            self.apply(tid,dict(operation_id=uuid4().hex,proposal_indexes=[0,1],confirm=True))
        self.assertEqual(error.exception.code,'locked')
        self.assertEqual(fixture.stored_entry(self.ids[0])['target_text'],'Cześć.')

    def test_separate_confirmed_subsets_accumulate_without_changing_exact_receipts(self):
        tid=self.insert_turn()
        first_body=dict(operation_id=uuid4().hex,proposal_indexes=[0],confirm=True)
        second_body=dict(operation_id=uuid4().hex,proposal_indexes=[1],confirm=True)
        first=self.apply(tid,first_body)
        second=self.apply(tid,second_body)
        self.assertEqual(first['proposal_indexes'],[0])
        self.assertEqual(second['proposal_indexes'],[1])
        self.assertEqual(self.apply(tid,first_body),first)
        self.assertEqual(self.apply(tid,second_body),second)
        with AiAssistantWork(self.runtime.paths.database) as work:
            combined=work.assistant.turn(1,self.pid,tid)['review_result']['changes']
            self.assertEqual(combined['proposal_indexes'],[0,1])
            self.assertEqual({entry['id'] for entry in combined['entries']},set(self.ids))
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_history WHERE operation_id IN (?,?)',
                (first['edit_operation_id'],second['edit_operation_id'])).fetchone()[0],2)
        with self.assertRaises(EditError) as error:
            self.apply(tid,dict(first_body,operation_id=uuid4().hex))
        self.assertEqual(error.exception.code,'state')

    def test_unconfirmed_stale_or_viewer_write_is_rejected(self):
        tid=self.insert_turn()
        body=dict(operation_id=uuid4().hex,proposal_indexes=[0],confirm=False)
        with self.assertRaises(EditError):
            self.apply(tid,body)
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE translator_editor_entries SET source_text=? WHERE id=?',('Changed source',self.ids[0]))
            work.commit()
        with self.assertRaises(EditError) as error:
            self.apply(tid,dict(body,confirm=True))
        self.assertEqual(error.exception.code,'conflict')
        self.runtime.projects.assign(1,self.pid,2)
        with self.assertRaises(EditError) as error:
            self.apply(tid,dict(body,confirm=True),uid=2)
        self.assertEqual(error.exception.code,'role_forbidden')

    def test_unchanged_suggestion_cannot_generate_unlimited_write_receipts(self):
        tid=self.insert_turn()
        with AiAssistantWork(self.runtime.paths.database,write=True) as work:
            row=work.assistant.turn(1,self.pid,tid)
            row['proposals'][0]['target_text']='Cześć.'
            work.assistant.update(tid,dict(proposals=row['proposals']))
            work.commit()
        with self.assertRaises(EditError) as error:
            self.apply(tid,dict(operation_id=uuid4().hex,proposal_indexes=[0],confirm=True))
        self.assertEqual(error.exception.code,'state')
