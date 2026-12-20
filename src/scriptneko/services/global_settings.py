"""Installation settings: explicit public fields and conditional commands."""
import json
import re
from typing import Protocol

from .accounts import AccountError
from .projects import ProjectError

LIMITS = {
    'BATCH_SIZE': (1, 1000), 'BATCH_DELAY': (0, 3600),
    'MAX_RETRIES': (0, 20), 'TIMEOUT_SECONDS': (1, 3600),
    'max_parallel': (1, 32), 'SERVER_PORT': (1, 65535),
}
FIELDS = frozenset(LIMITS) | {'technical_prompt', 'default_project_prompt', 'PROMPT_PRESETS', 'MCP', 'AI_CHAT_ENABLED', 'AI_CHAT_LIMITS', 'AI_CHAT_DEFAULTS'}
MAX_BYTES = 1024 * 1024


class SettingsStore(Protocol):
    def read(self) -> dict: ...
    def execute(self, actor_id: int, command: dict) -> dict: ...


def encoded(value):
    try:
        result = json.dumps(value, sort_keys=True, separators=(',', ':'),
                            ensure_ascii=False, allow_nan=False).encode('utf-8')
    except (ValueError, TypeError, UnicodeError) as error:
        raise ProjectError('invalid', 'Expected valid JSON and Unicode') from error
    return result


def validate(values):
    if not isinstance(values, dict) or not values or set(values) - FIELDS:
        raise ProjectError('invalid', 'Expected supported global settings')
    if len(encoded(values)) > MAX_BYTES:
        raise ProjectError('too_large', 'Settings exceed 1 MiB')
    for name, value in values.items():
        if name in LIMITS:
            low, high = LIMITS[name]
            if (type(value) not in (int, float) or not low <= value <= high
                    or (name != 'BATCH_DELAY' and type(value) is not int)):
                raise ProjectError('invalid', 'Invalid ' + name)
        elif name == 'AI_CHAT_ENABLED':
            if type(value) is not bool:
                raise ProjectError('invalid', 'AI chat enabled must be a boolean')
        elif name == 'AI_CHAT_DEFAULTS':
            from scriptneko.domain.ai_assistant import chat_defaults
            from scriptneko.services.edits import EditError
            try:
                chat_defaults(value)
            except EditError:
                raise ProjectError('invalid', 'Invalid AI chat provider or model') from None
        elif name == 'AI_CHAT_LIMITS':
            from scriptneko.domain.ai_assistant_limits import validate_installation
            from scriptneko.services.edits import EditError
            try:
                validate_installation(value)
            except EditError:
                raise ProjectError('invalid', 'Complete positive AI chat limits are required') from None
        elif name == 'MCP':
            from .mcp_configuration import validate_mcp
            validate_mcp(value)
        elif name in {'technical_prompt', 'default_project_prompt'}:
            if not isinstance(value, str) or len(value) > 100000:
                raise ProjectError('invalid', 'Prompt must contain at most 100000 characters')
        else:
            if not isinstance(value, list) or len(value) > 100:
                raise ProjectError('invalid', 'Expected at most 100 presets')
            ids = set()
            for preset in value:
                if not isinstance(preset, dict) or set(preset) != {'id', 'name', 'prompt'}:
                    raise ProjectError('invalid', 'Preset requires id, name and prompt')
                for field, limit in [('id', 128), ('name', 200), ('prompt', 100000)]:
                    text = preset[field]
                    if (not isinstance(text, str) or len(text) > limit
                            or (field != 'prompt' and not text.strip())):
                        raise ProjectError('invalid', 'Invalid preset ' + field)
                if preset['id'] in ids:
                    raise ProjectError('invalid', 'Preset ids must be unique')
                ids.add(preset['id'])


class GlobalSettings:
    def __init__(self, store: SettingsStore, identity, active_port: int, *, mcp_available=False):
        self.store, self.identity, self.active_port = store, identity, active_port
        self.mcp_available = mcp_available

    def _authorize(self, work, user_id, stamp, session_id):
        user = self.identity.authorize_credentials(work.credentials, user_id, stamp, session_id)
        if user['role'] != 'admin':
            raise AccountError('forbidden', 'Administrator required')

    def describe(self, result):
        values = result['values']
        return {**result, 'runtime': {
            'server_port': self.active_port,
            'restart_required': values['SERVER_PORT'] != self.active_port,
            'max_parallel': min(16, values['max_parallel']),
            'max_retries': min(5, values['MAX_RETRIES']),
            'batch_delay': min(300, values['BATCH_DELAY']),
            'batch_timeout': min(300, values['TIMEOUT_SECONDS']),
            'dialogue_timeout': min(120, values['TIMEOUT_SECONDS']),
            'mcp_available': self.mcp_available,
            'mcp_endpoint': values['MCP']['public_url'] + '/mcp' if values['MCP']['enabled'] else '',
        }}

    def read(self, user_id, stamp, session_id):
        with self.identity.work() as work:
            self._authorize(work, user_id, stamp, session_id)
            return self.describe(self.store.read())

    def update(self, user_id, stamp, session_id, command):
        # Lock order: authority database, then configuration. No database mutation
        # occurs: its writer reservation serializes revocation against publication.
        with self.identity.work(write=True) as work:
            self._authorize(work, user_id, stamp, session_id)
            if not isinstance(command, dict) or set(command) != {'revision', 'operation_id', 'values'}:
                raise ProjectError('invalid', 'Expected revision, operation_id and values')
            if not isinstance(command['revision'], str) or not re.fullmatch('[0-9a-f]{64}', command['revision']):
                raise ProjectError('invalid', 'Invalid revision')
            if not isinstance(command['operation_id'], str) or not re.fullmatch('[A-Za-z0-9_-]{16,128}', command['operation_id']):
                raise ProjectError('invalid', 'Invalid operation_id')
            validate(command['values'])
            if command['values'].get('MCP', {}).get('enabled') and not self.mcp_available:
                raise ProjectError('unavailable', 'Install the MCP extra before enabling MCP')
            return self.describe(self.store.execute(user_id, command))
