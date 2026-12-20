"""Offline backup/verify/restore for a source installation; never edits live data."""
import argparse
import json
from pathlib import Path
import sys
import sqlite3
import subprocess
import os
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'src')]
from scriptneko.platform_requirements import require_supported_runtime

require_supported_runtime()
from scriptneko.bootstrap.recovery import create_backup, verify_backup, restore_backup, prepare_upgrade
from scriptneko.bootstrap.locking import DataDirectoryBusy
from scriptneko.bootstrap.settings import DataPaths
from source_snapshot import installed_source_files

# A cold Windows launch after restoring thousands of verified files can
# outlast the normal server startup window. Bound only this isolated migration
# check. This does not change application startup or interactive request timeouts.
CANDIDATE_TIMEOUT_SECONDS = 600


def data_directory(value):
    """Offline tools require an explicit path, normalized like the launcher."""
    return DataPaths.select(value, environ={}).root


def validate_candidate(code, data):
    # -I ignores PYTHONPATH and user-site packages. This interpreter must come
    # from the candidate's locked environment (uv run --locked ...). Explicit
    # -B preserves release bytes because isolation discards PYTHON* settings.
    program = """
import sys
from pathlib import Path
root = Path(sys.argv[1])
sys.path[:0] = [str(root / 'src'), str(root)]
from scriptneko import create_app
app = create_app(sys.argv[2], environ={})
runtime = app.extensions['scriptneko']
try:
    for pid, settings in runtime.config.get('PLUGINS', {}).items():
        if settings.get('enabled') is True and pid not in runtime.plugins.records:
            raise RuntimeError('An enabled extension is missing from the candidate')
    with runtime.context():
        for pid in runtime.plugins.records:
            if runtime.plugins.enabled(pid):
                runtime.plugins.load(pid)
                if runtime.plugins.records[pid]['error']:
                    raise RuntimeError('An enabled extension failed candidate validation')
    if runtime.config.get('UI_TEMPLATE', 'neko') not in runtime.appearance.templates:
        raise RuntimeError('Selected appearance is missing from the candidate')
finally:
    runtime.close()
"""
    environment = {k: v for k, v in os.environ.items() if not k.startswith(('SCRIPTNEKO_', 'PYTHON'))}
    result = subprocess.run([sys.executable, '-I', '-B', '-c', program, str(code), str(data)],
                            env=environment, cwd=code, capture_output=True, timeout=CANDIDATE_TIMEOUT_SECONDS)
    if result.returncode:
        raise RuntimeError('Candidate validation failed')


def main(argv=None):
    require_supported_runtime()
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    backup = commands.add_parser('backup', help='Stop the server and native clients before backup')
    backup.add_argument('--data-dir', required=True, type=data_directory)
    backup.add_argument('--output', required=True, type=Path)
    verify = commands.add_parser('verify')
    verify.add_argument('archive', type=Path)
    restore = commands.add_parser('restore')
    restore.add_argument('archive', type=Path)
    restore.add_argument('--to', required=True, type=Path)
    upgrade = commands.add_parser('upgrade', help='Prepare an upgraded copy using this code and its locked environment')
    upgrade.add_argument('archive', type=Path)
    upgrade.add_argument('--to', required=True, type=Path)
    diagnose = commands.add_parser('diagnose', help='Output an allowlisted support report; no logs or configuration')
    diagnose.add_argument('--data-dir', required=True, type=data_directory)
    diagnose.add_argument('--output', type=Path)
    check = commands.add_parser('preflight', help='Back up a stopped installation and inspect project identity without migrating it')
    check.add_argument('--data-dir', required=True, type=data_directory)
    check.add_argument('--backup', required=True, type=Path)
    check.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == 'preflight' and args.output:
            if args.output.exists() or args.output.is_symlink():
                raise FileExistsError('Report already exists')
            if args.output.resolve().is_relative_to(args.data_dir.resolve()):
                raise ValueError('Report must be outside the data directory')
        if args.command == 'backup':
            files = {p.relative_to(ROOT).as_posix(): p for p in installed_source_files(ROOT)}
            version = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['project']['version']
            result = create_backup(args.data_dir, args.output, code_files=files, version=version)
        elif args.command == 'verify':
            result = verify_backup(args.archive)
        elif args.command == 'restore':
            result = restore_backup(args.archive, args.to)
        elif args.command == 'upgrade':
            files = {p.relative_to(ROOT).as_posix(): p for p in installed_source_files(ROOT)}
            result = prepare_upgrade(args.archive, args.to, code_files=files, validate=validate_candidate)
        elif args.command == 'preflight':
            from scriptneko.bootstrap.project_preflight import preflight, publish_report
            files = {p.relative_to(ROOT).as_posix(): p for p in installed_source_files(ROOT)}
            version = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['project']['version']
            result = preflight(args.data_dir, args.backup, code_files=files, version=version)
            if args.output:
                publish_report(result, args.output)
        else:
            from scriptneko.adapters.diagnostics import report
            result = report(args.data_dir)
            if args.output:
                with args.output.open('x', encoding='utf-8') as out:
                    json.dump(result, out, indent=2)
    except DataDirectoryBusy as exc:
        parser.exit(1, str(exc) + '\n')
    except subprocess.TimeoutExpired:
        parser.exit(1, f'Candidate validation exceeded {CANDIDATE_TIMEOUT_SECONDS} seconds. '
                    'The original data and backup were not replaced.\n')
    except (OSError, ValueError, RuntimeError, KeyError, zipfile.BadZipFile, sqlite3.DatabaseError):
        # Exception messages can contain a project path or a plugin secret.
        parser.exit(1, 'Operation failed: stop the installation, check paths, free space and archive integrity. No live data was replaced.\n')
    print(json.dumps(result, ensure_ascii=False))
    return 2 if args.command == 'preflight' and not result['ready'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
