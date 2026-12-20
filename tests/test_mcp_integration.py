"""Full Flask -> OAuth -> actual MCP SDK -> V3 use cases, with synthetic data."""
import base64
import hashlib
import importlib.util
import json
import re
import unittest
from unittest.mock import Mock
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import uuid4

import test_plugin_app as fixture
from scriptneko.services.edits import Actor

ORIGIN = 'https://mcp.example.test'
CLIENT = 'https://chatgpt.com/oauth/client.json'
CALLBACK = 'https://chatgpt.com/connector_platform_oauth_redirect'
VERSION = '2026-07-28'


@unittest.skipUnless(importlib.util.find_spec('mcp') and importlib.util.find_spec('a2wsgi'), 'Install the MCP extra')
class McpIntegrationTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.admin = self.app.test_client()
        fixture.authenticate(self.admin)
        self.project, self.document = fixture.document('Fixture', 'dialogue.json')
        self.runtime.editing.import_units(Actor(1), self.project, self.document,
            [dict(unit_id='one', source_text='Hello there!', target_text='Cześć!')])
        self.runtime.mcp_oauth.client_metadata_fetcher = Mock(return_value=dict(
            client_id=CLIENT, client_name='ChatGPT', redirect_uris=[CALLBACK],
            token_endpoint_auth_method='none', grant_types=['authorization_code','refresh_token'], response_types=['code']))
        self.setting = dict(enabled=True, public_url=ORIGIN, allowed_redirect_uris=[CALLBACK],
                            allowed_client_metadata_urls=[CLIENT])
        self.configure(self.setting)
        self.verifier = 'a' * 43
        self.parameters = dict(response_type='code', client_id=CLIENT, redirect_uri=CALLBACK,
            resource=ORIGIN + '/mcp', scope='scriptneko:read', state='fixture-client-state',
            code_challenge_method='S256', code_challenge=base64.urlsafe_b64encode(
                hashlib.sha256(self.verifier.encode()).digest()).decode().rstrip('='))

    def configure(self, value):
        read = self.admin.get('/api/v1/settings/global').json
        saved = self.admin.patch('/api/v1/settings/global', json=dict(
            revision=read['revision'], operation_id=uuid4().hex, values={'MCP':value}))
        self.assertEqual(saved.status_code, 200, saved.json)

    def authorize(self, browser=None, *, write=False, allow_write=True):
        browser = browser or self.admin
        parameters = dict(self.parameters)
        if write:
            parameters['scope'] = 'scriptneko:read scriptneko:write'
        page = browser.get('/oauth/authorize?' + urlencode(parameters), base_url='https://localhost')
        self.assertEqual(page.status_code, 200)
        request_id = re.search(r'name="request_id" value="([A-Za-z0-9_-]+)"', page.text).group(1)
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        data = dict(request_id=request_id, project_ids=self.project, decision='allow', csrf_token=csrf)
        if write and allow_write:
            data['allow_write'] = 'true'
        consent = browser.post('/oauth/consent', base_url='https://localhost', data=data)
        self.assertEqual(consent.status_code, 303)
        query = parse_qs(urlsplit(consent.location).query)
        self.assertEqual(query['iss'], [ORIGIN])
        self.assertEqual(query['state'], ['fixture-client-state'])
        client = self.app.test_client()
        pair = client.post('/oauth/token', base_url=ORIGIN, data=dict(grant_type='authorization_code',
            client_id=CLIENT, code=query['code'][0], redirect_uri=CALLBACK,
            resource=ORIGIN+'/mcp', code_verifier=self.verifier))
        self.assertEqual(pair.status_code, 200, pair.json)
        return client, pair.json

    def rpc(self, client, token, name=None, arguments=None):
        method = 'tools/call' if name else 'tools/list'
        params = {'_meta': {'io.modelcontextprotocol/protocolVersion':VERSION,
            'io.modelcontextprotocol/clientInfo':{'name':'fixture-client','version':'1'},
            'io.modelcontextprotocol/clientCapabilities':{}}}
        if name:
            params.update(name=name, arguments=arguments or {})
        headers = {'Authorization':'Bearer '+token, 'Accept':'application/json, text/event-stream',
                   'MCP-Protocol-Version':VERSION, 'Mcp-Method':method}
        if name:
            headers['Mcp-Name'] = name
        return client.post('/mcp', base_url=ORIGIN, headers=headers,
            json=dict(jsonrpc='2.0', id=1, method=method, params=params), buffered=True)

    def test_complete_oauth_sdk_read_and_personal_revocation(self):
        client, pair = self.authorize()
        token = pair['access_token']
        tools = self.rpc(client, token)
        self.assertEqual(tools.status_code, 200)
        registered = self.runtime.mcp_tools.tools
        self.assertCountEqual([tool['name'] for tool in tools.json['result']['tools']],
                              [tool['name'] for tool in registered])
        read_tools = [tool for tool in tools.json['result']['tools'] if tool['annotations']['readOnlyHint']]
        self.assertCountEqual([tool['name'] for tool in read_tools],
                              [tool['name'] for tool in registered if tool['required_scopes'] == ('scriptneko:read',)])
        self.assertTrue({'get_graphic', 'get_graphic_image', 'get_ai_team_brief',
                         'list_projects', 'get_document_entries'} <= {tool['name'] for tool in read_tools})
        with fixture.data().connection() as connection:
            before = tuple(connection.iterdump())
        projects = self.rpc(client, token, 'list_projects').json['result']['structuredContent']
        self.assertEqual([p['id'] for p in projects['items']], [self.project])
        entries = self.rpc(client, token, 'get_document_entries', dict(project_id=self.project, document_id=self.document))
        self.assertEqual(entries.status_code, 200)
        result = entries.json['result']['structuredContent']
        self.assertEqual(result['items'][0]['source_text'], 'Hello there!')
        self.assertEqual(result['items'][0]['target_text'], 'Cześć!')
        self.assertNotIn('ip_address', json.dumps(result))
        with fixture.data().connection() as connection:
            self.assertEqual(tuple(connection.iterdump()), before)
        principal = self.runtime.mcp_oauth.verify_token(token)
        revoked = self.admin.delete('/api/v1/self/mcp-connections/'+principal.grant_id)
        self.assertEqual(revoked.status_code, 200)
        rejected = self.rpc(client, token)
        self.assertEqual(rejected.status_code, 401)
        self.assertIn('/.well-known/oauth-protected-resource/mcp', rejected.headers['WWW-Authenticate'])

    def test_disabling_retires_sdk_and_reenable_does_not_resurrect_tokens(self):
        client, pair = self.authorize()
        self.assertEqual(self.rpc(client, pair['access_token']).status_code, 200)
        generation = self.runtime.mcp_server.generation
        self.configure(dict(self.setting, enabled=False))
        self.assertIsNone(self.runtime.mcp_server.generation)
        self.assertTrue(generation.closed)
        self.assertEqual(self.rpc(client, pair['access_token']).status_code, 503)
        self.configure(self.setting)
        self.assertEqual(self.rpc(client, pair['access_token']).status_code, 401)

    def test_read_grant_cannot_write_and_declining_write_preserves_read(self):
        for requested_write in (False, True):
            with self.subTest(requested_write=requested_write):
                client, pair = self.authorize(write=requested_write, allow_write=False)
                self.assertEqual(pair['scope'], 'scriptneko:read')
                token = pair['access_token']
                entry = self.rpc(client, token, 'get_document_entries', dict(
                    project_id=self.project, document_id=self.document)).json['result']['structuredContent']['items'][0]
                with fixture.data().connection() as connection:
                    before = tuple(connection.iterdump())
                denied = self.rpc(client, token, 'update_dialogue', dict(project_id=self.project,
                    document_id=self.document, entry_id=entry['id'], expected_revision=entry['revision'],
                    operation_id=uuid4().hex, changes={'target_text': 'Not permitted'})).json['result']
                self.assertTrue(denied['isError'])
                self.assertIn('insufficient_scope', denied['content'][0]['text'])
                self.assertIn('scriptneko:write', denied['_meta']['mcp/www_authenticate'][0])
                with fixture.data().connection() as connection:
                    self.assertEqual(tuple(connection.iterdump()), before)

    def test_write_consent_dialogue_retry_conflict_history_and_revoke(self):
        client, pair = self.authorize(write=True)
        token = pair['access_token']
        self.assertEqual(pair['scope'], 'scriptneko:read scriptneko:write')
        entry = self.rpc(client, token, 'get_document_entries', dict(
            project_id=self.project, document_id=self.document)).json['result']['structuredContent']['items'][0]
        command = dict(project_id=self.project, document_id=self.document, entry_id=entry['id'],
            expected_revision=entry['revision'], operation_id=uuid4().hex,
            changes={'target_text': 'Updated by MCP', 'entry_status': 'edited'})
        saved = self.rpc(client, token, 'update_dialogue', command).json['result']
        self.assertFalse(saved.get('isError', False))
        receipt = saved['structuredContent']
        self.assertEqual(receipt['revision'], entry['revision'] + 1)
        self.assertNotIn('target_text', receipt)
        self.assertNotIn('ip', json.dumps(receipt))
        replay = self.rpc(client, token, 'update_dialogue', command).json['result']['structuredContent']
        self.assertEqual(replay, receipt)
        with fixture.data().connection() as connection:
            count = connection.execute('SELECT COUNT(*) FROM translator_editor_history WHERE operation_id=?',
                                       (command['operation_id'],)).fetchone()[0]
            self.assertEqual(count, 1)
        changed_intent = dict(command, changes={'target_text': 'Changed intent'})
        conflict = self.rpc(client, token, 'update_dialogue', changed_intent).json['result']
        self.assertIn('operation_conflict', conflict['content'][0]['text'])
        stale = dict(command, operation_id=uuid4().hex)
        self.assertIn('conflict', self.rpc(client, token, 'update_dialogue', stale).json['result']['content'][0]['text'])
        principal = self.runtime.mcp_oauth.verify_token(token)
        self.assertEqual(self.admin.delete('/api/v1/self/mcp-connections/'+principal.grant_id).status_code, 200)
        self.assertEqual(self.rpc(client, token, 'update_dialogue', command).status_code, 401)

    def test_real_sdk_glossary_term_commands_are_conditional_and_retryable(self):
        client, pair = self.authorize(write=True)
        token = pair['access_token']
        glossary = self.rpc(client, token, 'get_glossary', {'project_id':self.project}).json['result']['structuredContent']
        command = dict(project_id=self.project, operation_id=uuid4().hex,
            expected_revision=glossary['revision'], term='sky', translation='niebo')
        response = self.rpc(client, token, 'create_glossary_term', command).json['result']
        self.assertFalse(response.get('isError', False))
        created = response['structuredContent']
        self.assertEqual(self.rpc(client, token, 'create_glossary_term', command).json['result']['structuredContent'], created)
        update = dict(project_id=self.project, term_id=created['term_id'], expected_revision=created['revision'],
                      operation_id=uuid4().hex, changes={'translation':'firmament'})
        updated = self.rpc(client, token, 'update_glossary_term', update).json['result']['structuredContent']
        self.assertEqual(updated['term_id'], created['term_id'])
        terms = self.rpc(client, token, 'get_glossary', {'project_id':self.project}).json['result']['structuredContent']
        self.assertEqual(terms['items'][0]['translation'], 'firmament')
        delete = dict(project_id=self.project, term_id=created['term_id'], expected_revision=updated['revision'], operation_id=uuid4().hex)
        deleted = self.rpc(client, token, 'delete_glossary_term', delete).json['result']['structuredContent']
        self.assertEqual(self.rpc(client, token, 'delete_glossary_term', delete).json['result']['structuredContent'], deleted)
        self.assertEqual(self.rpc(client, token, 'get_glossary', {'project_id':self.project}).json['result']['structuredContent']['total'], 0)

    def test_real_sdk_task_create_edit_comment_and_retry(self):
        client, pair = self.authorize(write=True)
        token = pair['access_token']
        command = dict(project_id=self.project, operation_id=uuid4().hex,
                       title='Check terminology', body='Review the terms.')
        result = self.rpc(client, token, 'create_task', command).json['result']
        self.assertFalse(result.get('isError', False))
        created = result['structuredContent']
        self.assertEqual(self.rpc(client, token, 'create_task', command).json['result']['structuredContent'], created)
        update = dict(project_id=self.project, task_id=created['task_id'], expected_revision=created['revision'],
                      operation_id=uuid4().hex, changes={'status':'in_progress', 'progress':25})
        updated = self.rpc(client, token, 'update_task', update).json['result']['structuredContent']
        self.assertEqual(updated['revision'], created['revision'] + 1)
        comment = dict(project_id=self.project, task_id=created['task_id'], operation_id=uuid4().hex, text='Reviewed.')
        reply = self.rpc(client, token, 'add_task_comment', comment).json['result']['structuredContent']
        self.assertEqual(self.rpc(client, token, 'add_task_comment', comment).json['result']['structuredContent'], reply)
        detail = self.rpc(client, token, 'get_task', {'project_id':self.project,'task_id':created['task_id']}).json['result']['structuredContent']
        self.assertEqual(detail['task']['progress'], 25)
        self.assertEqual(detail['comments']['total'], 1)
        self.assertEqual(detail['comments']['items'][0]['body'], 'Reviewed.')

    def test_member_revoke_and_admin_selected_scope_cannot_expand(self):
        other = self.runtime.projects.create(1, dict(name='Private', folder='Private', templates=[]))
        other_id = other.get('id', other.get('project_id'))
        client, pair = self.authorize()
        forbidden = self.rpc(client, pair['access_token'], 'get_project_stats', dict(project_id=other_id)).json['result']
        self.assertTrue(forbidden['isError'])
        self.assertNotIn('structuredContent', forbidden)
        self.runtime.projects.assign(1, self.project, 2)
        member = self.app.test_client(); fixture.authenticate(member, admin=False)
        member_client, member_pair = self.authorize(member)
        self.assertEqual(self.rpc(member_client, member_pair['access_token']).status_code, 200)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assertEqual(self.rpc(member_client, member_pair['access_token']).status_code, 401)
