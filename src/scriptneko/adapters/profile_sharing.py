# SPDX-License-Identifier: GPL-3.0-only
"""Selected canonical recipes only; no owner tree, settings, assets or code."""
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile

from plugin_manifest import validate_manifest
from scriptneko.game_assets.catalog import HEADER_FIELDS, OPTIONAL_HEADER_FIELDS, read_profile_catalog, release_metadata
from scriptneko.game_assets.contracts import LEGACY_GAME_SOURCES, GamePackage, profile_from_dict, profile_to_dict
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_library.paths import directory_entries, file_identity, open_readonly, pinned_directory, validated_local_root
from scriptneko.resources import application_root
from scriptneko.services.projects import ProjectError
from .plugin_packages import inspect_archive
from .plugin_source_archive import source_archive

MAX_TEXT = 1024 * 1024
MAX_NOTICES = 128
MAX_NOTICE_BYTES = 8 * 1024**2
PRIVATE_KEYS = {'apikey', 'password', 'passwd', 'secret', 'clientsecret', 'token', 'accesstoken',
                'refreshtoken', 'authtoken', 'authorization', 'credentials', 'credential'}


def _text(root, name):
    with open_readonly(root, name, prevent_changes=True) as stream:
        before = dict(file_identity(stream))
        if not 0 < before['size'] <= MAX_TEXT or os.fstat(stream.fileno()).st_nlink != 1:
            raise ValueError('Source notice is unavailable or exceeds its text budget')
        raw = stream.read(before['size'] + 1)
        if len(raw) != before['size'] or dict(file_identity(stream)) != before:
            raise ValueError('Source notice changed while being read')
    decoded = raw.decode('utf-8-sig', errors='strict')
    if any(ord(char) < 32 and char not in '\n\r\t' for char in decoded):
        raise ValueError('Source notice is not plain text')
    return raw


def source_notices(folder):
    """Read only explicit legal/provenance text, never arbitrary package files."""
    root = validated_local_root(folder)
    result = {}
    with pinned_directory(root):
        def walk(relative='', depth=0):
            location = root / relative
            for name, directory in directory_entries(location, max_entries=4096):
                selected = name.casefold()
                path = (relative + '/' if relative else '') + name
                if directory:
                    if relative or selected in {'licenses', 'notices'}:
                        if depth >= 4:
                            raise ValueError('Source notices exceed the directory depth budget')
                        walk(path, depth + 1)
                    continue
                legal = selected.startswith(('license', 'copying', 'notice', 'authors', 'third_party', 'third-party', 'gpl'))
                if relative or legal or selected == 'readme.md':
                    if len(result) >= MAX_NOTICES:
                        raise ValueError('Too many source notices')
                    result[path] = _text(root, path)
                    if sum(map(len, result.values())) > MAX_NOTICE_BYTES:
                        raise ValueError('Source notices exceed 8 MiB')
        walk()
    if 'LICENSE' not in result:
        raise ValueError('Source package requires its original LICENSE')
    return result


def _private_keys(value):
    if type(value) is dict:
        for key, item in value.items():
            if key.casefold().replace('-', '').replace('_', '') in PRIVATE_KEYS:
                raise ValueError('Profile contains private connection configuration')
            _private_keys(item)
    elif type(value) is list:
        for item in value:
            _private_keys(item)


