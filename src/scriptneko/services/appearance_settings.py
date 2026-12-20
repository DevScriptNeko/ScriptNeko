"""Conditional theme selection, independent of HTTP and package discovery."""
import re
from typing import Protocol

from .accounts import AccountError
from .projects import ProjectError
from .appearance_customization import validate_customization


class AppearanceSettingsPort(Protocol):
    def read(self) -> dict: ...
    def execute(self, actor_id: int, command: dict) -> dict: ...


def validate(command):
    if not isinstance(command, dict) or set(command) != {'revision', 'operation_id', 'values'}:
        raise ProjectError('invalid', 'Expected revision, operation_id and values')
    for key, pattern in [('revision', '[0-9a-f]{64}'), ('operation_id', '[A-Za-z0-9_-]{16,128}')]:
        if not isinstance(command[key], str) or not re.fullmatch(pattern, command[key]):
            raise ProjectError('invalid', 'Invalid ' + key)
    values = command['values']
    if (not isinstance(values, dict) or not {'template'}.issubset(values)
            or set(values) - {'template', 'customization'}
            or not isinstance(values['template'], str)
            or not re.fullmatch('[a-z][a-z0-9_-]{0,63}', values['template'])):
        raise ProjectError('invalid', 'Expected a template ID')
    if 'customization' in values:
        validate_customization(values['customization'])


class AppearanceSettings:
    def __init__(self, store: AppearanceSettingsPort, identity):
        self.store, self.identity = store, identity

    def _authorize(self, work, identity):
        user = self.identity.authorize_credentials(work.credentials, *identity)
        if user['role'] != 'admin':
            raise AccountError('forbidden', 'Administrator required')

    def read(self, *identity):
        with self.identity.work() as work:
            self._authorize(work, identity)
            return self.store.read()

    def update(self, identity, command):
        with self.identity.work() as work:
            self._authorize(work, identity)
        validate(command)
        # Authority DB -> configuration. The store uses the already-discovered
        # package catalogue; no filesystem discovery or theme code under DB lock.
        with self.identity.work(write=True) as work:
            self._authorize(work, identity)
            return self.store.execute(identity[0], command)

    def authorize_images(self, identity):
        """Resolve authority before decoding an upload, outside a DB transaction."""
        with self.identity.work() as work:
            self._authorize(work, identity)
