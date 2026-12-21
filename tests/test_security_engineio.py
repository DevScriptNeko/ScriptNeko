"""Exercise the real Engine.IO WSGI boundary, not the Socket.IO test shortcut."""
import json
from concurrent.futures import ThreadPoolExecutor
from time import monotonic
from types import SimpleNamespace
from engineio import packet
from flask.testing import FlaskClient
from unittest.mock import patch

import test_plugin_app as fixture


class EngineIOSecurityTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.url = '/socket.io/?EIO=4&transport=polling'

    def opened(self, client=None):
        response = (client or self.client).get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        return json.loads(response.data[1:])['sid']

    def subscribe_account(self, url):
        response = self.client.post(url, data='421["account.v1.subscribe",{}]', content_type='text/plain')
        self.assertEqual(response.status_code, 200, response.data)
        frames = self.client.get(url).data.decode().split('\x1e')
        self.assertTrue(any(frame.startswith('431') and json.loads(frame[3:])[0]['success']
                            for frame in frames), frames)

    def test_cookie_less_and_foreign_origin_handshake_never_allocate_transport(self):
        before = len(self.runtime.socketio.server.eio.sockets)
        self.assertEqual(self.app.test_client().get(self.url).status_code, 401)
        self.assertEqual(self.app.test_client().get('/socket.io/ignored/?EIO=4&transport=polling').status_code, 401)
        self.assertEqual(self.client.get(self.url, headers={'Origin': 'https://attacker.invalid'}).status_code, 403)
        self.assertEqual(self.client.get(self.url, headers={'Sec-Fetch-Site': 'cross-site'}).status_code, 403)
        self.assertEqual(len(self.runtime.socketio.server.eio.sockets), before)

    def test_oversized_polling_body_is_rejected_without_waiting_for_another_poll(self):
        sid = self.opened()
        for path in (self.url, self.url.replace('/socket.io/', '/socket.io/ignored/')):
            response = self.client.post(path + '&sid=' + sid, data='4' + 'x' * (64 * 1024), content_type='text/plain')
            self.assertEqual(response.status_code, 413)
            self.assertEqual(response.json['code'], 'transport_too_large')

    def test_malformed_polling_packets_close_without_waiting_for_another_poll(self):
        for value in ('garbage', '2', '3', '6', '', '4\xff', '4' + 'x\x1e' * 17):
            with self.subTest(value=value[:20]):
                sid = self.opened()
                response = self.client.post(self.url + '&sid=' + sid, data=value, content_type='text/plain')
                self.assertEqual(response.status_code, 400, response.data)
                self.assertNotIn(sid, self.runtime.socketio.server.eio.sockets)
        sid = self.opened()
        response = self.client.post(self.url.replace('/socket.io/', '/socket.io/ignored/') + '&sid=' + sid, data='2', content_type='text/plain')
        self.assertEqual(response.status_code, 400)
        self.assertNotIn(sid, self.runtime.socketio.server.eio.sockets)

    def test_real_polling_connect_json_event_and_ack_remain_compatible(self):
        sid = self.opened(); url = self.url + '&sid=' + sid
        self.assertEqual(self.client.post(url, data='40', content_type='text/plain').status_code, 200)
        self.assertIn(b'40', self.client.get(url).data)
        event = '421' + json.dumps(['presence.v1.join', {'project_id': fixture.project_id()}], separators=(',', ':'))
        self.assertEqual(self.client.post(url, data=event, content_type='text/plain').status_code, 200)
        frames = self.client.get(url).data.decode().split('\x1e')
        self.assertTrue(any(frame.startswith('431') and json.loads(frame[3:])[0]['success'] for frame in frames), frames)
        self.assertEqual(self.client.post(url, data='431[]', content_type='text/plain').status_code, 200)

    def test_transport_cookie_is_bound_to_the_initial_browser_authority(self):
        sid = self.opened()
        other = self.app.test_client(); fixture.authenticate(other)
        self.assertEqual(other.get(self.url + '&sid=' + sid).status_code, 403)
        self.assertIn(sid, self.runtime.socketio.server.eio.sockets)

    def test_navigation_during_connect_cannot_leave_a_presence_slot_behind(self):
        # A pagehide CLOSE can finish while the namespace CONNECT is still
        # reading the account. Make that ordering deterministic without sleeps.
        presence = self.runtime.presence
        account = presence.policy.account
        transport = self.opened()
        url = self.url + '&sid=' + transport

        def close_after_lookup(credentials):
            person = account(credentials)
            self.assertIsNotNone(self.runtime.socketio.server.manager.sid_from_eio_sid(transport, '/'))
            with ThreadPoolExecutor(max_workers=1) as pool:
                closed = pool.submit(self.client.post, url, data='1', content_type='text/plain').result(timeout=5)
            self.assertEqual(closed.status_code, 200)
            self.assertIsNone(self.runtime.socketio.server.manager.sid_from_eio_sid(transport, '/'))
            return person

        with patch.object(presence.policy, 'account', side_effect=close_after_lookup) as lookup:
            response = self.client.post(url, data='40', content_type='text/plain')
            self.assertEqual(response.status_code, 200)
            lookup.assert_called_once()
        self.assertEqual(presence.sessions, {})
        self.assertEqual(presence.command_budgets, {})
        with patch('scriptneko.services.presence.MAX_PARTICIPANT_CONNECTIONS', 1):
            next_url = self.url + '&sid=' + self.opened()
            self.assertEqual(self.client.post(next_url, data='40', content_type='text/plain').status_code, 200)
            self.assertIn(b'40', self.client.get(next_url).data)
            self.subscribe_account(next_url)
            self.assertEqual(self.client.post(next_url, data='1', content_type='text/plain').status_code, 200)

    def test_authenticated_engine_close_frees_namespace_and_capacity_without_handshake_ttl(self):
        # The page owner can use the existing Engine.IO CLOSE independently of
        # a polling XHR whose success/drain callback was detached by pagehide.
        with patch('scriptneko.adapters.engineio_security.MAX_PARTICIPANT_TRANSPORTS', 2):
            for _ in range(20):
                sid = self.opened(); url = self.url + '&sid=' + sid
                self.assertEqual(self.client.post(url, data='40', content_type='text/plain').status_code, 200)
                self.assertIn(b'40', self.client.get(url).data)
                self.subscribe_account(url)
                self.assertTrue(self.runtime.presence.is_online(1))
                closed = self.client.post(url, data='1', content_type='text/plain')
                self.assertEqual(closed.status_code, 200, closed.data)
                self.assertIsNone(self.runtime.socketio.server.manager.sid_from_eio_sid(sid, '/'))
                self.assertFalse(self.runtime.presence.is_online(1))
            self.assertLessEqual(len(self.runtime.socketio.server.eio.sockets), 1)
            from scriptneko.adapters.engineio_security import EngineIOSecurity, Transport
            guard = self.runtime.app.wsgi_app
            while not isinstance(guard, EngineIOSecurity):
                guard = guard.app
            engine = self.runtime.socketio.server.eio
            # Isolate the replacement boundary from the vendor's independent
            # background collector; the twenty cycles above use real sockets.
            replaced_sid = 'owned_cleanup_identity'
            old, replacement = SimpleNamespace(closed=True), SimpleNamespace(closed=False, closing=True)
            class ReplacedSockets(dict):
                def get(self, key, default=None):
                    value = super().get(key, default)
                    if key == replaced_sid and value is old:
                        self[key] = replacement
                    return value
            with patch.object(engine, 'sockets', ReplacedSockets({replaced_sid: old})), patch.object(
                    guard, 'transports', {replaced_sid: Transport('owned', '0' * 64, monotonic())}):
                guard.cleanup(monotonic())
                self.assertIs(engine.sockets[replaced_sid], replacement)
                self.assertNotIn(replaced_sid, guard.transports)

    def test_engine_close_preserves_origin_and_exact_browser_authority_checks(self):
        sid = self.opened(); url = self.url + '&sid=' + sid
        self.assertEqual(self.client.post(url, data='40', content_type='text/plain').status_code, 200)
        self.assertIn(b'40', self.client.get(url).data)
        self.subscribe_account(url)
        other = self.app.test_client(); fixture.authenticate(other)
        for client, headers, expected in ((self.client, {'Origin': 'https://attacker.invalid'}, 403),
                (other, {}, 403), (FlaskClient(self.app, self.app.response_class), {}, 401)):
            with self.subTest(expected=expected, headers=headers):
                response = client.post(url, data='1', content_type='text/plain', headers=headers)
                self.assertEqual(response.status_code, expected, response.data)
                self.assertFalse(self.runtime.socketio.server.eio.sockets[sid].closed)
                self.assertTrue(self.runtime.presence.is_online(1))
        self.assertEqual(self.client.post(url, data='1', content_type='text/plain').status_code, 200)
        self.assertFalse(self.runtime.presence.is_online(1))

    def test_pending_transport_account_cap_is_enforced_before_socketio_connect(self):
        with patch('scriptneko.adapters.engineio_security.MAX_PARTICIPANT_TRANSPORTS', 2):
            self.opened(); self.opened()
            self.assertEqual(self.client.get(self.url).status_code, 401)
            self.assertEqual(len(self.runtime.socketio.server.eio.sockets), 2)

    def test_pending_ttl_reaps_without_blocking_and_frees_capacity(self):
        with patch('scriptneko.adapters.engineio_security.time') as clock, patch('scriptneko.adapters.engineio_security.MAX_TRANSPORTS', 1):
            clock.monotonic.return_value = 100
            first = self.opened()
            self.assertEqual(self.client.get(self.url).status_code, 401)
            clock.monotonic.return_value = 111
            second = self.opened()
            self.assertNotEqual(first, second)
            self.assertNotIn(first, self.runtime.socketio.server.eio.sockets)
            self.assertEqual(len(self.runtime.socketio.server.eio.sockets), 1)

    def test_handshake_budget_cannot_be_reset_by_new_cookies_or_forwarded_peer(self):
        with patch('scriptneko.adapters.engineio_security.PEER_BURST', 2), patch('scriptneko.adapters.engineio_security.time') as clock:
            clock.monotonic.return_value = 100
            for _ in range(2):
                self.assertEqual(self.app.test_client().get(self.url, headers={'X-Forwarded-For': '198.51.100.1'}).status_code, 401)
            self.assertEqual(self.app.test_client().get(self.url, headers={'X-Forwarded-For': '198.51.100.2'}).status_code, 429)

    def test_remote_http_and_spoofed_tls_are_rejected_but_actual_tls_is_allowed(self):
        self.client.environ_base['REMOTE_ADDR'] = '198.51.100.7'
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.get(self.url, headers={'X-Forwarded-Proto': 'https'}).status_code, 403)
        self.assertEqual(self.client.get(self.url, base_url='https://localhost').status_code, 200)



class PredispatchEngineIOSecurityTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.client = self.runtime.app.test_client()
        fixture.authenticate(self.client)
        self.server = self.runtime.socketio.server
        self.engine = self.server.eio
        self.sent = []

    def opened(self):
        opened = self.client.get('/socket.io/?EIO=4&transport=polling')
        self.assertEqual(opened.status_code, 200)
        sid = json.loads(opened.data[1:])['sid']
        self.assertEqual(self.client.post('/socket.io/?EIO=4&transport=polling&sid=' + sid,
            data='40', content_type='text/plain').status_code, 200)
        return sid

    def receive(self, sid, data):
        sock = self.engine.sockets.get(sid)
        if sock is not None and not sock.closed:
            sock.receive(packet.Packet(packet.MESSAGE, data=data))

    def guard(self):
        from scriptneko.adapters.engineio_security import EngineIOSecurity
        middleware = self.runtime.app.wsgi_app
        while not isinstance(middleware, EngineIOSecurity):
            middleware = middleware.app
        return middleware

    def test_unsupported_event_never_reaches_socketio_event_dispatch(self):
        sid = self.opened()
        with patch.object(self.server, '_handle_event_internal', lambda *args: self.sent.append(args)):
            self.receive(sid, '2["audit.unknown",{}]')
        self.assertEqual(self.sent, [])

    def test_binary_count_and_frames_never_reach_socketio_assembly(self):
        sid = self.opened()
        with patch.object(self.server, '_handle_event_internal', lambda *args: self.sent.append(args)):
            self.receive(sid, '59999999999-["audit.unknown",{}]')
            for _ in range(3):
                self.receive(sid, b'x' * 64)
        self.assertNotIn(sid, self.server._binary_packet)
        self.assertEqual(self.sent, [])

    def test_foreign_namespace_never_reaches_socketio_namespace_handler(self):
        sid = self.opened()
        with patch.object(self.server, '_handle_event', lambda *args: self.sent.append(args)):
            self.receive(sid, '2/private,["presence.v1.join",{}]')
        self.assertEqual(self.sent, [])

    def test_json_event_rate_is_bounded_across_account_tabs_before_dispatch(self):
        first, second = self.opened(), self.opened()
        # No real background tasks or Presence/DB fanout; all event work is inert.
        with patch.object(self.server, '_handle_event_internal', lambda *args: self.sent.append(args)):
            for _ in range(200):
                self.receive(first, '2["account.v1.subscribe",{}]')
                self.receive(second, '2["account.v1.subscribe",{}]')
        self.assertLess(len(self.sent), 400)
        self.assertGreater(len(self.sent), 0)

    def test_known_json_root_event_still_dispatches_once(self):
        sid = self.opened()
        with patch.object(self.server, '_handle_event_internal', lambda *args: self.sent.append(args)):
            self.receive(sid, '2["account.v1.subscribe",{}]')
        self.assertEqual(len(self.sent), 1)

    def test_polling_query_with_upgrade_header_never_reaches_websocket_adapter(self):
        sid = self.opened()
        with patch.object(self.engine.sockets[sid], '_upgrade_websocket', return_value=self.engine._bad_request('inert sentinel')) as upgrade:
            response = self.client.get('/socket.io/?EIO=4&transport=polling&sid=' + sid,
                headers={'Connection': 'upgrade', 'Upgrade': 'websocket'})
        self.assertEqual(upgrade.call_count, 0)
        self.assertGreaterEqual(response.status_code, 400)

    def test_participant_budget_is_atomic_across_concurrent_tabs(self):
        first, second = self.opened(), self.opened()
        guard = self.guard()
        identity = guard.transports[first].identity
        self.assertEqual(identity, guard.transports[second].identity)
        with guard.lock:
            guard.messages[identity].tokens = 8
        with patch('scriptneko.adapters.engineio_security.MESSAGE_REFILL', 0):
            with ThreadPoolExecutor(max_workers=8) as pool:
                allowed = list(pool.map(lambda sid: guard.message_allowed(sid,
                    '2["account.v1.subscribe",{}]'), [first, second] * 40))
        self.assertEqual(sum(allowed), 8)

    def test_close_callback_never_owns_global_guard_lock(self):
        sid = self.opened()
        guard = self.guard()
        sock = self.engine.sockets[sid]
        owned = []
        def sentinel(**kwargs):
            owned.append(guard.lock._is_owned())
            self.assertFalse(kwargs['wait'])
        with patch.object(sock, 'close', sentinel):
            guard.close_transport(sid)
        self.assertEqual(owned, [False])
        self.assertNotIn(sid, guard.transports)
        self.assertNotIn(sid, self.engine.sockets)
