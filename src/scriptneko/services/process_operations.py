"""Administrator process operations; no OS or HTTP dependencies."""
import re
from typing import Protocol

from .accounts import AccountError
from .projects import ProjectError


class ProcessControl(Protocol):
    def read(self) -> dict: ...
    def restart(self, instance_id: str, operation_id: str, actor_id: int) -> dict: ...


class ProcessOperations:
    def __init__(self, control: ProcessControl, identity):
        self.control, self.identity = control, identity

    def _authorize(self, work, uid, stamp, token):
        user = self.identity.authorize_credentials(work.credentials, uid, stamp, token)
        if user['role'] != 'admin':
            raise AccountError('forbidden', 'Administrator required')

    def read(self, uid, stamp, token):
        with self.identity.work() as work:
            self._authorize(work, uid, stamp, token)
            return self.control.read()

    def restart(self, uid, stamp, token, command):
        # Order revocation and scheduling, without changing any database rows.
        with self.identity.work(write=True) as work:
            self._authorize(work, uid, stamp, token)
            if not isinstance(command, dict) or set(command) != {'instance_id', 'operation_id'}:
                raise ProjectError('invalid', 'Expected instance_id and operation_id')
            if not isinstance(command['instance_id'], str) or not re.fullmatch('[0-9a-f]{32}', command['instance_id']):
                raise ProjectError('invalid', 'Invalid instance_id')
            if not isinstance(command['operation_id'], str) or not re.fullmatch('[A-Za-z0-9_-]{16,128}', command['operation_id']):
                raise ProjectError('invalid', 'Invalid operation_id')
            return self.control.restart(command['instance_id'], command['operation_id'], uid)
