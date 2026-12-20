"""Canonical scoped navigation, disposable SQLite and synthetic chat only."""
from functools import partial
import json
from uuid import uuid4

import test_plugin_app as fixture
import test_ai_assistant as assistant_fixture
from scriptneko.adapters.persistence.ai_assistant_facts import AiAssistantFactsWork
from scriptneko.services.ai_assistant_facts import AiAssistantFacts
from scriptneko.services.edits import EditError


class AssistantNavigationTests(fixture.AppTestCase):
    body = assistant_fixture.AiAssistantTests.body
    start = assistant_fixture.AiAssistantTests.start
    read = assistant_fixture.AiAssistantTests.read

    def setUp(self):
        assistant_fixture.AiAssistantTests.setUp(self)
        self.service.read_tools = AiAssistantFacts(partial(AiAssistantFactsWork, self.runtime.paths.database),
            lambda uid, pid: self.service.authorize(uid, pid, enabled=True))
        self.service.graphics = self.runtime.ai_graphics

    def selection(self):
        return dict(document_id=self.did, entry_id=self.ids[0])

    def finish(self, target, *, facts=None):
        turn = self.start(selected_dialogue=self.selection())
        if facts is None:
            self.provider.responses = [assistant_fixture.answer('Opening the requested view.', navigation=target)]
            self.runner.run_once()
        else:
            owner = uuid4().hex
            self.service.claim(owner)
            with self.service.work(write=True) as work:
                row = work.assistant.by_id(turn['id'])
                row['facts'].update(facts)
                work.assistant.update(turn['id'], dict(facts=row['facts']))
                work.commit()
            self.service.complete(turn['id'], owner,
                self.service.parse(row, assistant_fixture.answer(navigation=target), final=True))
        return self.read(turn)

    def document_target(self):
        return dict(kind='document', document_id=self.did)

    def test_completed_dialogue_resolves_host_file_and_navigation_reads_never_edit_or_dispatch(self):
        with self.runtime.edit_work() as work:
            before = [tuple(row) for row in work.connection.execute('SELECT id,source_text,target_text,revision FROM translator_editor_entries ORDER BY id')]
            history = work.connection.execute('SELECT COUNT(*) FROM translator_editor_history').fetchone()[0]
        saved = self.finish(dict(kind='dialogue', **self.selection()))
        expected = dict(kind='dialogue', project_id=self.pid, **self.selection(), file_key='assistant.json')
        self.assertEqual(saved['navigation'], expected)
        self.assertEqual(saved['calls_used'], 1)
        for _ in range(2):
            self.assertEqual(self.service.navigation(1, self.pid, saved['id']), dict(success=True, navigation=expected))
        self.assertEqual(len(self.provider.calls), 1)
        with self.runtime.edit_work() as work:
            self.assertEqual(before, [tuple(row) for row in work.connection.execute('SELECT id,source_text,target_text,revision FROM translator_editor_entries ORDER BY id')])
            self.assertEqual(history, work.connection.execute('SELECT COUNT(*) FROM translator_editor_history').fetchone()[0])

    def test_document_uses_current_canonical_file_key_not_old_evidence_path(self):
        saved = self.finish(self.document_target())
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('UPDATE documents SET file_key=? WHERE id=?', ('renamed.json', self.did))
            work.commit()
        self.assertEqual(self.service.navigation(1, self.pid, saved['id'])['navigation']['file_key'], 'renamed.json')
        self.assertEqual(self.service.read(1, self.pid, saved['id'])['turn']['navigation']['file_key'], 'renamed.json')

    def test_named_empty_file_tool_round_completes_and_owner_http_preflight_resolves_it(self):
        pid, document = fixture.document('Fixture', 'empty-navigation.json')
        self.assertEqual(pid, self.pid)
        turn = self.start(message='Open empty-navigation.json in the editor.')
        self.provider.responses = [
            json.dumps(dict(type='tools', requests=[dict(name='list_documents', q='empty-navigation.json', limit=10)])),
            assistant_fixture.answer('Opening the requested file.', navigation=dict(kind='document', document_id=document))]
        self.runner.run_once()
        saved = self.read(turn)
        self.assertEqual((saved['state'], saved['calls_used'], saved['tokens_used']), ('completed', 2, 24))
        self.assertEqual([row['final'] for row in self.provider.calls], [False, True])
        documents = self.provider.calls[1]['facts']['list_documents']['documents']
        self.assertEqual([(row['id'], row['file_key'], row['dialogue_count']) for row in documents],
                         [(document, 'empty-navigation.json', 0)])
        expected = dict(kind='document', document_id=document, project_id=self.pid, file_key='empty-navigation.json')
        self.assertEqual(saved['navigation'], expected)
        with self.fixture_runtime_service():
            client = self.runtime.app.test_client()
            fixture.authenticate(client)
            response = client.get(f'/api/v1/projects/{self.pid}/ai-assistant/turns/{turn["id"]}/navigation')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json, dict(success=True, navigation=expected))
        self.assertEqual(len(self.provider.calls), 2)

    def test_task_and_graphic_targets_still_require_current_project_owned_resources(self):
        gid = uuid4().hex
        with self.runtime.edit_work(write=True) as work:
            metadata = json.loads(work.connection.execute('SELECT metadata FROM projects WHERE id=?', (self.pid,)).fetchone()[0])
            metadata['allow_graphics'] = True
            work.connection.execute('UPDATE projects SET metadata=? WHERE id=?', (json.dumps(metadata), self.pid))
            snapshot = dict(version=1, project_id=self.pid, folder='Fixture', document_id=self.did,
                            entry_id=self.ids[0], file_key='assistant.json', unit_id='a')
            task_id = work.connection.execute('''INSERT INTO translator_tasks(project_id,title,body,created_by,document_id,entry_id,context_snapshot)
                VALUES (?,'Synthetic task','Body',1,?,?,?)''', (self.pid, self.did, self.ids[0], json.dumps(snapshot))).lastrowid
            work.connection.execute("INSERT INTO project_graphics(id,project_id,name,created_by,created_at,updated_at) VALUES (?,?,'Synthetic graphic',1,1,1)", (gid, self.pid))
            work.commit()
        for target, facts in [(dict(kind='task', task_id=task_id), dict(task_details=dict(task=dict(id=task_id)))),
                              (dict(kind='graphic', graphic_id=gid), dict(graphic_details=dict(graphic=dict(id=gid))))]:
            with self.subTest(target=target):
                saved = self.finish(target, facts=facts)
                self.assertEqual(saved['navigation'], target | dict(project_id=self.pid))
                self.assertEqual(self.service.navigation(1, self.pid, saved['id'])['navigation'], saved['navigation'])

    def test_even_known_foreign_document_evidence_cannot_change_project_scope(self):
        self.runtime.projects.create(1, dict(folder='OtherNavigation', name='Other navigation'))
        _, foreign = fixture.document('OtherNavigation', 'foreign.json')
        target = dict(kind='document', document_id=foreign)
        turn = self.start()
        owner = uuid4().hex
        self.service.claim(owner)
        with self.service.work(write=True) as work:
            row = work.assistant.by_id(turn['id'])
            row['facts']['list_documents'] = dict(documents=[dict(id=foreign, file_key='foreign.json')])
            work.assistant.update(turn['id'], dict(facts=row['facts']))
            work.commit()
        decoded = self.service.parse(row, assistant_fixture.answer(navigation=target), final=True)
        with self.assertRaises(EditError) as absent:
            self.service.complete(turn['id'], owner, decoded)
        self.assertEqual(absent.exception.code, 'not_found')
        self.service.fail(turn['id'], owner, absent.exception.code)
        self.assertIsNone(self.read(turn)['navigation'])
        self.assertEqual(self.provider.calls, [])

    def test_removed_target_is_no_longer_emitted_or_executable(self):
        saved = self.finish(dict(kind='dialogue', **self.selection()))
        with self.runtime.edit_work(write=True) as work:
            work.connection.execute('DELETE FROM translator_editor_entries WHERE id=?', (self.ids[0],))
            work.commit()
        self.assertIsNone(self.service.read(1, self.pid, saved['id'])['turn']['navigation'])
        with self.assertRaises(EditError) as absent:
            self.service.navigation(1, self.pid, saved['id'])
        self.assertEqual(absent.exception.code, 'not_found')

    def test_module_permission_and_feature_revocation_block_execution(self):
        saved = self.finish(dict(kind='module', module='statistics'))
        self.assertEqual(saved['navigation'], dict(kind='module', module='statistics', project_id=self.pid))
        self.enabled = False
        with self.assertRaises(EditError) as disabled:
            self.service.navigation(1, self.pid, saved['id'])
        self.assertEqual(disabled.exception.code, 'disabled')
        self.enabled = True
        state = self.runtime.module_access.read(1, 'project', self.pid)
        self.runtime.module_access.update(1, 'project', self.pid, dict(operation_id=uuid4().hex,
            revision=state['revision'], modules=state['modules'] | dict(statistics=False)))
        with self.assertRaises(EditError) as denied:
            self.service.navigation(1, self.pid, saved['id'])
        self.assertEqual(denied.exception.code, 'forbidden')

    def test_other_owner_cannot_execute_private_turn_and_pending_turn_never_navigates(self):
        saved = self.finish(self.document_target())
        self.runtime.projects.assign(1, self.pid, 2)
        member = next(row for row in self.runtime.projects.members(1, self.pid) if row['id'] == 2)
        self.runtime.projects.set_ai_chat(1, self.pid, 2, dict(operation_id=uuid4().hex,
            revision=member['ai_chat_revision'], allow_ai_chat=True, limits=member['ai_chat_limits']))
        with self.assertRaises(EditError) as private:
            self.service.navigation(2, self.pid, saved['id'])
        self.assertEqual(private.exception.code, 'not_found')
        queued = self.start()
        self.assertIsNone(queued['navigation'])
        with self.assertRaises(EditError) as pending:
            self.service.navigation(1, self.pid, queued['id'])
        self.assertEqual(pending.exception.code, 'state')

    def test_http_preflight_is_read_only_authenticated_owned_and_rejects_destination_arguments(self):
        saved = self.finish(self.document_target())
        with self.fixture_runtime_service():
            client = self.runtime.app.test_client()
            path = f'/api/v1/projects/{self.pid}/ai-assistant/turns/{saved["id"]}/navigation'
            self.assertEqual(client.get(path).status_code, 401)
            fixture.authenticate(client)
            response = client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json, dict(success=True, navigation=saved['navigation']))
            self.assertEqual(response.headers['Cache-Control'], 'no-store')
            self.assertEqual(client.get(path + '?url=https://example.org').status_code, 400)
            self.assertEqual(client.post(path, json=dict(kind='module', module='statistics')).status_code, 405)
        self.assertEqual(len(self.provider.calls), 1)

    def fixture_runtime_service(self):
        from unittest.mock import patch
        return patch.object(self.runtime, 'ai_assistant', self.service)
