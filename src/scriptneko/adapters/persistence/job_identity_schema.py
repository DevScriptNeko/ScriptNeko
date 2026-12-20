"""V30: canonical queued documents, immutable source evidence and receipts.

The folder/file columns describe the frozen input, never a project/document
relation. Historical missing documents remain detached; no catalog is created
by migration. The isolated runner owns the transaction and foreign-key check.
"""
from functools import lru_cache
import json

from .project_identity_migration import _hash, _identifier, _issue, _relative_key, _sql_signature

JOBS = 'translation_jobs'
RECEIPTS = ('job_control_operations', 'job_submission_operations')
MANIFEST = 'queue_start_items'
TERMINAL = {'completed', 'cancelled'}
INDEX_SQL = {
    'translation_job_active_document': "CREATE UNIQUE INDEX translation_job_active_document ON translation_jobs(document_id) WHERE state NOT IN ('completed','cancelled')",
    'translation_job_document_history': 'CREATE INDEX translation_job_document_history ON translation_jobs(document_id)',
}
TRIGGER_SQL = {
    'translation_job_target_insert': '''CREATE TRIGGER translation_job_target_insert BEFORE INSERT ON translation_jobs
        WHEN json_type(NEW.source_context) IS NOT 'object'
          OR (SELECT COUNT(*) FROM json_each(NEW.source_context))!=2
          OR (SELECT COUNT(DISTINCT key) FROM json_each(NEW.source_context))!=2
          OR EXISTS(SELECT 1 FROM json_each(NEW.source_context) WHERE key NOT IN ('version','document_id'))
          OR json_type(NEW.source_context,'$.version') IS NOT 'integer'
          OR json_extract(NEW.source_context,'$.version') IS NOT 1
          OR (json_type(NEW.source_context,'$.document_id') IS NOT 'text' AND json_type(NEW.source_context,'$.document_id') IS NOT 'null')
          OR (NEW.document_id IS NOT NULL AND json_extract(NEW.source_context,'$.document_id') IS NOT NEW.document_id)
          OR (NEW.document_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM documents d WHERE d.id=NEW.document_id AND d.project_id=NEW.project_id))
          OR EXISTS(SELECT 1 FROM documents d WHERE d.id=json_extract(NEW.source_context,'$.document_id') AND d.project_id!=NEW.project_id)
          OR (NEW.document_id IS NULL AND NEW.state NOT IN ('completed','cancelled'))
        BEGIN SELECT RAISE(ABORT,'Queued document identity mismatch'); END''',
    'translation_job_identity_update': '''CREATE TRIGGER translation_job_identity_update BEFORE UPDATE ON translation_jobs
        WHEN NEW.id IS NOT OLD.id OR NEW.actor_id IS NOT OLD.actor_id OR NEW.provider IS NOT OLD.provider
          OR NEW.project_id IS NOT OLD.project_id OR NEW.folder IS NOT OLD.folder
          OR NEW.file_key IS NOT OLD.file_key OR NEW.source_hash IS NOT OLD.source_hash
          OR NEW.source_context IS NOT OLD.source_context
          OR (NEW.document_id IS NOT OLD.document_id AND NEW.document_id IS NOT NULL)
          OR (NEW.document_id IS NULL AND NEW.state NOT IN ('completed','cancelled'))
        BEGIN SELECT RAISE(ABORT,'Queued document identity is immutable'); END''',
    'translation_job_document_delete': '''CREATE TRIGGER translation_job_document_delete BEFORE DELETE ON documents
        WHEN EXISTS(SELECT 1 FROM translation_jobs j WHERE j.document_id=OLD.id AND j.state NOT IN ('completed','cancelled'))
        BEGIN SELECT RAISE(ABORT,'Cancel active translation before deleting its document'); END''',
    'translation_job_document_project': '''CREATE TRIGGER translation_job_document_project BEFORE UPDATE OF project_id ON documents
        WHEN NEW.project_id IS NOT OLD.project_id AND EXISTS(SELECT 1 FROM translation_jobs j WHERE j.document_id=OLD.id)
        BEGIN SELECT RAISE(ABORT,'Queued document project is immutable'); END''',
}


@lru_cache(maxsize=1)
def source_schema():
    from .collaboration_identity_schema import _source_schema, TABLES, TABLE_SQL, INDEX_SQL, TRIGGER_SQL
    expected = dict(_source_schema())
    for name, row in list(expected.items()):
        if row['tbl_name'] in TABLES:
            del expected[name]
    for kind, definitions in (('table', TABLE_SQL), ('index', INDEX_SQL), ('trigger', TRIGGER_SQL)):
        for name, sql in definitions.items():
            expected[name] = dict(type=kind, name=name, sql=sql,
                                 tbl_name=name if kind == 'table' else _owner(sql))
    return expected


