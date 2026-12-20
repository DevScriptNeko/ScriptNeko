"""Bounded descriptive indexes for listing profiles without executing plugins.

This is host metadata, not an alternative recipe format. Import/detection still
loads the canonical GameProfile registered by the trusted plugin.
"""
from collections import OrderedDict
from hashlib import sha256
import json
import os
import threading

from jsonschema import Draft202012Validator

from scriptneko.game_library.paths import open_readonly
from .contracts import asset_identity, asset_version
from scriptneko.resources import application_root

MAX_PROFILE_CATALOG_BYTES = 8 * 1024**2
_SCHEMA = json.loads((application_root() / 'schemas' /
                      'game-profile-catalog.schema.json').read_text(encoding='utf-8'))
_VALIDATOR = _DEFAULT_VALIDATOR = Draft202012Validator(_SCHEMA)
_DEFAULT_CHECK = Draft202012Validator.is_valid
_DEFAULT_SCHEMA = json.dumps(_SCHEMA)
_CACHE_ENTRIES = 1024
_validated = OrderedDict()
_cache_lock = threading.RLock()
HEADER_FIELDS = ('profile_id', 'version', 'name', 'engine', 'edition')
OPTIONAL_HEADER_FIELDS = ('vndb_id',)
RELEASE_FIELDS = ('platform', 'distribution')
_PLATFORM_SEARCH = {'pc': 'PC', 'windows': 'PC Windows', 'linux': 'PC Linux', 'macos': 'PC macOS'}
_DISTRIBUTION_SEARCH = {'epic': 'Epic Games', 'microsoft_store': 'Microsoft Store', 'itch_io': 'itch.io',
                        'retail': 'retail boxed pudełkowe', 'standalone': 'standalone samodzielne',
                        'other': 'other inne', 'unknown': 'unknown nieznana nieokreślona'}


class ProfileCatalogError(ValueError):
    """Safe stable diagnostic; never include descriptor bytes or local paths."""
    def __init__(self, code='profile_catalog_invalid'):
        self.code = code
        super().__init__('Game profile catalog is unavailable or invalid')


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ProfileCatalogError()
        result[key] = value
    return result


def _constant(_):
    raise ProfileCatalogError()


def _valid_schema(raw, value):
    # Cache only successful schema checks on the exact bytes just read. Never
    # retain catalog content, paths, or decisions about a plugin manifest.
    validator = _VALIDATOR
    if (validator is not _DEFAULT_VALIDATOR or type(validator).is_valid is not _DEFAULT_CHECK
            or json.dumps(validator.schema) != _DEFAULT_SCHEMA):
        return validator.is_valid(value)
    key = sha256(raw).digest()
    with _cache_lock:
        if key in _validated:
            _validated.move_to_end(key)
            return True
    if not validator.is_valid(value):
        return False
    with _cache_lock:
        _validated[key] = None
        if len(_validated) > _CACHE_ENTRIES:
            _validated.popitem(last=False)
    return True


def read_profile_catalog(record, *, require_manifest=True):
    """Return fresh header mappings, or None for a plugin without an index.

    Only the manifest and the descriptor beneath ``record['path']`` are read.
    Directory/file handles reject symlinks and reparse points throughout the
    path; the same pinned handle is bounded and read. User settings, state,
    plugin imports, setup, and lifecycle callbacks are never accessed.
    """
    manifest = record['manifest']
    if 'game_profile_catalog' not in manifest:
        if 'game_profiles_file' in manifest:
            from .profile_bundle import ProfileBundleError, read_profile_bundle
            try:
                return {profile.profile_id: {key: getattr(profile, key)
                    for key in HEADER_FIELDS + OPTIONAL_HEADER_FIELDS if getattr(profile, key) is not None}
                    for profile in read_profile_bundle(record['path'], manifest)}
            except ProfileBundleError:
                raise ProfileCatalogError() from None
        return None
    name = manifest['game_profile_catalog']
    try:
        if type(name) is not str or not name.endswith('.json'):
            raise ProfileCatalogError()
        with open_readonly(record['path'], name) as stream:
            # A large read(size) preallocates that buffer even for tiny files.
            # Use metadata from this same pinned handle, never a path stat.
            size = os.fstat(stream.fileno()).st_size
            if not 0 <= size <= MAX_PROFILE_CATALOG_BYTES:
                raise ProfileCatalogError('profile_catalog_limit')
            raw = stream.read(size + 1)
            if len(raw) != size:
                raise ProfileCatalogError()
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_object,
                           parse_constant=_constant)
        if not _valid_schema(raw, value) or type(value['schema_version']) is not int:
            raise ProfileCatalogError()
        profiles = value['profiles']
        for item in profiles:
            asset_identity(item['profile_id'])
            asset_version(item['version'])
            if successor := item.get('superseded_for_detection_by'):
                asset_identity(successor['profile_id'])
                asset_version(successor['version'])
            for field in ('name', 'engine', 'edition'):
                item[field].encode('utf-8')
        result = {item['profile_id']: item for item in profiles}
        if (len(result) != len(profiles)
                or require_manifest and set(result) != set(manifest.get('game_profiles', []))):
            raise ProfileCatalogError()
        return result
    except ProfileCatalogError:
        raise
    except (OSError, ValueError, TypeError, RecursionError, OverflowError):
        raise ProfileCatalogError() from None


def release_metadata(header=None):
    """Descriptive labels only; never a substitute for source verification."""
    header = header or {}
    return {key: header.get(key, 'unknown') for key in RELEASE_FIELDS}


def release_search_text(header):
    metadata = release_metadata(header)
    return ' '.join([*metadata.values(), _PLATFORM_SEARCH.get(metadata['platform'], ''),
                     _DISTRIBUTION_SEARCH.get(metadata['distribution'], '')])


def profile_release_metadata(record, profile_id, version, *, catalog=None):
    """Join only an exact indexed identity/version, without loading plugin code.

    Callers listing many profiles can pass a once-read catalog (or an empty
    mapping for an unavailable index). Missing, stale or invalid metadata never
    changes a canonical recipe snapshot or its import/export fingerprint.
    """
    if record is None:
        return release_metadata()
    if catalog is None:
        try:
            catalog = read_profile_catalog(record)
        except ProfileCatalogError:
            return release_metadata()
    header = (catalog or {}).get(profile_id)
    if header is None or header['version'] != version:
        return release_metadata()
    return release_metadata(header)
