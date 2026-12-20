"""Real SDK transport tests with an in-process WSGI host (no public server)."""
import asyncio
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
import importlib.util
import json
import threading
import time
import unittest
from unittest.mock import patch

from werkzeug.test import Client, EnvironBuilder
from werkzeug.wrappers import Response

from scriptneko.adapters.mcp_server import MAX_TOOL_SPECIFICATIONS, McpServer, _Generation


SDK_AVAILABLE = importlib.util.find_spec('mcp') is not None and importlib.util.find_spec('a2wsgi') is not None
ORIGIN = 'https://mcp.example'
MODERN = '2026-07-28'
LEGACY = '2025-11-25'


@dataclass(frozen=True)
class Principal:
    user_id: int = 7
    client_id: str = 'fixture-client'
    grant_id: int = 41
    project_ids: tuple = (11, 12)
    # Discovery may precede this isolated test host by several hours.
    expires_at: int = field(default_factory=lambda: int(time.time()) + 3600)
    resource: str = ORIGIN + '/mcp'
    scopes: tuple = ('scriptneko:read',)


class OAuth:
    def __init__(self):
        self.principal = Principal()

    def verify_token(self, raw):
        return self.principal if raw == 'fixture-token' else None


class Reads:
    tools = ({'name': 'search_dialogues', 'description': 'Search permitted project dialogues.',
              'required_scopes': ('scriptneko:read',),
              'annotations': {'readOnlyHint': True, 'destructiveHint': False,
                              'idempotentHint': True, 'openWorldHint': False},
              'inputSchema': {'type': 'object', 'additionalProperties': False,
                              'properties': {'query': {'type': 'string', 'minLength': 3, 'maxLength': 256}},
                              'required': ['query']}},)

    def __init__(self):
        self.calls = []
        self.result = {'items': [{'text': 'Fixture dialogue'}]}
        self.during_read = None

    def invoke(self, name, arguments, principal):
        self.calls.append((name, arguments, principal))
        if self.during_read:
            self.during_read()
        return self.result


WRITE_SPEC = {'name':'update_dialogue', 'description':'Update one permitted dialogue.',
    'required_scopes':('scriptneko:read','scriptneko:write'),
    'annotations':{'readOnlyHint':False,'destructiveHint':True,'idempotentHint':True,'openWorldHint':False},
    'inputSchema':{'type':'object','additionalProperties':False,
                   'properties':{'operation_id':{'type':'string','minLength':16,'maxLength':128}},
                   'required':['operation_id']}}


class WritableTools(Reads):
    tools = Reads.tools + (WRITE_SPEC,)

    def __init__(self):
        super().__init__()
        self.delay = 0
        self.after_commit = None
        self.receipts = {}

    def invoke(self, name, arguments, principal, *, deadline=None):
        if name == 'search_dialogues':
            return super().invoke(name, arguments, principal)
        self.calls.append((name, arguments, principal))
        time.sleep(self.delay)
        operation = arguments['operation_id']
        result = self.receipts.setdefault(operation, {'success':True,'operation_id':operation,'revision':1})
        if self.after_commit:
            self.after_commit()
        return result


