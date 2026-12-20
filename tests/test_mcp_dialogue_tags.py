"""Synthetic MCP transport and writer checks for canonical project tag commands."""
from functools import partial
import importlib.util
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from uuid import uuid4

from jsonschema import Draft202012Validator
import test_plugin_app as fixture
import test_mcp_integration as mcp_fixture
from scriptneko.adapters.persistence.dialogue_tags import DialogueTagsWork
from scriptneko.adapters.persistence.mcp_mutation_work import guarded_work
from scriptneko.services.dialogue_tags import DialogueTags
from scriptneko.services.edits import Actor
from scriptneko.services.mcp_dialogue_tags import McpDialogueTags
from scriptneko.services.mcp_oauth import OAuthError
from scriptneko.services.mcp_workspace import MCPWorkspaceError


class McpTagWriterTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.project, self.document = fixture.document('Fixture', 'tag-mcp.json')
        self.runtime.editing.import_units(Actor(1), self.project, self.document,
            [dict(unit_id='one', source_text='Item', target_text='Przedmiot')])
        with self.runtime.edit_work() as work:
            self.entry = work.connection.execute('SELECT id FROM translator_editor_entries WHERE document_id=?', (self.document,)).fetchone()[0]
        self.principal = SimpleNamespace(user_id=1, project_ids=(self.project,), scopes=('scriptneko:read', 'scriptneko:write'))
        self.oauth = SimpleNamespace(authorize_in_work=Mock())
        def commands(account, project, deadline):
            return DialogueTags(guarded_work(partial(DialogueTagsWork, self.runtime.paths.database),
                self.oauth, account, project, deadline=deadline))
        self.tools = McpDialogueTags(self.runtime.dialogue_tags, commands, lambda value: value)

    def create(self):
        return dict(project_id=self.project, name='Item', color='#a78bfa', operation_id=uuid4().hex)

    def test_strict_catalog_schemas_and_annotations(self):
        tools = self.tools.tools
        self.assertEqual(len(tools), 5)
        for tool in tools:
            Draft202012Validator.check_schema(tool['inputSchema'])
            if 'outputSchema' in tool:
                Draft202012Validator.check_schema(tool['outputSchema'])
            self.assertFalse(tool['inputSchema']['additionalProperties'])
            self.assertTrue(tool['annotations']['idempotentHint'])
            self.assertEqual(tool['annotations']['destructiveHint'], tool['name'] == 'assign_dialogue_tags')
        tools[0]['inputSchema']['properties'].clear()
        self.assertTrue(self.tools.tools[0]['inputSchema']['properties'])

    def test_no_unconsented_or_actor_spoofed_write_reaches_writer(self):
        read_only = SimpleNamespace(user_id=1, project_ids=(self.project,), scopes=('scriptneko:read',))
        for principal, body, code in [(read_only, self.create(), 'insufficient_scope'),
                (self.principal, self.create() | {'actor_id': 2}, 'invalid'),
                (self.principal, self.create() | {'source': 'ai'}, 'invalid'),
                (self.principal, self.create() | {'project_id': 'f' * 32}, 'forbidden')]:
            with self.subTest(code=code), self.assertRaises(MCPWorkspaceError) as error:
                self.tools.invoke('create_dialogue_tag', body, principal)
            self.assertEqual(error.exception.code, code)
        self.oauth.authorize_in_work.assert_not_called()

    def test_create_revocation_at_commit_rolls_back_catalog_and_receipt(self):
        self.oauth.authorize_in_work.side_effect = [None, OAuthError('access_denied')]
        with self.assertRaises(MCPWorkspaceError) as error:
            self.tools.invoke('create_dialogue_tag', self.create(), self.principal)
        self.assertEqual(error.exception.code, 'forbidden')
        with self.runtime.dialogue_tags.work() as work:
            self.assertEqual(work.tags.count(self.project), 0)
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM dialogue_tag_operations').fetchone()[0], 0)

    def test_assignment_revocation_rolls_back_state_associations_history_and_receipt(self):
        tag = self.tools.invoke('create_dialogue_tag', self.create(), self.principal)['tag_id']
        self.oauth.authorize_in_work.side_effect = [None, OAuthError('access_denied')]
        command = dict(project_id=self.project, document_id=self.document, entry_id=self.entry,
                       expected_revision=0, expected_entry_revision=fixture.stored_entry(self.entry)['revision'],
                       tag_ids=[tag], operation_id=uuid4().hex)
        with self.assertRaises(MCPWorkspaceError):
            self.tools.invoke('assign_dialogue_tags', command, self.principal)
        with self.runtime.dialogue_tags.work() as work:
            self.assertEqual(work.tags.state(self.project, self.entry)['revision'], 0)
            for table in ('dialogue_entry_tags', 'dialogue_tag_history', 'dialogue_tag_states'):
                self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0], 0)
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM dialogue_tag_operations').fetchone()[0], 1)


