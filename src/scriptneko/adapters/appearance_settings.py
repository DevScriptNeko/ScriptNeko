"""Theme catalogue and selection with one atomic, bounded command receipt."""
import copy
import hashlib
import json
import re
import secrets

from scriptneko.services.projects import ProjectError
from scriptneko.services.appearance_presets import available_presets
from scriptneko.services.appearance_customization import default_customization, validate_customization

STATE = 'APPEARANCE_SETTINGS_STATE'
CUSTOMIZATION = 'APPEARANCE_CUSTOMIZATION'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


class AppearanceSettingsStore:
    def __init__(self, registry, config, images=None):
        self.registry, self.config, self.images = registry, config, images

    def _snapshot(self):
        data = self.config.get_all()
        configured = data.get('UI_TEMPLATE', 'neko')
        if not isinstance(configured, str):
            raise ProjectError('unavailable', 'Template configuration is unreadable')
        state = data.get(STATE)
        if STATE in data and (
            not isinstance(state, dict) or set(state) != {'nonce', 'receipt'}
            or not isinstance(state['nonce'], str) or not re.fullmatch('[0-9a-f]{64}', state['nonce'])
            or not isinstance(state['receipt'], dict)
            or set(state['receipt']) != {'actor', 'operation_id', 'fingerprint', 'revision'}
            or type(state['receipt']['actor']) is not int
            or not isinstance(state['receipt']['operation_id'], str)
            or not re.fullmatch('[A-Za-z0-9_-]{16,128}', state['receipt']['operation_id'])
            or any(not isinstance(state['receipt'][key], str) or not re.fullmatch('[0-9a-f]{64}', state['receipt'][key])
                   for key in ('fingerprint', 'revision'))
        ):
            raise ProjectError('unavailable', 'Appearance receipt is unreadable; repair configuration')
        # Registry discovery happens at startup. Manifest changes invalidate
        # commands after restart; unrelated plugin/global settings do not.
        templates = copy.deepcopy(self.registry.templates)
        customization = copy.deepcopy(data.get(CUSTOMIZATION, default_customization()))
        try:
            validate_customization(customization)
        except ProjectError as error:
            raise ProjectError('unavailable', 'Appearance customization is unreadable') from error
        revision = digest([configured, templates, customization, state['nonce'] if state else None])
        return configured, templates, customization, state, revision

    def read(self):
        with self.config.lock:
            configured, templates, customization, _, revision = self._snapshot()
            return dict(success=True, revision=revision, configured=configured,
                        selected=configured if configured in templates else 'neko',
                        templates=list(templates.values()), errors=copy.deepcopy(self.registry.errors),
                        customization=customization, presets=available_presets())

    def execute(self, actor_id, command):
        with self.config.lock:
            configured, templates, customization, state, revision = self._snapshot()
            fingerprint = digest([actor_id, command])
            receipt = state['receipt'] if state else None
            replayed = bool(receipt and receipt['operation_id'] == command['operation_id'])
            if replayed:
                if receipt['actor'] != actor_id or receipt['fingerprint'] != fingerprint:
                    raise ProjectError('conflict', 'Operation identity was already used')
                if receipt['revision'] != revision:
                    raise ProjectError('conflict', 'Appearance changed after the operation')
            else:
                if command['revision'] != revision:
                    raise ProjectError('conflict', 'Appearance changed; reload before saving')
                configured = command['values']['template']
                if configured not in templates:
                    raise ProjectError('invalid', 'Choose an available template')
                customization = copy.deepcopy(command['values'].get('customization', customization))
                if any(identity is not None and (self.images is None or not self.images.available(identity))
                       for identity in customization['images'].values()):
                    raise ProjectError('invalid', 'Upload the appearance image before saving')
                nonce = secrets.token_hex(32)
                revision = digest([configured, templates, customization, nonce])
                receipt = dict(actor=actor_id, operation_id=command['operation_id'],
                               fingerprint=fingerprint, revision=revision)
                if not self.config.update({'UI_TEMPLATE': configured, CUSTOMIZATION: customization,
                                           STATE: dict(nonce=nonce, receipt=receipt)}):
                    raise ProjectError('unavailable', 'Template save unavailable; retry the same command')
            return dict(success=True, selected=configured, revision=revision,
                        operation_id=command['operation_id'], replayed=replayed,
                        customization=customization)
