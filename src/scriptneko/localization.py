"""Declarative UI catalogs shared by browser, desktop and local extensions.

Catalogs contain presentation text only. They never execute code, select paths
from a request, translate user content or replace wire-protocol identifiers.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
from threading import RLock
from scriptneko.resources import application_root

DEFAULT_LANGUAGE = 'en'
LOCALE_PATTERN = r'[a-z]{2,3}(?:-[A-Z][a-z]{3})?(?:-(?:[A-Z]{2}|[0-9]{3}))?'
KEY_PATTERN = r'[A-Za-z][A-Za-z0-9_-]*(?:\.[A-Za-z][A-Za-z0-9_-]*)*'
PARAMETER = re.compile(r'\{([a-zA-Z][a-zA-Z0-9_]*)\}')
# Search these fixed ranges in C; catalog startup scans every shipped message.
_SURROGATE = re.compile(r'[\ud800-\udfff]')
_NAME_CONTROL = re.compile(r'[\x00-\x1f]')
_MESSAGE_CONTROL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f]')
LIMIT_BYTES = 2 * 1024 * 1024
LIMIT_LANGUAGES = 128
LIMIT_MESSAGES = 20000


class CatalogError(ValueError):
    """A catalog author can repair this bounded, non-sensitive diagnostic."""


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise CatalogError('Duplicate JSON property')
        result[key] = value
    return result


def _constant(value):
    raise CatalogError('Non-finite JSON number')


def _well_formed(value):
    return _SURROGATE.search(value) is None


def _valid_key(key):
    return (isinstance(key, str) and len(key) <= 256 and re.fullmatch(KEY_PATTERN, key)
            and not any(part in {'__proto__', 'prototype', 'constructor'} for part in key.split('.')))


def read_catalog(path, root):
    """Read one bounded UTF-8 catalog; reject escaped paths and symlinks."""
    return _read_catalog(path, root)


def _read_catalog(path, root, validated_keys=None):
    """Reuse only pure key validation within one complete snapshot rebuild."""
    path, root = Path(path), Path(root).resolve()
    if path.is_symlink() or not path.resolve().is_relative_to(root):
        raise CatalogError('Catalog must be a regular file inside its locale directory')
    try:
        with path.open('rb') as source:
            raw = source.read(LIMIT_BYTES + 1)
        if len(raw) > LIMIT_BYTES:
            raise CatalogError('Catalog exceeds 2 MiB')
        catalog = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique, parse_constant=_constant)
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise CatalogError('Catalog must contain valid UTF-8 JSON') from error
    expected = {'schema_version', 'language', 'name', 'native_name', 'direction', 'messages'}
    if not isinstance(catalog, dict) or set(catalog) != expected:
        raise CatalogError('Expected schema_version, language, name, native_name, direction and messages')
    if type(catalog['schema_version']) is not int or catalog['schema_version'] != 1:
        raise CatalogError('Unsupported locale schema version')
    language = catalog['language']
    if not isinstance(language, str) or not re.fullmatch(LOCALE_PATTERN, language) or path.stem != language:
        raise CatalogError('Language must use the documented BCP 47 form and match the filename')
    for field in ('name', 'native_name'):
        value = catalog[field]
        if not isinstance(value, str) or not value.strip() or not _well_formed(value) or len(value) > 100 or _NAME_CONTROL.search(value):
            raise CatalogError('Language names must be nonempty text up to 100 characters')
    if catalog['direction'] not in ('ltr', 'rtl'):
        raise CatalogError('Direction must be ltr or rtl')
    messages = catalog['messages']
    if not isinstance(messages, dict) or len(messages) > LIMIT_MESSAGES:
        raise CatalogError('Messages must be an object with at most 20000 entries')
    for key, value in messages.items():
        if validated_keys is None or key not in validated_keys:
            if not _valid_key(key):
                raise CatalogError('Invalid message key')
            if validated_keys is not None and len(validated_keys) < LIMIT_MESSAGES:
                validated_keys.add(key)
        if not isinstance(value, str) or not _well_formed(value) or len(value) > 16384 or _MESSAGE_CONTROL.search(value):
            raise CatalogError('Messages must be text up to 16384 characters without control characters')
    return catalog


def _check_messages(catalog, english, source_parameters=None):
    if source_parameters is None:
        source_parameters = {key: frozenset(PARAMETER.findall(value)) for key, value in english.items()}
    for key, value in catalog['messages'].items():
        if key not in english:
            raise CatalogError('Message key has no English source: ' + key)
        if value and set(PARAMETER.findall(value)) != source_parameters[key]:
            raise CatalogError('Message parameters differ from English: ' + key)


class Localizations:
    """Discover on demand and cache immutable accepted snapshots by file state.

    Invalid optional files are excluded with diagnostics. An invalid English
    source is a configuration error rather than a silent incomplete fallback.
    Plugin contributions cannot overwrite host or another plugin's messages.
    """
    def __init__(self, root=None, plugins=None, *, only_language=None):
        if only_language is not None and (not isinstance(only_language, str)
                                          or not re.fullmatch(LOCALE_PATTERN, only_language)):
            raise CatalogError('Selected language must use the documented BCP 47 form')
        selected = Path(root or application_root() / 'locales')
        if selected.is_symlink():
            raise CatalogError('Locale directories must not be symlinks')
        self.root = selected.resolve()
        self.plugins = plugins
        self.only_language = only_language
        self._lock = RLock()
        self._fingerprint = None
        self._snapshot = None
        self._accepted_snapshot()  # Fail startup if the source language is damaged.

    def _files(self, root):
        # A symlinked locale directory may otherwise escape the package root.
        if root.is_symlink():
            raise CatalogError('Locale directories must not be symlinks')
        paths = sorted(root.glob('*.json'))
        if len(paths) > LIMIT_LANGUAGES:
            raise CatalogError('A locale directory contains more than 128 catalogs')
        if self.only_language is not None:
            paths = [path for path in paths if path.stem in {DEFAULT_LANGUAGE, self.only_language}]
        return paths

    def _sources(self):
        result = [('host', self.root, self._files(self.root))]
        for pid, record in sorted((self.plugins.records if self.plugins else {}).items()):
            root = record['path'] / 'locales'
            if root.exists():
                if not root.resolve().is_relative_to(record['path'].resolve()):
                    result.append((pid, root, []))
                else:
                    try:
                        result.append((pid, root, self._files(root)))
                    except CatalogError:
                        result.append((pid, root, []))
        return result

    @staticmethod
    def _state(sources):
        result = []
        for namespace, root, paths in sources:
            result.append((namespace, str(root)))
            for path in paths:
                try:
                    stat = path.lstat()
                    result.append((str(path), stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, path.is_symlink()))
                except OSError:
                    result.append((str(path), None))
        return tuple(result)

    def snapshot(self):
        return deepcopy(self._accepted_snapshot())

    def _accepted_snapshot(self):
        """Return the private projection. Refresh replaces it as a whole."""
        with self._lock:
            sources = self._sources()
            state = self._state(sources)
            if state == self._fingerprint:
                return self._snapshot
            languages, catalogs, diagnostics = [], {}, []
            # Keys are presentation identifiers, independent of the file path,
            # language or namespace. Never cache file trust or message values.
            validated_keys = set()
            english_path = self.root / 'en.json'
            english = _read_catalog(english_path, self.root, validated_keys)
            if not english['messages'] or any(not value for value in english['messages'].values()):
                raise CatalogError('The English source must contain nonempty messages')
            english_parameters = {key: frozenset(PARAMETER.findall(value)) for key, value in english['messages'].items()}
            for path in sources[0][2]:
                try:
                    catalog = english if path == english_path else _read_catalog(path, self.root, validated_keys)
                    _check_messages(catalog, english['messages'], english_parameters)
                    languages.append({key: catalog[key] for key in ('language', 'name', 'native_name', 'direction')})
                    catalogs[catalog['language']] = {key: value for key, value in catalog['messages'].items() if value}
                except CatalogError as error:
                    diagnostics.append({'file': 'locales/' + path.name, 'error': str(error)})
            bundled = getattr(self.plugins, 'root', None)
            for pid, root, paths in sources[1:]:
                # Show the package's real category without leaking the absolute
                # application or installation data directory in diagnostics.
                relative = (root.relative_to(bundled).as_posix()
                            if bundled is not None and root.is_relative_to(bundled)
                            else pid + '/locales')
                location = 'plugins/' + relative
                if not paths:
                    diagnostics.append({'file': location, 'error': 'Missing or unsafe plugin locale directory'})
                    continue
                try:
                    plugin_english = _read_catalog(root / 'en.json', root, validated_keys)
                    if any(not value for value in plugin_english['messages'].values()):
                        raise CatalogError('Plugin English messages must be nonempty')
                    prefix = 'plugins.' + pid + '.'
                    if any(not _valid_key(prefix + key) for key in plugin_english['messages']):
                        raise CatalogError('Generated plugin message key is invalid or exceeds 256 characters')
                    if any(prefix + key in english['messages'] for key in plugin_english['messages']):
                        raise CatalogError('Plugin namespace collides with a host message')
                    if len(catalogs[DEFAULT_LANGUAGE]) + len(plugin_english['messages']) > LIMIT_MESSAGES:
                        raise CatalogError('Combined catalog exceeds 20000 messages')
                except CatalogError as error:
                    diagnostics.append({'file': location + '/en.json', 'error': str(error)})
                    continue
                plugin_parameters = {key: frozenset(PARAMETER.findall(value)) for key, value in plugin_english['messages'].items()}
                for path in paths:
                    try:
                        catalog = plugin_english if path.name == 'en.json' else _read_catalog(path, root, validated_keys)
                        _check_messages(catalog, plugin_english['messages'], plugin_parameters)
                        if catalog['language'] not in catalogs:
                            continue  # Plugins do not advertise application-wide locales.
                        pending = {}
                        for key, value in catalog['messages'].items():
                            name = prefix + key
                            if name in english['messages']:
                                raise CatalogError('Plugin namespace collides with a host message')
                            if value:
                                pending[name] = value
                        if len(catalogs[catalog['language']]) + len(pending) > LIMIT_MESSAGES:
                            raise CatalogError('Combined catalog exceeds 20000 messages')
                        catalogs[catalog['language']].update(pending)
                    except CatalogError as error:
                        diagnostics.append({'file': location + '/' + path.name, 'error': str(error)})
            languages.sort(key=lambda item: (item['language'] != DEFAULT_LANGUAGE, item['native_name'].casefold()))
            snapshot = {'schema_version': 1, 'default_language': DEFAULT_LANGUAGE, 'languages': languages,
                        'catalogs': catalogs, 'diagnostics': diagnostics}
            snapshot['revision'] = sha256(json.dumps(snapshot, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
            self._fingerprint, self._snapshot = state, snapshot
            return snapshot

    def text(self, key, language=DEFAULT_LANGUAGE, values=None):
        # Rendering is a lookup in an accepted projection. Disk discovery belongs
        # to snapshot()/bundle() at catalog boundaries, never to each UI label or
        # native repaint; copying all dictionaries here made dragging stutter.
        with self._lock:
            source = self._snapshot['catalogs'][DEFAULT_LANGUAGE]
            selected = self._snapshot['catalogs'].get(language, source)
            value = selected.get(key, source.get(key, key))
        return PARAMETER.sub(lambda match: str((values or {}).get(match[1], match[0])), value)

    def bundle(self, language=DEFAULT_LANGUAGE):
        """Ship English plus one selected catalog, regardless of locale count."""
        snapshot = self._accepted_snapshot()
        catalogs = snapshot['catalogs']
        if language not in catalogs:
            language = DEFAULT_LANGUAGE
        # Detach presentation metadata and only the requested dictionaries.
        # Validated catalog keys and message values are immutable strings.
        result = deepcopy(snapshot | {'catalogs': {}, 'language': language})
        for key in dict.fromkeys((DEFAULT_LANGUAGE, language)):
            result['catalogs'][key] = catalogs[key].copy()
        return result
