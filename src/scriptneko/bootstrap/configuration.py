"""Versioned installation configuration; historical mappings exist only here.

Pure conversion. Config publishes the complete result atomically, while the
application or offline tool owns the installation lease. No plugin code runs.
"""
from copy import deepcopy

VERSION = 3
VERSION_KEY = 'CONFIG_SCHEMA_VERSION'
LEGACY_PLUGIN_FIELDS = (
    ('DEEPSEEK_API_KEY', 'deepseek', 'api_key', 'secret_list'),
    ('ENABLE_KEY_ROTATION', 'deepseek', 'rotate_keys', 'boolean'),
    ('GEMINI_API_KEY', 'gemini', 'api_key', 'string'),
    ('OPENAI_API_KEY', 'openai', 'api_key', 'string'),
    ('DISCORD_WEBHOOK_URL', 'discord', 'webhook_url', 'string'),
    ('CLOUDFLARE_SITE_KEY', 'cloudflare_turnstile', 'site_key', 'string'),
    ('CLOUDFLARE_SECRET_KEY', 'cloudflare_turnstile', 'secret_key', 'string'),
)
RETIRED_FIELDS = {row[0] for row in LEGACY_PLUGIN_FIELDS} | {'ADMIN_USERNAME', 'ADMIN_PASSWORD', 'system_message'}


def validate_current(data):
    if 'AI_CHAT_ENABLED' in data and type(data['AI_CHAT_ENABLED']) is not bool:
        raise ValueError('AI_CHAT_ENABLED must be a boolean')
    if 'AI_CHAT_DEFAULTS' in data:
        from scriptneko.domain.ai_assistant import chat_defaults
        from scriptneko.services.edits import EditError
        try:
            chat_defaults(data['AI_CHAT_DEFAULTS'])
        except EditError:
            raise ValueError('Invalid AI chat provider or model') from None
    if 'AI_CHAT_LIMITS' in data:
        from scriptneko.domain.ai_assistant_limits import validate_installation
        from scriptneko.services.edits import EditError
        try:
            validate_installation(data['AI_CHAT_LIMITS'])
        except EditError:
            raise ValueError('Invalid AI chat limits') from None
    if type(data.get(VERSION_KEY)) is not int or data[VERSION_KEY] != VERSION:
        raise ValueError('Unsupported configuration schema version')
    if RETIRED_FIELDS.intersection(data):
        raise ValueError('Retired fields in current configuration; use PLUGINS settings')
    plugins = data.get('PLUGINS', {})
    if not isinstance(plugins, dict):
        raise ValueError('PLUGINS must be an object')
    for entry in plugins.values():
        if (not isinstance(entry, dict)
                or not isinstance(entry.get('settings', {}), dict)
                or ('enabled' in entry and type(entry['enabled']) is not bool)
                or type(entry.get('settings_version', 0)) is not int
                or entry.get('settings_version', 0) < 0):
            raise ValueError('Invalid plugin configuration record')


def _convert(value, kind):
    if kind == 'secret_list' and isinstance(value, str):
        value = [line.strip() for line in value.splitlines() if line.strip()]
    valid = (isinstance(value, str) if kind == 'string' else
             type(value) is bool if kind == 'boolean' else
             isinstance(value, list) and all(isinstance(item, str) for item in value))
    if not valid:
        # Do not include values or secrets in errors.
        raise ValueError('Invalid historical plugin setting; repair configuration before migrating')
    return deepcopy(value)


def upgrade(data):
    if not isinstance(data, dict):
        raise ValueError('Configuration must be an object')
    version = data.get(VERSION_KEY, 0)
    if type(version) is not int or version not in (0, 1, 2, VERSION):
        raise ValueError('Unsupported configuration schema version')
    result = deepcopy(data)
    if version == 0:
        # Validate structure before following nested fields, including disabled
        # and absent plugins. Migration never changes enablement or defaults.
        result[VERSION_KEY] = VERSION
        structure = {key: value for key, value in result.items() if key not in RETIRED_FIELDS}
        validate_current(structure)
        plugins = result.setdefault('PLUGINS', {})
        for old, pid, key, kind in LEGACY_PLUGIN_FIELDS:
            entry = plugins.get(pid, {})
            saved = entry.get('settings', {})
            if key in saved:
                saved[key] = _convert(saved[key], kind)
            elif old in result and result[old] is not None:
                plugins.setdefault(pid, {}).setdefault('settings', {})[key] = _convert(result[old], kind)
        for key in RETIRED_FIELDS - {'system_message'}:
            result.pop(key, None)
    if version < 2:
        # Device API 2 invalidates all folder-scoped tokens; discard their
        # generations instead of guessing which project used a folder.
        result.pop('LOCAL_DEVICE_GENERATIONS', None)
        result[VERSION_KEY] = VERSION
    if version < 3:
        from scriptneko.languages import DEFAULT_PROJECT_PROMPT, DEFAULT_TECHNICAL_PROMPT
        result.setdefault('default_project_prompt', result.pop('system_message', DEFAULT_PROJECT_PROMPT))
        result.pop('system_message', None)
        result.setdefault('technical_prompt', DEFAULT_TECHNICAL_PROMPT)
        result[VERSION_KEY] = VERSION
    validate_current(result)
    return result
