"""Administrator management of module ceilings; action roles stay independent."""

from hashlib import sha256
import json
import re

from scriptneko.domain.module_access import LEGACY_FLAGS, MODULES
from .accounts import AccountsService, AccountError
from .edits import EditError


class ModuleAccess:
    def __init__(self, work, changed=lambda *_: None):
        self.work, self.changed = work, changed

    @staticmethod
    def authorize(work, actor, kind, subject):
        try:
            AccountsService.admin(work.accounts, actor)
        except AccountError as error:
            raise EditError('forbidden', str(error)) from None
        if kind == 'account':
            if type(subject) is not int or not 0 < subject < 1 << 63:
                raise EditError('invalid', 'Valid account identity required')
            if not work.accounts.get(subject):
                raise EditError('not_found', 'Account not found')
            return None
        if kind != 'project' or type(subject) is not str or not re.fullmatch('[a-f0-9]{32}', subject):
            raise EditError('invalid', 'Valid project identity required')
        project = work.projects.get(subject)
        if not project:
            raise EditError('not_found', 'Project not found')
        return project.metadata

    def read(self, actor, kind, subject):
        with self.work() as work:
            metadata = self.authorize(work, actor, kind, subject)
            return work.module_access.snapshot(kind, subject, metadata=metadata)

    def update(self, actor, kind, subject, body):
        with self.work(write=True) as work:
            metadata = self.authorize(work, actor, kind, subject)
            if (type(body) is not dict or set(body) != {'operation_id', 'revision', 'modules'}
                    or type(body['operation_id']) is not str
                    or not re.fullmatch('[a-f0-9]{32}', body['operation_id'])
                    or type(body['revision']) is not int or not 0 <= body['revision'] < 1 << 52
                    or type(body['modules']) is not dict or set(body['modules']) != set(MODULES)
                    or any(type(value) is not bool for value in body['modules'].values())):
                raise EditError('invalid', 'Operation, revision and complete boolean module map required')
            fingerprint = sha256(json.dumps([kind, subject, body], sort_keys=True,
                                           separators=(',', ':')).encode()).hexdigest()
            receipt = work.module_access.receipt(actor, body['operation_id'])
            if receipt:
                if receipt['fingerprint'] != fingerprint:
                    raise EditError('operation_conflict', 'Module operation was already used for another change')
                return receipt['result']
            before = work.module_access.snapshot(kind, subject, metadata=metadata)
            if body['revision'] != before['revision']:
                raise EditError('conflict', 'Module settings changed; reload before saving', before)
            if body['modules'] == before['modules']:
                result = before
            else:
                work.module_access.update(kind, subject, body['modules'])
                if kind == 'project':
                    metadata = work.projects.patch(subject, {
                        flag: body['modules'][name] for name, (flag, _) in LEGACY_FLAGS.items()
                    }).metadata
                result = work.module_access.snapshot(kind, subject, metadata=metadata)
            work.module_access.record(actor, body['operation_id'], fingerprint, result)
            work.commit()
        try:
            self.changed(kind, subject)
        except Exception:
            pass  # A committed setting is never reported as a failed command.
        return result

