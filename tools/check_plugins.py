"""Validate local plugins without Flask, DB access or executing entrypoints.

Usage: python tools/check_plugins.py [--root PATH] [--load]
--load additionally runs trusted setup callbacks and cleanup, never providers.
"""
import argparse
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plugin_manager import PluginManager
from scriptneko.sdk import PluginError
from scriptneko.game_assets.catalog import ProfileCatalogError, read_profile_catalog


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path)
    parser.add_argument('--load', action='store_true', help='Execute trusted setup and cleanup callbacks')
    args = parser.parse_args()
    if args.root is not None and not args.root.is_dir():
        parser.error('--root must be an existing plugin collection directory')
    import tempfile
    temporary = tempfile.TemporaryDirectory(prefix='scriptneko-plugin-check-')
    registry = PluginManager(args.root, data_root=Path(temporary.name) / 'plugin_data')
    errors = list(registry.discovery_errors)
    for pid, record in registry.records.items():
        try:
            read_profile_catalog(record)
        except ProfileCatalogError:
            errors.append({'directory': pid, 'error': 'Invalid game profile catalog'})
        if args.load:
            try: registry.load(pid)
            except PluginError as exc: errors.append({'directory':pid,'error':str(exc)})
        print(f'{pid}: API {record["manifest"]["api_version"]}, version {record["manifest"]["version"]}')
    if args.load:
        errors.extend({'directory':'cleanup','error':message} for message in registry.shutdown())
    for error in errors: print(f'ERROR {error["directory"]}: {error["error"]}',file=sys.stderr)
    print(f'{len(registry.records)} manifests accepted; {len(errors)} errors')
    temporary.cleanup()
    return int(bool(errors))


if __name__ == '__main__': raise SystemExit(main())
