"""Audit reproductions for unauthenticated handshakes and presence amplification."""
from unittest.mock import patch
import unittest
from types import SimpleNamespace

import test_plugin_app as fixture


class RealtimeAuditTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.project = fixture.project_id()

    def socket(self, client=None):
        socket = self.runtime.socketio.test_client(self.app, flask_test_client=client or self.client)
        self.addCleanup(lambda: socket.disconnect() if socket.is_connected() else None)
        return socket

    def test_cookie_less_handshake_is_rejected_before_registering_presence(self):
        before = len(self.runtime.presence.sessions)
        socket = self.socket(self.app.test_client())
        self.assertFalse(socket.is_connected(), 'Cookie-less sockets must not occupy the presence registry')
        self.assertEqual(len(self.runtime.presence.sessions), before)

    def test_command_budget_is_shared_between_tabs_and_retained_across_reconnect(self):
        with patch('scriptneko.services.presence.time', create=True) as clock:
            clock.monotonic.return_value = 100
            first, second = self.socket(), self.socket()
            results = []
            for index in range(45):
                source = first if index % 2 else second
                results.append(source.emit('presence.v1.join', {'project_id': self.project}, callback=True))
            self.assertEqual(sum(result['success'] for result in results), 40)
            self.assertTrue(all(result.get('code') == 'rate_limited' for result in results[40:]))
            first.disconnect(); second.disconnect()
            third = self.socket()
            self.assertEqual(third.emit('presence.v1.join', {'project_id': self.project}, callback=True)['code'], 'rate_limited')
        with patch('scriptneko.services.presence.time', create=True) as clock:
            clock.monotonic.return_value = 101
            self.assertTrue(third.emit('presence.v1.join', {'project_id': self.project}, callback=True)['success'])

    def test_active_connection_limit_is_shared_across_same_account_sessions(self):
        connections = [self.socket() for _ in range(16)]
        self.assertTrue(all(socket.is_connected() for socket in connections))
        another_session = self.app.test_client(); fixture.authenticate(another_session)
        self.assertFalse(self.socket(another_session).is_connected())
        connections[0].disconnect()
        self.assertTrue(self.socket(another_session).is_connected())

    def test_open_project_guest_still_connects_but_cannot_subscribe_account(self):
        fixture.set_guest_policy('Fixture', allow_guest_edit=True)
        guest = self.app.test_client(); guest.get('/editor/Fixture/')
        socket = self.socket(guest)
        self.assertTrue(socket.is_connected())
        result = socket.emit('presence.v1.join', {'project_id': self.project}, callback=True)
        self.assertTrue(result['success'], result)
        self.assertFalse(socket.emit('account.v1.subscribe', {}, callback=True)['success'])

    def test_account_socket_transport_requires_tls_outside_direct_loopback(self):
        self.client.environ_base['REMOTE_ADDR'] = '198.51.100.8'
        self.assertFalse(self.socket().is_connected())
        socket = self.runtime.socketio.test_client(self.app, flask_test_client=self.client, headers={'X-Forwarded-Proto': 'https'})
        self.assertFalse(socket.is_connected())
        # Flask-SocketIO's shortcut follows this test client's base environ;
        # real HTTPS/polling is independently exercised in Engine.IO tests.


class PresenceBoundsTests(unittest.TestCase):
    def setUp(self):
        from scriptneko.services.presence import Presence
        self.presence = Presence(SimpleNamespace(account=lambda credentials: {'participant_id': credentials['identity']}), lambda *_: None, lambda *_: None, lambda *_: True)

    def test_global_active_registry_is_bounded_and_close_clears_every_budget(self):
        from scriptneko.services.edits import EditError
        with patch('scriptneko.services.presence.MAX_CONNECTIONS', 2):
            self.presence.connect('one', {'identity': 'user:1'}); self.presence.connect('two', {'identity': 'user:2'})
            with self.assertRaises(EditError): self.presence.connect('three', {'identity': 'user:3'})
            self.assertEqual(len(self.presence.sessions), 2)
        self.presence.close(); self.assertEqual(self.presence.sessions, {}); self.assertEqual(self.presence.command_budgets, {})

    def test_retained_identity_budget_is_bounded_and_reaped_after_expiry(self):
        from scriptneko.services.edits import EditError
        with patch('scriptneko.services.presence.MAX_COMMAND_BUDGETS', 2), patch('scriptneko.services.presence.time') as clock:
            clock.monotonic.return_value = 100
            for index in (1, 2):
                self.presence.connect(str(index), {'identity': 'user:' + str(index)}); self.presence.disconnect(str(index))
            with self.assertRaises(EditError): self.presence.connect('three', {'identity': 'user:3'})
            self.assertEqual(len(self.presence.command_budgets), 2)
            clock.monotonic.return_value = 161
            self.presence.connect('three', {'identity': 'user:3'})
            self.assertEqual(set(self.presence.command_budgets), {'user:3'})