def _owner(sql):
    import re
    return re.search(r'\bON\s+([A-Za-z_]+)', sql, re.I).group(1)


def table_sql():
    original = source_schema()[JOBS]['sql']
    return original.replace('id TEXT PRIMARY KEY, folder', 'id TEXT PRIMARY KEY NOT NULL, folder', 1).replace('snapshot TEXT NOT NULL,',
        '''snapshot TEXT NOT NULL,
        document_id TEXT REFERENCES documents(id) ON DELETE SET NULL,
        source_context TEXT NOT NULL CHECK(json_valid(source_context)),''', 1)


def job_schema_issues(conn, issues, *, canonical):
    expected = dict(source_schema())
    if canonical:
        expected[JOBS] = dict(type='table', name=JOBS, tbl_name=JOBS, sql=table_sql())
        for kind, definitions in (('index', INDEX_SQL), ('trigger', TRIGGER_SQL)):
            for name, sql in definitions.items():
                expected[name] = dict(type=kind, name=name, tbl_name=_owner(sql), sql=sql)
    actual = {r['name']: dict(r) for r in conn.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}
    # Validate known host DDL, then reject unknown inbound/dependent extensions.
    for name, row in expected.items():
        found = actual.get(name)
        if found is None or _sql_signature(found['sql'] or '') != _sql_signature(row['sql'] or ''):
            _issue(issues, 'unsupported_job_schema', 'schema', [name])
    for name, row in actual.items():
        if name in expected:
            continue
        dependent = row['tbl_name'] in {JOBS, 'documents'} or row['type'] in {'trigger', 'view'} and JOBS in _sql_signature(row['sql'] or '')
        if row['type'] == 'table':
            dependent |= any(fk['table'] == JOBS for fk in conn.execute('PRAGMA foreign_key_list(' + _identifier(name) + ')'))
        if dependent:
            _issue(issues, 'unsupported_job_dependents', 'schema', [name])


def prepare_jobs(conn, issues, observations, *, canonical):
    projects = {r['id']: dict(r) for r in conn.execute('SELECT * FROM projects')}
    documents = {r['id']: dict(r) for r in conn.execute('SELECT * FROM documents')}
    keys = {(r['project_id'], r['file_key']): r['id'] for r in documents.values()}
    entries = {r['id']: dict(r) for r in conn.execute('SELECT id,document_id FROM translator_editor_entries')}
    result, active = [], set()
    for item in conn.execute('SELECT rowid AS _ordinal,* FROM translation_jobs ORDER BY rowid'):
        row = dict(item)
        pid, key = row['project_id'], row['file_key']
        if pid not in projects or not _relative_key(key) or not _relative_key(row['folder']) or '/' in row['folder']:
            _issue(issues, 'invalid_job_source', JOBS, [row])
        targets = set()
        try:
            for batch in conn.execute('SELECT snapshot FROM translation_batches WHERE job_id=?', (row['id'],)):
                value = json.loads(batch['snapshot'])
                if not isinstance(value, dict) or not isinstance(value.get('entries', []), list):
                    raise ValueError()
                for entry in value.get('entries', []):
                    if not isinstance(entry, dict) or entry.get('project_id') != pid or not isinstance(entry.get('document_id'), str):
                        raise ValueError()
                    targets.add(entry['document_id'])
                    live = entries.get(entry.get('id'))
                    if live and live['document_id'] != entry['document_id']:
                        raise ValueError()
            if len(targets) > 1:
                raise ValueError()
            if canonical:
                context = json.loads(row['source_context'], object_pairs_hook=_unique_object)
                if (not isinstance(context, dict) or set(context) != {'version', 'document_id'}
                    or type(context['version']) is not int or context['version'] != 1
                    or context['document_id'] is not None and not isinstance(context['document_id'], str)
                    or row['document_id'] is not None and row['document_id'] != context['document_id']
                    or targets and targets != {context['document_id']}):
                    raise ValueError()
                original = context['document_id']
            else:
                # A compacted terminal job has no surviving target evidence.
                # Its old key must never attach history to a replacement doc.
                original = next(iter(targets)) if targets else (None if row['state'] in TERMINAL else keys.get((pid, key)))
                row['document_id'] = original if original in documents else None
                row['source_context'] = json.dumps(dict(version=1, document_id=original), separators=(',', ':'))
            document = documents.get(original)
            if document and document['project_id'] != pid:
                raise ValueError()
            if row['document_id'] is not None and row['document_id'] not in documents:
                raise ValueError()
            if row['state'] not in TERMINAL:
                if row['document_id'] is None:
                    _issue(issues, 'missing_active_job_document', JOBS, [row])
                elif row['document_id'] in active:
                    _issue(issues, 'duplicate_active_job_document', JOBS, [row])
                active.add(row['document_id'])
            elif row['document_id'] is None:
                _issue(observations, 'historical_job_document_missing', JOBS, [row])
            if document and (document['file_key'] != key or projects[pid]['folder'] != row['folder']):
                _issue(observations, 'historical_job_location_changed', JOBS, [row])
        except (ValueError, TypeError, KeyError, RecursionError):
            _issue(issues, 'invalid_job_target_snapshot', JOBS, [row])
        result.append(row)
    return result


