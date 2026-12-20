"""Generate/check descriptive profile catalogs from trusted registration code.

Developer-only: executes setup via an isolated manager with empty configuration
and temporary plugin state. Never use this for HTTP listing or app startup.
No providers, operations, startup callbacks, games, or user data are invoked.
"""
import argparse
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from plugin_manager import PluginManager
from scriptneko.game_assets.catalog import (HEADER_FIELDS, OPTIONAL_HEADER_FIELDS, RELEASE_FIELDS,
                                           ProfileCatalogError, read_profile_catalog)
from scriptneko.game_library.paths import open_readonly, validated_local_root


def registered_headers(context):
    """Project actual registrations to the single descriptive schema."""
    return {'schema_version': 1, 'profiles': [
        {key: getattr(profile, key) for key in HEADER_FIELDS + OPTIONAL_HEADER_FIELDS
         if getattr(profile, key) is not None}
        for _, profile in sorted(context.game_profiles.items())]}


def run(root, *, write=False, only=None):
    errors, plugins, profiles = [], 0, 0
    with tempfile.TemporaryDirectory(prefix='scriptneko-profile-catalogs-') as temporary:
        manager = PluginManager(root, config_getter=lambda: {},
                                data_root=Path(temporary) / 'plugin_data')
        try:
            if manager.discovery_errors:
                errors.extend('Invalid plugin manifest: ' + item['directory']
                              for item in manager.discovery_errors)
            selected = set(only or ())
            if selected - set(manager.records):
                errors.append('Unknown selected plugin')
            for pid, record in sorted(manager.records.items()):
                manifest = record['manifest']
                if not manifest.get('game_profiles') or selected and pid not in selected:
                    continue
                plugins += 1
                if 'game_profile_catalog' not in manifest:
                    if 'game_profiles_file' in manifest:
                        try:
                            profiles += len(read_profile_catalog(record))
                        except ProfileCatalogError:
                            errors.append(f'{pid}: game profile data validation failed')
                        continue
                    errors.append(f'{pid}: declare game_profile_catalog and min_sdk 2.19.0 first')
                    continue
                try:
                    generated = registered_headers(manager.load(pid))
                    profiles += len(generated['profiles'])
                    if write:
                        try:
                            previous = read_profile_catalog(record, require_manifest=False) or {}
                        except ProfileCatalogError:
                            previous = {}
                        for header in generated['profiles']:
                            old = previous.get(header['profile_id'], {})
                            if old.get('version') == header['version']:
                                keys = (*RELEASE_FIELDS, 'superseded_for_detection_by')
                                header.update({key: old[key] for key in keys if key in old})
                        # Check ancestors using the same pinned path boundary.
                        # Existing catalog files are validated before replacement;
                        # first generation also checks its parent without links.
                        destination = record['path'] / manifest['game_profile_catalog']
                        validated_local_root(destination.parent)
                        if destination.exists() or destination.is_symlink():
                            with open_readonly(record['path'], manifest['game_profile_catalog']):
                                pass
                        destination.write_text(json.dumps(generated, ensure_ascii=False, indent=2) + '\n',
                                               encoding='utf-8')
                    indexed = read_profile_catalog(record)
                    core = None if indexed is None else {identity: {key: item[key] for key in HEADER_FIELDS + OPTIONAL_HEADER_FIELDS if key in item}
                                                        for identity, item in indexed.items()}
                    if core != {item['profile_id']: {key: item[key] for key in HEADER_FIELDS + OPTIONAL_HEADER_FIELDS if key in item}
                                for item in generated['profiles']}:
                        errors.append(f'{pid}: catalog differs from registered profiles; regenerate it')
                except Exception:
                    errors.append(f'{pid}: catalog generation or validation failed')
        finally:
            if manager.shutdown():
                errors.append('Plugin cleanup failed')
    return {'plugins': plugins, 'profiles': profiles, 'errors': errors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT / 'plugins')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--write', action='store_true')
    parser.add_argument('--plugin', action='append', help='Only selected plugin IDs; repeatable')
    args = parser.parse_args()
    if not args.root.is_dir():
        parser.error('--root must be an existing trusted plugin collection')
    result = run(args.root, write=args.write, only=args.plugin)
    for error in result['errors']:
        print('ERROR ' + error, file=sys.stderr)
    print(f"{result['plugins']} plugins; {result['profiles']} profiles; {len(result['errors'])} errors")
    return int(bool(result['errors']))


if __name__ == '__main__':
    raise SystemExit(main())
