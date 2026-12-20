"""One-process WSGI server for Windows/Linux; Socket.IO uses HTTP polling.

The application owns proxy trust. Preserve forwarding headers so the local
device boundary can distinguish a proxy hop from a direct loopback request.
"""
import ipaddress
import os
import socket
import threading


class ServerLifecycle:
    """Close Waitress descriptors only while its event loop owns them."""
    def __init__(self, server):
        self._server = server
        self._condition = threading.Condition(threading.RLock())
        self._owner = None
        self._on_closing = None
        self._closing = self._closed = False
        self._close_error = None
        self._trigger = next(channel for channel in self._channels().values()
                             if hasattr(channel, 'thunks') and callable(getattr(channel, 'pull_trigger', None)))

    def __getattr__(self, name):
        return getattr(self._server, name)

    def _channels(self):
        return getattr(self._server, 'map', getattr(self._server, '_map', {}))

    def run(self, *, on_ready=None, on_closing=None, on_stopped=None):
        with self._condition:
            if self._closed:
                return
            if self._owner is not None:
                raise RuntimeError('Server event loop is already running')
            self._owner = threading.get_ident()
            self._on_closing = on_closing
            run_token = object()
            self._run_token = run_token
            self._ready_error = None
        try:
            if on_ready is not None:
                def ready():
                    # A bound socket alone is insufficient: the owning loop
                    # must actually service its trigger before workers resume.
                    with self._condition:
                        if (self._run_token is run_token and self._owner is not None
                                and not self._closing and not self._closed):
                            try:
                                on_ready()
                            except BaseException as error:
                                # Waitress catches trigger exceptions. Stop its
                                # owned loop and re-raise to the launcher below.
                                self._ready_error = error
                                self.close()
                self._trigger.pull_trigger(ready)
            result = self._server.run()
            if self._ready_error is not None:
                raise self._ready_error
            return result
        finally:
            with self._condition:
                self._owner = None
                self._on_closing = None
                try:
                    if on_stopped is not None:
                        on_stopped()
                finally:
                    # A loop error may race with a queued shutdown callback.
                    # Always finish cleanup and wake concurrent close callers.
                    try:
                        if self._closing and not self._closed:
                            self._finish_close()
                    finally:
                        self._condition.notify_all()

    def _finish_close(self):
        from waitress import wasyncore
        with self._condition:
            if self._closed:
                return
            try:
                try:
                    self._server.task_dispatcher.shutdown()
                finally:
                    wasyncore.close_all(self._channels())
            except BaseException as error:
                self._close_error = error
            finally:
                self._closed = True
                self._condition.notify_all()

    def close(self, timeout=10):
        with self._condition:
            if not self._closing:
                self._closing = True
                if self._on_closing is not None:
                    try:
                        self._on_closing()
                    except BaseException as error:
                        self._close_error = error
                if self._owner is None or self._owner == threading.get_ident():
                    self._finish_close()
                else:
                    # Waitress invokes this callback after select returns, on
                    # the loop thread, rather than closing a selected socket.
                    self._trigger.pull_trigger(self._finish_close)
            if not self._condition.wait_for(lambda: self._closed, timeout):
                raise TimeoutError('Server event loop did not acknowledge shutdown')
            if self._close_error is not None:
                raise self._close_error


def validate_profile(host, profile):
    if profile not in {'local', 'team'}:
        raise ValueError('Unknown launch profile')
    if profile == 'local':
        try:
            local = ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = host == 'localhost'
        if not local:
            raise ValueError('LAN listening requires --profile team')


def check_listener(host, port):
    """Fail early on an occupied address, without starting workers or accepting.

    This is an advisory startup check. make_server still performs the final
    authoritative bind, since another process can claim the port afterwards.
    """
    listeners = []
    try:
        addresses = socket.getaddrinfo(None if host == '*' else host, port, socket.AF_UNSPEC,
                                       socket.SOCK_STREAM, socket.IPPROTO_TCP, socket.AI_PASSIVE)
        seen = set()
        for family, kind, protocol, _, address in addresses:
            if (family, address) in seen:
                continue
            seen.add((family, address))
            listener = socket.socket(family, kind, protocol)
            listeners.append(listener)
            listener.setsockopt(socket.SOL_SOCKET,
                socket.SO_EXCLUSIVEADDRUSE if os.name == 'nt' else socket.SO_REUSEADDR, 1)
            if family == socket.AF_INET6:
                listener.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            listener.bind(address)
    finally:
        for listener in listeners:
            listener.close()


def make_server(app, *, threads=32):
    from waitress import create_server
    runtime = app.extensions['scriptneko']
    runtime.socketio.server.eio.allow_upgrades = False
    runtime.socketio.server.eio.transports = ['polling']
    options = dict(threads=threads, clear_untrusted_proxy_headers=False,
                   max_request_body_size=app.config['MAX_CONTENT_LENGTH'],
                   expose_tracebacks=False, ident='ScriptNeko')
    if os.name != 'nt':
        return ServerLifecycle(create_server(app, host=runtime.settings.host, port=runtime.settings.port, **options))

    # Windows SO_REUSEADDR permits multiple listeners on the SAME live port.
    # Reserve each address exclusively before giving Waitress pre-bound sockets.
    # Binding first also avoids starting its worker pool on a port conflict.
    listeners = []
    try:
        host = None if runtime.settings.host == '*' else runtime.settings.host
        addresses = socket.getaddrinfo(host, runtime.settings.port, socket.AF_UNSPEC,
                                       socket.SOCK_STREAM, socket.IPPROTO_TCP, socket.AI_PASSIVE)
        seen = set()
        for family, kind, protocol, _, address in addresses:
            if (family, address) in seen:
                continue
            seen.add((family, address))
            listener = socket.socket(family, kind, protocol)
            listeners.append(listener)
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            if family == socket.AF_INET6:
                listener.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            listener.bind(address)
        return ServerLifecycle(create_server(app, sockets=listeners, **options))
    except BaseException:
        for listener in listeners:
            listener.close()
        raise


def close_server(server):
    server.close()
