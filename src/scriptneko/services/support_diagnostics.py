"""Explicit, bounded support reports. No automatic uploads or paid retries."""
from copy import deepcopy
from hashlib import sha256
import json
from threading import BoundedSemaphore, RLock
import time
from uuid import uuid4
import re

from .accounts import AccountError
from .projects import ProjectError

REPORT_TTL = 3600
MAX_REPORTS = 20
MAX_RECENT_REPORTS = 200


def command(value):
    if type(value) is not dict or set(value) != {'operation_id', 'checks', 'provider', 'confirm_cost'}:
        raise ProjectError('invalid', 'Expected an explicit diagnostic command')
    if not isinstance(value['operation_id'], str) or not re.fullmatch('[A-Za-z0-9_-]{16,128}', value['operation_id']):
        raise ProjectError('invalid', 'Invalid operation identity')
    checks = value['checks']
    if type(checks) is not dict or set(checks) != {'local_port', 'translation'} or any(type(v) is not bool for v in checks.values()):
        raise ProjectError('invalid', 'Choose supported diagnostic checks')
    if type(value['provider']) is not str or len(value['provider']) > 100 or type(value['confirm_cost']) is not bool:
        raise ProjectError('invalid', 'Invalid diagnostic provider or confirmation')
    if checks['translation'] and (not value['confirm_cost'] or not value['provider']):
        raise ProjectError('confirmation', 'Confirm the optional paid translation test')
    if not checks['translation'] and (value['confirm_cost'] or value['provider']):
        raise ProjectError('invalid', 'A provider is used only for the explicit translation test')
    return deepcopy(value)


class SupportDiagnostics:
    """One admitted worker and private, actor-owned database receipts.

    Expired paid receipts retain only the fingerprint and operation metadata.
    Restart recovery marks an interrupted exchange without resubmitting it.
    Reports never persist game content, keys or provider exchanges.
    """
    def __init__(self, work, identity, checks, executor, *, clock=time.time, stopping=lambda: False):
        self.work, self.identity, self.checks, self.executor = work, identity, checks, executor
        self.clock, self.stopping = clock, stopping
        self.lock = RLock()
        self.admission = BoundedSemaphore(1)

    def _authorize(self, work, uid, stamp, token):
        user = self.identity.authorize_credentials(work.credentials, uid, stamp, token)
        if user['role'] != 'admin':
            raise AccountError('forbidden', 'Administrator required')
        return user['id']

    def authorize(self, uid, stamp, token):
        with self.work() as work:
            return self._authorize(work, uid, stamp, token)

    def recover(self):
        with self.work(write=True) as work:
            work.diagnostics.recover(self.clock())
            work.diagnostics.purge(self.clock())
            work.commit()

    def options(self, uid, stamp, token):
        self.authorize(uid, stamp, token)
        return {'success': True, 'providers': self.checks.providers(), 'report_ttl_seconds': REPORT_TTL,
                'max_parallel': 1, 'automatic_upload': False, 'translation_default': False}

    def create(self, uid, stamp, token, body):
        self.authorize(uid, stamp, token)
        value = command(body)
        fingerprint = sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
        with self.lock:
            with self.work(write=True) as work:
                actor = self._authorize(work, uid, stamp, token)
                work.diagnostics.purge(self.clock())
                receipt = work.diagnostics.by_operation(actor, value['operation_id'])
                if receipt:
                    if receipt['fingerprint'] != fingerprint:
                        raise ProjectError('operation_conflict', 'Retry the identical diagnostic command')
                    if receipt['report'] is None and receipt['state'] != 'running':
                        raise ProjectError('expired', 'The report expired; a new explicit command is required')
                    work.commit()
                    return self._public(receipt)
                if self.stopping():
                    raise ProjectError('unavailable', 'The application is stopping')
                if (work.diagnostics.live_count(self.clock()) >= MAX_REPORTS
                        or work.diagnostics.recent_count(self.clock()) >= MAX_RECENT_REPORTS
                        or not self.admission.acquire(blocking=False)):
                    raise ProjectError('busy', 'A diagnostic check is running or the report limit was reached')
                try:
                    if value['checks']['translation']:
                        self.checks.check_provider(value['provider'])
                    record = dict(id=uuid4().hex, actor_id=actor, operation_id=value['operation_id'],
                        fingerprint=fingerprint, costly=int(value['checks']['translation']), state='running',
                        created_at=self.clock(), expires_at=self.clock() + REPORT_TTL, report=None)
                    work.diagnostics.reserve(record)
                    work.commit()
                except BaseException:
                    self.admission.release()
                    raise
            try:
                future = self.executor.submit(self._run, record['id'], (uid, stamp, token), value)
                future.add_done_callback(lambda _: self.admission.release())
            except Exception:
                self.admission.release()
                with self.work(write=True) as work:
                    work.diagnostics.finish(record['id'], 'interrupted', {'report_version': 1,
                        'checks': {'collection': {'status': 'failed', 'code': 'worker_not_admitted'}}}, self.clock() + REPORT_TTL)
                    work.commit()
                raise ProjectError('unavailable', 'Diagnostic worker unavailable; inspect the same operation') from None
            return self._public(record)

    def _run(self, report_id, identity, value):
        try:
            actor = self.authorize(*identity)
            report = self.checks.collect(value, actor, authorize=lambda: self.authorize(*identity))
            state = 'completed'
        except Exception:
            report = {'report_version': 1, 'checks': {'collection': {'status': 'failed', 'code': 'collection_unavailable'}}}
            state = 'failed'
        with self.work(write=True) as work:
            work.diagnostics.finish(report_id, state, report, self.clock() + REPORT_TTL)
            work.commit()

    @staticmethod
    def _public(record):
        return {'success': True, **deepcopy({key: record[key] for key in
                ('id', 'operation_id', 'state', 'created_at', 'expires_at', 'report')})}

    def read(self, uid, stamp, token, report_id):
        self.authorize(uid, stamp, token)
        if not isinstance(report_id, str) or not re.fullmatch('[0-9a-f]{32}', report_id):
            raise ProjectError('not_found', 'Report not found')
        with self.work(write=True) as work:
            actor = self._authorize(work, uid, stamp, token)
            work.diagnostics.purge(self.clock())
            record = work.diagnostics.by_id(actor, report_id)
            work.commit()
            if not record or (record['report'] is None and record['state'] != 'running'):
                raise ProjectError('not_found', 'Report not found or expired')
            return self._public(record)

    def bundle(self, uid, stamp, token, report_id):
        result = self.read(uid, stamp, token, report_id)
        if result['state'] == 'running':
            raise ProjectError('state', 'The report is still being collected')
        return self.checks.bundle(result['report'])

    def close(self):
        """Runtime calls this after its owned provider workers have drained."""
        self.checks.close()
