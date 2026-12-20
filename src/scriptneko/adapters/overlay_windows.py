"""Bounded application-owned leases; never discover a replacement for a lost HWND."""
from dataclasses import dataclass
import re
import secrets
import threading
import time
from scriptneko.services.edits import EditError


@dataclass
class WindowLease:
    owner: tuple
    title: str
    created: float
    binding: object = None


class LocalOverlayWindows:
    def __init__(self, native, report, clock=time.monotonic):
        self.native, self.report, self.clock = native, report, clock
        self.leases = {}
        self.lock = threading.RLock()

    def register(self, owner):
        with self.lock:
            if self.native is None:
                raise EditError('invalid', 'Window control requires Windows')
            try:
                for key, lease in list(self.leases.items()):
                    if ((lease.binding is None and self.clock() - lease.created > 300)
                            or (lease.binding is not None and not self.native.alive(lease.binding))):
                        del self.leases[key]
            except OSError as error:
                self.report('overlay_window_os_failure')
                raise EditError('unavailable', 'System window operation failed') from error
            if len(self.leases) >= 128 or sum(v.owner == owner for v in self.leases.values()) >= 16:
                raise EditError('unavailable', 'Too many local overlay windows')
            key = secrets.token_hex(16)
            title = f'ScriptNeko Overlay [{key}]'
            self.leases[key] = WindowLease(owner, title, self.clock())
            return dict(window_id=key, title=title)

    def command(self, owner, key, body):
        if not isinstance(key, str) or not re.fullmatch('[a-f0-9]{32}', key):
            raise EditError('invalid', 'Invalid window ID')
        with self.lock:
            lease = self.leases.get(key)
            if lease is None:
                if body['action'] in ('close', 'release'):
                    return  # Idempotent disposal; never searches a new window.
                raise EditError('not_found', 'Window registration not found')
            if lease.owner != owner:
                raise EditError('not_found', 'Window registration not found')
            try:
                if body['action'] == 'release':
                    if lease.binding is not None:
                        self.native.restore(lease.binding)
                    del self.leases[key]
                    return
                if lease.binding is None:
                    if self.clock() - lease.created > 300:
                        del self.leases[key]
                        raise EditError('not_found', 'Window registration expired')
                    lease.binding = self.native.bind(lease.title, key)
                    if lease.binding is None:
                        if body['action'] == 'close':
                            del self.leases[key]
                            return
                        raise EditError('window_pending', 'Overlay window not found yet')
                if not self.native.alive(lease.binding):
                    del self.leases[key]
                    if body['action'] == 'close':
                        return
                    raise EditError('not_found', 'Overlay window was closed or replaced')
                self.native.apply(lease.binding, body)
                if body['action'] == 'close':
                    del self.leases[key]
            except OSError as error:
                self.report('overlay_window_os_failure')
                raise EditError('unavailable', 'System window operation failed') from error

    def close(self):
        with self.lock:
            for lease in self.leases.values():
                if lease.binding is not None:
                    try:
                        self.native.restore(lease.binding)
                    except OSError:
                        self.report('overlay_window_restore_failed')
            self.leases.clear()
