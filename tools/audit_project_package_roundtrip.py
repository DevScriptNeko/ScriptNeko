"""Audit a live project's portable roundtrip through disposable host installations.

The live database is opened with SQLite mode=ro and backed up. Migration,
coordinator mutations, decoding, and publication touch only temporary copies.
Only portable archives and a content-free hash/count report remain on success.
No application factory, plugin code, provider, or external service is started.
"""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

REPOSITORY = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPOSITORY), str(REPOSITORY / 'src')]

from plugin_manager import PluginManager
from scriptneko.adapters.persistence.migrations import migrate
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.adapters.project_package_transfers import ProjectPackageTransfers
from scriptneko.adapters.recipe_storage import STORAGE_VERSION, digest, encoded
from scriptneko.adapters.recipe_store import RecipeStore
from scriptneko.project_packages.archive import json_bytes
from scriptneko.project_packages.schema import BY_NAME, FOREIGN_KEYS


class DeferredExecutor:
    def __init__(self):
        self.pending = []

    def submit(self, callback, *arguments):
        self.pending.append((callback, arguments))
        return Mock()

    def drain(self):
        while self.pending:
            callback, arguments = self.pending.pop(0)
            callback(*arguments)


def installation(root, *, database=None):
    """Small offline host; only local package and recipe publication is installed."""
    root = Path(root)
    root.mkdir(exist_ok=True)
    projects, recipes = root / 'projects', root / 'recipes'
    projects.mkdir(exist_ok=True)
    recipes.mkdir(exist_ok=True)
    (recipes / '.recipe-store-version').write_bytes((str(STORAGE_VERSION) + '\n').encode('ascii'))
    database = database or root / 'host.sqlite'
    if not Path(database).exists():
        migrate(database)
        with connect(database) as connection:
            for identity, role, active in ((99, 'admin', 1), (100, 'translator', 1), (101, 'admin', 1), (102, 'translator', 0)):
                connection.execute('INSERT INTO translator_users(id,username,password_hash,role,is_active) VALUES (?,?,?,?,?)',
                                   (identity, 'local-' + str(identity), 'inert-audit-password', role, active))
            connection.commit()
    executor = DeferredExecutor()
    registry = Mock()
    runtime = SimpleNamespace(paths=SimpleNamespace(root=root, database=database, projects=projects),
        executor=lambda workers: executor, config={'default_project_prompt': 'Inherited instructions'},
        plugins=PluginManager(root / 'empty-plugins', data_root=root / 'plugin-state'),
        templates=SimpleNamespace(registry=registry, load_definitions=Mock()),
        closing=Event(), error_logger=Mock(), recipe_store=RecipeStore(recipes, registry))
    runtime.project_packages = ProjectPackageTransfers(runtime)
    return runtime, executor


def fingerprint(value):
    return sha256(json_bytes(value)).hexdigest()


def tree_files(root):
    result = {}
    for path in root.rglob('*'):
        if path.is_symlink() or path.is_junction():
            raise RuntimeError('A linked source file prevents a bounded read-only audit')
        if path.is_file():
            result[path.relative_to(root).as_posix()] = dict(size=path.stat().st_size,
                sha256=sha256(path.read_bytes()).hexdigest())
    return result


def section_hash(rows):
    result = sha256()
    for raw in sorted(json_bytes(row) for row in rows):
        result.update(raw)
    return result.hexdigest()


def reverse_context(imported):
    maps = {table: {target: source for source, target in mapping.items()}
            for table, mapping in imported.id_maps.items()}
    maps['participants'] = {'person:' + target: source
        for source, target in imported.participants.items()}
    return maps


def normalized_context(value, maps, project_id, folder):
    value = deepcopy(value)
    value.update(project_id=project_id, folder=folder)
    for field, table in (('document_id', 'documents'), ('entry_id', 'translator_editor_entries')):
        if value.get(field) is not None:
            value[field] = maps.get(table, {}).get(value[field], value[field])
    return value


