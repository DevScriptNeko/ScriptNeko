"""V27 document/dialogue relations and deterministic historical projection.

Only the frozen host schema and known receipt envelopes are supported. No SQL
extension is copied, no catalog identity is created, and no current row replaces
a historical receipt. The migration runner owns the atomic FK-safe rebuild.
"""
import json
from itertools import permutations
import re
import sqlite3
import unicodedata

from .project_identity_migration import _hash, _identifier, _issue, _legacy_sql, _relative_key, _sql_signature


ENTRIES = 'translator_editor_entries'
COMMENTS = 'translator_comments'
HISTORY = 'translator_edit_history'
TABLES = (ENTRIES, COMMENTS, HISTORY)
ENTRY_VALUES = ('id', 'unit_id', 'source_text', 'target_text', 'speaker', 'unit_order',
                'last_edited_by', 'last_modified', 'is_locked', 'last_edited_ip',
                'lock_note', 'entry_status', 'revision')
OLD_ENTRY_FIELDS = set(ENTRY_VALUES) | {'project_folder', 'file_key'}
TABLE_SQL = {
    ENTRIES: '''CREATE TABLE translator_editor_entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE RESTRICT,
        unit_id TEXT NOT NULL, source_text TEXT, target_text TEXT, speaker TEXT,
        unit_order INTEGER DEFAULT 0,
        last_edited_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        last_modified DATETIME DEFAULT CURRENT_TIMESTAMP, is_locked INTEGER DEFAULT 0,
        last_edited_ip TEXT, lock_note TEXT, entry_status TEXT DEFAULT 'untranslated',
        revision INTEGER NOT NULL DEFAULT 0, UNIQUE(document_id,unit_id))''',
    COMMENTS: '''CREATE TABLE translator_comments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL CHECK(kind IN ('editor','review')),
        entry_id INTEGER REFERENCES translator_editor_entries(id) ON DELETE RESTRICT,
        document_id TEXT REFERENCES documents(id) ON DELETE RESTRICT,
        unit_id TEXT, user_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        comment_text TEXT NOT NULL, created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        CHECK((kind='editor' AND entry_id IS NOT NULL AND document_id IS NULL AND unit_id IS NULL)
           OR (kind='review' AND entry_id IS NULL AND document_id IS NOT NULL AND unit_id IS NOT NULL)))''',
    HISTORY: '''CREATE TABLE translator_edit_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE RESTRICT,
        unit_id TEXT NOT NULL, user_id INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        old_text TEXT, new_text TEXT NOT NULL, edited_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        ip_address TEXT)''',
}
INDEX_SQL = {
    'idx_ee_file': 'CREATE INDEX idx_ee_file ON translator_editor_entries(document_id)',
    'idx_ee_project_order': 'CREATE INDEX idx_ee_project_order ON translator_editor_entries(document_id,unit_order)',
    'idx_comm_unit': 'CREATE INDEX idx_comm_unit ON translator_comments(document_id,unit_id)',
    'idx_comm_entry': 'CREATE INDEX idx_comm_entry ON translator_comments(entry_id)',
    'idx_hist_file': 'CREATE INDEX idx_hist_file ON translator_edit_history(document_id)',
    'idx_hist_unit': 'CREATE INDEX idx_hist_unit ON translator_edit_history(unit_id)',
}
OLD_INDEX_SQL = {
    'idx_ee_file': 'CREATE INDEX idx_ee_file ON translator_editor_entries(project_folder,file_key)',
    'idx_ee_project_order': 'CREATE INDEX idx_ee_project_order ON translator_editor_entries(project_folder,file_key,unit_order)',
    'idx_comm_unit': 'CREATE INDEX idx_comm_unit ON translator_comments(file_key,unit_id)',
    'idx_hist_file': 'CREATE INDEX idx_hist_file ON translator_edit_history(file_key)',
    'idx_hist_unit': 'CREATE INDEX idx_hist_unit ON translator_edit_history(unit_id)',
}
IDENTITY_TRIGGER = '''CREATE TRIGGER editor_document_identity AFTER INSERT ON translator_editor_entries
    BEGIN
      INSERT INTO projects(id,folder,storage_key)
        SELECT lower(hex(randomblob(16))),NEW.project_folder,storage_key(NEW.project_folder)
        WHERE NOT EXISTS (SELECT 1 FROM projects WHERE folder=NEW.project_folder);
      INSERT OR IGNORE INTO documents(id,project_id,file_key)
        SELECT lower(hex(randomblob(16))),id,NEW.file_key FROM projects WHERE folder=NEW.project_folder;
    END'''
