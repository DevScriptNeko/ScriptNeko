"""Plan or resume restoration of explicit stages omitted by an archive import.

Planning reads frozen, checkpointed database copies. Application uses the
existing EditService writer, CAS, history, outbox and operation receipts.
It never infers a stage from text or history and never merges old history.
"""
import argparse
from collections import Counter
from contextlib import closing
from functools import partial
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
from scriptneko.adapters.persistence.edits import EditUnitOfWork
from scriptneko.services.edits import Actor, Edit, EditService

FIELDS = ('id', 'document_id', 'file_key', 'unit_id', 'entry_status', 'revision',
          'is_locked', 'lock_note', 'speaker', 'unit_order')


def fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                             separators=(',', ':')).encode()).hexdigest()


def file_hash(path):
    with Path(path).open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def frozen_connection(path):
    path = Path(path).resolve(strict=True)
    if path.is_symlink() or path.is_junction():
        raise ValueError('Use a regular checkpointed database copy')
    wal = Path(str(path) + '-wal')
    if wal.exists() and wal.stat().st_size:
        raise ValueError('Use a consistent checkpointed backup, not a database with pending WAL')
    connection = sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA query_only=ON')
    return connection


def check_integrity(connection):
    if connection.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
        raise ValueError('Database integrity check failed')
    if connection.execute('PRAGMA foreign_key_check').fetchone():
        raise ValueError('Database has a foreign key violation')


def source_rows(connection, folder):
    columns = {row['name'] for row in connection.execute('PRAGMA table_info(translator_editor_entries)')}
    if 'entry_status' not in columns:
        raise ValueError('Source has no explicit entry stages')
    if 'document_id' in columns:
        query = '''SELECT d.file_key,e.unit_id,e.source_text,e.target_text,e.entry_status
            FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id
            JOIN projects p ON p.id=d.project_id WHERE p.folder=?'''
        rows = [dict(row) for row in connection.execute(query, (folder,))]
    else:
        scopes = [folder]
        if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='projects'").fetchone():
            scopes.extend(row[0] for row in connection.execute('SELECT id FROM projects WHERE folder=?', (folder,)))
        query = '''SELECT file_key,unit_id,source_text,target_text,entry_status
            FROM translator_editor_entries WHERE project_folder IN (''' + ','.join('?' for _ in scopes) + ')'
        rows = [dict(row) for row in connection.execute(query, scopes)]
    mapped = {}
    for row in rows:
        key = (row['file_key'], row['unit_id'])
        if key in mapped:
            raise ValueError('Source contains duplicate document/unit identity')
        if row['entry_status'] not in ('untranslated', 'translated'):
            raise ValueError('This repair supports only explicit untranslated/translated source stages')
        mapped[key] = row
    if not mapped:
        raise ValueError('Source project has no entries')
    return mapped


def destination_rows(connection, project_id):
    return [dict(row) for row in connection.execute('''SELECT e.*,d.file_key
        FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id
        WHERE d.project_id=? ORDER BY d.file_key,e.unit_id''', (project_id,))]


def witness(row):
    return {field: row[field] for field in FIELDS} | {
        'text_hash': fingerprint((row['source_text'], row['target_text']))}


def project_receipt(connection, project_id):
    row = connection.execute('''SELECT folder,json_extract(metadata,'$._archive_import') receipt
        FROM projects WHERE id=? AND metadata IS NOT NULL''', (project_id,)).fetchone()
    if not row or not row['receipt']:
        raise ValueError('Destination is not an identifiable archive-imported project')
    receipt = json.loads(row['receipt'])
    if not isinstance(receipt, dict) or not receipt.get('upload_id') or not receipt.get('sha256'):
        raise ValueError('Archive import receipt is incomplete')
    return {'folder': row['folder'], 'archive_import': receipt}


def admin_identity(connection, username):
    row = connection.execute('''SELECT id,username,role,is_active FROM translator_users
        WHERE username=?''', (username,)).fetchone()
    if not row or row['role'] != 'admin' or row['is_active'] != 1:
        raise ValueError('A current active local administrator is required')
    return {'id': row['id'], 'username': row['username']}


def import_evidence(connection, project_id):
    histories = {}
    for item in connection.execute('''SELECT h.entry_id,h.revision,h.operation_id,h.changes,
        h.old_text,h.new_text FROM translator_editor_history h
        JOIN translator_editor_entries e ON e.id=h.entry_id
        JOIN documents d ON d.id=e.document_id WHERE d.project_id=?''', (project_id,)):
        histories.setdefault(item['entry_id'], []).append(dict(item))
    events = {tuple(row) for row in connection.execute('''SELECT
        json_extract(payload,'$.entry_id'),json_extract(payload,'$.revision'),
        json_extract(payload,'$.operation_id') FROM edit_outbox
        WHERE project_id=? AND json_extract(payload,'$.surface')='import' ''', (project_id,))}
    return histories, events


