"""Offline review and explicit assignment of captured historical avatars."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from sqlite3 import Error as DatabaseError

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
from scriptneko import create_app
from scriptneko.adapters.persistence.avatar_adoption import AvatarImports
from scriptneko.adapters.persistence.speakers import SpeakersRepository
from scriptneko.adapters.speaker_avatars import destination
from scriptneko.bootstrap.avatar_migration import inventory, plans, finish, valid_image
from scriptneko.bootstrap.character_portraits import adopt_resolved_portrait
from scriptneko.adapters.persistence.project_enrichment import EnrichmentWork
from functools import partial
from scriptneko.paths import within
from scriptneko.services.speakers import speaker_id


def report(runtime):
    with runtime.project_work() as work:
        rows = [dict(row) for row in work.connection.execute('SELECT * FROM avatar_imports ORDER BY id')]
    return [dict(import_id=row['id'], project_id=row['project_id'], source=row['source_name'],
                 state=row['state'], issue=row['issue'], speaker_id=speaker_id(row['speaker']) if row['speaker'] is not None else None,
                 evidence=json.loads(row['evidence'])) for row in rows]


def selected(work, identity):
    repo = AvatarImports(work.connection)
    row = repo.get(identity)
    if row is None or row['state'] != 'blocked':
        raise ValueError('Select a blocked import')
    project = work.projects.get(row['project_id'])
    if not project:
        raise ValueError('Project is not active')
    return repo, row, project


def assign(runtime, identity, target_id, *, keep=False):
    with runtime.project_work() as work:
        _, row, project = selected(work, identity)
        names = SpeakersRepository(work.connection).names(project.id)
        name = next((name for name in names if speaker_id(name) == target_id), None)
        if name is None or not row['source_name']:
            raise ValueError('Choose a current speaker for a captured source')
    root = within(runtime.paths.projects, project.folder, 'postacie')
    target = destination(root, name)
    data = valid_image(target if keep else within(root, row['source_name']))
    digest = sha256(data).hexdigest()
    if not keep and target.exists() and sha256(valid_image(target)).hexdigest() != digest:
        raise ValueError('A different current avatar exists; keep it or use the avatar editor')
    with runtime.project_work(write=True) as work:
        repo, current, current_project = selected(work, identity)
        if current != row or current_project != project or name not in SpeakersRepository(work.connection).names(project.id):
            raise ValueError('Import or speakers changed')
        repo.assign(identity, name, digest)
        if keep:
            repo.transition(identity, 'kept', action='keep_current')
        work.commit()
    if not keep:
        finish(runtime.project_work, runtime.paths.projects, identity)
    adopt_resolved_portrait(partial(EnrichmentWork, runtime.paths.database), runtime.paths.projects,
                           project.id, name, import_id=identity)


def ignore(runtime, identity):
    with runtime.project_work(write=True) as work:
        repo, _, _ = selected(work, identity)
        repo.transition(identity, 'ignored', action='explicit_ignore')
        work.commit()


def scan(runtime, project_id):
    with runtime.project_work() as work:
        project = work.projects.get(project_id)
        if not project:
            raise ValueError('Project not found')
        names = SpeakersRepository(work.connection).names(project.id)
    directory = within(runtime.paths.projects, project.folder)
    found = inventory(directory)
    prepared = plans(directory, names, found)
    with runtime.project_work(write=True) as work:
        if work.projects.get(project_id) != project or SpeakersRepository(work.connection).names(project.id) != names:
            raise ValueError('Project speakers changed')
        if inventory(directory) != found:
            raise ValueError('Avatar sources changed')
        repo = AvatarImports(work.connection)
        for source, evidence, state, issue, name, digest in prepared:
            repo.capture(project_id, source, evidence, state, issue, name, digest)
        pending = [row[0] for row in work.connection.execute("SELECT id FROM avatar_imports WHERE project_id=? AND state='pending'", (project_id,))]
        work.commit()
    for identity in pending:
        finish(runtime.project_work, runtime.paths.projects, identity)
        with runtime.project_work() as work:
            completed = AvatarImports(work.connection).get(identity)
        if completed and completed['state'] in {'published', 'kept'}:
            adopt_resolved_portrait(partial(EnrichmentWork, runtime.paths.database), runtime.paths.projects,
                                   project_id, completed['speaker'], import_id=identity)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', required=True)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('report')
    command = commands.add_parser('scan')
    command.add_argument('--project-id', required=True)
    for name in ('assign', 'keep-current', 'ignore'):
        command = commands.add_parser(name)
        command.add_argument('--import-id', type=int, required=True)
        if name != 'ignore':
            command.add_argument('--speaker-id', required=True)
    args = parser.parse_args(argv)
    runtime = None
    try:
        if not (Path(args.data_dir).expanduser() / 'translator.db').is_file():
            raise ValueError('Choose an existing installation')
        runtime = create_app(args.data_dir, environ={}).extensions['scriptneko']
        if args.command == 'scan':
            scan(runtime, args.project_id)
        elif args.command == 'ignore':
            ignore(runtime, args.import_id)
        elif args.command != 'report':
            assign(runtime, args.import_id, args.speaker_id, keep=args.command == 'keep-current')
        result = report(runtime)
        print(json.dumps(result, ensure_ascii=True, indent=2))
        return 2 if args.command != 'report' and any(row['state'] == 'blocked' and (
            row['project_id'] == args.project_id if args.command == 'scan' else row['import_id'] == args.import_id
        ) for row in result) else 0
    except (OSError, ValueError, RuntimeError, DatabaseError):
        parser.exit(1, 'Avatar migration failed. Stop the server, check the selected data directory and IDs, and review the report.\n')
    finally:
        if runtime:
            runtime.close()


if __name__ == '__main__':
    raise SystemExit(main())
