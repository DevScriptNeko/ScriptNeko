# SPDX-License-Identifier: GPL-3.0-only
"""Exercise only synthetic Luna frames on ephemeral loopback ports."""
from contextlib import contextmanager
from http import HTTPStatus
from queue import Empty
import threading
import time

import pytest
from websockets.sync.server import serve

from scriptneko.desktop import luna_receiver
from scriptneko.desktop.luna_receiver import LunaReceiver
from scriptneko.services.ocr_patch import MAX_TEXT_BYTES


@contextmanager
def local_server(handler, **kwargs):
    with serve(handler, '127.0.0.1', 0, close_timeout=0.5, **kwargs) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.socket.getsockname()[1]
        finally:
            server.shutdown()
            thread.join(3)
            assert not thread.is_alive()


@contextmanager
def listening(port):
    receiver = LunaReceiver(port)
    receiver.start()
    try:
        yield receiver
    finally:
        receiver.close()
        receiver._thread.join(4)
        assert not receiver._thread.is_alive()


def take(receiver, count):
    return [receiver.events.get(timeout=5) for _ in range(count)]


@pytest.mark.parametrize('port', [0, -1, 65536, 1.5, True, None, '2333', '2333@other'])
def test_only_numeric_ports(port):
    with pytest.raises(ValueError):
        LunaReceiver(port)


def test_ordered_raw_text_fragmented_unicode_no_proxy_or_client_payload(monkeypatch):
    from websockets.sync import client

    def unexpected_proxy(*args, **kwargs):
        pytest.fail('A local reader must not use proxy discovery')

    monkeypatch.setattr(client, 'get_proxy', unexpected_proxy)
    received = []
    sent = threading.Event()
    lines = ['  星空 🐈\r\n一緒に  ', 'same', 'same', *[f'行 {i}' for i in range(310)]]

    def stream(ws):
        received.append(ws.request)
        ws.send(b'binary')
        ws.send('')
        ws.send([lines[0][:5], lines[0][5:]])
        for item in lines[1:]:
            ws.send(item)
        sent.set()
        received.extend(ws)

    with local_server(stream) as port:
        with listening(port) as receiver:
            assert sent.wait(5)
            assert take(receiver, 3) == [('status', 'connecting'), ('status', 'connected'), ('status', 'invalid')]
            assert 0 < receiver.events.maxsize < len(lines)
            assert take(receiver, len(lines)) == [('line', line) for line in lines]
        request, = received
        assert request.path == '/api/ws/text/origin'
        assert request.headers['Host'] == f'127.0.0.1:{port}'
        for key in ('Authorization', 'Cookie', 'Proxy-Authorization', 'User-Agent'):
            assert key not in request.headers


def test_invalid_control_does_not_block_the_next_original():
    def stream(ws):
        ws.send('bad\x00frame')
        ws.send('行くな')
        ws.wait_closed()

    with local_server(stream) as port, listening(port) as receiver:
        assert take(receiver, 4) == [
            ('status', 'connecting'), ('status', 'connected'), ('status', 'invalid'), ('line', '行くな'),
        ]


def test_redirect_is_rejected_without_second_connection():
    hits = []

    def redirect(ws, request):
        hits.append(request.path)
        response = ws.respond(HTTPStatus.FOUND, 'not Luna')
        response.headers['Location'] = f'ws://127.0.0.1:{other}/redirected'
        return response

    def wrong_server(ws):
        hits.append(ws.request.path)

    with local_server(wrong_server) as other, local_server(wrong_server, process_request=redirect) as port:
        with listening(port) as receiver:
            assert take(receiver, 3) == [('status', 'connecting'), ('status', 'invalid'), ('status', 'stopped')]
            assert hits == ['/api/ws/text/origin']


def test_reconnect_receives_more_lines_and_stops_after_bounded_attempts(monkeypatch):
    monkeypatch.setattr(luna_receiver, '_RETRY_DELAYS', (0.01, 0.02, 0.04))
    visits = []

    def stream(ws):
        visits.append(ws.request.path)
        ws.send(f'line {len(visits)}')

    with local_server(stream) as port, listening(port) as receiver:
        for index in range(1, 5):
            assert take(receiver, 4) == [
                ('status', 'connecting'), ('status', 'connected'),
                ('line', f'line {index}'), ('status', 'disconnected'),
            ]
        assert take(receiver, 1) == [('status', 'stopped')]
        assert len(visits) == 4


def test_too_large_message_is_not_delivered_as_partial_text(monkeypatch):
    monkeypatch.setattr(luna_receiver, '_RETRY_DELAYS', ())

    def stream(ws):
        ws.send('a' * (MAX_TEXT_BYTES+1))
        ws.wait_closed()

    with local_server(stream) as port, listening(port) as receiver:
        assert take(receiver, 5) == [
            ('status', 'connecting'), ('status', 'connected'), ('status', 'invalid'),
            ('status', 'disconnected'), ('status', 'stopped'),
        ]


def test_close_with_backpressure_preserves_already_queued_lines_and_does_not_wait():
    done = threading.Event()

    def stream(ws):
        for i in range(200):
            ws.send(str(i))
        done.set()
        ws.wait_closed()

    with local_server(stream) as port, listening(port) as receiver:
        assert done.wait(5)
        deadline = time.monotonic() + 3
        while not receiver.events.full() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert receiver.events.full()
        start = time.monotonic()
        receiver.close()
        receiver.close()
        assert time.monotonic() - start < 0.25
        receiver._thread.join(3)
        assert not receiver._thread.is_alive()
        assert take(receiver, 2) == [('status', 'connecting'), ('status', 'connected')]
        queued = receiver.events.qsize()
        assert take(receiver, queued) == [('line', str(i)) for i in range(queued)]
        with pytest.raises(Empty):
            receiver.events.get_nowait()


def test_close_interrupts_retry_backoff(monkeypatch):
    monkeypatch.setattr(luna_receiver, '_RETRY_DELAYS', (60,))
    with local_server(lambda ws: None) as port, listening(port) as receiver:
        assert take(receiver, 3)[-1] == ('status', 'disconnected')
        receiver.close()
        assert take(receiver, 1) == [('status', 'stopped')]
