"""Cancelled SDK requests retain owned DB work and retry canonical intent.

Runs the actual SDK ASGI application inside the adapter's owned lifespan/loop.
The transport interruption is simulated with cancellation of the HTTP task;
all storage and credentials are private fixtures, never the live installation.
"""
import asyncio
from contextlib import closing
from dataclasses import dataclass, field
from functools import partial
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest

from scriptneko.adapters.mcp_server import McpServer
from scriptneko.adapters.persistence.mcp_mutation_work import guarded_work
from scriptneko.adapters.persistence.sqlite import UnitOfWork


SDK_AVAILABLE = importlib.util.find_spec('mcp') is not None and importlib.util.find_spec('httpx2') is not None
ORIGIN = 'https://cancellation.example'
OPERATION = 'fixture-operation-cancelled'
VERSION = '2026-07-28'


@dataclass(frozen=True)
class Principal:
    user_id: int = 1
    client_id: str = 'fixture-client'
    grant_id: str = 'a' * 32
    project_ids: tuple = ('b' * 32,)
    expires_at: float = field(default_factory=lambda: time.time() + 3600)
    resource: str = ORIGIN + '/mcp'
    scopes: tuple = ('scriptneko:read', 'scriptneko:write')


class Commands:
    tools = ({
        'name': 'update_dialogue', 'description': 'Fixture guarded update.',
        'required_scopes': ('scriptneko:read', 'scriptneko:write'),
        'annotations': dict(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False),
        'inputSchema': dict(type='object', additionalProperties=False,
            properties=dict(operation_id=dict(type='string', minLength=16, maxLength=128)),
            required=['operation_id']),
    },)

    def __init__(self, path):
        self.path = path
        self.entered, self.release, self.finished = (threading.Event() for _ in range(3))
        self.authority = SimpleNamespace(authorize_in_work=lambda *args, **kwargs: None)

    def invoke(self, name, arguments, principal, *, deadline=None):
        factory = guarded_work(partial(UnitOfWork, self.path), self.authority, principal,
                               principal.project_ids[0], deadline=deadline)
        try:
            with factory(write=True) as work:
                operation = arguments['operation_id']
                previous = work.connection.execute('SELECT receipt FROM commands WHERE operation_id=?',
                                                    (operation,)).fetchone()
                if previous is not None:
                    return json.loads(previous['receipt'])
                receipt = dict(success=True, operation_id=operation, revision=1)
                work.connection.execute('INSERT INTO commands VALUES (?,?)', (operation, json.dumps(receipt)))
                self.entered.set()
                if not self.release.wait(3):
                    raise AssertionError('Fixture command was not released')
                work.commit()
                return receipt
        finally:
            self.finished.set()