def normalized_row(table, original, package, maps, project_id, folder):
    row = deepcopy(original)
    spec = BY_NAME[table]
    if 'id' in row:
        row['id'] = maps.get(table, {}).get(row['id'], row['id'])
    if 'project_id' in row:
        row['project_id'] = project_id
    if 'project_folder' in row:
        row['project_folder'] = folder
    for field, target in FOREIGN_KEYS.items():
        if row.get(field) is not None:
            row[field] = maps.get(target, {}).get(row[field], row[field])
    if 'group_id' in row:
        target = 'translator_chat_groups' if table.startswith('translator_chat_') else 'translator_editor_file_groups'
        row['group_id'] = maps.get(target, {}).get(row['group_id'], row['group_id'])
    for field in spec.actors:
        row[field] = maps.get('participants', {}).get(row[field], row[field])
    for field in spec.blob_fields:
        if row[field] is not None:
            descriptor = package.files[row[field]['asset']]
            row[field] = {key: descriptor[key] for key in ('size', 'sha256')}
    if table == 'translator_tasks':
        row['context_snapshot'] = normalized_context(row['context_snapshot'], maps, project_id, folder)
    elif table == 'document_baselines':
        revisions = row['snapshot']['revisions']
        row['snapshot']['revisions'] = {str(maps.get('translator_editor_entries', {}).get(int(key), int(key))): value
                                        for key, value in revisions.items()}
    elif table == 'project_enrichment_provenance':
        baseline = {}
        for key, value in row['baseline'].items():
            parts = key.split(':')
            if parts[0] in ('character', 'portrait') and len(parts) > 1:
                parts[1] = maps.get('characters', {}).get(parts[1], parts[1])
            elif len(parts) > 2 and parts[:2] in (['asset_source', 'character'], ['asset_source', 'portrait']):
                parts[2] = maps.get('characters', {}).get(parts[2], parts[2])
            baseline[':'.join(parts)] = value
        row['baseline'] = baseline
    elif table == 'task_activity':
        changes = row['changes']
        if isinstance(changes, dict):
            for field in ('context', 'context_snapshot'):
                if isinstance(changes.get(field), dict) and changes[field].get('version') == 1 and 'project_id' in changes[field]:
                    changes[field] = normalized_context(changes[field], maps, project_id, folder)
            for field, target in (('comment_id', 'translator_task_comments'), ('document_id', 'documents'), ('entry_id', 'translator_editor_entries')):
                if isinstance(changes.get(field), dict):
                    for side in ('before', 'after'):
                        value = changes[field].get(side)
                        if value is not None:
                            changes[field][side] = maps.get(target, {}).get(value, value)
            if isinstance(changes.get('attachment'), dict):
                for value in changes['attachment'].values():
                    if isinstance(value, dict) and value.get('id') is not None:
                        value['id'] = maps.get('task_attachments', {}).get(value['id'], value['id'])
            if isinstance(changes.get('assigned_to'), dict):
                for value in changes['assigned_to'].values():
                    if isinstance(value, dict) and value.get('participant') is not None:
                        value['participant'] = maps.get('participants', {}).get(value['participant'], value['participant'])
    return row


def inventory(package, maps):
    result = []
    for descriptor in package.files.values():
        if descriptor['kind'] not in ('project', 'attachment'):
            continue
        value = {key: descriptor[key] for key in ('kind', 'relative_path', 'size', 'sha256')}
        if descriptor['kind'] == 'attachment':
            value['entry_id'] = maps.get('translator_editor_entries', {}).get(descriptor['entry_id'], descriptor['entry_id'])
        result.append(value)
    return result


