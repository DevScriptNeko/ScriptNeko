"""Resolve a selected folder against the shipped game catalog.

The browser checks relative paths, then fingerprints. No directory listing,
local path or file contents are needed to get the matching recipes. The
ordinary native import separately validates the bytes it actually receives.
"""
from functools import lru_cache
from hashlib import file_digest
import json
from pathlib import Path

from scriptneko.game_assets.contracts import GameAssetError, GamePackage
from scriptneko.game_assets.import_scope import ALL_IMPORT_KINDS
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.profile_ids import legacy_profile_id
from scriptneko.game_library.paths import open_readonly
from scriptneko.sdk import PluginError
from scriptneko.services.accounts import AccountError


@lru_cache(maxsize=1)
def _index():
    # Generated at release time, never from uploaded or locally installed plugins.
    try:
        index = json.loads((Path(__file__).parents[1] / 'game_assets' / 'folder_discovery.json').read_bytes())
        items = {item['profile_id']: item for item in index['items']}
        if index['schema_version'] != 1 or len(items) != len(index['items']):
            raise ValueError()
        return items, index['plugins']
    except (OSError, KeyError, TypeError, ValueError):
        raise GameAssetError('unavailable', 'Bundled game index unavailable') from None


def _unavailable():
    return GameAssetError('plugin_unavailable', 'The bundled game profile or its dependencies are unavailable')


def _bundled(manager, pid, *, verify=False):
    pin = _index()[1].get(pid)
    record = manager.records.get(pid)
    if (not pin or not record or record.get('installed')
            or record['path'] != manager.root / pin['path']):
        raise _unavailable()
    if verify:
        for name, digest in pin['files'].items():
            try:
                with open_readonly(manager.root, pin['path'] + '/' + name) as stream:
                    actual = file_digest(stream, 'sha256').hexdigest()
            except (OSError, ValueError):
                raise _unavailable() from None
            if actual != digest:
                raise _unavailable()
    return record


def anchors(manager):
    items, pins = _index()
    result = []
    for pid, row in items.items():
        plugin = pid.split(':')[0]
        record = manager.records.get(plugin)
        if (record and not record.get('installed') and plugin in pins
                and record['path'] == manager.root / pins[plugin]['path']
                and pid in record['manifest'].get('game_profiles', ())):
            result.append({key: row[key] for key in ('profile_id', 'version', 'anchor')})
    return {'success': True, 'items': result}


def _bundle(manager, plugin):
    record = _bundled(manager, plugin, verify=True)
    try:
        return {p.profile_id: p for p in read_profile_bundle(record['path'], record['manifest'])}
    except (ValueError, OSError):
        raise _unavailable() from None


def _source(source):
    if isinstance(source, GamePackage):
        return {'name': source.name, 'package': {'codec_id': source.archive.codec_id,
                'version': source.archive.version},
                'files': [{'name': f.name, 'sha256': f.sha256} for f in source.files]}
    return {'name': source.name, 'sha256': source.sha256}


def profile_kinds(profile):
    kinds = {rule.kind for source in profile.sources for rule in source.rules}
    return [kind for kind in ALL_IMPORT_KINDS if kind in kinds]


def _availability(manager, config, row):
    if row.get('read_only'):
        return {'read': True, 'write': False, 'reason': 'read_only'}
    entries = config.get('PLUGINS', {})
    for pid in row['plugins']:
        try:
            record = _bundled(manager, pid)
        except GameAssetError:
            return {'read': False, 'write': False, 'reason': 'unavailable'}
        if record.get('error') or record.get('shutdown_pending') or record.get('shutdown_error'):
            return {'read': False, 'write': False, 'reason': 'unavailable'}
        key = pid if pid in entries or 'game_profiles_file' not in record['manifest'] else legacy_profile_id(pid)
        if entries.get(key, {}).get('enabled') is False:
            return {'read': False, 'write': False, 'reason': 'disabled'}
    return {'read': True, 'write': True}


