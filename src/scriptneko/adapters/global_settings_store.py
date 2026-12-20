"""One atomic configuration publication, including revision and last receipt."""
import hashlib
import secrets
import re

from scriptneko.services.global_settings import FIELDS, encoded, validate
from scriptneko.services.projects import ProjectError

STATE = 'GLOBAL_SETTINGS_STATE'


class GlobalSettingsStore:
    def __init__(self, config):
        self.config = config

    def _snapshot(self):
        data = self.config.get_all()
        values = {key: data[key] for key in FIELDS}
        state = data.get(STATE)
        if STATE in data and (
            not isinstance(state, dict) or set(state) != {'nonce', 'receipt'}
            or not isinstance(state['nonce'], str) or not re.fullmatch('[0-9a-f]{64}', state['nonce'])
            or not isinstance(state['receipt'], dict)
            or set(state['receipt']) != {'actor', 'operation_id', 'fingerprint', 'revision'}
            or type(state['receipt']['actor']) is not int
            or any(not isinstance(state['receipt'][key], str) for key in ('operation_id', 'fingerprint', 'revision'))
            or not re.fullmatch('[A-Za-z0-9_-]{16,128}', state['receipt']['operation_id'])
            or any(not re.fullmatch('[0-9a-f]{64}', state['receipt'][key]) for key in ('fingerprint', 'revision'))
        ):
            raise ProjectError('unavailable', 'Settings receipt is unreadable; repair configuration')
        revision = hashlib.sha256(encoded([values, state['nonce'] if state else None])).hexdigest()
        return values, state, revision

    def read(self):
        with self.config.lock:
            values, _, revision = self._snapshot()
            return dict(values=values, revision=revision)

    def execute(self, actor_id, command):
        with self.config.lock:
            values, state, revision = self._snapshot()
            fingerprint = hashlib.sha256(encoded([actor_id, command])).hexdigest()
            receipt = state['receipt'] if state else None
            if receipt and receipt['operation_id'] == command['operation_id']:
                if receipt['fingerprint'] != fingerprint or receipt['actor'] != actor_id:
                    raise ProjectError('conflict', 'Operation identity was already used')
                if receipt['revision'] != revision:
                    raise ProjectError('conflict', 'Settings changed after the operation')
                return dict(success=True, values=values, revision=revision, replayed=True, operation_id=command['operation_id'])
            if revision != command['revision']:
                raise ProjectError('conflict', 'Settings changed; reload before saving')
            updated = {**values, **command['values']}
            # Validate the aggregate as well as the patch. Never silently truncate
            # historical presets or discard unknown configuration fields.
            validate(updated)
            nonce = secrets.token_hex(32)
            revision = hashlib.sha256(encoded([updated, nonce])).hexdigest()
            receipt = dict(actor=actor_id, operation_id=command['operation_id'],
                           fingerprint=fingerprint, revision=revision)
            publication = {**updated, STATE: dict(nonce=nonce, receipt=receipt)}
            if updated['MCP'] != values['MCP']:
                # Changing issuer, consent policy or enablement invalidates all
                # outstanding grants, including when an old URL is restored.
                publication['MCP_EPOCH'] = secrets.token_hex(32)
            if not self.config.update(publication):
                raise ProjectError('unavailable', 'Settings save unavailable; retry the same command')
            return dict(success=True, values=updated, revision=revision, replayed=False, operation_id=command['operation_id'])