RECEIPT_SQL = {
    'edit_operations': '''CREATE TABLE edit_operations (
        actor_key TEXT NOT NULL, operation_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
        result TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(actor_key,operation_id))''',
    'edit_outbox': '''CREATE TABLE edit_outbox (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
        payload TEXT NOT NULL, delivered_at TEXT, attempts INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''',
    'edit_outbox_pending': 'CREATE INDEX edit_outbox_pending ON edit_outbox(delivered_at,created_at)',
}


def clock_sql(table, action):
    return f'''CREATE TRIGGER query_clock_{table}_{action.lower()}
        AFTER {action} ON {table} BEGIN
        UPDATE dialogue_query_clock SET revision=revision+1 WHERE id=1;
        END'''


ENTRY_ADDITIONS = ('last_edited_ip TEXT', 'lock_note TEXT', "entry_status TEXT DEFAULT 'untranslated'")


def _old_tables(entry_additions=ENTRY_ADDITIONS):
    old = {table: _legacy_sql(table) for table in TABLES}
    # ALTER TABLE inserts added columns before the original table constraints.
    old[ENTRIES] = old[ENTRIES].replace(
        'UNIQUE(project_folder, file_key, unit_id)',
        ', '.join(entry_additions) + ', revision INTEGER NOT NULL DEFAULT 0, '
        'UNIQUE(project_folder, file_key, unit_id)')
    return old


def snapshot_values_valid(value):
    """Validate the stored SQL row types, preserving nullable historical values."""
    if (type(value.get('id')) is not int or value['id'] <= 0 or
            type(value.get('revision')) is not int or value['revision'] < 0 or
            not isinstance(value.get('unit_id'), str)):
        return False
    nullable_text = ('source_text', 'target_text', 'speaker', 'last_modified', 'last_edited_ip', 'lock_note', 'entry_status')
    nullable_integer = ('unit_order', 'last_edited_by', 'is_locked')
    return (all(value.get(field) is None or isinstance(value[field], str) for field in nullable_text) and
            all(value.get(field) is None or type(value[field]) is int for field in nullable_integer))


