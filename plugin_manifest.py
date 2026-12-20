"""Manifest and configuration validation shared by runtime and author tooling."""
import copy
import json
import math
from pathlib import Path
from jsonschema import Draft202012Validator

from scriptneko.resources import application_root

SCHEMA_PATH = application_root() / 'schemas' / 'plugin-v2.schema.json'
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding='utf-8'))
VALIDATOR = Draft202012Validator(SCHEMA)


def declared_file(root, name):
    """Resolve a declared local file without importing the plugin registry."""
    if not isinstance(name, str) or Path(name).is_absolute():
        raise ValueError('Plugin path must be relative')
    result = (root / name).resolve()
    if not result.is_relative_to(root.resolve()) or not result.is_file():
        raise ValueError('Missing file or path escapes plugin directory')
    return result


def read_manifest(path):
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate JSON property')
            result[key] = value
        return result

    def reject_constant(_):
        raise ValueError('Non-finite JSON number')

    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique_object,
                      parse_constant=reject_constant)


def _finite(value):
    try:
        return math.isfinite(value)
    except OverflowError:
        # A JSON integer can exceed the range of the float used by isfinite.
        return False


def validate_values(schema, values):
    if not isinstance(values, dict) or set(values) - set(schema):
        raise ValueError('Unknown plugin setting')
    for key, value in values.items():
        field = schema[key]
        kind = field['type']
        if kind in ('string', 'secret') and not isinstance(value, str):
            raise ValueError(f'{key}: expected text')
        if kind == 'secret_list' and (not isinstance(value, list) or not all(isinstance(v, str) for v in value)):
            raise ValueError(f'{key}: expected a list of strings')
        if kind == 'boolean' and type(value) is not bool:
            raise ValueError(f'{key}: expected boolean')
        if kind in ('integer', 'number'):
            if type(value) not in ((int,) if kind == 'integer' else (int, float)):
                raise ValueError(f'{key}: expected number')
            if not _finite(value) or not field.get('min', -math.inf) <= value <= field.get('max', math.inf):
                raise ValueError(f'{key}: outside allowed range')
        if kind == 'string' and field.get('required') and not value.strip():
            raise ValueError(f'{key}: cannot be blank')
    return copy.deepcopy(values)