def _unique_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError('Duplicate context field')
        value[key] = item
    return value


def prepare_receipts(conn, jobs, issues, *, canonical):
    targets = {row['id']: row for row in jobs}
    result = {}
    for table in RECEIPTS:
        result[table] = []
        for item in conn.execute('SELECT * FROM ' + table):
            row = dict(item)
            try:
                value = json.loads(row['result'])
                job = value['job']
                target = targets[job['id']]
                if not isinstance(job, dict) or (table == RECEIPTS[0] and row['job_id'] != job['id']
                    or table == RECEIPTS[1] and row['project_id'] != target['project_id']):
                    raise ValueError()
                if canonical:
                    if job.get('project_id') != target['project_id'] or 'document_id' not in job:
                        raise ValueError()
                    original = json.loads(target['source_context'])['document_id']
                    if job['document_id'] not in (None, original):
                        raise ValueError()
                else:
                    if 'project_id' in job or 'document_id' in job:
                        raise ValueError()
                    job.update(project_id=target['project_id'], document_id=target['document_id'])
                    row['result'] = json.dumps(value, separators=(',', ':'))
            except (ValueError, TypeError, KeyError, RecursionError):
                _issue(issues, 'unsupported_job_receipt', table, [row])
            result[table].append(row)
    return result


def prepare_manifests(conn, jobs, issues, *, canonical):
    from .project_identity_migration import _queue_scope
    targets = {row['id']: row for row in jobs}
    keys = {(row['project_id'], row['file_key']): row['id'] for row in conn.execute('SELECT * FROM documents')}
    result = []
    for item in conn.execute('SELECT * FROM queue_start_items'):
        row = dict(item)
        try:
            scope = json.loads(row['scope'])
            source = {k:v for k,v in scope.items() if k != 'document_id'} if canonical else scope
            if not _queue_scope(source):
                raise ValueError()
            if canonical:
                if 'document_id' not in scope or scope['document_id'] is not None and not isinstance(scope['document_id'], str):
                    raise ValueError()
            else:
                previous = targets.get(scope['job_id'])
                if scope['job_id'] is not None and (previous is None or previous['project_id'] != scope['project_id']):
                    raise ValueError()
                scope['document_id'] = json.loads(previous['source_context'])['document_id'] if previous else keys.get((scope['project_id'], scope['file_key']))
                row['scope'] = json.dumps(scope, separators=(',', ':'))
            target = conn.execute('SELECT project_id FROM documents WHERE id=?', (scope['document_id'],)).fetchone()
            if target and target['project_id'] != scope['project_id']:
                raise ValueError()
        except (ValueError, TypeError, KeyError, RecursionError):
            _issue(issues, 'unsupported_queue_manifest', MANIFEST, [row])
        result.append(row)
    return result


