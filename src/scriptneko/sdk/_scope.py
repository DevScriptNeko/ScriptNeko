"""Host-only binding; extensions receive a read-only Invocation through services."""
from contextlib import contextmanager
from contextvars import ContextVar

current = ContextVar("scriptneko_plugin_invocation", default=None)


@contextmanager
def invocation_scope(invocation):
    token = current.set(invocation)
    try:
        yield
    finally:
        current.reset(token)
