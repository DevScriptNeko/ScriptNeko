"""Bound and authenticate Engine.IO before its polling/WebSocket middleware.

Flask's before_request does not run for Socket.IO. Rejected oversized polling
requests must not reach Engine.IO's blocking close(wait=True) error branch.
The adapter owns ephemeral transport state, never project/room authority.
"""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import ipaddress
import json
import threading
import time
from urllib.parse import parse_qs

from werkzeug.exceptions import HTTPException
from engineio.payload import Payload
from engineio import packet
from socketio import packet as socket_packet

from scriptneko.services.edits import EditError

MAX_TRANSPORTS = 512
MAX_PARTICIPANT_TRANSPORTS = 16
MAX_PEER_BUDGETS = 4096
PEER_BURST = 64
PEER_REFILL = 2
PEER_RETENTION = 60
HANDSHAKE_TTL = 10
MAX_MESSAGE_BUDGETS = 4096
MESSAGE_BURST = 80
MESSAGE_REFILL = 20
MESSAGE_RETENTION = 60
COMMAND_EVENTS = frozenset({
    'presence.v1.join', 'presence.v1.select', 'presence.v1.wave',
    'account.v1.subscribe',
})


@dataclass
class Transport:
    identity: str
    fingerprint: str
    created: float


@dataclass
class PeerBudget:
    tokens: float
    updated: float


@dataclass
class MessageBudget:
    tokens: float
    updated: float
    seen: float