def job_identity_preflight(conn, *, canonical=False):
    from .migrations import MIGRATIONS
    issues, observations = [], []
    version = 30 if canonical else 29
    ledger = [tuple(row) for row in conn.execute('SELECT version,name FROM schema_migrations ORDER BY version')]
    if canonical and len(ledger) == 31:
        version = 31
    if ledger != [(m.version, m.name) for m in MIGRATIONS[:version]]:
        _issue(issues, 'unsupported_ledger', 'schema_migrations', count=1)
    job_schema_issues(conn, issues, canonical=canonical)
    if version == 31:
        from .query_snapshot_schema import attachment_clock_issues
        for name in attachment_clock_issues(conn):
            _issue(issues, 'unsupported_query_snapshot_clock', 'schema', [name])
    report = dict(version=1, module='job_identity', source_schema=version, ready=False,
                  blockers=issues, observations=observations, invariants={})
    if any(i['code'] == 'unsupported_job_schema' for i in issues):
        return report
    jobs = prepare_jobs(conn, issues, observations, canonical=canonical)
    mapped = {JOBS: jobs, MANIFEST: prepare_manifests(conn, jobs, issues, canonical=canonical),
              **prepare_receipts(conn, jobs, issues, canonical=canonical)}
    for table, rows in mapped.items():
        report['invariants'][table] = dict(count=len(rows), mapped_rows_hash=_hash(sorted(rows, key=_hash)))
    report['invariants']['preserved'] = {}
    for item in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
        table = item['name']
        if table not in mapped:
            rows = [dict(row) for row in conn.execute('SELECT * FROM ' + _identifier(table))]
            report['invariants']['preserved'][table] = dict(count=len(rows), rows_hash=_hash(sorted(rows, key=_hash)))
    if list(conn.execute('PRAGMA foreign_key_check')):
        _issue(issues, 'foreign_key_violation', 'schema', count=1)
    if [tuple(row) for row in conn.execute('PRAGMA integrity_check')] != [('ok',)]:
        _issue(issues, 'database_integrity', 'schema', count=1)
    report['ready'] = not issues
    return report


def job_identity(conn, _):
    from .migrations import MigrationError
    report = job_identity_preflight(conn)
    if not report['ready']:
        error = MigrationError('Job identity migration blocked (' + ', '.join(sorted({i['code'] for i in report['blockers']})) + '). Preserve the backup and reconcile the opaque preflight report before retrying.')
        error.report = report
        raise error
    if conn.execute('PRAGMA foreign_keys').fetchone()[0] != 0:
        raise MigrationError('Job identity requires the isolated FK-safe runner')
    jobs = prepare_jobs(conn, [], [], canonical=False)
    receipts = prepare_receipts(conn, jobs, [], canonical=False)
    manifests = prepare_manifests(conn, jobs, [], canonical=False)
    for row in list(conn.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name=?", (JOBS,))):
        conn.execute('DROP TRIGGER ' + _identifier(row['name']))
    conn.execute(table_sql().replace('CREATE TABLE translation_jobs', 'CREATE TABLE translation_jobs_v30', 1))
    for row in jobs:
        fields = [field for field in row if field != '_ordinal']
        conn.execute('INSERT INTO translation_jobs_v30(rowid,' + ','.join(fields) + ') VALUES (' + ','.join('?' for _ in row) + ')',
                     (row['_ordinal'], *(row[field] for field in fields)))
    copied = [dict(row) for row in conn.execute('SELECT rowid AS _ordinal,* FROM translation_jobs_v30 ORDER BY rowid')]
    if _hash(sorted(copied, key=_hash)) != report['invariants'][JOBS]['mapped_rows_hash']:
        raise MigrationError('Job row/order preservation invariant failed')
    conn.execute('DROP TABLE translation_jobs')
    conn.execute('ALTER TABLE translation_jobs_v30 RENAME TO translation_jobs')
    for table, rows in receipts.items():
        for row in rows:
            conn.execute('UPDATE ' + table + ' SET result=? WHERE operation_id=?', (row['result'], row['operation_id']))
        copied = [dict(row) for row in conn.execute('SELECT * FROM ' + table)]
        if _hash(sorted(copied, key=_hash)) != report['invariants'][table]['mapped_rows_hash']:
            raise MigrationError('Job receipt preservation invariant failed')
    for row in manifests:
        conn.execute('UPDATE queue_start_items SET scope=? WHERE operation_id=? AND position=?',
                     (row['scope'], row['operation_id'], row['position']))
    copied = [dict(row) for row in conn.execute('SELECT * FROM queue_start_items')]
    if _hash(sorted(copied, key=_hash)) != report['invariants'][MANIFEST]['mapped_rows_hash']:
        raise MigrationError('Queue manifest preservation invariant failed')
    for row in source_schema().values():
        if row['tbl_name'] == JOBS and row['type'] in {'index', 'trigger'} and row['name'] not in INDEX_SQL:
            conn.execute(row['sql'])
    for statement in (*INDEX_SQL.values(), *TRIGGER_SQL.values()):
        conn.execute(statement)
    for table, expected in report['invariants']['preserved'].items():
        rows = [dict(row) for row in conn.execute('SELECT * FROM ' + _identifier(table))]
        if dict(count=len(rows), rows_hash=_hash(sorted(rows, key=_hash))) != expected:
            raise MigrationError('Job historical evidence preservation invariant failed')
