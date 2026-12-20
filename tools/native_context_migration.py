"""Offline workspace 1 adoption. Portable 3 requires a fresh native import.

Stop the host first. This tool starts no application or provider/queue workers;
only explicitly registered trusted native codecs run during reinspection.
"""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]

from scriptneko.bootstrap.locking import DataDirectoryBusy
from scriptneko.bootstrap.native_context_migration import (
    NativeContextMigrationError, OfflineNativeContextMigration,
)
from scriptneko.game_assets import GameAssetError, GameAssetRegistry
from scriptneko.formats import FormatError
from scriptneko.formats.builtins import default_registry
from scriptneko.adapters.integrity_json import read_evidence
from scriptneko.paths import within
from scriptneko.sdk import PluginError
from plugin_manager import PluginManager


def _execute(args):
    directory = Path(args.data_dir).absolute()
    with OfflineNativeContextMigration(directory) as migration:
        config = within(directory, 'config.json')
        if config.exists():
            with config.open('rb') as stream:
                raw = stream.read(4 * 1024**2 + 1)
            if len(raw) > 4 * 1024**2:
                raise NativeContextMigrationError('limit', 'Installation configuration exceeds its budget')
            configuration = read_evidence(raw)
            if type(configuration) is not dict:
                raise NativeContextMigrationError('invalid', 'Installation configuration is invalid')
        else:
            configuration = {}
        # Code comes only from the selected release, never from data/ZIP inputs.
        # Setup and shutdown both remain inside this single installation lease.
        manager = PluginManager(ROOT / 'plugins', lambda: configuration)
        try:
            registry, formats = GameAssetRegistry(), default_registry()
            manager.register_game_assets(registry)
            manager.register_formats(formats)
            if args.command == 'plan':
                return migration.plan(args.project_id, registry=registry)
            if args.command == 'migrate':
                return migration.migrate(args.project_id, args.operation_id, registry=registry, formats=formats)
            return migration.recover(args.operation_id, registry=registry, formats=formats)
        finally:
            manager.shutdown()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', required=True)
    commands = parser.add_subparsers(dest='command', required=True)
    plan = commands.add_parser('plan', help='Validate original upload intent; never infer languages')
    plan.add_argument('--project-id', required=True)
    apply = commands.add_parser('migrate', help='Create a new baseline and atomically change its binding')
    apply.add_argument('--project-id', required=True)
    apply.add_argument('--operation-id', required=True)
    recover = commands.add_parser('recover', help='Explicitly finish one retained migration journal')
    recover.add_argument('--operation-id', required=True)
    args = parser.parse_args(argv)
    try:
        result = _execute(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except DataDirectoryBusy:
        print(json.dumps({'error': 'busy', 'message': 'Stop the host and other maintenance tools first.'}))
        return 2
    except (NativeContextMigrationError, GameAssetError, FormatError, PluginError,
            OSError, ValueError, RuntimeError, sqlite3.Error) as error:
        # Codec exception text may contain source dialogue or private settings.
        print(json.dumps({'error': getattr(error, 'code', 'unavailable'),
                          'message': 'Native context migration refused. Retain the journal and original files; use a new native import when original intent cannot be proved.'}))
        return 1

if __name__ == '__main__':
    raise SystemExit(main())