def assert_initial_import(row, histories, events):
    """Use revision/history only to reject edits after initial archive adoption."""
    history = histories.get(row['id'], [])
    if row['entry_status'] != 'untranslated':
        raise ValueError('Destination stage conflicts with omitted-stage baseline')
    if row['revision'] == 0 and not history and row['target_text'] is None:
        return
    if row['revision'] != 1 or len(history) != 1:
        raise ValueError('Destination has edits after archive adoption')
    old = history[0]
    if (old['revision'] != 1 or json.loads(old['changes'] or '{}') != {'target_text': row['target_text']}
            or old['old_text'] is not None or old['new_text'] != row['target_text']):
        raise ValueError('Destination history is not initial target adoption')
    if (row['id'], 1, old['operation_id']) not in events:
        raise ValueError('Destination lacks an initial import event')


def make_plan(source_db, destination_db, source_folder, project_id, username='admin', batch_size=10000):
    if type(batch_size) is not int or not 1 <= batch_size <= 10000:
        raise ValueError('Batch size must be between 1 and 10000')
    with closing(frozen_connection(source_db)) as source, closing(frozen_connection(destination_db)) as destination:
        check_integrity(source)
        check_integrity(destination)
        source_map = source_rows(source, source_folder)
        rows = destination_rows(destination, project_id)
        if {(row['file_key'], row['unit_id']) for row in rows} != set(source_map) or len(rows) != len(source_map):
            raise ValueError('Complete source/destination document-unit identities do not match')
        plan = {'version': 1, 'project_id': project_id, 'source_folder': source_folder,
                'source_db': str(Path(source_db).resolve()), 'source_db_sha256': file_hash(source_db),
                'destination_snapshot_sha256': file_hash(destination_db),
                'project_receipt': project_receipt(destination, project_id),
                'actor': admin_identity(destination, username), 'batch_size': batch_size,
                'source_stage_counts': dict(Counter(row['entry_status'] for row in source_map.values())),
                'rows': [], 'batches': []}
        selected = []
        histories, events = import_evidence(destination, project_id)
        for row in rows:
            source_row = source_map[(row['file_key'], row['unit_id'])]
            if (row['source_text'], row['target_text']) != (source_row['source_text'], source_row['target_text']):
                raise ValueError('Source/destination text differs; no stages may be restored')
            row['project_id'] = project_id
            assert_initial_import(row, histories, events)
            proof = witness(row) | {'source_status': source_row['entry_status']}
            plan['rows'].append(proof)
            if source_row['entry_status'] == 'translated':
                selected.append(proof)
        for start in range(0, len(selected), batch_size):
            plan['batches'].append({'entry_ids': [row['id'] for row in selected[start:start + batch_size]]})
        plan['plan_id'] = fingerprint(plan)
        for index, batch in enumerate(plan['batches']):
            batch['operation_id'] = 'restore_stages_' + plan['plan_id'][:40] + '_' + str(index)
        return plan


def validate_plan(plan):
    if plan.get('version') != 1:
        raise ValueError('Unknown restoration plan version')
    clean = {key: value for key, value in plan.items() if key != 'plan_id'}
    clean['batches'] = [{'entry_ids': batch['entry_ids']} for batch in plan['batches']]
    if fingerprint(clean) != plan['plan_id']:
        raise ValueError('Restoration plan changed after review')
    for index, batch in enumerate(plan['batches']):
        if batch['operation_id'] != 'restore_stages_' + plan['plan_id'][:40] + '_' + str(index):
            raise ValueError('Restoration operation identity changed')


def batch_edits(plan, batch):
    rows = {row['id']: row for row in plan['rows']}
    return [Edit(plan['project_id'], rows[identity]['document_id'], identity,
                 rows[identity]['revision'], {'entry_status': 'translated'}) for identity in batch['entry_ids']]


