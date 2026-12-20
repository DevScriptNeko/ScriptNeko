"""Atomically publish account preferences and one idempotent save receipt."""
import hashlib
import re
import secrets

from scriptneko.services.global_settings import encoded
from scriptneko.services.projects import ProjectError
from scriptneko.services.spelling_settings import validate

STATE = 'SPELLING_SETTINGS'
DEFAULTS = dict(enabled=False, language='')


class SpellingSettingsStore:
    def __init__(self, config):
        self.config = config

    def _snapshot(self, actor_id):
        records = self.config.get(STATE, {})
        if not isinstance(records, dict):
            raise ProjectError('unavailable', 'Spelling preferences are unreadable')
        state = records.get(str(actor_id))
        values = dict(DEFAULTS)
        if str(actor_id) in records:
            try:
                if (not isinstance(state, dict) or set(state) != {'values', 'nonce', 'receipt'}
                        or not isinstance(state['nonce'], str) or not re.fullmatch('[0-9a-f]{64}', state['nonce'])
                        or not isinstance(state['receipt'], dict)
                        or set(state['receipt']) != {'operation_id', 'fingerprint', 'revision'}
                        or not isinstance(state['receipt']['operation_id'], str)
                        or not re.fullmatch('[A-Za-z0-9_-]{16,128}', state['receipt']['operation_id'])
                        or any(not isinstance(state['receipt'][key], str)
                               or not re.fullmatch('[0-9a-f]{64}', state['receipt'][key])
                               for key in ('fingerprint', 'revision'))
                        or not isinstance(state['values'], dict) or set(state['values']) != set(DEFAULTS)):
                    raise ValueError('Invalid state')
                validate(state['values'])
            except (ValueError, ProjectError) as error:
                raise ProjectError('unavailable', 'Spelling preferences are unreadable') from error
            values.update(state['values'])
        revision = hashlib.sha256(encoded([actor_id, values, state['nonce'] if state else None])).hexdigest()
        return records, state, values, revision

    def read(self, actor_id):
        with self.config.lock:
            _, _, values, revision = self._snapshot(actor_id)
            return dict(values=values, revision=revision)

    def execute(self, actor_id, command):
        with self.config.lock:
            records, state, values, revision = self._snapshot(actor_id)
            fingerprint = hashlib.sha256(encoded([actor_id, command])).hexdigest()
            receipt = state['receipt'] if state else None
            if receipt and receipt['operation_id'] == command['operation_id']:
                if receipt['fingerprint'] != fingerprint or receipt['revision'] != revision:
                    raise ProjectError('conflict', 'Operation identity was already used or superseded')
                return dict(success=True, values=values, revision=revision, replayed=True,
                            operation_id=command['operation_id'])
            if command['revision'] != revision:
                raise ProjectError('conflict', 'Spelling settings changed; reload before saving')
            values = {**values, **command['values']}
            validate(values)
            nonce = secrets.token_hex(32)
            revision = hashlib.sha256(encoded([actor_id, values, nonce])).hexdigest()
            receipt = dict(operation_id=command['operation_id'], fingerprint=fingerprint, revision=revision)
            if not self.config.update({STATE: {**records, str(actor_id): dict(values=values, nonce=nonce, receipt=receipt)}}):
                raise ProjectError('unavailable', 'Spelling preferences save unavailable; retry the same command')
            return dict(success=True, values=values, revision=revision, replayed=False,
                        operation_id=command['operation_id'])
