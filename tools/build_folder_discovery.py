#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Build folder lookup hints from the trusted checkout, without running plugin code."""
import argparse
import ast
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
from plugin_manifest import read_manifest, validate_manifest
from scriptneko.adapters.game_library_support import STEAM_SUPPORT
from scriptneko.game_assets.profile_bundle import validate_bundled_discovery
from scriptneko.plugin_layout import plugin_directories

PLUGINS = ROOT / 'plugins'
DEST = ROOT / 'src/scriptneko/game_assets/folder_discovery.json'
CODECS = {'formats', 'archive_codecs', 'package_codecs', 'image_codecs'}
# Catalog lookup must not import plugin code. Pin the bundled read-only
# codecs here, then check live codec capabilities again before activation.
READ_ONLY = {'vn_luca:pak-descriptor-view', 'vn_unity_container:unityfs-stripped-video'}


def _read(folder, name):
    path = folder / name
    if path.resolve() != path or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError(f'Unsafe plugin file: {path}')
    return path.read_bytes()


def _imports(raw, path):
    """Include implementation helpers imported from sibling engine packages."""
    for node in ast.walk(ast.parse(raw, filename=str(path))):
        if isinstance(node, ast.Import):
            names = [entry.name for entry in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level:
            names = (['plugins.' + entry.name for entry in node.names] if node.module == 'plugins'
                     else [node.module or ''])
        else:
            continue
        for name in names:
            if name.startswith('plugins.'):
                yield name.split('.')[1]


def _pin(folder, manifest):
    location = folder.relative_to(PLUGINS)
    dependencies = set()
    files = {'plugin.json'}
    if location.parts[0] == 'games':
        if manifest.get('capabilities') != ['game_profiles'] or not manifest.get('game_profiles_file'):
            raise ValueError(f'Expected a data-only profile: {location}')
        files.add(manifest['game_profiles_file'])
        if 'game_profile_catalog' in manifest:
            files.add(manifest['game_profile_catalog'])
    else:
        if (location.parts[0] not in ('engines', 'resources') or not set(manifest['capabilities']) <= CODECS
                or set(manifest.get('services', ())) - {'formats'} or manifest.get('settings')
                or manifest.get('ui')):
            raise ValueError(f'Unexpected executable plugin capabilities: {location}')
        files.update(p.relative_to(folder).as_posix() for p in folder.rglob('*.py'))
        if manifest.get('entrypoint', 'plugin.py') not in files:
            raise ValueError(f'Missing executable entrypoint: {location}')
    hashes = {}
    for name in sorted(files):
        raw = _read(folder, name)
        hashes[name] = sha256(raw).hexdigest()
        if name.endswith('.py'):
            dependencies.update(_imports(raw, folder / name))
    dependencies.discard(manifest['id'])
    return {'path': location.as_posix(), 'files': hashes}, dependencies


def _profile(profile, manifests):
    names, providers, codecs = [], set(), set()

    def require(reference, kind):
        codec = reference['codec_id']
        pid = codec.partition(':')[0]
        if codec not in manifests[pid].get(kind, ()):
            raise ValueError(f'Undeclared {kind} dependency {codec}')
        providers.add(pid)
        codecs.add(codec)

    for source in profile['sources']:
        if 'package' in source:
            require(source['package'], 'package_codecs')
            files = source['files']
        else:
            require(source['archive'], 'archive_codecs')
            files = (source,)
        for file in files:
            if not re.fullmatch('[a-f0-9]{64}', file.get('sha256') or ''):
                raise ValueError(f"Unfingerprinted source in {profile['profile_id']}")
            names.append(file['name'])
        for rule in source['rules']:
            if rule.get('codec'):
                require(rule['codec'], {'dialogue': 'formats', 'image': 'image_codecs'}[rule['kind']])
    return names, providers, bool(READ_ONLY & codecs)


def _portable(name):
    return unicodedata.normalize('NFC', name).casefold()


def build():
    directories = plugin_directories(PLUGINS)
    manifests = {pid: read_manifest(folder / 'plugin.json') for pid, folder in directories.items()}
    pins, dependencies, profiles = {}, {}, {}
    frequency = Counter()
    declared = defaultdict(set)
    for pid, folder in sorted(directories.items()):
        if folder.parent.parent != PLUGINS / 'games':
            continue
        manifest = manifests[pid]
        validate_bundled_discovery(folder, manifest)
        pins[pid], _ = _pin(folder, manifest)
        name = manifest['game_profiles_file']
        raw = _read(folder, name)
        if sha256(raw).hexdigest() != pins[pid]['files'][name]:
            raise ValueError(f'Profile bundle changed while reading {pid}')
        for profile in json.loads(raw)['profiles']:
            identity = profile['profile_id']
            if identity in profiles or identity.partition(':')[0] != pid:
                raise ValueError(f'Conflicting profile ID: {identity}')
            names, providers, read_only = _profile(profile, manifests)
            profiles[identity] = (pid, profile['version'], names, providers, read_only)
            declared[pid].update(providers)
            frequency.update(_portable(name) for name in names)

    # Supplemental provider requirements in the existing Steam inventory
    # apply to the package. A codec unique to another edition does not.
    extras = defaultdict(set)
    for *providers, pid in STEAM_SUPPORT.values():
        extras[pid].update(set(providers) - declared[pid])

    def include(pid, ordered):
        if pid in ordered:
            return
        if pid not in dependencies:
            folder, manifest = directories[pid], manifests[pid]
            if folder.parent not in (PLUGINS / 'engines', PLUGINS / 'resources'):
                raise ValueError(f'Untrusted codec location: {pid}')
            validate_manifest(manifest)
            pins[pid], dependencies[pid] = _pin(folder, manifest)
        ordered[pid] = None
        for dep in sorted(dependencies[pid]):
            include(dep, ordered)
        # A dependency may itself import a helper from this package.
        ordered.pop(pid)
        ordered[pid] = None

    items = []
    for identity, (pid, version, names, providers, read_only) in sorted(profiles.items()):
        # A rare full path reduces the candidate set. Preserve the author's
        # first source among ties.
        anchor = min(names, key=lambda name: frequency[_portable(name)])
        ordered = {}
        for provider in sorted(providers | extras[pid]):
            include(provider, ordered)
        items.append({'profile_id': identity, 'version': version, 'anchor': anchor,
                      'plugins': [*ordered, pid]})
        if read_only:
            items[-1]['read_only'] = True
    # Local-only VN readers can be needed before any profile refers to
    # them. Pin their files without registering a game or enabling a plugin.
    for pid in ('vn_hunex', 'vn_rugp'):
        include(pid, {})
    return {'schema_version': 1, 'plugins': dict(sorted(pins.items())), 'items': items}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Fail if the installed index is missing or stale')
    args = parser.parse_args()
    index = build()
    raw = (json.dumps(index, ensure_ascii=False, separators=(',', ':')) + '\n').encode('utf-8')
    if args.check:
        if not DEST.is_file() or DEST.read_bytes() != raw:
            parser.error('Stale folder discovery index. Run tools/build_folder_discovery.py')
    else:
        DEST.write_bytes(raw)
    print(f"{len(index['items'])} profiles, {len(index['plugins'])} plugins, {len(raw)} bytes")


if __name__ == '__main__':
    main()