@unittest.skipUnless(importlib.util.find_spec('mcp') and importlib.util.find_spec('a2wsgi'), 'Install the MCP extra')
class McpTagTransportTests(fixture.AppTestCase):
    setUp = mcp_fixture.McpIntegrationTests.setUp
    configure = mcp_fixture.McpIntegrationTests.configure
    authorize = mcp_fixture.McpIntegrationTests.authorize
    rpc = mcp_fixture.McpIntegrationTests.rpc

    def test_current_read_consent_exposes_tag_tools_without_write_authority(self):
        client, pair = self.authorize()
        token = pair['access_token']
        response = self.rpc(client, token)
        self.assertEqual(response.status_code, 200, response.json)
        tools = response.json['result']['tools']
        names = {row['name'] for row in tools}
        self.assertTrue({'list_dialogue_tags', 'get_dialogue_tags', 'get_tagged_dialogues', 'create_dialogue_tag', 'assign_dialogue_tags'} <= names)
        listed = self.rpc(client, token, 'list_dialogue_tags', dict(project_id=self.project)).json['result']
        self.assertFalse(listed.get('isError', False), listed)
        self.assertEqual(listed['structuredContent']['total'], 0)
        error = self.rpc(client, token, 'create_dialogue_tag', dict(project_id=self.project,
            name='Item', color='#a78bfa', operation_id=uuid4().hex)).json['result']
        self.assertTrue(error['isError'])
        self.assertIn('insufficient_scope', error['content'][0]['text'])
        tag = self.runtime.dialogue_tags.create(1, self.project, dict(name='Quest item',
            color='#a78bfa', operation_id=uuid4().hex))['tag']
        entry = self.rpc(client, token, 'get_document_entries', dict(project_id=self.project, document_id=self.document)).json['result']['structuredContent']['items'][0]
        self.runtime.dialogue_tags.assign(1, self.project, self.document, entry['id'], dict(
            tag_ids=[tag['id']], expected_revision=0, operation_id=uuid4().hex))
        previews = self.rpc(client, token, 'get_tagged_dialogues', dict(project_id=self.project,
            tag_id=tag['id'], limit=10)).json['result']
        self.assertFalse(previews.get('isError', False), previews)
        self.assertEqual(previews['structuredContent']['entries'][0]['id'], entry['id'])
        self.assertIn('source_truncated', previews['structuredContent']['entries'][0])
        self.assertNotIn('last_edited_ip', previews['structuredContent']['entries'][0])

    def test_real_write_receipts_locks_and_revision_are_independent_of_translation(self):
        client, pair = self.authorize(write=True)
        token = pair['access_token']
        current = self.rpc(client, token, 'get_document_entries', dict(project_id=self.project, document_id=self.document)).json['result']['structuredContent']['items'][0]
        create = dict(project_id=self.project, name='Item', color='#a78bfa', operation_id=uuid4().hex)
        first = self.rpc(client, token, 'create_dialogue_tag', create).json['result']['structuredContent']
        self.assertEqual(self.rpc(client, token, 'create_dialogue_tag', create).json['result']['structuredContent'], first)
        command = dict(project_id=self.project, document_id=self.document, entry_id=current['id'],
                       tag_ids=[first['tag_id']], expected_revision=0,
                       expected_entry_revision=current['revision'], operation_id=uuid4().hex)
        changed = self.rpc(client, token, 'assign_dialogue_tags', command).json['result']['structuredContent']
        self.assertEqual(changed['revision'], 1)
        self.assertEqual(self.rpc(client, token, 'assign_dialogue_tags', command).json['result']['structuredContent'], changed)
        detail = self.rpc(client, token, 'get_dialogue_tags', dict(project_id=self.project,
                        document_id=self.document, entry_id=current['id'])).json['result']['structuredContent']
        self.assertEqual(detail['tags'][0]['source'], 'mcp')
        self.assertEqual(detail['entry_revision'], current['revision'])
        self.assertEqual(fixture.stored_entry(current['id'])['revision'], current['revision'])
        with fixture.data().connection() as connection:
            connection.execute('UPDATE translator_editor_entries SET is_locked=1 WHERE id=?', (current['id'],))
        blocked = self.rpc(client, token, 'assign_dialogue_tags', command | dict(tag_ids=[], expected_revision=1, operation_id=uuid4().hex)).json['result']
        self.assertIn('locked', blocked['content'][0]['text'])

    def test_stale_text_evidence_cannot_assign_tags_via_mcp(self):
        client, pair = self.authorize(write=True)
        token = pair['access_token']
        current = self.rpc(client, token, 'get_document_entries', dict(project_id=self.project, document_id=self.document)).json['result']['structuredContent']['items'][0]
        tag = self.rpc(client, token, 'create_dialogue_tag', dict(project_id=self.project,
            name='Item', color='#a78bfa', operation_id=uuid4().hex)).json['result']['structuredContent']['tag_id']
        command = dict(project_id=self.project, document_id=self.document, entry_id=current['id'],
            tag_ids=[tag], expected_revision=0, expected_entry_revision=current['revision'], operation_id=uuid4().hex)
        changed = self.rpc(client, token, 'update_dialogue', dict(project_id=self.project,
            document_id=self.document, entry_id=current['id'], expected_revision=current['revision'],
            changes={'target_text': 'A newer human baseline'}, operation_id=uuid4().hex))
        self.assertFalse(changed.json['result'].get('isError', False), changed.json)
        rejected = self.rpc(client, token, 'assign_dialogue_tags', command).json['result']
        self.assertIn('conflict', rejected['content'][0]['text'])
        tags = self.rpc(client, token, 'get_dialogue_tags', dict(project_id=self.project,
            document_id=self.document, entry_id=current['id'])).json['result']['structuredContent']
        self.assertEqual(tags['tags'], [])
        self.assertGreater(tags['entry_revision'], current['revision'])