def command_fingerprint(edits):
    # Same serialized command envelope as EditService.apply_in_work.
    return sha256(json.dumps({'surface': 'import', 'edits': [edit.__dict__ for edit in edits]},
                             sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def preflight_current(connection, repository, plan):
    if project_receipt(connection, plan['project_id']) != plan['project_receipt']:
        raise ValueError('Destination archive import identity changed')
    if admin_identity(connection, plan['actor']['username']) != plan['actor']:
        raise ValueError('Administrator identity changed')
    current = {row['id']: witness(row) for row in destination_rows(connection, plan['project_id'])}
    if set(current) != {row['id'] for row in plan['rows']}:
        raise ValueError('Destination entry inventory changed')
    completed, restored = [], set()
    actor_key = Actor(user_id=plan['actor']['id']).key
    for batch in plan['batches']:
        receipt = repository.receipt(actor_key, batch['operation_id'])
        if receipt:
            if receipt['fingerprint'] != command_fingerprint(batch_edits(plan, batch)):
                raise ValueError('Restoration receipt conflicts with reviewed command')
            completed.append(batch['operation_id'])
            restored.update(batch['entry_ids'])
    for before in plan['rows']:
        expected = {key: value for key, value in before.items() if key != 'source_status'}
        if before['id'] in restored:
            expected['entry_status'] = 'translated'
            expected['revision'] += 1
        if current[before['id']] != expected:
            raise ValueError('Destination text, stage, revision or metadata changed; preserve user edits')
    return completed


def apply_plan(plan, destination_db, backup_db, *, service_factory=EditService, progress=None):
    """Explicit mutation; only canonical bounded edit commands can write rows."""
    validate_plan(plan)
    destination_path = Path(destination_db).resolve(strict=True)
    if destination_path in (Path(backup_db).resolve(strict=True), Path(plan['source_db']).resolve(strict=True)):
        raise ValueError('Destination must differ from the preserved source and backup')
    if file_hash(plan['source_db']) != plan['source_db_sha256']:
        raise ValueError('Frozen source database changed')
    with closing(frozen_connection(plan['source_db'])):
        pass
    if file_hash(backup_db) != plan['destination_snapshot_sha256']:
        raise ValueError('Verified backup differs from reviewed destination snapshot')
    with closing(frozen_connection(backup_db)) as backup:
        check_integrity(backup)
    work_factory = partial(EditUnitOfWork, Path(destination_db))
    service = service_factory(work_factory)
    actor = Actor(user_id=plan['actor']['id'])
    applied = 0
    for batch in plan['batches']:
        with work_factory(write=True) as work:
            completed = preflight_current(work.connection, work.edits, plan)
            if batch['operation_id'] in completed:
                continue
            edits = batch_edits(plan, batch)
            service.apply_in_work(work, actor, edits, batch['operation_id'], surface='import', ip='')
            work.commit()
        service.publish()
        applied += len(edits)
        if progress:
            progress({'operation_id': batch['operation_id'], 'restored': len(edits)})
    with work_factory() as work:
        completed = preflight_current(work.connection, work.edits, plan)
        check_integrity(work.connection)
    return {'plan_id': plan['plan_id'], 'project_id': plan['project_id'],
            'restored_this_run': applied, 'restored_total': sum(len(batch['entry_ids']) for batch in plan['batches']),
            'completed_operations': completed, 'source_stage_counts': plan['source_stage_counts'],
            'source_target_text_unchanged': True, 'old_history_imported': False}


def summary(plan):
    return {'plan_id': plan['plan_id'], 'project_id': plan['project_id'],
            'matched_entries': len(plan['rows']), 'source_stage_counts': plan['source_stage_counts'],
            'planned_status_changes': sum(len(batch['entry_ids']) for batch in plan['batches']),
            'batches': len(plan['batches']), 'source_target_text_unchanged': True,
            'old_history_imported': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('plan', 'apply'), nargs='?', default='plan')
    parser.add_argument('--source-db', type=Path)
    parser.add_argument('--destination-db', type=Path, required=True)
    parser.add_argument('--source-folder')
    parser.add_argument('--project-id')
    parser.add_argument('--username', default='admin')
    parser.add_argument('--batch-size', type=int, default=10000)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--backup-db', type=Path)
    parser.add_argument('--result', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == 'plan':
            if not args.source_db or not args.source_folder or not args.project_id:
                raise ValueError('Planning requires source DB, source folder and canonical project ID')
            plan = make_plan(args.source_db, args.destination_db, args.source_folder,
                             args.project_id, args.username, args.batch_size)
            args.plan.parent.mkdir(parents=True, exist_ok=True)
            with args.plan.open('x', encoding='utf-8') as stream:
                json.dump(plan, stream, ensure_ascii=False, indent=2)
                stream.write('\n')
            result = summary(plan)
        else:
            if not args.backup_db or not args.result:
                raise ValueError('Application requires the verified pre-write backup and a result path')
            plan = json.loads(args.plan.read_text(encoding='utf-8'))
            result = apply_plan(plan, args.destination_db, args.backup_db,
                                progress=lambda value: print(json.dumps(value), flush=True))
            args.result.parent.mkdir(parents=True, exist_ok=True)
            args.result.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError, sqlite3.DatabaseError):
        parser.exit(1, 'Stage restoration stopped. Preserve the source, backup and reviewed plan; inspect conflicts before retrying.\n')


if __name__ == '__main__':
    raise SystemExit(main())
