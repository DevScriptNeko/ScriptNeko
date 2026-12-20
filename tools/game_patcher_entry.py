"""Frozen installer entry point; optional explicit CLI is useful for release QA."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='ScriptNeko offline game patch installer')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--verify', metavar='PACKAGE', type=Path)
    modes.add_argument('--apply', action='store_true')
    modes.add_argument('--restore', action='store_true')
    modes.add_argument('--recover', action='store_true')
    modes.add_argument('--extract-source', metavar='NEW_ZIP', type=Path)
    parser.add_argument('--package', type=Path)
    parser.add_argument('--game', type=Path)
    parser.add_argument('--backup', action='store_true')
    parser.add_argument('--receipt', type=Path)
    args = parser.parse_args(argv)
    cli = bool(args.verify or args.apply or args.restore or args.recover or args.extract_source)
    if not cli:
        if args.package or args.game or args.backup or args.receipt:
            parser.error('Explicit --verify, --apply, --restore or --recover is required for CLI options')
        from scriptneko.game_patches.runtime_gui import run_gui
        package_dir = Path(sys.executable) if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
        return run_gui(package_dir)
    if args.extract_source:
        if args.package or args.game or args.backup:
            parser.error('--extract-source accepts a new output ZIP and optional --receipt only')
    elif args.verify:
        if args.package or args.game or args.backup:
            parser.error('--verify accepts its package path and optional --receipt only')
    elif not args.package or not args.game:
        parser.error('--apply, --restore and --recover require explicit --package and --game')
    elif args.backup and not args.apply:
        parser.error('--backup is an --apply option')
    try:
        if args.extract_source:
            from scriptneko.game_patches.source_delivery import save_source
            result = {'source_saved': True, **save_source(args.extract_source)}
        else:
            from scriptneko.game_patches.reader import load_release, verify_file
            from scriptneko.game_patches.install import install_release, restore_originals, recover_release
        if args.verify:
            manifest = load_release(args.verify)
            for item in manifest['files']:
                payload = item['payload']
                if payload is not None:
                    verify_file(args.verify, payload['path'], {key: payload[key] for key in ('size', 'sha256')})
            for item in manifest.get('extras', []):
                payload = item['payload']
                verify_file(args.verify, payload['path'], {key: payload[key] for key in ('size', 'sha256')})
            result = {'verified': True, 'runtime_version': manifest.get('runtime_version')}
        elif args.apply:
            result = install_release(args.package, args.game, backup=args.backup)
        elif args.restore:
            result = restore_originals(args.package, args.game)
        elif args.recover:
            result = recover_release(args.package, args.game)
        receipt = {'ok': True, 'result': result}
        code = 0
    except Exception as error:
        value = getattr(error, 'code', 'unavailable')
        # Only stable codes are public; never leak a machine path/exception.
        if not isinstance(value, str) or not value.replace('_', '').isalnum() or len(value) > 80:
            value = 'unavailable'
        receipt = {'ok': False, 'error': value}
        code = 1
    text = json.dumps(receipt, ensure_ascii=False, sort_keys=True)
    if args.receipt:
        # This destination comes solely from an explicit local CLI argument.
        with args.receipt.open('x', encoding='utf-8') as output:
            output.write(text + '\n')
    if sys.stdout is not None:
        print(text)
    return code


if __name__ == '__main__':
    raise SystemExit(main())
