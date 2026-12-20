"""Offline review of captured queue evidence. Never calls a translation provider."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
from scriptneko import create_app
from scriptneko.adapters.persistence.queue_baselines import BaselinesRepository
from scriptneko.bootstrap.queue_migration import capture


def resolve(runtime, project_id, key, *, retry=False):
    with runtime.edit_work(write=True) as work:
        repo = BaselinesRepository(work.connection)
        value = repo.get(project_id, key)
        project = work.connection.execute('SELECT * FROM projects WHERE id=? AND metadata IS NOT NULL',
                                          (project_id,)).fetchone()
        if not value or not project:
            raise ValueError('Captured file not found')
        if retry:
            value.update(released=True, resolution='confirmed_retranslation')
        else:
            # Reconcile current DB/source using captured IDs, never reread sidecars.
            markers = {'progress': ('captured', json.dumps(value['requested']).encode())}
            if 'done' in value['evidence']:
                markers['done'] = ('captured', b'')
            current = capture(runtime, work, project, key, markers)
            current['evidence'] = value['evidence']
            current['issues'] = sorted(set(current['issues']) | (set(value['issues']) &
                                      {'case_collision', 'invalid_progress', 'oversized_progress'}))
            current['resolution'] = 'reconciled'
            value = current
        repo.save(project_id, key, value)
        work.commit()
        return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', required=True)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('report')
    for name in ('reconcile', 'release'):
        command = commands.add_parser(name)
        command.add_argument('--project-id', required=True)
        command.add_argument('--file-key', required=True)
        if name == 'release':
            command.add_argument('--confirm-retranslation', required=True, action='store_true')
    args = parser.parse_args(argv)
    runtime = None
    try:
        runtime = create_app(args.data_dir, environ={}).extensions['scriptneko']
        if args.command == 'report':
            with runtime.edit_work() as work:
                rows = BaselinesRepository(work.connection).report()
            result = [dict(project_id=row['project_id'], file_key=row['file_key'], total=row['total'],
                           completed_units=len(row['completed']), issues=row['issues'],
                           released=row.get('released', False), evidence=row['evidence']) for row in rows]
        else:
            result = resolve(runtime, args.project_id, args.file_key, retry=args.command == 'release')
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, RuntimeError):
        parser.exit(1, 'Queue migration operation failed. Stop the server and check the selected directory and file identity.\n')
    finally:
        if runtime:
            runtime.close()


if __name__ == '__main__':
    main()