@unittest.skipUnless(SDK_AVAILABLE, 'Install optional MCP dependencies')
class McpWriteCancellationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / 'commands.sqlite3'
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute('CREATE TABLE commands(operation_id TEXT PRIMARY KEY, receipt TEXT NOT NULL)')
            connection.commit()
        self.commands = Commands(self.path)
        # A token retains its original expiry throughout all verification calls.
        principal = Principal()
        self.oauth = SimpleNamespace(verify_token=lambda value: principal if value == 'fixture-token' else None)
        self.server = McpServer(lambda: dict(enabled=True, public_url=ORIGIN, epoch=1), self.oauth,
                                self.commands, concurrency=2)
        self.server.start()
        self.addCleanup(self.server.close)
        self.addCleanup(self.commands.release.set)

    def count(self):
        with closing(sqlite3.connect(self.path)) as connection:
            return connection.execute('SELECT COUNT(*) FROM commands').fetchone()[0]

    async def wait_event(self, event):
        deadline = time.monotonic() + 3
        while not event.is_set():
            if time.monotonic() >= deadline:
                self.fail('Fixture event did not complete')
            await asyncio.sleep(.005)

    @staticmethod
    def request_values():
        headers = {'Authorization': 'Bearer fixture-token', 'Accept': 'application/json, text/event-stream',
                   'MCP-Protocol-Version': VERSION, 'Mcp-Method': 'tools/call', 'Mcp-Name': 'update_dialogue'}
        payload = dict(jsonrpc='2.0', id=1, method='tools/call', params=dict(
            name='update_dialogue', arguments=dict(operation_id=OPERATION),
            _meta={'io.modelcontextprotocol/protocolVersion': VERSION,
                   'io.modelcontextprotocol/clientInfo': {'name': 'fixture', 'version': '1'},
                   'io.modelcontextprotocol/clientCapabilities': {}}))
        return headers, payload

    async def wait_workers(self, expected):
        deadline = time.monotonic() + 3
        generation = self.server.generation
        while True:
            with generation.condition:
                if len(generation.workers) == expected:
                    return
            if time.monotonic() >= deadline:
                self.fail('Owned worker count did not settle')
            await asyncio.sleep(.005)

    async def scenario(self, *, expire):
        import httpx2

        generation = self.server.generation
        headers, payload = self.request_values()
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=generation.wsgi.app)) as http:
            request = asyncio.create_task(http.post(ORIGIN + '/mcp', headers=headers, json=payload))
            await self.wait_event(self.commands.entered)
            request.cancel()
            result = await asyncio.gather(request, return_exceptions=True)
            self.assertIsInstance(result[0], asyncio.CancelledError)
            with generation.condition:
                self.assertEqual(len(generation.workers), 1)
            if expire:
                await asyncio.sleep(.06)
            self.commands.release.set()
            await self.wait_event(self.commands.finished)
            # Cancellation cannot imply rollback; the canonical precommit
            # deadline determines the first attempt's actual database outcome.
            self.assertEqual(self.count(), 0 if expire else 1)
            replay = await http.post(ORIGIN + '/mcp', headers=headers, json=payload)
            self.assertEqual(replay.status_code, 200)
            self.assertFalse(replay.json()['result']['isError'])
            self.assertEqual(replay.json()['result']['structuredContent'],
                             dict(success=True, operation_id=OPERATION, revision=1))
            repeated = await http.post(ORIGIN + '/mcp', headers=headers, json=payload)
            self.assertEqual(repeated.json()['result']['structuredContent'],
                             replay.json()['result']['structuredContent'])
            self.assertEqual(self.count(), 1)

    async def admission_scenario(self):
        import httpx2

        generation = self.server.generation
        headers, payload = self.request_values()
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=generation.wsgi.app)) as http:
            # Two running commands occupy the executor; two more authenticated
            # requests then own queued verification work. Cancellation cannot
            # free their admission capacity before that work finishes.
            for expected in range(1, 5):
                request = asyncio.create_task(http.post(ORIGIN + '/mcp', headers=headers, json=payload))
                if expected == 1:
                    await self.wait_event(self.commands.entered)
                await self.wait_workers(expected)
                request.cancel()
                result = await asyncio.gather(request, return_exceptions=True)
                self.assertIsInstance(result[0], asyncio.CancelledError)
            denied = await asyncio.wait_for(http.post(ORIGIN + '/mcp', headers=headers, json=payload), timeout=1)
            self.assertEqual(denied.status_code, 429)
            with generation.condition:
                self.assertEqual(len(generation.workers), 4)
            self.commands.release.set()
            await self.wait_workers(0)
            replay = await http.post(ORIGIN + '/mcp', headers=headers, json=payload)
            self.assertEqual(replay.status_code, 200)
            self.assertFalse(replay.json()['result']['isError'])
            self.assertEqual(self.count(), 1)

    def execute(self, *, expire):
        future = asyncio.run_coroutine_threadsafe(self.scenario(expire=expire), self.server.generation.loop)
        future.result(timeout=10)
        generation = self.server.generation
        self.server.close()
        self.assertTrue(generation.closed)
        self.assertFalse(generation.thread.is_alive())
        self.assertEqual(generation.workers, set())

    def test_cancelled_http_response_can_commit_and_same_operation_recovers_one_receipt(self):
        self.execute(expire=False)

    def test_cancelled_request_expiring_before_commit_rolls_back_and_retry_commits_once(self):
        self.server.write_timeout = .04
        self.execute(expire=True)

    def test_cancelled_requests_keep_bounded_admission_until_owned_workers_finish(self):
        future = asyncio.run_coroutine_threadsafe(self.admission_scenario(), self.server.generation.loop)
        future.result(timeout=10)


if __name__ == '__main__':
    unittest.main()
