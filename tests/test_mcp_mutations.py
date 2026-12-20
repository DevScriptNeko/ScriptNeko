"""Strict MCP commands, canonical effects and transaction-time write authority."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import copy
from functools import partial
import json
from pathlib import Path
import sqlite3
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from jsonschema import Draft202012Validator

from scriptneko.adapters.persistence.edits import EditUnitOfWork
from scriptneko.adapters.persistence.mcp_mutation_work import guarded_work
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork
from scriptneko.adapters.persistence.sqlite import UnitOfWork
from scriptneko.adapters.persistence.tasks import TasksWork
from scriptneko.services.edits import Actor, Edit, EditError, EditService
from scriptneko.services.glossary import Glossary
from scriptneko.services.mcp_mutations import McpMutations, SCOPES
from scriptneko.services.mcp_oauth import OAuthError
from scriptneko.services.mcp_workspace import MCPWorkspaceError
import test_plugin_app as fixture


P, DOC, OTHER = '1' * 32, '2' * 32, '3' * 32
OP = 'operation_test_01'
REV = 'a' * 64
SECRET = 'INTERNAL_SENTINEL_NEVER_RETURNED'


def principal(user=1, projects=(P,), scopes=SCOPES):
    return SimpleNamespace(user_id=user, project_ids=projects, scopes=scopes)


class McpMutationBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.actor = principal()
        self.edits = SimpleNamespace(apply=Mock(return_value=dict(entries=[dict(
            id=2, document_id=DOC, revision=4, target_text=SECRET, source_text=SECRET,
            last_edited_ip=SECRET, password_hash=SECRET)])))
        self.glossary = SimpleNamespace(mutate_term=Mock(return_value=dict(
            success=True, project_id=P, operation_id=OP, revision=REV, term_id='term-01', metadata=SECRET)))
        self.tasks = SimpleNamespace(mutate=Mock(return_value=dict(
            success=True, task_id=7, revision=0, operation_id=OP, ip=SECRET)))
        self.factory = Mock(return_value=dict(edits=self.edits, glossary=self.glossary, tasks=self.tasks))
        self.mutations = McpMutations(self.factory, lambda value: value)

    def invoke(self, name, **values):
        return self.mutations.invoke(name, dict(project_id=P, operation_id=OP, **values), self.actor)

    def rejected(self, code, name, values, account=None):
        with self.assertRaises(MCPWorkspaceError) as caught:
            self.mutations.invoke(name, values, self.actor if account is None else account)
        self.assertEqual(caught.exception.code, code)
        self.assertNotIn(SECRET, str(caught.exception))

    def test_seven_strict_schemas_use_write_scopes_and_correct_annotations(self):
        tools = self.mutations.tools
        self.assertEqual(len(tools), 7)
        for tool in tools:
            Draft202012Validator.check_schema(tool['inputSchema'])
            Draft202012Validator.check_schema(tool['outputSchema'])
            self.assertEqual(tool['required_scopes'], SCOPES)
            self.assertFalse(tool['annotations']['readOnlyHint'])
            self.assertTrue(tool['annotations']['idempotentHint'])
            self.assertEqual(tool['annotations']['destructiveHint'], tool['name'].startswith(('update_', 'delete_')))
            self.assertFalse(tool['inputSchema']['additionalProperties'])
        tools[0]['inputSchema']['properties'].clear()
        self.assertTrue(self.mutations.tools[0]['inputSchema']['properties'])

    def test_unknown_actor_source_attachment_and_unbounded_fields_never_reach_services(self):
        base = dict(project_id=P, operation_id=OP, document_id=DOC, entry_id=2,
                    expected_revision=0, changes=dict(target_text='Hi'))
        invalid = [
            base | dict(user_id=2), base | dict(project_id='Island'), base | dict(entry_id=True),
            base | dict(operation_id='short'), base | dict(expected_revision=-1),
            base | dict(changes={}), base | dict(changes=dict(source_text='Rewrite source')),
            base | dict(changes=dict(is_locked=False)), base | dict(changes=dict(target_text='x' * 32001)),
            base | dict(changes=dict(target_text='\ud800')), base | dict(changes=dict(target_text='\x00')),
            base | dict(changes=dict(entry_status='approved', arbitrary='bad')),
        ]
        for values in invalid:
            with self.subTest(values=str(values)[:120]):
                self.rejected('invalid', 'update_dialogue', values)
        self.rejected('invalid', 'create_task', dict(project_id=P, operation_id=OP,
            title='Task', entry_id=1))
        self.rejected('invalid', 'create_task', dict(project_id=P, operation_id=OP,
            title='Task', attachments=[dict(content=SECRET)]))
        self.rejected('invalid', 'delete_project', dict(project_id=P, operation_id=OP))
        self.factory.assert_not_called()

    def test_scope_and_consent_are_checked_before_command_service_factory(self):
        values = dict(project_id=P, operation_id=OP, title='Task')
        self.rejected('insufficient_scope', 'create_task', values, principal(scopes=('scriptneko:read',)))
        self.rejected('forbidden', 'create_task', values, principal(projects=(OTHER,)))
        self.rejected('unauthorized', 'create_task', values, principal(user=True))
        self.rejected('unauthorized', 'create_task', values, principal(projects=(P, P)))
        self.factory.assert_not_called()

    def test_dialogue_uses_authenticated_actor_canonical_api_and_minimal_receipt(self):
        values = dict(project_id=P, operation_id=OP, document_id=DOC, entry_id=2,
            expected_revision=3, changes=dict(target_text='Cześć', entry_status='translated'))
        before = json.dumps(values)
        receipt = self.mutations.invoke('update_dialogue', values, self.actor, deadline=1234.5)
        self.assertEqual(json.dumps(values), before)
        self.factory.assert_called_once_with(self.actor, P, 1234.5)
        self.edits.apply.assert_called_once_with(Actor(1), [Edit(P, DOC, 2, 3, values['changes'])], OP, surface='mcp')
        self.assertEqual(receipt, dict(success=True, project_id=P, operation_id=OP,
            entry_id=2, document_id=DOC, revision=4))
        self.assertNotIn(SECRET, json.dumps(receipt))

    def test_glossary_tools_delegate_single_term_commands_and_return_only_receipts(self):
        result = self.invoke('create_glossary_term', expected_revision=REV, term='Hello', translation='Cześć')
        self.glossary.mutate_term.assert_called_with(Actor(1), P, 'create', dict(
            expected_revision=REV, operation_id=OP, term='Hello', translation='Cześć', notes=''))
        self.assertEqual(result['term_id'], 'term-01')
        self.invoke('update_glossary_term', expected_revision=REV, term_id='term-01', changes=dict(notes='Keep'))
        self.glossary.mutate_term.assert_called_with(Actor(1), P, 'update', dict(
            expected_revision=REV, operation_id=OP, term_id='term-01', changes=dict(notes='Keep')))
        self.invoke('delete_glossary_term', expected_revision=REV, term_id='term-01')
        self.glossary.mutate_term.assert_called_with(Actor(1), P, 'delete', dict(
            expected_revision=REV, operation_id=OP, term_id='term-01'))
        self.assertNotIn(SECRET, json.dumps(result))

    def test_task_tools_keep_canonical_version_revisions_and_comment_receipts(self):
        self.invoke('create_task', title='Review', document_id=DOC, entry_id=2)
        self.tasks.mutate.assert_called_with(Actor(1), P, 'create', dict(
            command_version=2, operation_id=OP, title='Review', document_id=DOC, entry_id=2))
        self.invoke('update_task', task_id=7, expected_revision=4, changes=dict(status='resolved'))
        self.tasks.mutate.assert_called_with(Actor(1), P, 'update', dict(
            operation_id=OP, expected_revision=4, status='resolved'), 7)
        self.tasks.mutate.return_value['comment_id'] = 42
        result = self.invoke('add_task_comment', task_id=7, text='Please check')
        self.tasks.mutate.assert_called_with(Actor(1), P, 'reply', dict(operation_id=OP, text='Please check'), 7)
        self.assertEqual(result['comment_id'], 42)
        self.assertNotIn(SECRET, json.dumps(result))

    def test_canonical_errors_do_not_leak_private_current_or_descriptions(self):
        for source, mapped in (('operation_conflict', 'operation_conflict'), ('conflict', 'conflict'),
                               ('role_forbidden', 'forbidden'), ('locked', 'locked')):
            self.tasks.mutate.side_effect = EditError(source, SECRET, current=dict(credentials=SECRET))
            self.rejected(mapped, 'create_task', dict(project_id=P, operation_id=OP, title='Task'))
        self.tasks.mutate.side_effect = OAuthError('access_denied', SECRET)
        self.rejected('forbidden', 'create_task', dict(project_id=P, operation_id=OP, title='Task'))


class McpMutationWorkTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / 'test.sqlite3'
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute('CREATE TABLE mutations(value TEXT)')
            connection.commit()
        self.oauth = SimpleNamespace(authorize_in_work=Mock())
        self.factory = guarded_work(partial(UnitOfWork, self.path), self.oauth, principal(), P)

    def rows(self):
        with closing(sqlite3.connect(self.path)) as connection:
            return connection.execute('SELECT value FROM mutations').fetchall()

    def test_same_writer_connection_is_authorized_on_enter_and_before_commit(self):
        def authorize(work, account, project, **kwargs):
            self.assertTrue(work.connection.in_transaction)
            self.assertTrue(work.write)
            self.assertIs(work.oauth.conn, work.connection)
            self.assertIs(work.credentials.connection, work.connection)
            self.assertIs(work.projects.conn, work.connection)
            self.assertEqual(kwargs, dict(required_scope='scriptneko:write'))
        self.oauth.authorize_in_work.side_effect = authorize
        with self.factory(write=True) as work:
            work.connection.execute("INSERT INTO mutations VALUES ('committed')")
            work.commit()
        self.assertEqual(self.oauth.authorize_in_work.call_count, 2)
        self.assertEqual(self.rows(), [('committed',)])

    def test_revocation_at_commit_rolls_back_the_entire_command(self):
        self.oauth.authorize_in_work.side_effect = [None, OAuthError('access_denied')]
        with self.assertRaises(OAuthError):
            with self.factory(write=True) as work:
                work.connection.execute("INSERT INTO mutations VALUES ('rejected')")
                work.commit()
        self.assertEqual(self.rows(), [])

    def test_enter_failure_closes_connection_and_read_work_is_rejected(self):
        self.oauth.authorize_in_work.side_effect = OAuthError('access_denied')
        wrapped = self.factory(write=True)
        with self.assertRaises(OAuthError):
            wrapped.__enter__()
        with self.assertRaises(sqlite3.ProgrammingError):
            wrapped.connection.execute('SELECT 1')
        self.oauth.authorize_in_work.side_effect = None
        with self.assertRaises(ValueError):
            with self.factory():
                self.fail('Read transaction accepted')

    def test_expired_deadline_before_enter_and_before_commit_never_publishes(self):
        factory = guarded_work(partial(UnitOfWork, self.path), self.oauth, principal(), P,
            deadline=time.monotonic() - 1)
        with self.assertRaises(MCPWorkspaceError) as caught:
            with factory(write=True):
                self.fail('Expired deadline opened transaction')
        self.assertEqual(caught.exception.code, 'timeout')
        with self.factory(write=True) as work:
            work.connection.execute("INSERT INTO mutations VALUES ('expired')")
            work._deadline = time.monotonic() - 1
            with self.assertRaises(MCPWorkspaceError):
                work.commit()
        self.assertEqual(self.rows(), [])

    def test_mismatched_repository_connection_cannot_authorize_or_commit(self):
        with self.factory(write=True) as work:
            work.connection.execute("INSERT INTO mutations VALUES ('invalid')")
            work.projects = SimpleNamespace(conn=None)
            with self.assertRaises(ValueError):
                work.commit()
        self.assertEqual(self.rows(), [])


class McpCanonicalMutationTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.project, self.document = fixture.document('Fixture', 'mcp-dialogue.json')
        self.runtime.projects.assign(1, self.project, 2, roles=['translator'])
        self.runtime.editing.import_units(Actor(1), self.project, self.document, [
            dict(unit_id='one', source_text='Hello there!', target_text='')])
        self.entry = self.runtime.dialogue_queries.read(Actor(1), self.project, 'entries',
            {}, self.document)['dialogues'][0]
        self.account = principal(2, (self.project,))
        self.revoked = False
        self.calls = []
        self.validation = None
        self.oauth = SimpleNamespace(authorize_in_work=self.authorize)
        self.mutations = McpMutations(self.services, lambda value: value)

    def authorize(self, work, account, project, **kwargs):
        self.calls.append(work.connection)
        user = work.credentials.get(account.user_id)
        if self.revoked or not user or not user['is_active']:
            raise OAuthError('access_denied')
        if not work.projects.has_access(account.user_id, project):
            raise OAuthError('access_denied')

    def services(self, account, project, deadline):
        def bound(kind):
            return guarded_work(partial(kind, self.runtime.paths.database), self.oauth, account, project,
                deadline=deadline)
        tasks = copy(self.runtime.tasks)
        tasks.work = bound(TasksWork)
        return dict(edits=EditService(bound(EditUnitOfWork), self.validation),
                    glossary=Glossary(bound(ProjectsUnitOfWork)), tasks=tasks)

    def invoke(self, name, operation=None, **values):
        return self.mutations.invoke(name, dict(project_id=self.project, operation_id=operation or uuid4().hex,
            **values), self.account)

    def dialogue(self, operation=None, **changes):
        return self.invoke('update_dialogue', operation, document_id=self.document, entry_id=self.entry['id'],
            expected_revision=self.entry['revision'], changes=changes or dict(target_text='Cześć!'))

    def dump(self):
        with fixture.data().connection() as connection:
            return tuple(connection.iterdump())

    def glossary(self):
        return self.runtime.glossary.read(Actor(2), self.project)

    def assert_code(self, code, callback):
        with self.assertRaises(MCPWorkspaceError) as caught:
            callback()
        self.assertEqual(caught.exception.code, code)

    def test_dialogue_write_uses_history_memory_outbox_and_durable_canonical_receipt(self):
        operation = uuid4().hex
        result = self.dialogue(operation)
        before = self.dump()
        self.assertEqual(result, self.dialogue(operation))
        self.assertEqual(self.dump(), before)
        with fixture.data().connection() as connection:
            history = connection.execute('SELECT user_id,new_text,revision FROM translator_editor_history WHERE operation_id=?',
                (operation,)).fetchall()
            self.assertEqual([tuple(row) for row in history], [(2, 'Cześć!', self.entry['revision'] + 1)])
            self.assertEqual(connection.execute('SELECT target_text FROM translator_translation_memory WHERE source_text=?',
                ('Hello there!',)).fetchone()[0], 'Cześć!')
            events = [json.loads(row[0]) for row in connection.execute('SELECT payload FROM edit_outbox')]
            current = [event for event in events if event['operation_id'] == operation]
            self.assertEqual(len(current), 1)
            self.assertEqual(current[0]['surface'], 'mcp')
        self.assertIs(self.calls[0], self.calls[1])

    def test_plugin_validator_receives_explicit_mcp_surface_and_real_user(self):
        emitted = []
        self.validation = self.runtime.edits.validate
        original = self.runtime.plugins.emit
        def observe(name, event):
            if name == 'editor.before_save':
                emitted.append(dict(event))
            return original(name, event)
        self.runtime.plugins.emit = observe
        self.dialogue(target_text='Plugin-validated')
        self.assertEqual(len(emitted), 1)
        self.assertEqual((emitted[0]['surface'], emitted[0]['user_id']), ('mcp', 2))
        self.assertEqual(emitted[0]['changes'], dict(target_text='Plugin-validated'))

    def test_mcp_surface_is_part_of_receipt_fingerprint(self):
        operation = uuid4().hex
        self.dialogue(operation)
        service = EditService(self.runtime.edit_work)
        with self.assertRaises(EditError) as caught:
            service.apply(Actor(2), [Edit(self.project, self.document, self.entry['id'],
                self.entry['revision'], dict(target_text='Cześć!'))], operation, surface='editor')
        self.assertEqual(caught.exception.code, 'operation_conflict')

    def test_mcp_surface_never_accepts_a_guest_browser_authority(self):
        fixture.set_guest_policy('Fixture', allow_guest_edit=True)
        before = self.dump()
        service = EditService(self.runtime.edit_work)
        with self.assertRaises(EditError) as caught:
            service.apply(Actor(guest_key='fixture-guest'), [Edit(self.project, self.document,
                self.entry['id'], self.entry['revision'], dict(target_text='Rejected'))], uuid4().hex, surface='mcp')
        self.assertEqual(caught.exception.code, 'forbidden')
        self.assertEqual(self.dump(), before)

    def test_dialogue_conflicts_locked_entries_and_review_roles_do_not_write(self):
        before = self.dump()
        self.assert_code('forbidden', lambda: self.dialogue(entry_status='approved'))
        self.assertEqual(self.dump(), before)
        with fixture.data().connection() as connection:
            connection.execute('UPDATE translator_editor_entries SET is_locked=1 WHERE id=?', (self.entry['id'],))
        before = self.dump()
        self.assert_code('locked', self.dialogue)
        self.assertEqual(self.dump(), before)

    def test_same_operation_with_different_dialogue_payload_and_stale_revision_roll_back(self):
        operation = uuid4().hex
        self.dialogue(operation)
        before = self.dump()
        self.assert_code('operation_conflict', lambda: self.dialogue(operation, target_text='Different'))
        self.assert_code('conflict', lambda: self.dialogue(target_text='Stale'))
        self.assertEqual(self.dump(), before)

    def test_revocation_during_validator_rolls_back_history_memory_outbox_and_receipt(self):
        before = self.dump()
        self.validation = lambda event: setattr(self, 'revoked', True)
        self.assert_code('forbidden', self.dialogue)
        self.assertEqual(self.dump(), before)

    def test_expired_deadline_rolls_back_after_canonical_validation(self):
        before = self.dump()
        clock = {'now': 10.0}
        self.validation = Mock(side_effect=lambda event: clock.update(now=101.0))
        with patch('scriptneko.adapters.persistence.mcp_mutation_work.time.monotonic',
                   side_effect=lambda: clock['now']), self.assertRaises(MCPWorkspaceError) as caught:
            self.mutations.invoke('update_dialogue', dict(project_id=self.project, document_id=self.document,
                entry_id=self.entry['id'], expected_revision=self.entry['revision'], operation_id=uuid4().hex,
                changes=dict(target_text='Rejected')), self.account, deadline=100.0)
        self.assertEqual(caught.exception.code, 'timeout')
        self.validation.assert_called_once()
        self.assertEqual(self.dump(), before)

    def test_concurrent_identical_commands_commit_one_history_row(self):
        operation = uuid4().hex
        def invoke(_):
            with self.runtime.app.app_context():
                return self.dialogue(operation)
        with ThreadPoolExecutor(max_workers=2) as executor:
            receipts = list(executor.map(invoke, range(2)))
        self.assertEqual(receipts[0], receipts[1])
        with fixture.data().connection() as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM translator_editor_history WHERE operation_id=?',
                (operation,)).fetchone()[0], 1)

    def test_single_term_crud_keeps_other_terms_and_idempotent_delete_receipt(self):
        first = self.invoke('create_glossary_term', expected_revision=self.glossary()['revision'],
            term='Hello', translation='Cześć', notes='Greeting')
        second = self.invoke('create_glossary_term', expected_revision=first['revision'],
            term='Summer', translation='Lato')
        updated = self.invoke('update_glossary_term', expected_revision=second['revision'],
            term_id=first['term_id'], changes=dict(notes='Keep consistent'))
        operation = uuid4().hex
        deleted = self.invoke('delete_glossary_term', operation, expected_revision=updated['revision'],
            term_id=first['term_id'])
        before = self.dump()
        self.assertEqual(deleted, self.invoke('delete_glossary_term', operation,
            expected_revision=updated['revision'], term_id=first['term_id']))
        self.assertEqual(before, self.dump())
        self.assertEqual(self.glossary()['terms'], [dict(id=second['term_id'], term='Summer', translation='Lato', notes='')])

    def test_glossary_conflict_duplicate_and_receipt_payload_conflict_are_atomic(self):
        old = self.glossary()['revision']
        operation = uuid4().hex
        first = self.invoke('create_glossary_term', operation, expected_revision=old, term='Hello', translation='Cześć')
        before = self.dump()
        self.assert_code('conflict', lambda: self.invoke('create_glossary_term', expected_revision=old,
            term='Summer', translation='Lato'))
        self.assert_code('invalid', lambda: self.invoke('create_glossary_term', expected_revision=first['revision'],
            term='Hello', translation='Again'))
        self.assert_code('operation_conflict', lambda: self.invoke('create_glossary_term', operation,
            expected_revision=old, term='Hello', translation='Different'))
        self.assertEqual(before, self.dump())

    def test_glossary_revocation_at_commit_rolls_back_term_and_receipt(self):
        revision = self.glossary()['revision']
        original = self.authorize
        count = 0
        def authorize(work, account, project, **kwargs):
            nonlocal count
            count += 1
            if count == 2:
                self.revoked = True
            return original(work, account, project, **kwargs)
        self.oauth.authorize_in_work = authorize
        before = self.dump()
        self.assert_code('forbidden', lambda: self.invoke('create_glossary_term',
            expected_revision=revision, term='Rejected', translation='Nie'))
        self.assertEqual(before, self.dump())

    def test_tasks_create_update_and_comment_preserve_canonical_effects_and_retries(self):
        created = self.invoke('create_task', title='Review dialogue', document_id=self.document,
            entry_id=self.entry['id'], assigned_to=1)
        task_id = created['task_id']
        updated = self.invoke('update_task', task_id=task_id, expected_revision=0,
            changes=dict(status='resolved'))
        operation = uuid4().hex
        reply = self.invoke('add_task_comment', operation, task_id=task_id, text='Checked')
        before = self.dump()
        self.assertEqual(reply, self.invoke('add_task_comment', operation, task_id=task_id, text='Checked'))
        self.assertEqual(before, self.dump())
        task = self.runtime.tasks.read(Actor(2), self.project, task_id)['task']
        self.assertEqual((task['status'], task['progress'], task['entry_id']), ('resolved', 100, self.entry['id']))
        self.assertEqual(task['revision'], updated['revision'])
        with fixture.data().connection() as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM translator_task_comments WHERE task_id=?',
                (task_id,)).fetchone()[0], 1)
            self.assertGreater(connection.execute('SELECT COUNT(*) FROM translator_editor_notifications WHERE user_id=1').fetchone()[0], 0)

    def test_task_create_and_reply_conflicting_operations_and_stale_update_do_not_write(self):
        operation = uuid4().hex
        created = self.invoke('create_task', operation, title='Task')
        task = created['task_id']
        self.invoke('update_task', task_id=task, expected_revision=0, changes=dict(title='Updated'))
        before = self.dump()
        self.assert_code('operation_conflict', lambda: self.invoke('create_task', operation, title='Other'))
        self.assert_code('conflict', lambda: self.invoke('update_task', task_id=task, expected_revision=0,
            changes=dict(status='resolved')))
        self.assertEqual(before, self.dump())

    def test_membership_revocation_blocks_all_receipt_replay_without_changes(self):
        operation = uuid4().hex
        self.dialogue(operation)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        before = self.dump()
        self.assert_code('forbidden', lambda: self.dialogue(operation))
        self.assertEqual(before, self.dump())


if __name__ == '__main__':
    unittest.main()
