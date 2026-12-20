"""Portable appearance drafts; archive decoding does not mutate configuration."""
from typing import Protocol

from .accounts import AccountError


class AppearanceTransferPort(Protocol):
    def export(self, values: dict) -> tuple[bytes, str]: ...
    def prepare(self, stream): ...
    def publish(self, prepared) -> dict: ...


class AppearanceTransfer:
    def __init__(self, store: AppearanceTransferPort, identity):
        self.store, self.identity = store, identity

    def _authorize(self, work, identity):
        user = self.identity.authorize_credentials(work.credentials, *identity)
        if user['role'] != 'admin':
            raise AccountError('forbidden', 'Administrator required')

    def export(self, identity, values):
        with self.identity.work() as work:
            self._authorize(work, identity)
        result = self.store.export(values)
        with self.identity.work() as work:
            self._authorize(work, identity)
        return result

    def import_archive(self, identity, stream):
        with self.identity.work() as work:
            self._authorize(work, identity)
        # ZIP parsing and raster decoding happen outside the authority DB lock.
        prepared = self.store.prepare(stream)
        with self.identity.work(write=True) as work:
            self._authorize(work, identity)
            return self.store.publish(prepared)
