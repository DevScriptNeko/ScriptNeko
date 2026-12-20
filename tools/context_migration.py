"""Offline review and explicit retry of historical project-context adoption."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
from scriptneko import create_app
from scriptneko.bootstrap.context_migration import import_project, is_current


def report(runtime):
    with runtime.project_work() as work:
        attempts = {row['project_id']: row for row in work.connection.execute(
            '''SELECT * FROM context_import_attempts WHERE id IN
               (SELECT MAX(id) FROM context_import_attempts GROUP BY project_id)''')}
        result = []
        for project in work.projects.list(None, -1, 0)[0]:
            attempt = attempts.get(project.id)
            evidence = json.loads(attempt['evidence']) if attempt else {}
            current = is_current(project)
            conflicts = sum(len(state['conflicts']) for state in project.metadata['_glossaries']['pairs'].values()) if current else 0
            result.append(dict(project_id=project.id, ready=current, translation_conflicts=conflicts,
                               attempt_id=attempt['id'] if attempt else None,
                               issues=json.loads(attempt['issues']) if attempt else [],
                               files=evidence.get('files', {})))
        return result


def retry(runtime, project_id):
    with runtime.project_work(write=True) as work:
        project = work.projects.get(project_id)
        if not project:
            raise ValueError('Project not found')
        if is_current(project):
            raise ValueError('Project context is already current; use the configuration editor')
        issues = import_project(work, runtime.paths.projects, project)
        work.commit()
        return dict(project_id=project_id, ready=not issues, issues=issues)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', required=True)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('report')
    command = commands.add_parser('retry')
    command.add_argument('--project-id', required=True)
    args = parser.parse_args(argv)
    runtime = None
    try:
        runtime = create_app(args.data_dir, environ={}).extensions['scriptneko']
        result = report(runtime) if args.command == 'report' else retry(runtime, args.project_id)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.command == 'retry' and not result['ready']:
            return 2
        return 0
    except (OSError, ValueError, RuntimeError):
        parser.exit(1, 'Context migration operation failed. Stop the server, check the directory and project ID, and inspect the report.\n')
    finally:
        if runtime:
            runtime.close()


if __name__ == '__main__':
    raise SystemExit(main())
