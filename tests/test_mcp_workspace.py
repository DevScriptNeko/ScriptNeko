"""Consent/current ACL, safe projections and limits at the read-only MCP boundary."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from scriptneko.services.edits import Actor, EditError
from scriptneko.services.mcp_workspace import McpWorkspace, MCPWorkspaceError
from scriptneko.services.projects import ProjectError
import test_plugin_app as fixture


P, OTHER, DOC = '1' * 32, '2' * 32, '3' * 32
SECRET = 'SENSITIVE_SENTINEL_NOT_FOR_MCP'


def principal(user=1, projects=(P,)):
    return SimpleNamespace(user_id=user, project_ids=projects)


class WorkspaceUnitTests(unittest.TestCase):
    def setUp(self):
        self.principal = principal()
        self.authorize = Mock(side_effect=lambda current: current)
        self.projects = SimpleNamespace(get=Mock(side_effect=lambda user, identity: dict(
            id=identity, name='Fixture', status='active', source_locale='en', target_locale='pl',
            folder=SECRET, api_key=SECRET, guest_password=SECRET, cover=dict(path=SECRET))))
        entry = dict(id=1, document_id=DOC, file_key='a.json', unit_id='unit', source_text='Hello',
                     target_text='Cześć', speaker='Alice', revision=0, last_edited_ip=SECRET,
                     credentials=SECRET, internal_path=SECRET)
        self.dialogues = SimpleNamespace(read=Mock(return_value=dict(results=[entry], dialogues=[entry],
            total=1, limit=20, offset=0, snapshot='a' * 64)))
        self.files = SimpleNamespace(list=Mock(return_value=dict(files=[
            dict(document_id=DOC, file_key='a.json', entry_count=1, translated_count=1, internal_path=SECRET),
            dict(document_id=None, file_key='not-registered.json', internal_path=SECRET)])))
        self.glossary = SimpleNamespace(read=Mock(return_value=dict(project_id=P, source_locale='en',
            target_locale='pl', revision='b' * 64, terms=[dict(id='term', term='Summer',
                translation='Lato', notes='Warm', credentials=SECRET)], conflicts=[dict(api_key=SECRET)])))
        self.task = dict(id=1, project_id=P, title='Review', body='Literal <script> text', labels=['Review'],
                         checklist=[dict(id='item', text='Check', done=False, token=SECRET)],
                         attachments=[dict(content=SECRET, path=SECRET)], guest_password=SECRET,
                         poll=dict(closed=False, total_votes=0, options=[dict(id=2, text='Yes', votes=0, token=SECRET)]))
        def tasks_read(actor, project, task_id=None, *, comments=False, query=None):
            if comments:
                return dict(comments=[dict(id=1, body='Reply', username='Alice', created_at='now',
                    attachments=[dict(content=SECRET)], ip_address=SECRET)], total=1,
                    limit=int(query['limit']), offset=int(query['offset']))
            if task_id is None:
                return dict(tasks=[self.task], total=1, limit=int(query['limit']), offset=0)
            return dict(task=self.task)
        self.tasks = SimpleNamespace(read=Mock(side_effect=tasks_read))
        self.stats = SimpleNamespace(read=Mock(return_value=dict(overview=dict(total=1, translated=1,
            file_count=1, source_chars=5, target_chars=5, ip_address=SECRET), files=[dict(path=SECRET)])))
        self.discussion = SimpleNamespace(activity=Mock(return_value=dict(edits=[dict(id=1, kind='edit',
            old_text='Old', new_text='New', username='Alice', ip_address=SECRET)], total=1)))
        self.reads = McpWorkspace(projects=self.projects, dialogue_queries=self.dialogues,
            file_catalog=self.files, glossary=self.glossary, tasks=self.tasks,
            statistics=self.stats, discussion=self.discussion, authorize=self.authorize)

    def invoke(self, name, **arguments):
        return self.reads.invoke(name, arguments, self.principal)

    def error(self, code, name, arguments, account=None):
        with self.assertRaises(MCPWorkspaceError) as caught:
            self.reads.invoke(name, arguments, self.principal if account is None else account)
        self.assertEqual(caught.exception.code, code)
        self.assertNotIn(SECRET, str(caught.exception))

    def test_tools_have_one_strict_schema_and_defensive_copies(self):
        tools = self.reads.tools
        self.assertEqual(len(tools), 9)
        self.assertEqual(len({spec['name'] for spec in tools}), 9)
        for spec in tools:
            self.assertFalse(spec['inputSchema']['additionalProperties'])
            self.assertIn('untrusted data', spec['description'])
            self.assertNotIn('write', spec['name'])
        tools[0]['inputSchema']['properties']['limit']['maximum'] = 99999
        self.assertEqual(self.reads.tools[0]['inputSchema']['properties']['limit']['maximum'], 50)

    def test_all_nine_tools_have_explicit_projections_without_private_fields(self):
        calls = [('list_projects', {}), ('get_project_stats', dict(project_id=P)),
                 ('list_documents', dict(project_id=P)), ('search_dialogues', dict(project_id=P, q='Hello')),
                 ('get_document_entries', dict(project_id=P, document_id=DOC)),
                 ('get_glossary', dict(project_id=P)), ('list_tasks', dict(project_id=P)),
                 ('get_task', dict(project_id=P, task_id=1)), ('get_recent_changes', dict(project_id=P))]
        for name, arguments in calls:
            with self.subTest(tool=name):
                result = self.reads.invoke(name, arguments, self.principal)
                self.assertNotIn(SECRET, json.dumps(result))
        self.assertEqual(self.invoke('get_task', project_id=P, task_id=1)['comments']['items'][0]['body'], 'Reply')
        for service in (self.dialogues.read, self.files.list, self.glossary.read, self.tasks.read,
                        self.stats.read, self.discussion.activity):
            self.assertTrue(all(call.args[0] == Actor(1) for call in service.call_args_list))

    def test_even_administrator_cannot_read_an_unconsented_project(self):
        self.error('forbidden', 'get_project_stats', dict(project_id=OTHER))
        self.projects.get.assert_not_called()
        self.stats.read.assert_not_called()

    def test_list_projects_never_queries_the_global_catalog(self):
        result = self.invoke('list_projects')
        self.assertEqual([item['id'] for item in result['items']], [P])
        self.assertEqual([call.args for call in self.projects.get.call_args_list], [(1, P)])

    def test_current_scope_is_checked_before_services_and_after_read(self):
        self.authorize.side_effect = [self.principal, principal(projects=())]
        self.error('forbidden', 'get_project_stats', dict(project_id=P))
        self.assertEqual(self.stats.read.call_count, 1)

    def test_revoked_or_inactive_principal_never_falls_back_to_public_guest(self):
        for account in (None, principal(user=None), principal(user=True), principal(projects=[P]),
                        principal(projects=(OTHER, P)), principal(projects=(P, P))):
            with self.subTest(account=account):
                if account is None:
                    self.authorize.side_effect = lambda _current: None
                else:
                    self.authorize.side_effect = lambda _current: account
                self.error('unauthorized', 'get_project_stats', dict(project_id=P))
        self.stats.read.assert_not_called()

    def test_revocation_after_content_serialization_is_checked(self):
        with patch('scriptneko.services.mcp_workspace._bound_output', side_effect=lambda value: (
                setattr(self.principal, 'project_ids', ()), value)[1]):
            self.error('forbidden', 'get_project_stats', dict(project_id=P))

    def test_existing_membership_acl_still_blocks_public_statistics(self):
        self.projects.get.side_effect = ProjectError('not_found', SECRET)
        self.error('not_found', 'get_project_stats', dict(project_id=P))
        self.stats.read.assert_not_called()

    def test_membership_is_rechecked_after_a_long_project_read(self):
        self.projects.get.side_effect = [dict(id=P), ProjectError('not_found', SECRET)]
        self.error('not_found', 'get_project_stats', dict(project_id=P))
        self.assertEqual(self.stats.read.call_count, 1)

    def test_strict_input_limits_and_ids_reject_before_resource_access(self):
        invalid = [dict(limit=True), dict(limit=0), dict(limit=51), dict(limit='1'), dict(offset=-1),
                   dict(offset=1000001), dict(path='../../db'), dict(project_id=P), {'limit':1.5}]
        for arguments in invalid:
            with self.subTest(arguments=arguments):
                self.error('invalid', 'list_projects', arguments)
        for value in ('../project', 'C:\\data\\secret', P.upper().replace('1', 'A'), '\ud800'):
            self.error('invalid', 'get_project_stats', dict(project_id=value))
        for name in ('mutate', None, [], 'x' * 65):
            self.error('invalid', name, {})
        self.projects.get.assert_not_called()

    def test_unknown_write_like_arguments_are_rejected(self):
        for arguments in (dict(project_id=P, document_id=DOC, target_text='Overwrite'),
                          dict(project_id=P, document_id=DOC, actor_id=99),
                          dict(project_id=P, document_id=DOC, snapshot='invalid')):
            self.error('invalid', 'get_document_entries', arguments)
        self.dialogues.read.assert_not_called()

    def test_unicode_output_byte_limit_never_silently_truncates_dialogue(self):
        self.dialogues.read.return_value['dialogues'][0]['source_text'] = '猫' * 1000
        with patch('scriptneko.services.mcp_workspace.MAX_OUTPUT_BYTES', 2000):
            self.error('too_large', 'get_document_entries', dict(project_id=P, document_id=DOC))

    def test_upstream_error_messages_and_paths_are_sanitized(self):
        for error, code in ((EditError('conflict', SECRET), 'conflict'),
                            (ProjectError('unauthenticated', SECRET), 'unauthorized'),
                            (RuntimeError(SECRET), 'unavailable')):
            self.stats.read.side_effect = error
            self.error(code, 'get_project_stats', dict(project_id=P))

    def test_snapshot_is_delegated_to_existing_dialogue_query_authority(self):
        self.invoke('get_document_entries', project_id=P, document_id=DOC,
                    limit=1, offset=1, snapshot='a' * 64)
        self.assertEqual(self.dialogues.read.call_args.kwargs, dict(document_id=DOC))
        self.assertEqual(self.dialogues.read.call_args.args[3], dict(limit='1', offset='1', snapshot='a' * 64))

    def test_documents_and_glossary_search_are_bounded_pages(self):
        self.assertEqual(self.invoke('list_documents', project_id=P)['total'], 1)
        self.assertEqual(self.invoke('list_documents', project_id=P, q='NO')['items'], [])
        result = self.invoke('get_glossary', project_id=P, q='LATO', limit=1)
        self.assertEqual([row['id'] for row in result['items']], ['term'])
        self.assertEqual(self.invoke('get_glossary', project_id=P, offset=99)['items'], [])

    def test_task_comments_can_be_skipped_and_actual_page_offset_is_retained(self):
        result = self.invoke('get_task', project_id=P, task_id=1, include_comments=False)
        self.assertNotIn('comments', result)
        self.assertEqual(self.tasks.read.call_count, 1)
        page = self.invoke('list_tasks', project_id=P, offset=99)
        self.assertEqual(page['offset'], 0)


class WorkspaceServiceTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.project = fixture.project_id('Fixture')
        self.runtime.projects.assign(1, self.project, 2)
        self.project, self.document = fixture.document('Fixture', 'a.json')
        self.runtime.editing.import_units(Actor(1), self.project, self.document, [
            dict(unit_id='one', source_text='Literal 100% needle', target_text='Cześć'),
            dict(unit_id='two', source_text='Another needle', target_text='')])
        self.actor = principal(2, (self.project,))
        self.reads = McpWorkspace(projects=self.runtime.projects, dialogue_queries=self.runtime.dialogue_queries,
            file_catalog=self.runtime.file_catalog, glossary=self.runtime.glossary, tasks=self.runtime.tasks,
            statistics=self.runtime.statistics, discussion=self.runtime.discussion, authorize=lambda account: account)

    def invoke(self, name, **values):
        return self.reads.invoke(name, values, self.actor)

    def test_real_service_reads_leave_database_unchanged(self):
        with fixture.data().connection() as connection:
            before = tuple(connection.iterdump())
        result = self.invoke('get_document_entries', project_id=self.project, document_id=self.document)
        self.assertEqual([row['unit_id'] for row in result['items']], ['one', 'two'])
        self.assertNotIn('last_edited_ip', result['items'][0])
        self.invoke('list_projects')
        self.invoke('list_documents', project_id=self.project)
        self.invoke('get_project_stats', project_id=self.project)
        self.invoke('get_glossary', project_id=self.project)
        self.invoke('list_tasks', project_id=self.project)
        with fixture.data().connection() as connection:
            self.assertEqual(tuple(connection.iterdump()), before)

    def test_real_dialogue_pages_require_and_reuse_current_snapshot(self):
        first = self.invoke('get_document_entries', project_id=self.project, document_id=self.document, limit=1)
        with self.assertRaises(MCPWorkspaceError) as caught:
            self.invoke('get_document_entries', project_id=self.project, document_id=self.document, limit=1, offset=1)
        self.assertEqual(caught.exception.code, 'invalid')
        second = self.invoke('get_document_entries', project_id=self.project, document_id=self.document,
                             limit=1, offset=1, snapshot=first['snapshot'])
        self.assertEqual(second['items'][0]['unit_id'], 'two')
        search = self.invoke('search_dialogues', project_id=self.project, q='100%', scope='source')
        self.assertEqual(search['total'], 1)

    def test_real_membership_revocation_blocks_previously_consented_project(self):
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        with self.assertRaises(MCPWorkspaceError) as caught:
            self.invoke('get_document_entries', project_id=self.project, document_id=self.document)
        self.assertEqual(caught.exception.code, 'not_found')

    def test_project_changes_keep_existing_admin_only_acl(self):
        with self.assertRaises(MCPWorkspaceError) as caught:
            self.invoke('get_recent_changes', project_id=self.project)
        self.assertEqual(caught.exception.code, 'forbidden')

    def test_task_and_comments_use_existing_use_cases_and_preserve_unread_state(self):
        created = self.runtime.tasks.mutate(Actor(1), self.project, 'create', dict(
            command_version=2, title='Review', body='Check dialogue', operation_id=uuid4().hex))
        task = created['task_id']
        self.runtime.tasks.mutate(Actor(1), self.project, 'reply',
                                  dict(text='Literal <script> comment', operation_id=uuid4().hex), task_id=task)
        with fixture.data().connection() as connection:
            before = tuple(connection.iterdump())
        result = self.invoke('get_task', project_id=self.project, task_id=task)
        self.assertEqual(result['task']['title'], 'Review')
        self.assertEqual(result['comments']['items'][0]['body'], 'Literal <script> comment')
        with fixture.data().connection() as connection:
            self.assertEqual(tuple(connection.iterdump()), before)


if __name__ == '__main__':
    unittest.main()