def validate_manifest(manifest):
    from scriptneko.sdk import API_VERSION
    if isinstance(manifest, dict) and type(manifest.get('api_version')) is int and manifest['api_version'] != API_VERSION:
        raise ValueError('Unsupported plugin API; migrate the plugin to API 2 / SDK 2.0')
    error = next(VALIDATOR.iter_errors(manifest), None)
    if error:
        location = '.'.join(map(str, error.absolute_path)) or 'manifest'
        # jsonschema's full message includes the rejected value; it may be secret.
        raise ValueError(f'{location}: invalid {error.validator}')
    if manifest['id'] == 'game_assets':
        raise ValueError('Plugin identity game_assets is reserved for the host wizard')
    from scriptneko.sdk import SDK_VERSION
    minimum = tuple(map(int, manifest.get('min_sdk', '2.0.0').split('.')))
    if minimum > tuple(map(int, SDK_VERSION.split('.'))):
        raise ValueError('Plugin requires a newer ScriptNeko SDK')
    if 'game_profiles_file' in manifest:
        if minimum < (2, 20, 0):
            raise ValueError('Data-only game profile packages require min_sdk 2.20.0')
        forbidden = {'entrypoint', 'services', 'actions', 'status_action', 'ui', 'dependencies',
                     'settings', 'settings_version', 'data_version', 'formats',
                     'archive_codecs', 'package_codecs', 'image_codecs'}
        if manifest['capabilities'] != ['game_profiles'] or forbidden.intersection(manifest):
            raise ValueError('Data-only game profile packages cannot declare executable capabilities or state')
        if not manifest.get('game_profiles'):
            raise ValueError('Data-only game profile packages require declared game_profiles')
        from scriptneko.game_assets.contracts import member_name
        try:
            member_name(manifest['game_profiles_file'])
        except ValueError:
            raise ValueError('Game profile data requires a safe relative JSON path') from None
    if 'game_profile_catalog' in manifest:
        if minimum < (2, 19, 0):
            raise ValueError('Descriptive game profile catalogs require min_sdk 2.19.0')
        if not manifest.get('game_profiles'):
            raise ValueError('Game profile catalogs require declared game_profiles')
        from scriptneko.game_assets.contracts import member_name
        try:
            member_name(manifest['game_profile_catalog'])
        except ValueError:
            raise ValueError('Game profile catalog requires a safe relative JSON path') from None
    enrichment = {'project.read', 'enrichment.prepare', 'enrichment.apply'}
    character_import = any('characters.import' in assets.get('slots', []) for assets in manifest.get('ui', {}).values())
    if character_import and minimum < (2, 3, 0):
        raise ValueError('Character import slot requires min_sdk 2.3.0')
    if any('characters.import' in assets.get('slots', []) and surface not in ('editor', 'translator')
           for surface, assets in manifest.get('ui', {}).items()):
        raise ValueError('Character import slot is only available on editor and translator')
    wizard_start = any('wizard.start' in assets.get('slots', []) for assets in manifest.get('ui', {}).values())
    if wizard_start and minimum < (2, 2, 0):
        raise ValueError('Wizard start slot requires min_sdk 2.2.0')
    if any('wizard.start' in assets.get('slots', []) and surface != 'dashboard'
           for surface, assets in manifest.get('ui', {}).items()):
        raise ValueError('Wizard start slot is only available on dashboard')
    wizard_enrichment = any('wizard.enrichment' in assets.get('slots', []) for assets in manifest.get('ui', {}).values())
    if wizard_enrichment and minimum < (2, 18, 0):
        raise ValueError('Wizard enrichment slot requires min_sdk 2.18.0')
    if any('wizard.enrichment' in assets.get('slots', []) and surface != 'dashboard'
           for surface, assets in manifest.get('ui', {}).items()):
        raise ValueError('Wizard enrichment slot is only available on dashboard')
    context_ui = any('slots' in assets or 'access' in assets for assets in manifest.get('ui', {}).values())
    if (enrichment.intersection(manifest.get('services', [])) or context_ui) and minimum < (2, 1, 0):
        raise ValueError('Project enrichment and UI slots/access require min_sdk 2.1.0')
    formats = manifest.get('formats', [])
    if bool(formats) != ('formats' in manifest['capabilities']) or any(not name.startswith(manifest['id'] + ':') for name in formats):
        raise ValueError('Formats must match capability and plugin namespace')
    for capability in ('archive_codecs', 'package_codecs', 'image_codecs', 'game_profiles'):
        identities = manifest.get(capability, [])
        if bool(identities) != (capability in manifest['capabilities']) or any(not name.startswith(manifest['id'] + ':') for name in identities):
            raise ValueError('Game asset declarations must match capability and plugin namespace')
        if identities and capability == 'package_codecs' and minimum < (2, 16, 0):
            raise ValueError('Native package context requires min_sdk 2.16.0')
        if identities and minimum < (2, 9, 0):
            raise ValueError('Game asset codecs and profiles require min_sdk 2.9.0')
    caps = manifest['capabilities']
    actions = manifest.get('actions', [])
    ids = [a['id'] for a in actions]
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate action IDs')
    if actions and 'actions' not in caps or manifest.get('ui') and 'ui' not in caps:
        raise ValueError('Undeclared capability')
    if 'status_action' in manifest and not any(a['id'] == manifest['status_action'] and a.get('scope') == 'global' for a in actions):
        raise ValueError('status_action must reference a declared global action')
    for key, field in manifest.get('settings', {}).items():
        if any(not _finite(field[bound]) for bound in ('min', 'max') if bound in field):
            raise ValueError(f'{key}: numeric bounds must be finite')
        if any(bound in field for bound in ('min', 'max')) and field['type'] not in ('number', 'integer'):
            raise ValueError(f'{key}: numeric bounds on non-numeric setting')
        if field.get('min', -math.inf) > field.get('max', math.inf):
            raise ValueError(f'{key}: min exceeds max')
        if 'default' in field:
            validate_values({key: field}, {key: field['default']})
        elif field['type'] not in ('string', 'secret', 'secret_list'):
            raise ValueError(f'{key}: typed default required')
