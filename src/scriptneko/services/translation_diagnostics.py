"""Administrator attempt history and explicit diagnostic-file maintenance."""
import re
from typing import Protocol
from .accounts import AccountError
from .projects import ProjectError


class DiagnosticFiles(Protocol):
    def read(self) -> dict: ...
    def clear(self, revision: str, operation_id: str, actor_id: int) -> dict: ...


def history_query(query):
    if set(query) - {'file_key', 'page', 'per_page', 'filter'}:
        raise ProjectError('invalid', 'Unsupported query')
    key = query.get('file_key')
    if 'file_key' in query and (not isinstance(key, str) or not 1 <= len(key) <= 1024
            or any(c in key for c in ('\\', ':', '\0'))
            or any(p in {'', '.', '..'} for p in key.split('/'))):
        raise ProjectError('invalid', 'Relative file_key required')
    values = []
    for name, default, maximum in [('page', '1', 100000), ('per_page', '20', 100)]:
        value = query.get(name, default)
        if not isinstance(value, str) or not re.fullmatch('[0-9]{1,6}', value) or not 1 <= int(value) <= maximum:
            raise ProjectError('invalid', 'Invalid pagination')
        values.append(int(value))
    status = query.get('filter', 'all')
    if status not in {'all', 'error', 'success'}:
        raise ProjectError('invalid', 'Invalid translation history filter')
    return key, *values, status


class TranslationDiagnostics:
    def __init__(self, work, identity, files: DiagnosticFiles):
        self.work, self.identity, self.files = work, identity, files

    def authorize(self, work, uid, stamp, token):
        user = self.identity.authorize_credentials(work.credentials, uid, stamp, token)
        if user['role'] != 'admin':
            raise AccountError('forbidden', 'Administrator required')

    def attempts(self, uid, stamp, token, project_id, query):
        with self.work() as work:
            self.authorize(work, uid, stamp, token)
            key, page, per_page, status = history_query(query)
            if not work.attempts.project_exists(project_id):
                raise ProjectError('not_found', 'Project not found')
            return work.attempts.page(project_id, key, page, per_page, status)

    def batches(self, uid, stamp, token, project_id, query):
        with self.work() as work:
            self.authorize(work, uid, stamp, token)
            key, page, per_page, status = history_query(query)
            if not work.batches.project_exists(project_id):
                raise ProjectError('not_found', 'Project not found')
            return work.batches.batch_page(project_id, key, page, per_page, status)

    def read(self, uid, stamp, token):
        with self.work() as work:
            self.authorize(work, uid, stamp, token)
            return self.files.read()

    def clear(self, uid, stamp, token, command):
        # Serialize revocation against the bounded filesystem side effect.
        with self.work(write=True) as work:
            self.authorize(work, uid, stamp, token)
            if not isinstance(command, dict) or set(command) != {'revision', 'operation_id'}:
                raise ProjectError('invalid', 'Expected revision and operation_id')
            if not isinstance(command['revision'], str) or not re.fullmatch('[0-9a-f]{32}', command['revision']):
                raise ProjectError('invalid', 'Invalid revision')
            if not isinstance(command['operation_id'], str) or not re.fullmatch('[A-Za-z0-9_-]{16,128}', command['operation_id']):
                raise ProjectError('invalid', 'Invalid operation_id')
            return self.files.clear(command['revision'], command['operation_id'], uid)
