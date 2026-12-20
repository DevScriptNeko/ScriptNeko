"""Project complete sources into runnable files and a small user manual.

The complete preferred source remains in one source capsule. This projection
does not change repository/source-checkpoint membership or read user data.
SPDX-License-Identifier: GPL-3.0-only
"""
from __future__ import annotations

import json
from pathlib import PurePosixPath
from collections.abc import Iterable, Mapping
from source_snapshot import EXCLUDED_NAMES, EXCLUDED_PARTS

SOURCE_ARCHIVE_NAME = 'ScriptNeko-source.zip'
PROJECTION_MANIFEST_NAME = 'source-manifest.json'
USER_SITE_PREFIX = 'docs/user-site/'
USER_DOCS_PREFIX = 'docs/site/'
# These exact originals are part of the standalone patcher's source fingerprint.
REQUIRED_RUNTIME_DOCS = frozenset({'docs/licenses/ASSETS.md', 'docs/licenses/assets.json'})
USER_TEXT_ALIASES = {
    'SOURCE.txt': 'tools/distribution/SOURCE.txt',
    'README.md': 'tools/distribution/README-APP.md',
}


def _name(value: str) -> str:
    if (not isinstance(value, str) or not value or '\\' in value or ':' in value
            or any(ord(character) < 32 or ord(character) == 127 for character in value)):
        raise ValueError('Invalid user-package path')
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {'', '.', '..'} for part in value.split('/')):
        raise ValueError('Invalid user-package path')
    if set(path.parts) & EXCLUDED_PARTS or path.name in EXCLUDED_NAMES or path.name.startswith('.env.'):
        raise ValueError('Private data cannot be projected into a user package')
    return value


def projection(root, full_hashes: Mapping[str, str]) -> dict[str, str]:
    """Return installed relative path -> original archived source relative path.

    `root` is accepted by both source-tree and archive-backed callers; the policy
    is pure and makes no filesystem reads. Generated manifest/capsule are added
    separately by the distribution builder.
    """
    del root
    result = {}
    for source in sorted(full_hashes):
        _name(source)
        if source == SOURCE_ARCHIVE_NAME or source.startswith(SOURCE_ARCHIVE_NAME + '/'):
            raise ValueError('A preferred-source closure must not include its own capsule')
        if source == PROJECTION_MANIFEST_NAME or source.split('/')[0].casefold() in {'tests', 'illustrated'}:
            continue
        if source.split('/')[0].casefold() == 'docs':
            if source in REQUIRED_RUNTIME_DOCS:
                target = source
            elif source.startswith(USER_SITE_PREFIX):
                relative = source[len(USER_SITE_PREFIX):]
                if relative == 'build.json':
                    continue
                if any(part in {'_source', 'development', 'security', 'adr', 'implementation', 'v3'}
                       for part in PurePosixPath(relative).parts) or relative.endswith('manual-source.zip'):
                    raise ValueError('Internal documentation in user manual output')
                target = USER_DOCS_PREFIX + relative
            else:
                continue
        else:
            target = source
        if target in result:
            raise ValueError('User-package projection collision')
        result[target] = source
    for target, source in USER_TEXT_ALIASES.items():
        if target in result and source in full_hashes:
            result[target] = source
    if 'docs/en/README.md' in full_hashes and USER_SITE_PREFIX + 'index.html' not in full_hashes:
        raise ValueError('Build the user manual before creating a user package')
    return dict(sorted(result.items()))


def projection_manifest(installed_names: Iterable[str]) -> bytes:
    """Exact flat code inventory, including the capsule for backup and restore."""
    names = {_name(name) for name in installed_names}
    names.update((PROJECTION_MANIFEST_NAME, SOURCE_ARCHIVE_NAME))
    if any(name.split('/')[0].casefold() == 'tests' for name in names):
        raise ValueError('Tests cannot be installed in the runnable application')
    value = {
        'version': 1,
        'description': 'Runnable user-package inventory; complete preferred source is in ScriptNeko-source.zip.',
        'files': sorted(names),
        'trees': {},
    }
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf8')