class StartupCleanupTests(unittest.TestCase):
    def setUp(self):
        config = {'enabled': True, 'public_url': ORIGIN, 'epoch': 1}
        self.server = McpServer(lambda: config, OAuth(), Reads())
        self.addCleanup(self.server.close)

    def test_expired_start_cancels_pending_lifespan_and_closes_loop(self):
        generation = _Generation(self.server, (ORIGIN, 1))
        self.addCleanup(generation.close)
        entered = threading.Event()

        async def pending():
            entered.set()
            await asyncio.Event().wait()

        def expired(timeout):
            self.assertTrue(entered.wait(timeout))
            return False

        with patch.object(generation, '_lifecycle', pending), patch.object(generation.ready, 'wait', expired):
            with self.assertRaisesRegex(RuntimeError, 'startup unavailable'):
                generation.start()
        self.assertTrue(generation.closed)
        self.assertTrue(generation.loop.is_closed())
        self.assertFalse(generation.thread.is_alive())

    def test_sdk_timeout_is_a_failed_start_not_an_unfinished_lifespan(self):
        generation = _Generation(self.server, (ORIGIN, 1))
        self.addCleanup(generation.close)

        async def fail():
            generation.failure = True
            raise TimeoutError('synthetic SDK timeout')

        def wait_for_failure(timeout):
            with self.assertRaisesRegex(TimeoutError, 'synthetic SDK timeout'):
                generation.lifetime.result(timeout=timeout)
            return True

        with patch.object(generation, '_lifecycle', fail), patch.object(generation.ready, 'wait', wait_for_failure):
            with self.assertRaisesRegex(RuntimeError, 'startup unavailable'):
                generation.start()
        self.assertTrue(generation.closed)
        self.assertFalse(generation.thread.is_alive())

    def test_failed_start_with_incomplete_cleanup_remains_owned_for_shutdown(self):
        def unavailable():
            response = []
            body = self.server({'PATH_INFO': '/mcp'}, lambda status, headers: response.append(status))
            self.assertEqual(response, ['503 Service Unavailable'])
            self.assertEqual(json.loads(b''.join(body)), {'error': 'mcp_unavailable'})
            self.assertIsNone(self.server.generation)

        with patch.object(_Generation, 'start', side_effect=TimeoutError('cleanup pending')) as start:
            unavailable()
            self.assertEqual(len(self.server.retired), 1)
            generation = self.server.retired[0]
            self.assertTrue(generation.retired)
            with patch.object(generation, 'close', side_effect=TimeoutError('still pending')):
                unavailable()
                unavailable()
                start.assert_called_once()
                self.assertEqual(self.server.retired, [generation])
        self.server.close()
        self.assertTrue(generation.closed)
        self.assertTrue(generation.loop.is_closed())


class DisabledTransportTests(unittest.TestCase):
    def test_disabled_adapter_never_imports_optional_sdk_or_creates_threads(self):
        before = set(threading.enumerate())
        server = McpServer(lambda: {'enabled': False}, OAuth(), Reads())
        with patch('builtins.__import__', side_effect=AssertionError('Unexpected optional import')):
            server.start()
            response = []
            body = server({'PATH_INFO': '/mcp'}, lambda status, headers: response.append(status))
            self.assertEqual(response, ['503 Service Unavailable'])
            self.assertEqual(json.loads(b''.join(body)), {'error': 'mcp_disabled'})
            server.close()
        self.assertEqual(set(threading.enumerate()), before)


