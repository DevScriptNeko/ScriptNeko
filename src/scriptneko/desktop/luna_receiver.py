# SPDX-License-Identifier: GPL-3.0-only
"""Read Luna's local original-text feed without sending project data or credentials."""
from queue import Full, Queue
import threading
import time

from scriptneko.services.ocr_patch import MAX_TEXT_BYTES, _validated


_RETRY_DELAYS = (1, 2, 4)
_HEALTHY_CONNECTION = 60


class LunaReceiver:
    """One local session. Only the worker touches the socket, never Tk.

    Each text frame is a separate dialogue candidate. Leave normalization and
    deduplication to the recording. A busy editor applies backpressure instead
    of replacing pending lines with the latest message.
    """
    def __init__(self, port: int):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError('Invalid Luna WebSocket port')
        self._uri = f'ws://127.0.0.1:{port}/api/ws/text/origin'
        self.events: Queue[tuple[str, str]] = Queue(maxsize=128)
        self._stop = threading.Event()
        self._publishing = threading.Lock()
        self._thread = threading.Thread(target=self._run, name='LunaReceiver', daemon=True)

    def start(self):
        self._thread.start()

    def close(self):
        # Even a pending handshake or a full queue cannot block the UI.
        with self._publishing:
            self._stop.set()

    def _emit(self, kind, value):
        # A waiting put must not append to an abandoned queue after Pause
        # has drained it. Never sleep while holding the publication lock.
        while True:
            with self._publishing:
                if self._stop.is_set():
                    return
                try:
                    self.events.put_nowait((kind, value))
                    return
                except Full:
                    pass
            if self._stop.wait(.02):
                return

    def _receive(self, stream):
        while not self._stop.is_set():
            try:
                text = stream.recv(timeout=0.2)
            except TimeoutError:
                continue
            try:
                _validated(text)
            except ValueError:
                self._emit('status', 'invalid')
                continue
            if text:
                self._emit('line', text)

    def _run(self):
        try:
            self._listen()
        except ImportError:
            # Keep the existing project overlay usable without the desktop extra.
            self._emit('status', 'invalid')
        finally:
            if self._stop.is_set():
                try:
                    self.events.put_nowait(('status', 'stopped'))
                except Full:
                    pass  # Preserve queued originals on an explicit close.
            else:
                self._emit('status', 'stopped')

    def _listen(self):
        from websockets.exceptions import ConnectionClosed, InvalidHandshake, WebSocketException
        from websockets.sync.client import connect

        retries = 0
        while not self._stop.is_set():
            self._emit('status', 'connecting')
            if self._stop.is_set():
                return
            opened = None
            try:
                # The synchronous client rejects HTTP redirects as InvalidStatus.
                # Never follow Location or inherit proxy settings from the machine.
                with connect(self._uri, proxy=None, compression=None, user_agent_header=None,
                             open_timeout=2, close_timeout=0.5, ping_interval=None,
                             max_size=MAX_TEXT_BYTES, max_queue=8) as stream:
                    opened = time.monotonic()
                    self._emit('status', 'connected')
                    self._receive(stream)
                    return
            except InvalidHandshake:
                self._emit('status', 'invalid')
                return
            except ConnectionClosed as exc:
                if exc.sent is not None and exc.sent.code in (1002, 1007, 1009):
                    self._emit('status', 'invalid')
            except (OSError, WebSocketException):
                pass
            if self._stop.is_set():
                return
            self._emit('status', 'disconnected')
            # A server that immediately closes each handshake must not create
            # an endless reconnect loop. A healthy session earns a fresh budget.
            if opened is not None and time.monotonic() - opened >= _HEALTHY_CONNECTION:
                retries = 0
            if retries == len(_RETRY_DELAYS) or self._stop.wait(_RETRY_DELAYS[retries]):
                return
            retries += 1