def _profiles(manager, ids, *, check=None):
    """Read each requested, pinned data bundle once. No codec is loaded here."""
    items, _ = _index()
    grouped = {}
    for pid in ids:
        if type(pid) is not str or pid not in items:
            raise GameAssetError('invalid', 'Unknown bundled profile')
        grouped.setdefault(pid.split(':')[0], []).append(pid)
    config = manager.config()
    result = {}
    for plugin, requested in grouped.items():
        if check:
            check()
        profiles = _bundle(manager, plugin)
        for i, pid in enumerate(requested):
            if check and i and i % 8 == 0:
                check()
            profile = profiles.get(pid)
            row = items[pid]
            if not profile or profile.version != row['version'] or row['plugins'][-1] != plugin:
                raise _unavailable()
            result[pid] = profile, _availability(manager, config, row)
    return result


def bundled_profiles(manager, ids, *, check=None):
    """Return editable library candidates, in input order, before activating any provider."""
    ids = tuple(ids)
    profiles = _profiles(manager, ids, check=check)
    return tuple(profiles[pid][0] for pid in ids if profiles[pid][1]['write'])


def candidates(manager, body):
    items, _ = _index()
    if type(body) is not dict or set(body) != {'profile_ids'}:
        raise GameAssetError('invalid', 'Expected profile_ids')
    ids = body['profile_ids']
    if (type(ids) is not list or not 1 <= len(ids) <= 256
            or any(type(pid) is not str or pid not in items for pid in ids)
            or len(ids) != len(set(ids))):
        raise GameAssetError('invalid', 'Expected unique bundled profile IDs')
    result = []
    for profile, availability in _profiles(manager, ids).values():
        item = {key: getattr(profile, key) for key in
                ('profile_id', 'version', 'name', 'edition', 'description', 'engine')}
        if profile.source_locales:
            item['source_locales'] = list(profile.source_locales)
        item.update(auto_enable=availability['write'], availability=availability,
                    import_kinds=profile_kinds(profile), sources=[_source(s) for s in profile.sources])
        result.append(item)
    return {'success': True, 'items': result}


def resolve(manager, body):
    """Apply the library's succession rules within each browser-confirmed root.

    Only IDs cross the boundary. A group never enables a plugin, proves file
    ownership, or substitutes for the import's own source validation.
    """
    from .game_library_profile_selection import superseded_selections
    groups = body.get('groups') if type(body) is dict and set(body) == {'groups'} else None
    if (type(groups) is not list or not 1 <= len(groups) <= 256
            or any(type(group) is not list or len(group) < 2 for group in groups)
            or sum(map(len, groups)) > 4096
            or any(any(type(pid) is not str for pid in group) or len(set(group)) != len(group)
                   for group in groups)):
        raise GameAssetError('invalid', 'Expected groups of unique bundled profile IDs')
    ids = dict.fromkeys(pid for group in groups for pid in group)
    profiles = bundled_profiles(manager, ids)
    matches = {}
    for profile in profiles:
        pins = frozenset((file.name.casefold(), file.sha256) for source in profile.sources
                         for file in (source.files if isinstance(source, GamePackage) else (source,)))
        matches[profile.profile_id] = (profile.profile_id, profile.version, '', pins)
    resolved = {}
    result = []
    for group in groups:
        key = frozenset(group)
        if key not in resolved:
            selected = {pid: matches[pid] for pid in group if pid in matches}
            resolved[key] = superseded_selections(selected, manager.records) if len(selected) > 1 else set()
        result.append([pid for pid in group if pid in resolved[key]])
    return {'success': True, 'suppressed': result}


def activate(runtime, identity, body):
    if (type(body) is not dict or set(body) != {'profile_id', 'profile_version'}
            or any(type(v) is not str or not v for v in body.values())):
        raise GameAssetError('invalid', 'Expected one game profile and version')
    pid = body['profile_id']
    row = _index()[0].get(pid)
    if not row or row['version'] != body['profile_version']:
        raise _unavailable()
    # Resolve dependency identities and paths exclusively from the shipped index.
    profile, availability = _profiles(runtime.plugins, [pid])[pid]
    if not availability['write']:
        raise _unavailable()
    for plugin in row['plugins'][:-1]:
        _bundled(runtime.plugins, plugin, verify=True)
    try:
        runtime.plugin_administration.enable_bundled(identity, row['plugins'], profile=profile)
    except AccountError as error:
        raise GameAssetError(error.code, 'Administrator session required') from None
    except PluginError:
        raise _unavailable() from None
    return runtime.game_asset_projects.profiles(identity[0])