def document_schema_issues(conn, issues, *, canonical=False):
    schema = [dict(row) for row in conn.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")]
    expected = dict(TABLE_SQL if canonical else _old_tables())
    expected.update(RECEIPT_SQL)
    expected.update(INDEX_SQL if canonical else OLD_INDEX_SQL)
    for table in (ENTRIES, COMMENTS):
        for action in ('INSERT', 'UPDATE', 'DELETE'):
            expected[f'query_clock_{table}_{action.lower()}'] = clock_sql(table, action)
    if not canonical:
        expected['editor_document_identity'] = IDENTITY_TRIGGER
    by_name = {row['name']: row for row in schema}
    for name, sql in expected.items():
        actual = by_name.get(name)
        signatures = [_sql_signature(sql)]
        if not canonical and name == ENTRIES:
            # V1 deliberately leaves pre-existing host additions in place and
            # appends only missing ones. Their known definitions may therefore
            # appear in six orders. Base columns, V3 revision, table constraints
            # and every other schema object still require exact signatures.
            signatures = [_sql_signature(_old_tables(order)[ENTRIES]) for order in permutations(ENTRY_ADDITIONS)]
        if actual is None or _sql_signature(actual['sql'] or '') not in signatures:
            _issue(issues, 'unsupported_document_schema', 'schema', [name])
    for row in schema:
        if row['tbl_name'] in (*TABLES, 'edit_operations', 'edit_outbox') and row['name'] not in expected:
            _issue(issues, 'unsupported_document_extensions', 'schema', [row['name']])
        elif row['type'] in ('view', 'trigger') and row['tbl_name'] not in TABLES:
            if any(table in _sql_signature(row['sql'] or '') for table in TABLES):
                _issue(issues, 'unsupported_document_dependents', 'schema', [row['name']])
        elif row['type'] == 'table' and row['name'] not in TABLES:
            for fk in conn.execute('PRAGMA foreign_key_list(' + _identifier(row['name']) + ')'):
                if fk['table'] not in TABLES:
                    continue
                allowed = (row['name'] in ('translator_editor_history', 'translator_editor_attachments') and
                           fk['table'] == ENTRIES and fk['from'] == 'entry_id' and fk['to'] == 'id' and
                           fk['seq'] == 0 and fk['on_update'] == 'NO ACTION' and fk['on_delete'] == 'CASCADE')
                if not allowed:
                    _issue(issues, 'unsupported_document_dependents', 'schema', [row['name']])


def _catalog(conn, issues):
    project_rows = [dict(row) for row in conn.execute('SELECT * FROM projects')]
    document_rows = [dict(row) for row in conn.execute('SELECT * FROM documents')]
    projects = {row['id']: row for row in project_rows}
    documents = {row['id']: row for row in document_rows}
    if len(project_rows) != len(projects):
        _issue(issues, 'ambiguous_project_identity', 'projects', count=1)
    if len(document_rows) != len(documents):
        _issue(issues, 'ambiguous_document_identity', 'documents', count=1)
    folders, keys, folded, folded_keys = {}, {}, {}, {}
    for row in projects.values():
        valid = isinstance(row['id'], str) and bool(row['id']) and _relative_key(row['folder']) and '/' not in row['folder']
        if not valid or row['storage_key'] != row['folder'].casefold():
            _issue(issues, 'invalid_project_identity', 'projects', [row])
        if row['metadata'] is not None:
            try:
                metadata = json.loads(row['metadata'])
                if not isinstance(metadata, dict) or metadata.get('folder') != row['folder']:
                    raise ValueError()
            except (ValueError, TypeError):
                _issue(issues, 'project_metadata_mismatch', 'projects', [row])
        folders[row['folder']] = row['id']
        if isinstance(row['folder'], str):
            folded.setdefault(unicodedata.normalize('NFC', row['folder']).casefold(), []).append(row['id'])
    for identities in folded.values():
        if len(identities) > 1:
            _issue(issues, 'project_folder_collision', 'projects', identities)
    for row in documents.values():
        if not isinstance(row['id'], str) or not row['id'] or row['project_id'] not in projects or not _relative_key(row['file_key']):
            _issue(issues, 'invalid_document_identity', 'documents', [row])
            continue
        key = (row['project_id'], row['file_key'])
        keys[key] = row['id']
        folded_keys.setdefault((row['project_id'], unicodedata.normalize('NFC', row['file_key']).casefold()), []).append(row['id'])
    for identities in folded_keys.values():
        if len(identities) > 1:
            _issue(issues, 'document_file_collision', 'documents', identities)
    return projects, documents, folders, keys


def _prepare(conn, issues):
    projects, documents, folders, keys = _catalog(conn, issues)
    original = {table: [dict(row) for row in conn.execute('SELECT * FROM ' + table)] for table in TABLES}
    entries = {row['id']: row for row in original[ENTRIES]}
    users = {row['id'] for row in conn.execute('SELECT id FROM translator_users')}

    def resolve(folder, key, table, row):
        project = folders.get(folder) if isinstance(folder, str) else None
        document = keys.get((project, key)) if isinstance(key, str) else None
        if project is None:
            _issue(issues, 'unmapped_project_folder', table, [row])
        if not _relative_key(key):
            _issue(issues, 'invalid_file_key', table, [row])
        elif document is None:
            _issue(issues, 'missing_document_identity', table, [row])
        return document

    def review(row, table):
        encoded = row['file_key']
        if not isinstance(encoded, str) or '/' not in encoded:
            _issue(issues, 'unresolved_history_key', table, [row])
            return None
        folder, key = encoded.split('/', 1)
        return resolve(folder, key, table, row)

    mapped = {table: [] for table in TABLES}
    for row in original[ENTRIES]:
        document = resolve(row['project_folder'], row['file_key'], ENTRIES, row)
        mapped[ENTRIES].append({field: row[field] for field in ENTRY_VALUES} | {'document_id': document})
    for row in original[COMMENTS]:
        values = {field: row[field] for field in ('id', 'user_id', 'comment_text', 'created_at')}
        if row['file_key'] == '__editor__':
            entry_id = int(row['unit_id']) if isinstance(row['unit_id'], str) and re.fullmatch('[1-9][0-9]*', row['unit_id']) else None
            if entry_id not in entries:
                _issue(issues, 'unresolved_editor_comment', COMMENTS, [row])
            values.update(kind='editor', entry_id=entry_id, document_id=None, unit_id=None)
        else:
            values.update(kind='review', entry_id=None, document_id=review(row, COMMENTS), unit_id=row['unit_id'])
        mapped[COMMENTS].append(values)
    for row in original[HISTORY]:
        mapped[HISTORY].append({key: value for key, value in row.items() if key != 'file_key'} |
                               {'document_id': review(row, HISTORY)})
    for table, author in ((ENTRIES, 'last_edited_by'), (COMMENTS, 'user_id'), (HISTORY, 'user_id')):
        for row in original[table]:
            if row[author] is not None and row[author] not in users:
                _issue(issues, 'missing_document_user', table, [row])

    def snapshot(value, table, row, project_id=None, document_id=None, *, public=False):
        if not isinstance(value, dict) or not OLD_ENTRY_FIELDS <= value.keys() or value.keys() - (OLD_ENTRY_FIELDS | {'project_id', 'document_id'}):
            _issue(issues, 'unsupported_entry_snapshot', table, [row])
            return value
        if not snapshot_values_valid(value):
            _issue(issues, 'invalid_entry_snapshot', table, [row])
        document = resolve(value['project_folder'], value['file_key'], table, row)
        project = documents[document]['project_id'] if document in documents else None
        if (project_id is not None and project_id != project or document_id is not None and document_id != document or
                'project_id' in value and value['project_id'] != project or 'document_id' in value and value['document_id'] != document):
            _issue(issues, 'snapshot_identity_mismatch', table, [row])
        current = entries.get(value['id'])
        if current is not None and (current['project_folder'] != value['project_folder'] or current['file_key'] != value['file_key'] or current['unit_id'] != value['unit_id']):
            _issue(issues, 'snapshot_identity_mismatch', table, [row])
        result = dict(value)
        result['folder'] = result.pop('project_folder')
        result.update(project_id=project, document_id=document)
        if public:
            result.pop('folder')
        return result

    receipts = []
    for row in conn.execute('SELECT * FROM edit_operations'):
        row = dict(row)
        try:
            value = json.loads(row['result'])
            if (not isinstance(value, dict) or set(value) != {'success', 'entries', 'operation_id'} or value['success'] is not True or
                    value['operation_id'] != row['operation_id'] or not isinstance(value['entries'], list) or not value['entries']):
                raise ValueError()
            value['entries'] = [snapshot(entry, 'edit_operations', row, public=True) for entry in value['entries']]
            ids = [entry.get('id') for entry in value['entries'] if isinstance(entry, dict)]
            if any(type(identity) is not int for identity in ids) or len(ids) != len(set(ids)):
                _issue(issues, 'invalid_entry_snapshot', 'edit_operations', [row])
            receipts.append((row['actor_key'], row['operation_id'], value))
        except (ValueError, TypeError, RecursionError):
            _issue(issues, 'unsupported_edit_receipt', 'edit_operations', [row])
    events = []
    allowed = {'event_id', 'project_id', 'document_id', 'entry_id', 'source', 'text', 'changes', 'user_id',
               'surface', 'operation_id', 'revision', 'entry', 'source_locale', 'target_locale'}
    required = allowed - {'document_id', 'source_locale', 'target_locale'}
    for row in conn.execute('SELECT * FROM edit_outbox'):
        row = dict(row)
        try:
            value = json.loads(row['payload'])
            if not isinstance(value, dict) or not required <= value.keys() or value.keys() - allowed or value['event_id'] != row['id'] or value['project_id'] != row['project_id']:
                raise ValueError()
            if (not isinstance(value['source'], str) or not isinstance(value['text'], str) or
                    not isinstance(value['changes'], dict) or value['changes'].keys() - {'source_text', 'target_text', 'is_locked', 'lock_note', 'entry_status'} or
                    value['surface'] not in ('editor', 'native', 'review', 'bulk', 'copy', 'ai', 'import') or
                    not isinstance(value['operation_id'], str) or not value['operation_id'] or
                    value['user_id'] is not None and type(value['user_id']) is not int or
                    any(field in value and not isinstance(value[field], str) for field in ('source_locale', 'target_locale'))):
                raise ValueError()
            value['entry'] = snapshot(value['entry'], 'edit_outbox', row, row['project_id'], value.get('document_id'))
            entry = value['entry']
            if isinstance(entry, dict) and (value['entry_id'] != entry.get('id') or value['revision'] != entry.get('revision')):
                _issue(issues, 'snapshot_identity_mismatch', 'edit_outbox', [row])
            if isinstance(entry, dict):
                value['document_id'] = entry.get('document_id')
            events.append((row['id'], value))
        except (ValueError, TypeError, RecursionError):
            _issue(issues, 'unsupported_edit_event', 'edit_outbox', [row])
    return mapped, receipts, events


def document_identity_preflight(conn):
    """Read-only V26 check; safe hashes describe blockers and preserved data."""
    from .migrations import MIGRATIONS
    issues = []
    try:
        ledger = [tuple(row) for row in conn.execute('SELECT version,name FROM schema_migrations ORDER BY version')]
    except sqlite3.DatabaseError:
        ledger = []
    if ledger != [(m.version, m.name) for m in MIGRATIONS[:26]]:
        _issue(issues, 'unsupported_ledger', 'schema_migrations', count=1)
    document_schema_issues(conn, issues)
    report = {'version': 1, 'module': 'document_identity', 'source_schema': 26,
              'ready': False, 'ledger_hash': _hash(ledger), 'blockers': issues, 'invariants': {}}
    if any(issue['code'] == 'unsupported_document_schema' for issue in issues):
        return report
    try:
        violations = [tuple(row) for row in conn.execute('PRAGMA foreign_key_check')]
        if violations:
            _issue(issues, 'foreign_key_violation', 'schema', violations)
        mapped, receipts, events = _prepare(conn, issues)
        report['invariants'] = {table: {'count': len(rows), 'mapped_rows_hash': _hash(sorted(rows, key=_hash))}
                                for table, rows in mapped.items()}
        report['invariants']['receipts_hash'] = _hash(receipts)
        report['invariants']['events_hash'] = _hash(events)
        for table, content in (('edit_operations', 'result'), ('edit_outbox', 'payload')):
            metadata = [{key: value for key, value in dict(row).items() if key != content}
                        for row in conn.execute('SELECT * FROM ' + table)]
            report['invariants'][table] = {'metadata_hash': _hash(sorted(metadata, key=_hash))}
        report['invariants']['sequences'] = {row['name']: row['seq'] for row in conn.execute('SELECT * FROM sqlite_sequence') if row['name'] in TABLES}
        for table in ('translator_editor_history', 'translator_editor_attachments', 'comment_operations', 'event_deliveries', 'dialogue_query_clock'):
            report['invariants'][table] = {'rows_hash': _hash(sorted([dict(row) for row in conn.execute('SELECT * FROM ' + table)], key=_hash))}
    except (sqlite3.DatabaseError, KeyError, TypeError):
        _issue(issues, 'unreadable_document_relations', 'schema', count=1)
    report['ready'] = not issues
    return report


def document_identity(conn, _):
    """Replace parent first without renaming old; caller suspended FK before BEGIN."""
    from .migrations import MigrationError
    report = document_identity_preflight(conn)
    if not report['ready']:
        codes = ', '.join(sorted({issue['code'] for issue in report['blockers']}))
        error = MigrationError('Document identity migration blocked (' + codes +
                               '). Keep the original backup; reconcile the preflight report before retrying.')
        error.report = report
        raise error
    if conn.execute('PRAGMA foreign_keys').fetchone()[0] != 0:
        raise MigrationError('Document identity requires the isolated FK-safe migration runner')
    mapped, receipts, events = _prepare(conn, [])
    for table in TABLES:
        conn.execute(TABLE_SQL[table].replace('CREATE TABLE ' + table, 'CREATE TABLE ' + table + '_v27', 1))
        rows = mapped[table]
        if rows:
            fields = list(rows[0])
            conn.executemany('INSERT INTO ' + table + '_v27(' + ','.join(fields) + ') VALUES (' + ','.join('?' for _ in fields) + ')',
                             [tuple(row[field] for field in fields) for row in rows])
        copied = [dict(row) for row in conn.execute('SELECT * FROM ' + table + '_v27')]
        if _hash(sorted(copied, key=_hash)) != report['invariants'][table]['mapped_rows_hash']:
            raise MigrationError('Document identity row preservation invariant failed')
        conn.execute('DROP TABLE ' + table)
        conn.execute('ALTER TABLE ' + table + '_v27 RENAME TO ' + table)
    for sql in INDEX_SQL.values():
        conn.execute(sql)
    for table in (ENTRIES, COMMENTS):
        for action in ('INSERT', 'UPDATE', 'DELETE'):
            conn.execute(clock_sql(table, action))
    for table, high_water in report['invariants']['sequences'].items():
        conn.execute('UPDATE sqlite_sequence SET seq=MAX(seq,?) WHERE name=?', (high_water, table))
        if conn.execute('SELECT 1 FROM sqlite_sequence WHERE name=?', (table,)).fetchone() is None:
            conn.execute('INSERT INTO sqlite_sequence(name,seq) VALUES (?,?)', (table, high_water))
    for actor, operation, value in receipts:
        conn.execute('UPDATE edit_operations SET result=? WHERE actor_key=? AND operation_id=?',
                     (json.dumps(value, ensure_ascii=False), actor, operation))
    for identity, value in events:
        conn.execute('UPDATE edit_outbox SET payload=? WHERE id=?', (json.dumps(value, ensure_ascii=False), identity))
    for table, content in (('edit_operations', 'result'), ('edit_outbox', 'payload')):
        metadata = [{key: value for key, value in dict(row).items() if key != content}
                    for row in conn.execute('SELECT * FROM ' + table)]
        if _hash(sorted(metadata, key=_hash)) != report['invariants'][table]['metadata_hash']:
            raise MigrationError('Document identity receipt metadata preservation invariant failed')
    actual_receipts = [(row['actor_key'], row['operation_id'], json.loads(row['result']))
                       for row in conn.execute('SELECT * FROM edit_operations')]
    actual_events = [(row['id'], json.loads(row['payload'])) for row in conn.execute('SELECT * FROM edit_outbox')]
    if _hash(actual_receipts) != report['invariants']['receipts_hash'] or _hash(actual_events) != report['invariants']['events_hash']:
        raise MigrationError('Document identity historical snapshot preservation invariant failed')
    for table in ('translator_editor_history', 'translator_editor_attachments', 'comment_operations', 'event_deliveries', 'dialogue_query_clock'):
        actual = _hash(sorted([dict(row) for row in conn.execute('SELECT * FROM ' + table)], key=_hash))
        if actual != report['invariants'][table]['rows_hash']:
            raise MigrationError('Document identity historical child preservation invariant failed')