def _json(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode('utf-8')


def build_profile_package(profile, owner, notices, release, provider_versions):
    """Return a portable inert source ZIP, validated by the normal installer."""
    try:
        canonical = profile_to_dict(profile)
        _private_keys(canonical)
        profile = profile_from_dict(canonical)
        original = profile.profile_id
        if not original.startswith(owner['id'] + ':') or original not in owner.get('game_profiles', []):
            raise ValueError('Profile differs from its declared owner')
        package_id = 'profile_shared_' + sha256(original.encode('utf-8')).hexdigest()[:24]
        portable = replace(profile, profile_id=package_id + ':' + original.split(':', 1)[1])
        physical = sum(len(source.files) if type(source) is GamePackage else 1 for source in portable.sources)
        minimum = max(tuple(map(int, owner.get('min_sdk', '2.0.0').split('.'))),
                      (2, 21, 0) if physical > LEGACY_GAME_SOURCES else (2, 20, 0),
                      (2, 24, 0) if portable.source_locales is not None else (2, 0, 0))
        contracts = set()
        for source in portable.sources:
            contracts.add((source.archive.codec_id, source.archive.version))
            for rule in source.rules:
                if rule.codec is not None:
                    contracts.add((rule.codec.codec_id, rule.codec.version))
        manifest = {'id': package_id, 'name': portable.name[:160], 'version': portable.version,
                    'api_version': 2, 'min_sdk': '.'.join(map(str, minimum)),
                    'enabled_by_default': False, 'capabilities': ['game_profiles'],
                    'description': 'One shared canonical game profile. Required provider code is separate. No game assets or host settings included.',
                    'game_profiles': [portable.profile_id], 'game_profiles_file': 'profiles.json',
                    'game_profile_catalog': 'profile-catalog.json'}
        validate_manifest(manifest)
        catalog = {key: getattr(portable, key) for key in HEADER_FIELDS + OPTIONAL_HEADER_FIELDS
                   if getattr(portable, key) is not None} | release_metadata(release)
        root_gpl = _text(validated_local_root(application_root()), 'LICENSE')
        files = {'plugin.json': _json(manifest), 'profiles.json': _json({'schema_version': 1, 'profiles': [profile_to_dict(portable)]}),
                 'profile-catalog.json': _json({'schema_version': 1, 'profiles': [catalog]}),
                 'LICENSE': notices['LICENSE'], 'GENERATED-GPL-3.0.md': root_gpl}
        notice_map = []
        for name, raw in sorted(notices.items()):
            if name == 'LICENSE':
                continue
            target = 'source-notices/' + sha256(name.encode('utf-8')).hexdigest()[:24] + '.md'
            files[target] = raw
            notice_map.append((name, target, sha256(raw).hexdigest()))
        lines = ['# Shared game profile', '',
                 'Only one selected recipe is included. Install this ZIP through the existing plugin ZIP preview; it installs disabled. Enable it and the separately installed required providers to use it.', '',
                 'No game assets, provider implementation, host/plugin settings, account state, credentials or database are bundled.', '',
                 '## Identity and exact edition', '',
                 'Original profile identity: ' + json.dumps(original, ensure_ascii=False),
                 'Portable profile identity: ' + json.dumps(portable.profile_id, ensure_ascii=False),
                 'Original owner package/version: ' + json.dumps([owner['id'], owner['version']], ensure_ascii=False),
                 'Recipe version/source hashes/codec IDs/configuration are retained. Only the profile namespace is remapped for this one-profile data package.', '',
                 '## Required providers', '',
                 'Exact codec contract pins remain in profiles.json. The package versions below were observed on the exporting installation; they are not inferred minimum compatible versions.', '',
                 '| Provider | Observed package version | Required codec contract |', '| --- | --- | --- |']
        for identity, version in sorted(contracts):
            provider = identity.split(':', 1)[0]
            lines.append('| ' + provider + ' | ' + provider_versions.get(provider, 'not installed') + ' | ' + identity + ' ' + version + ' |')
        lines += ['', '## Source terms and provenance', '',
                  'LICENSE is the original owner license, retained verbatim. All retained source notices below are byte-exact. Original recipe data retains those terms; it is not relabeled. The exporter-generated wrapper/README is GPL-3.0-only; its full text is GENERATED-GPL-3.0.md. This grants no rights to original game assets.', '',
                  'Generated manifest, catalog, one-profile bundle and README: Copyright ScriptNeko contributors; SPDX-License-Identifier: GPL-3.0-only for the generated wrapper. Embedded original recipe fields retain the source terms above.', '',
                  '| Original notice path | Exported notice | SHA-256 |', '| --- | --- | --- |']
        for name, target, digest in notice_map:
            lines.append('| ' + json.dumps(name, ensure_ascii=False).replace('|', '\\|') + ' | ' + target + ' | ' + digest + ' |')
        files['README.md'] = ('\n'.join(lines) + '\n').encode('utf-8')
        payload = source_archive(package_id, dict(sorted(files.items())))
        with tempfile.TemporaryDirectory(prefix='scriptneko-profile-source-') as temporary:
            target = Path(temporary) / 'preview'
            checked = inspect_archive(payload, target)
            index = read_profile_catalog({'path': target, 'manifest': manifest})
            if (checked != manifest or read_profile_bundle(target, manifest) != (portable,)
                    or index != {portable.profile_id: catalog}):
                raise ValueError('Shared source ZIP differs after normal preview validation')
        return payload, package_id + '-' + portable.version + '.zip'
    except (ValueError, OSError, KeyError, TypeError, UnicodeError, RecursionError, OverflowError):
        raise ProjectError('unavailable', 'This profile cannot be shared as a portable source ZIP; check its recipe and source notices') from None