@unittest.skipUnless(SDK_AVAILABLE, 'Install optional mcp dependencies to test the real transport')
class McpTransportTests(unittest.TestCase):
    def setUp(self):
        self.config = {'enabled': True, 'public_url': ORIGIN, 'epoch': 1}
        self.oauth, self.reads = OAuth(), Reads()
        self.context_entries = []

        @contextmanager
        def context():
            self.context_entries.append(threading.current_thread().name)
            yield

        self.server = McpServer(lambda: dict(self.config), self.oauth, self.reads, app_context=context)
        self.client = Client(self.server, Response)

    def tearDown(self):
        self.server.close()

    def post(self, method='tools/list', arguments=None, *, token='fixture-token', version=MODERN,
             headers=None, base_url=ORIGIN, name='search_dialogues'):
        params = {}
        if method == 'tools/call':
            params.update(name=name, arguments=arguments or {})
        if version == MODERN:
            params['_meta'] = {'io.modelcontextprotocol/protocolVersion': MODERN,
                               'io.modelcontextprotocol/clientInfo': {'name': 'fixture', 'version': '1'},
                               'io.modelcontextprotocol/clientCapabilities': {}}
        elif method == 'initialize':
            params = {'protocolVersion': version, 'clientInfo': {'name': 'fixture', 'version': '1'},
                      'capabilities': {}}
        values = {'Accept': 'application/json, text/event-stream', 'MCP-Protocol-Version': version}
        if token is not None:
            values['Authorization'] = 'Bearer ' + token
        if version == MODERN:
            values['Mcp-Method'] = method
            if method == 'tools/call':
                values['Mcp-Name'] = name
        values.update(headers or {})
        return self.client.post('/mcp', json={'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params},
                                headers=values, base_url=base_url, buffered=True)

    def test_real_sdk_lists_read_only_tools_with_chatgpt_security_extension(self):
        response = self.post()
        self.assertEqual(response.status_code, 200)
        result = response.json['result']
        tool = result['tools'][0]
        self.assertEqual(tool['securitySchemes'], [{'type': 'oauth2', 'scopes': ['scriptneko:read']}])
        self.assertEqual(tool['_meta']['securitySchemes'], tool['securitySchemes'])
        self.assertEqual(tool['annotations'], {'readOnlyHint': True, 'destructiveHint': False,
                                              'idempotentHint': True, 'openWorldHint': False})
        self.assertEqual(result['resultType'], 'complete')
        self.assertEqual(result['cacheScope'], 'private')
        self.assertNotIn('Mcp-Session-Id', response.headers)

    def test_composed_registry_at_capacity_starts_and_calls_last_module_tool(self):
        self.reads.tools = tuple(dict(Reads.tools[0], name=f'fixture_tool_{index}')
                                for index in range(MAX_TOOL_SPECIFICATIONS))
        response = self.post()
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(len(response.json['result']['tools']), MAX_TOOL_SPECIFICATIONS)
        final_name = f'fixture_tool_{MAX_TOOL_SPECIFICATIONS - 1}'
        result = self.post('tools/call', {'query': 'dialogue'}, name=final_name)
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json['result']['structuredContent'], self.reads.result)
        self.assertEqual(self.reads.calls[0][0], final_name)

    def test_composed_registry_above_capacity_fails_closed_before_invocation(self):
        self.reads.tools = tuple(dict(Reads.tools[0], name=f'fixture_tool_{index}')
                                for index in range(MAX_TOOL_SPECIFICATIONS + 1))
        response = self.post()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.reads.calls, [])

    def test_authenticated_call_passes_frozen_principal_in_host_context(self):
        response = self.post('tools/call', {'query': 'dialogue'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['result']['structuredContent'], self.reads.result)
        self.assertEqual(self.reads.calls, [('search_dialogues', {'query': 'dialogue'}, self.oauth.principal)])
        self.assertGreaterEqual(len(self.context_entries), 3)
        self.assertTrue(all(name.startswith('scriptneko-mcp-work') for name in self.context_entries))

    def install_writes(self):
        self.reads = WritableTools()
        self.server.tools = self.reads

    def test_write_metadata_and_scope_challenge_are_per_tool(self):
        self.install_writes()
        tools = self.post().json['result']['tools']
        write = next(tool for tool in tools if tool['name']=='update_dialogue')
        self.assertEqual(write['securitySchemes'][0]['scopes'], ['scriptneko:read','scriptneko:write'])
        self.assertEqual(write['_meta']['securitySchemes'], write['securitySchemes'])
        self.assertEqual(write['annotations'], WRITE_SPEC['annotations'])
        denied = self.post('tools/call', {'operation_id':'fixture-operation'}, name='update_dialogue').json['result']
        self.assertTrue(denied['isError'])
        self.assertIn('insufficient_scope', denied['_meta']['mcp/www_authenticate'][0])
        self.assertIn('scriptneko:write', denied['_meta']['mcp/www_authenticate'][0])
        self.assertEqual(self.reads.calls, [])

    def test_write_outlives_read_timeout_and_returns_same_receipt_on_retry(self):
        self.install_writes()
        self.oauth.principal = replace(self.oauth.principal, scopes=('scriptneko:read','scriptneko:write'))
        self.server.read_timeout = .01
        self.reads.delay = .06
        arguments = {'operation_id':'fixture-operation'}
        saved = self.post('tools/call', arguments, name='update_dialogue').json['result']
        self.assertFalse(saved['isError'])
        replay = self.post('tools/call', arguments, name='update_dialogue').json['result']
        self.assertEqual(replay['structuredContent'], saved['structuredContent'])
        self.assertEqual(len(self.reads.receipts), 1)

    def test_revocation_after_commit_does_not_mask_the_minimal_receipt(self):
        self.install_writes()
        self.oauth.principal = replace(self.oauth.principal, scopes=('scriptneko:read','scriptneko:write'))
        self.reads.after_commit = lambda: setattr(self.oauth,'principal',None)
        result = self.post('tools/call', {'operation_id':'fixture-operation'}, name='update_dialogue').json['result']
        self.assertFalse(result['isError'])
        self.assertEqual(result['structuredContent'], {'success':True,'operation_id':'fixture-operation','revision':1})
        self.assertEqual(self.post().status_code, 401)

    def test_unexpected_postcommit_error_reports_unknown_outcome_and_retry_recovers(self):
        self.install_writes()
        self.oauth.principal = replace(self.oauth.principal, scopes=('scriptneko:read','scriptneko:write'))
        def fail_after_commit():
            raise RuntimeError('Private internal detail must not escape')
        self.reads.after_commit = fail_after_commit
        arguments = {'operation_id':'fixture-operation'}
        unknown = self.post('tools/call', arguments, name='update_dialogue').json['result']
        self.assertTrue(unknown['isError'])
        self.assertEqual(json.loads(unknown['content'][0]['text']),
            {'success':False,'code':'unavailable','outcome':'unknown','operation_id':'fixture-operation'})
        self.reads.after_commit = None
        recovered = self.post('tools/call', arguments, name='update_dialogue').json['result']
        self.assertFalse(recovered['isError'])
        self.assertEqual(recovered['structuredContent']['revision'], 1)
        self.assertEqual(len(self.reads.receipts), 1)

    def test_token_required_and_cookie_does_not_authorize(self):
        self.client.set_cookie('session', 'fixture-browser-session', domain='mcp.example')
        for token in (None, 'invalid'):
            with self.subTest(token=token):
                response = self.post(token=token)
                self.assertEqual(response.status_code, 401)
                self.assertIn('resource_metadata="' + ORIGIN + '/.well-known/oauth-protected-resource/mcp"',
                              response.headers['WWW-Authenticate'])
        self.assertEqual(self.reads.calls, [])

    def test_expired_wrong_resource_and_invalid_subject_tokens_rejected(self):
        principal = self.oauth.principal
        for change in ({'expires_at': 1}, {'resource': ORIGIN + '/other'}, {'user_id': 0}, {'user_id': True}):
            with self.subTest(change=change):
                self.oauth.principal = replace(principal, **change)
                self.assertEqual(self.post().status_code, 401)

    def test_https_host_origin_and_sdk_header_binding(self):
        self.assertEqual(self.post(base_url='http://mcp.example').status_code, 403)
        self.assertEqual(self.post(headers={'Host': 'attacker.invalid'}).status_code, 421)
        self.assertEqual(self.post(headers={'Origin': 'https://attacker.invalid'}).status_code, 403)
        self.assertEqual(self.post(headers={'Mcp-Method': 'tools/call'}).status_code, 400)

    def test_strict_arguments_and_unknown_tools_never_reach_read_service(self):
        for arguments in ({'query': 'ok'}, {'query': 42}, {'query': 'valid', 'project_id': 'invented'}):
            with self.subTest(arguments=arguments):
                result = self.post('tools/call', arguments).json['result']
                self.assertTrue(result['isError'])
                self.assertEqual(json.loads(result['content'][0]['text'])['code'], 'invalid')
        result = self.post('tools/call', {'query': 'valid'}, name='delete_project').json['result']
        self.assertTrue(result['isError'])
        self.assertEqual(json.loads(result['content'][0]['text'])['code'], 'unknown_tool')
        self.assertEqual(self.reads.calls, [])

    def test_revocation_during_read_blocks_late_result_and_challenges(self):
        self.reads.during_read = lambda: setattr(self.oauth, 'principal', None)
        result = self.post('tools/call', {'query': 'valid'}).json['result']
        self.assertTrue(result['isError'])
        self.assertNotIn('structuredContent', result)
        self.assertIn('resource_metadata=', result['_meta']['mcp/www_authenticate'][0])
        self.assertNotIn('Fixture dialogue', json.dumps(result))

    def test_expiry_or_configuration_change_during_read_blocks_result(self):
        for change in ('expiry', 'epoch'):
            with self.subTest(change=change):
                self.oauth.principal = Principal()
                if change == 'expiry':
                    # Keep the verifier's same principal to exercise the
                    # adapter's own final expiration check as well.
                    self.oauth.principal = replace(self.oauth.principal, expires_at=100)
                    clock = {'now': 99}
                    self.reads.during_read = lambda: clock.update(now=101)
                    with patch('scriptneko.adapters.mcp_server.time.time', side_effect=lambda: clock['now']):
                        result = self.post('tools/call', {'query': 'valid'}).json['result']
                else:
                    self.reads.during_read = lambda: self.config.update(epoch=self.config['epoch'] + 1)
                    result = self.post('tools/call', {'query': 'valid'}).json['result']
                self.assertTrue(result['isError'])
                self.assertEqual(json.loads(result['content'][0]['text'])['code'], 'unauthorized')
                self.assertNotIn('structuredContent', result)

    def test_bounded_request_result_and_sanitized_domain_failures(self):
        response = self.client.post('/mcp', data=b'x' * 65537,
                                    headers={'Authorization': 'Bearer fixture-token', 'Content-Type': 'application/json',
                                             'Accept': 'application/json, text/event-stream'}, base_url=ORIGIN, buffered=True)
        self.assertEqual(response.status_code, 413)
        self.reads.result = {'text': 'x' * (512 * 1024)}
        result = self.post('tools/call', {'query': 'valid'}).json['result']
        self.assertEqual(json.loads(result['content'][0]['text'])['code'], 'too_large')

        class DomainFailure(Exception):
            code = 'forbidden'
        def fail():
            raise DomainFailure('private-source-text fixture-token')
        self.reads.during_read = fail
        result = self.post('tools/call', {'query': 'valid'}).json['result']
        self.assertEqual(json.loads(result['content'][0]['text'])['code'], 'forbidden')
        self.assertNotIn('private-source-text', json.dumps(result))

    def test_config_epochs_origins_and_disable_retire_owned_lifespans(self):
        self.assertEqual(self.post().status_code, 200)
        first = self.server.generation
        self.config['epoch'] = 2
        self.server.reconfigure()
        self.assertTrue(first.closed)
        self.assertFalse(first.thread.is_alive())
        second = self.server.generation
        self.config.update(public_url='https://new.example', epoch=3)
        self.oauth.principal = replace(self.oauth.principal, resource='https://new.example/mcp')
        self.assertEqual(self.post(base_url='https://new.example').status_code, 200)
        self.server._reap()
        self.assertTrue(second.closed)
        third = self.server.generation
        self.config['enabled'] = False
        self.assertEqual(self.post().status_code, 503)
        self.server._reap()
        self.assertTrue(third.closed)
        self.assertIsNone(self.server.generation)
        self.server.close()
        self.server.close()

    def test_invalid_origin_fails_closed_before_optional_runtime(self):
        for origin in ('http://mcp.example', ORIGIN + '/', ORIGIN + '/mcp', 'https://user@mcp.example',
                       'https://MCP.example', ORIGIN + '?next=1', 'https://mcp.example:0'):
            with self.subTest(origin=origin):
                self.config['public_url'] = origin
                self.assertEqual(self.post().status_code, 503)
                self.assertIsNone(self.server.generation)

    def test_pending_wsgi_iterables_bound_concurrency_and_shutdown(self):
        self.server.close()
        self.server = McpServer(lambda: dict(self.config), self.oauth, self.reads, concurrency=1)
        bodies = []
        try:
            for _ in range(2):
                builder = EnvironBuilder(path='/mcp', base_url=ORIGIN, method='POST', json={})
                bodies.append(self.server(builder.get_environ(), lambda status, headers: None))
            self.assertEqual(self.server.generation.leases, 2)
            response = Client(self.server, Response).post('/mcp', base_url=ORIGIN, buffered=True)
            self.assertEqual(response.status_code, 429)
            with self.assertRaises(TimeoutError):
                self.server.close(timeout=.01)
        finally:
            for body in bodies:
                body.close()
        self.server.close()
        self.assertFalse(any(thread.name.startswith('scriptneko-mcp') for thread in threading.enumerate()))

    def test_official_sdk_client_negotiates_both_protocol_eras_on_wsgi_host(self):
        import anyio
        import httpx2
        from mcp.client.session import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        client = self.client

        class WsgiTransport(httpx2.AsyncBaseTransport):
            async def handle_async_request(self, request):
                body = await request.aread()
                def invoke():
                    return client.open(str(request.url), method=request.method, data=body,
                                       headers=dict(request.headers), base_url=ORIGIN)
                response = await anyio.to_thread.run_sync(invoke)
                return httpx2.Response(response.status_code, headers=list(response.headers),
                                       content=response.get_data(), request=request)

        async def check(version):
            async with httpx2.AsyncClient(transport=WsgiTransport(), headers={'Authorization': 'Bearer fixture-token'}) as http:
                async with streamable_http_client(ORIGIN + '/mcp', http_client=http) as (read, write):
                    async with ClientSession(read, write) as session:
                        if version == MODERN:
                            await session.discover()
                        else:
                            await session.initialize()
                        self.assertEqual(session.protocol_version, version)
                        tools = await session.list_tools()
                        self.assertEqual(tools.tools[0].name, 'search_dialogues')
                        result = await session.call_tool('search_dialogues', {'query': 'valid'})
                        self.assertEqual(result.structured_content, self.reads.result)
                        self.assertFalse(result.is_error)

        for version in (MODERN, LEGACY):
            with self.subTest(version=version):
                asyncio.run(check(version))


if __name__ == '__main__':
    unittest.main()