class EngineIOSecurity:
    def __init__(self, downstream, app, socketio, presence):
        self.downstream, self.app = downstream, app
        self.engine = socketio.server.eio
        self.manager = socketio.server.manager
        self.policy = presence.policy
        self.transports = {}
        self.peers = {}
        self.messages = {}
        self.lock = threading.RLock()
        previous = self.engine.handlers['connect']

        def connected(sid, environ):
            authority = environ.pop('scriptneko.engineio_authority', None)
            if authority is None:
                authority, error = self.authority(environ)
                if error:
                    return False
            identity, fingerprint = authority
            now = time.monotonic()
            self.cleanup(now)
            with self.lock:
                if (len(self.transports) >= MAX_TRANSPORTS or
                        sum(item.identity == identity for item in self.transports.values()) >= MAX_PARTICIPANT_TRANSPORTS):
                    return False
                if identity not in self.messages:
                    if len(self.messages) >= MAX_MESSAGE_BUDGETS:
                        return False
                    self.messages[identity] = MessageBudget(MESSAGE_BURST, now, now)
                self.messages[identity].seen = now
                self.transports[sid] = Transport(identity, fingerprint, now)
            try:
                result = previous(sid, environ)
            except Exception:
                with self.lock:
                    self.transports.pop(sid, None)
                raise
            if result is False:
                with self.lock:
                    self.transports.pop(sid, None)
            return result

        self.engine.on('connect', connected)
        previous_message = self.engine.handlers['message']

        def message(sid, data):
            # This boundary also protects an embedded transport host. Decode
            # only the application's text protocol, before Socket.IO dispatch.
            if not self.message_allowed(sid, data):
                self.close_transport(sid)
                return None
            return previous_message(sid, data)

        self.engine.on('message', message)

    def message_allowed(self, sid, data):
        if not isinstance(data, str) or len(data) > self.engine.max_http_buffer_size:
            return False
        try:
            if len(data.encode('utf-8')) > self.engine.max_http_buffer_size:
                return False
            # Binary messages/attachment counters are not this application's
            # protocol. Binary files have authenticated, bounded HTTP uploads.
            if not data or data[0] not in '0123':
                return False
            decoded = socket_packet.Packet(encoded_packet=data)
            if decoded.namespace not in (None, '/'):
                return False
            if decoded.packet_type == socket_packet.EVENT:
                if (not isinstance(decoded.data, list) or len(decoded.data) != 2
                        or decoded.data[0] not in COMMAND_EVENTS
                        or not isinstance(decoded.data[1], dict)):
                    return False
            elif decoded.packet_type == socket_packet.ACK:
                if not isinstance(decoded.data, list):
                    return False
            elif decoded.packet_type == socket_packet.CONNECT:
                if decoded.data is not None and not isinstance(decoded.data, dict):
                    return False
            elif decoded.packet_type == socket_packet.DISCONNECT:
                if decoded.data is not None:
                    return False
            else:
                return False
        except (ValueError, TypeError, UnicodeError, RecursionError):
            return False
        now = time.monotonic()
        with self.lock:
            transport = self.transports.get(sid)
            if transport is None:
                return False
            budget = self.messages.get(transport.identity)
            if budget is None:
                return False
            budget.tokens = min(MESSAGE_BURST, budget.tokens + max(0, now - budget.updated) * MESSAGE_REFILL)
            budget.updated = budget.seen = now
            if budget.tokens < 1:
                return False
            budget.tokens -= 1
        return True

    def cleanup(self, now):
        """Detach under lock; disconnect delivery/ACL work never owns this lock."""
        closing = []
        with self.lock:
            for sid, transport in list(self.transports.items()):
                sock = self.engine.sockets.get(sid)
                if sock is None or sock.closed:
                    del self.transports[sid]
                    # A polling CLOSE may have no pending GET to remove the
                    # already closed socket. Prune only the object observed;
                    # never remove a replacement published for this identity.
                    if sock is not None and self.engine.sockets.get(sid) is sock:
                        self.engine.sockets.pop(sid, None)
                elif now - transport.created >= HANDSHAKE_TTL and self.manager.sid_from_eio_sid(sid, '/') is None:
                    self.engine.sockets.pop(sid, None)
                    del self.transports[sid]
                    closing.append(sock)
            for peer, budget in list(self.peers.items()):
                if now - budget.updated >= PEER_RETENTION:
                    del self.peers[peer]
            active = {transport.identity for transport in self.transports.values()}
            for identity, budget in list(self.messages.items()):
                if identity not in active and now - budget.seen >= MESSAGE_RETENTION:
                    del self.messages[identity]
        for sock in closing:
            sock.close(wait=False, abort=True, reason=self.engine.reason.TRANSPORT_ERROR)

    def admit_peer(self, peer, now):
        self.cleanup(now)
        with self.lock:
            budget = self.peers.get(peer)
            if budget is None:
                if len(self.peers) >= MAX_PEER_BUDGETS:
                    return False
                budget = self.peers[peer] = PeerBudget(PEER_BURST, now)
            budget.tokens = min(PEER_BURST, budget.tokens + max(0, now - budget.updated) * PEER_REFILL)
            budget.updated = now
            if budget.tokens < 1:
                return False
            budget.tokens -= 1
            return True

    @staticmethod
    def reject(start_response, status, code):
        body = json.dumps({'success': False, 'code': code}).encode('ascii')
        start_response(status, [('Content-Type', 'application/json'), ('Content-Length', str(len(body))),
                                ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff')])
        return [body]

    def authority(self, environ, sid=None):
        """One browser authority policy, including non-WSGI transport adapters."""
        try:
            from flask import request, session
            from scriptneko.services.browser_transport import has_private_authority, protected_transport
            from scriptneko.services.guest_entry import guest_grant_key
            with self.app.request_context(environ):
                if (request.headers.get('Sec-Fetch-Site') == 'cross-site' or
                        request.headers.get('Origin') and request.headers['Origin'] != request.host_url.rstrip('/')):
                    return None, ('403 Forbidden', 'cross_origin')
                credentials = dict(session)
                csrf = credentials.get('csrf_token')
                if not isinstance(csrf, str) or not csrf:
                    return None, ('401 Unauthorized', 'browser_session_required')
                if has_private_authority(credentials) and not protected_transport(
                        secure=request.is_secure, peer=request.remote_addr, host=request.host_url, headers=request.headers):
                    return None, ('403 Forbidden', 'secure_transport_required')
                stamp = {key: value for key, value in credentials.items() if key in
                         {'user_id', 'auth_session', 'auth_stamp', 'csrf_token'} or key.startswith(guest_grant_key(''))}
                fingerprint = sha256(json.dumps(stamp, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
                if sid is None:
                    try:
                        identity = self.policy.account(credentials)['participant_id']
                    except EditError:
                        return None, ('401 Unauthorized', 'account_expired')
                    except Exception:
                        return None, ('503 Service Unavailable', 'transport_unavailable')
                    return (identity, fingerprint), None
                with self.lock:
                    transport = self.transports.get(sid)
                    if transport is None or transport.fingerprint != fingerprint:
                        return None, ('403 Forbidden', 'transport_authority_changed')
                return (transport.identity, fingerprint), None
        except HTTPException:
            return None, ('400 Bad Request', 'invalid_host')

    def reject_payload(self, sid, start_response):
        # Do not call Engine.IO.disconnect: its synchronous queue.join awaits
        # another polling request from the very client that sent invalid data.
        self.close_transport(sid)
        return self.reject(start_response, '400 Bad Request', 'invalid_transport_payload')

    def close_transport(self, sid):
        with self.lock:
            sock = self.engine.sockets.pop(sid, None)
            self.transports.pop(sid, None)
        if sock is not None:
            sock.close(wait=False, abort=True, reason=self.engine.reason.TRANSPORT_ERROR)

    def __call__(self, environ, start_response):
        path = environ.get('PATH_INFO', '')
        # Match the underlying Engine.IO middleware's prefix too, so suffixes
        # cannot bypass this boundary while still reaching the transport.
        if path != '/socket.io' and not path.startswith('/socket.io/'):
            return self.downstream(environ, start_response)
        # Engine.IO's socket handler can attempt an upgrade even with the
        # polling query and allow_upgrades=False. Enforce the host contract.
        if (environ.get('HTTP_UPGRADE') or 'upgrade' in {
                item.strip().lower() for item in environ.get('HTTP_CONNECTION', '').split(',')}):
            return self.reject(start_response, '400 Bad Request', 'unsupported_transport')
        query = environ.get('QUERY_STRING', '')
        if len(query) > 4096:
            return self.reject(start_response, '400 Bad Request', 'invalid_transport')
        try:
            params = parse_qs(query, max_num_fields=16, keep_blank_values=True)
        except ValueError:
            return self.reject(start_response, '400 Bad Request', 'invalid_transport')
        if any(len(values) != 1 for values in params.values()):
            return self.reject(start_response, '400 Bad Request', 'invalid_transport')
        if params.get('transport') != ['polling']:
            return self.reject(start_response, '400 Bad Request', 'unsupported_transport')
        sid = params.get('sid', [None])[0]
        if sid is not None and (not isinstance(sid, str) or not 1 <= len(sid) <= 128):
            return self.reject(start_response, '400 Bad Request', 'invalid_transport')
        try:
            length = int(environ.get('CONTENT_LENGTH') or 0)
        except (ValueError, TypeError):
            return self.reject(start_response, '400 Bad Request', 'invalid_transport')
        if length < 0:
            return self.reject(start_response, '400 Bad Request', 'invalid_transport')
        if length > self.engine.max_http_buffer_size:
            return self.reject(start_response, '413 Payload Too Large', 'transport_too_large')
        now = time.monotonic()
        if sid is None:
            try:
                peer = str(ipaddress.ip_address(environ.get('REMOTE_ADDR', '')))
            except ValueError:
                return self.reject(start_response, '403 Forbidden', 'invalid_peer')
            if not self.admit_peer(peer, now):
                return self.reject(start_response, '429 Too Many Requests', 'rate_limited')
        else:
            self.cleanup(now)
            with self.lock:
                if sid not in self.transports:
                    return self.reject(start_response, '400 Bad Request', 'invalid_transport')
        # Cookie signature parsing is cheap; DB authority is checked only on
        # first connect. Commands/deliveries separately recheck current ACL.
        authority, error = self.authority(environ, sid)
        if error:
            return self.reject(start_response, *error)
        if sid is None:
            environ['scriptneko.engineio_authority'] = authority
        if environ.get('REQUEST_METHOD') == 'POST':
            try:
                body = environ['wsgi.input'].read(length)
                frames = Payload(encoded_payload=body.decode('utf-8')).packets
                if not frames or any(frame.packet_type not in {packet.MESSAGE, packet.PONG, packet.CLOSE, packet.UPGRADE} for frame in frames):
                    return self.reject_payload(sid, start_response)
                for frame in frames:
                    if frame.packet_type != packet.MESSAGE:
                        continue
                    if not isinstance(frame.data, str):
                        return self.reject_payload(sid, start_response)
                    message = socket_packet.Packet(encoded_packet=frame.data)
                    if (message.packet_type not in {socket_packet.CONNECT, socket_packet.DISCONNECT, socket_packet.EVENT, socket_packet.ACK}
                            or message.namespace not in (None, '/')
                            or message.packet_type == socket_packet.EVENT and
                            (not isinstance(message.data, list) or not message.data or not isinstance(message.data[0], str) or len(message.data[0]) > 80)):
                        return self.reject_payload(sid, start_response)
                # An unsolicited PONG otherwise creates a sleeping ping task
                # every time, even while no server ping awaits an answer.
                if any(frame.packet_type == packet.PONG for frame in frames):
                    sock = self.engine.sockets.get(sid)
                    if len(frames) != 1 or sock is None or sock.last_ping is None:
                        return self.reject_payload(sid, start_response)
                environ['wsgi.input'] = BytesIO(body)
            except Exception:
                return self.reject_payload(sid, start_response)
        return self.downstream(environ, start_response)


def install(app, socketio, presence):
    middleware = EngineIOSecurity(app.wsgi_app, app, socketio, presence)
    app.wsgi_app = middleware
    return middleware