def complete(service, executor, actor, identity):
    executor.drain()
    operation = service.get(actor, identity)
    if operation['status'] not in ('completed', 'preview'):
        raise RuntimeError('Coordinator failed: ' + str(operation['error_code']))
    return operation


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', type=Path, required=True)
    parser.add_argument('--project-id', required=True)
    parser.add_argument('--output-root', type=Path, required=True)
    args = parser.parse_args()
    live = args.data_root.resolve()
    output = args.output_root.resolve()
    if output == live or output.is_relative_to(live):
        parser.error('Audit output must be outside the live installation')
    output.mkdir(parents=True, exist_ok=False)
    report = dict(project_id=args.project_id, live_open='SQLite mode=ro backup',
                  no_provider_or_plugin_execution=True, mismatches=[])
    with TemporaryDirectory(prefix='scratch-', dir=output) as temporary:
        scratch = Path(temporary)
        source_root = scratch / 'source'
        source_root.mkdir()
        database = source_root / 'source.sqlite'
        print('Read-only database backup', flush=True)
        with closing(sqlite3.connect((live / 'translator.db').as_uri() + '?mode=ro', uri=True)) as original:
            with closing(sqlite3.connect(database)) as copied:
                original.backup(copied)
        migrate(database)  # Only the disposable backup can be migrated.
        with connect(database) as copied:
            record = copied.execute('SELECT folder,metadata FROM projects WHERE id=?', (args.project_id,)).fetchone()
            if record is None:
                raise RuntimeError('Source project does not exist')
            metadata = json.loads(record['metadata'])
            actor = copied.execute("SELECT id FROM translator_users WHERE role='admin' AND is_active=1 ORDER BY id LIMIT 1").fetchone()[0]
            needed = set(metadata['templates'])
            for row in copied.execute('SELECT snapshot FROM document_baselines WHERE document_id IN (SELECT id FROM documents WHERE project_id=?)', (args.project_id,)):
                needed.add(json.loads(row[0])['recipe_name'])
        source_project = live / 'projects' / record['folder']
        if source_project.resolve().parent != (live / 'projects').resolve():
            raise RuntimeError('Source project folder escapes its owner')
        print('Copy and verify project bytes', flush=True)
        before = tree_files(source_project)
        copied_project = source_root / 'projects' / record['folder']
        shutil.copytree(source_project, copied_project)
        after = tree_files(source_project)
        if before != after or before != tree_files(copied_project):
            raise RuntimeError('Source files changed while copying')
        report['source_files_stable_during_copy'] = True
        report['source_files'] = len(before)
        report['source_bytes'] = sum(value['size'] for value in before.values())
        recipes = source_root / 'recipes'
        recipes.mkdir()
        (recipes / '.recipe-store-version').write_bytes((str(STORAGE_VERSION) + '\n').encode('ascii'))
        definitions = {value['name']: value for value in RecipeStore(live / 'game_templates', Mock()).definitions()}
        for index, name in enumerate(sorted(needed)):
            recipe = definitions[name]
            saved = dict(name=name, revision=digest(recipe), deleted=False, recipe=recipe, creations=[], receipt=None)
            (recipes / ('recipe-' + str(index) + '.json')).write_bytes(encoded(dict(storage_version=STORAGE_VERSION, record=saved)))
        report['excluded_installation_plugin_states'] = 0
        for state in (live / 'plugin_data').glob('*/state.sqlite3'):
            with closing(sqlite3.connect(state.as_uri() + '?mode=ro', uri=True)) as plugin:
                rows = plugin.execute('SELECT scope,data FROM state').fetchall()
                if any(scope == 'project:' + args.project_id and json.loads(data) for scope, data in rows):
                    raise RuntimeError('A project plugin scope requires an explicit registered portable handler')
                report['excluded_installation_plugin_states'] += sum(scope == 'installation' for scope, _ in rows)
        runtime, executor = installation(source_root, database=database)
        service = runtime.project_packages
        print('Coordinator export with chat and inert AI archive', flush=True)
        export_id = uuid4().hex
        service.export(actor, args.project_id, dict(operation_id=export_id, include_chat=True, include_ai_history=True))
        complete(service, executor, actor, export_id)
        first_path = service.content(actor, export_id)[0]
        first = service.engine.preview(first_path)
        destination, executor = installation(scratch / 'destination')
        second_service = destination.project_packages
        print('Coordinator import into an independent installation', flush=True)
        import_id = uuid4().hex
        raw = first_path.read_bytes()
        second_service.upload(99, dict(operation_id=import_id, filename='project.zip', size=len(raw)))
        from scriptneko.adapters.project_package_transfers import PART_BYTES
        for index, offset in enumerate(range(0, len(raw), PART_BYTES)):
            chunk = raw[offset:offset + PART_BYTES]
            second_service.part(99, import_id, index, chunk, sha256(chunk).hexdigest())
        second_service.validate(99, import_id)
        complete(second_service, executor, 99, import_id)
        captured = []
        original_apply = second_service.engine.apply
        def observe_apply(*arguments, **keywords):
            value = original_apply(*arguments, **keywords)
            captured.append(value)
            return value
        second_service.engine.apply = observe_apply
        second_service.apply(99, import_id, {})
        operation = complete(second_service, executor, 99, import_id)
        imported = captured[0]
        clone = operation['result']['project_id']
        report['new_project_identity'] = clone != args.project_id
        if not report['new_project_identity']:
            report['mismatches'].append('project identity reused')
        print('Coordinator re-export and normalized durable comparisons', flush=True)
        export_id = uuid4().hex
        second_service.export(99, clone, dict(operation_id=export_id, include_chat=True, include_ai_history=True))
        complete(second_service, executor, 99, export_id)
        second_path = second_service.content(99, export_id)[0]
        second = second_service.engine.preview(second_path)
        maps = reverse_context(imported)
        report['sections'] = {}
        if set(first.sections) != set(second.sections):
            report['mismatches'].append('section inventory')
        for table in sorted(first.sections):
            old = [normalized_row(table, row, first, {}, args.project_id, record['folder']) for row in first.sections[table]]
            new = [normalized_row(table, row, second, maps, args.project_id, record['folder']) for row in second.sections[table]]
            same = len(old) == len(new) and section_hash(old) == section_hash(new)
            report['sections'][table] = dict(rows=len(old), matched=same, sha256=section_hash(old))
            if not same:
                report['mismatches'].append(table)
        normalized_metadata = deepcopy(second.metadata)
        normalized_metadata['folder'] = first.metadata['folder']
        for character in normalized_metadata['_configuration']['characters']:
            character['id'] = maps['characters'][character['id']]
        for label, expected, actual in (
            ('metadata', first.metadata, normalized_metadata), ('recipes', first.recipes, second.recipes),
            ('extensions', first.extensions, second.extensions),
        ):
            if fingerprint(expected) != fingerprint(actual):
                report['mismatches'].append(label)
        people = deepcopy(second.participants)
        for person in people:
            person['id'] = maps['participants'][person['id']]
        if section_hash(first.participants) != section_hash(people):
            report['mismatches'].append('participants')
        history = deepcopy(second.ai_history)
        for item in history:
            item['participant'] = maps['participants'].get(item['participant'], item['participant'])
        if fingerprint(first.ai_history) != fingerprint(history):
            report['mismatches'].append('inert AI history')
        if section_hash(inventory(first, {})) != section_hash(inventory(second, maps)):
            report['mismatches'].append('source/output/attachment bytes')
        entries = first.sections['translator_editor_entries']
        report['entry_status_counts'] = [dict(value=value, rows=count) for value, count
            in sorted(Counter(row['entry_status'] for row in entries).items(), key=lambda pair: str(pair[0]))]
        report['target_text_counts'] = dict(null=sum(row['target_text'] is None for row in entries),
            empty=sum(row['target_text'] == '' for row in entries),
            nonempty=sum(row['target_text'] not in (None, '') for row in entries))
        report['new_record_ids'] = {table: not ({row['id'] for row in first.sections[table]}
            & {row['id'] for row in second.sections[table]}) for table, spec in BY_NAME.items()
            if 'id' in spec.fields and table in first.sections}
        if not all(report['new_record_ids'].values()):
            report['mismatches'].append('durable record identity reused')
        report['source_and_output_files'] = dict(Counter('output' if value['relative_path'].startswith('output/') else 'source'
            for value in first.files.values() if value['kind'] == 'project'))
        report.update(participants=len(first.participants), ai_history=len(first.ai_history),
                      characters=len(first.metadata['_configuration']['characters']), extensions=len(first.extensions),
                      glossary_pairs={key: dict(terms=len(value['terms']), conflicts=len(value['conflicts']))
                                      for key, value in first.metadata['_glossaries']['pairs'].items()},
                      portable_file_kinds=dict(Counter(value['kind'] for value in first.files.values())),
                      archive_bytes=len(raw), portable_bytes=sum(value['size'] for value in first.files.values()),
                      metadata_sha256=fingerprint(first.metadata), binary_inventory_sha256=section_hash(inventory(first, {})))
        with connect(destination.paths.database) as copied:
            report['foreign_key_check'] = [list(row) for row in copied.execute('PRAGMA foreign_key_check')]
            excluded = ('translator_project_access', 'translator_user_project_roles', 'translator_chat_group_members',
                'translation_jobs', 'translation_batches', 'translation_attempts', 'edit_operations',
                'translator_editor_notifications', 'task_reads')
            report['excluded_live_rows'] = {table: copied.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0] for table in excluded}
            report['destination_accounts'] = copied.execute('SELECT COUNT(*) FROM translator_users').fetchone()[0]
        if report['foreign_key_check'] or any(report['excluded_live_rows'].values()) or report['destination_accounts'] != 4:
            report['mismatches'].append('destination accounts, ACL, queue or relationships')
        shutil.copyfile(first_path, output / 'export.zip')
        shutil.copyfile(second_path, output / 'reexport.zip')
    report['scratch_removed'] = True
    report['limitation'] = 'Database backup and stable file copy are separate read-only snapshots; no cross-process lock on the running live application was taken.'
    (output / 'report.json').write_bytes(json_bytes(report, pretty=True))
    print(json.dumps(dict(output=str(output), matched=not report['mismatches'], rows=sum(value['rows'] for value in report['sections'].values()),
                          ai_history=report['ai_history'], mismatches=report['mismatches']), ensure_ascii=False), flush=True)
    return bool(report['mismatches'])


if __name__ == '__main__':
    raise SystemExit(main())
