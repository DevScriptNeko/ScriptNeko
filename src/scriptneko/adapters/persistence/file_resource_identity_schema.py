"""V28 exact file/TM catalog relations; the runner owns the FK-safe rebuild.

No identity is created, no extension SQL is copied, and historical command
receipts stay byte exact. Group membership preserves every JSON array position,
including duplicate documents and groups with no members.
"""
import json
import sqlite3

from .document_identity_schema import _catalog
from .project_identity_migration import _hash, _identifier, _issue, _legacy_sql, _relative_key, _sql_signature


STATUS = 'translator_editor_file_status'
ASSIGNMENTS = 'translator_file_assignments'
GROUPS = 'translator_editor_file_groups'
MEMBERS = 'translator_editor_file_group_members'
MEMORY = 'translator_translation_memory'
GENERATIONS = 'tm_generations'
TABLES = (STATUS, ASSIGNMENTS, GROUPS, MEMORY, GENERATIONS)
TABLE_SQL = {
    STATUS: '''CREATE TABLE translator_editor_file_status (
        document_id TEXT NOT NULL PRIMARY KEY REFERENCES documents(id) ON DELETE RESTRICT,
        status TEXT DEFAULT 'incomplete' CHECK(status IN ('complete','incomplete')),
        updated_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        pipeline_status TEXT DEFAULT 'untranslated')''',
    ASSIGNMENTS: '''CREATE TABLE translator_file_assignments (
        document_id TEXT NOT NULL PRIMARY KEY REFERENCES documents(id) ON DELETE RESTRICT,
        user_id INTEGER NOT NULL REFERENCES translator_users(id) ON DELETE CASCADE,
        assigned_by INTEGER, assigned_at DATETIME DEFAULT CURRENT_TIMESTAMP)''',
    GROUPS: '''CREATE TABLE translator_editor_file_groups (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
        group_name TEXT NOT NULL, sort_order INTEGER DEFAULT 0,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        revision INTEGER NOT NULL DEFAULT 0, UNIQUE(project_id,group_name))''',
    MEMBERS: '''CREATE TABLE translator_editor_file_group_members (
        group_id INTEGER NOT NULL REFERENCES translator_editor_file_groups(id) ON DELETE CASCADE,
        position INTEGER NOT NULL CHECK(typeof(position)='integer' AND position>=0),
        document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE RESTRICT,
        PRIMARY KEY(group_id,position))''',
    MEMORY: '''CREATE TABLE translator_translation_memory (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
        source_text TEXT NOT NULL, target_text TEXT NOT NULL,
        usage_count INTEGER DEFAULT 1, last_used_at TEXT DEFAULT CURRENT_TIMESTAMP,
        created_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        source_locale TEXT NOT NULL DEFAULT 'en', target_locale TEXT NOT NULL DEFAULT 'pl',
        UNIQUE(project_id,source_locale,target_locale,source_text))''',
    GENERATIONS: '''CREATE TABLE tm_generations (
        project_id TEXT NOT NULL PRIMARY KEY REFERENCES projects(id) ON DELETE RESTRICT,
        revision INTEGER NOT NULL)''',
}
OLD_TABLE_SQL = {
    STATUS: _legacy_sql(STATUS).replace('PRIMARY KEY(project_folder, file_key)',
                                      "pipeline_status TEXT DEFAULT 'untranslated', PRIMARY KEY(project_folder, file_key)"),
    ASSIGNMENTS: _legacy_sql(ASSIGNMENTS),
    GROUPS: _legacy_sql(GROUPS).replace('UNIQUE(project_folder, group_name)',
                                      'revision INTEGER NOT NULL DEFAULT 0, UNIQUE(project_folder, group_name)'),
    MEMORY: '''CREATE TABLE translator_translation_memory (
        id INTEGER PRIMARY KEY AUTOINCREMENT, project_folder TEXT NOT NULL,
        source_text TEXT NOT NULL, target_text TEXT NOT NULL, usage_count INTEGER DEFAULT 1,
        last_used_at TEXT DEFAULT CURRENT_TIMESTAMP,
        created_by INTEGER REFERENCES translator_users(id) ON DELETE SET NULL,
        source_locale TEXT NOT NULL DEFAULT 'en', target_locale TEXT NOT NULL DEFAULT 'pl',
        UNIQUE(project_folder,source_locale,target_locale,source_text))''',
    GENERATIONS: 'CREATE TABLE tm_generations (project_folder TEXT PRIMARY KEY, revision INTEGER NOT NULL)',
}


def generation_sql(action, *, canonical=True):
    field = 'project_id' if canonical else 'project_folder'
    row = 'OLD' if action == 'DELETE' else 'NEW'
    old_project = '''INSERT INTO tm_generations(project_id,revision)
        SELECT OLD.project_id,1 WHERE OLD.project_id IS NOT NEW.project_id
        ON CONFLICT(project_id) DO UPDATE SET revision=revision+1;''' if canonical and action == 'UPDATE' else ''
    return f'''CREATE TRIGGER tm_generation_{action.lower()} AFTER {action} ON translator_translation_memory BEGIN
        INSERT INTO tm_generations({field},revision) VALUES ({row}.{field},1)
        ON CONFLICT({field}) DO UPDATE SET revision=revision+1; {old_project} END'''


TRIGGER_SQL = {
    'file_group_member_scope_insert': '''CREATE TRIGGER file_group_member_scope_insert
        BEFORE INSERT ON translator_editor_file_group_members
        WHEN (SELECT project_id FROM translator_editor_file_groups WHERE id=NEW.group_id)
             IS NOT (SELECT project_id FROM documents WHERE id=NEW.document_id)
        BEGIN SELECT RAISE(ABORT,'File group document project mismatch'); END''',
    'file_group_member_scope_update': '''CREATE TRIGGER file_group_member_scope_update
        BEFORE UPDATE OF group_id,document_id ON translator_editor_file_group_members
        WHEN (SELECT project_id FROM translator_editor_file_groups WHERE id=NEW.group_id)
             IS NOT (SELECT project_id FROM documents WHERE id=NEW.document_id)
        BEGIN SELECT RAISE(ABORT,'File group document project mismatch'); END''',
    'file_group_scope_update': '''CREATE TRIGGER file_group_scope_update
        BEFORE UPDATE OF project_id ON translator_editor_file_groups
        WHEN EXISTS (SELECT 1 FROM translator_editor_file_group_members m
            JOIN documents d ON d.id=m.document_id WHERE m.group_id=OLD.id AND d.project_id IS NOT NEW.project_id)
        BEGIN SELECT RAISE(ABORT,'File group document project mismatch'); END''',
    'file_group_document_scope_update': '''CREATE TRIGGER file_group_document_scope_update
        BEFORE UPDATE OF project_id ON documents
        WHEN EXISTS (SELECT 1 FROM translator_editor_file_group_members m
            JOIN translator_editor_file_groups g ON g.id=m.group_id
            WHERE m.document_id=OLD.id AND g.project_id IS NOT NEW.project_id)
        BEGIN SELECT RAISE(ABORT,'File group document project mismatch'); END''',
}
TRIGGER_SQL.update({f'tm_generation_{action.lower()}': generation_sql(action)
                    for action in ('INSERT', 'UPDATE', 'DELETE')})


def file_resource_schema_issues(conn, issues, *, canonical=False):
    """Only known host DDL may participate in the rebuild."""
    schema = [dict(row) for row in conn.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")]
    expected = dict(TABLE_SQL if canonical else OLD_TABLE_SQL)
    expected.update(TRIGGER_SQL if canonical else {
        f'tm_generation_{action.lower()}': generation_sql(action, canonical=False)
        for action in ('INSERT', 'UPDATE', 'DELETE')})
    by_name = {row['name']: row for row in schema}
    for name, sql in expected.items():
        actual = by_name.get(name)
        if actual is None or _sql_signature(actual['sql'] or '') != _sql_signature(sql):
            _issue(issues, 'unsupported_file_resource_schema', 'schema', [name])
    targets = (*TABLES, MEMBERS)
    for row in schema:
        if row['tbl_name'] in targets and row['name'] not in expected:
            _issue(issues, 'unsupported_file_resource_extensions', 'schema', [row['name']])
        elif row['type'] in ('view', 'trigger') and row['name'] not in expected:
            if any(table in _sql_signature(row['sql'] or '') for table in targets):
                _issue(issues, 'unsupported_file_resource_dependents', 'schema', [row['name']])
        elif row['type'] == 'table' and row['name'] not in targets:
            if any(fk['table'] in targets for fk in conn.execute('PRAGMA foreign_key_list(' + _identifier(row['name']) + ')')):
                _issue(issues, 'unsupported_file_resource_dependents', 'schema', [row['name']])


def _prepare(conn, issues, *, canonical=False):
    projects, documents, folders, keys = _catalog(conn, issues)
    users = {row['id'] for row in conn.execute('SELECT id FROM translator_users')}
    original = {table: [dict(row) for row in conn.execute('SELECT * FROM ' + table)] for table in TABLES}
    mapped = {table: [] for table in (*TABLES, MEMBERS)}
    for table in TABLES:
        for old in original[table]:
            row = dict(old)
            if canonical:
                project_id = row.get('project_id')
            else:
                project_id = folders.get(row.pop('project_folder'))
            if table in (STATUS, ASSIGNMENTS):
                if canonical:
                    document_id = row['document_id']
                    if document_id not in documents:
                        _issue(issues, 'missing_document_identity', table, [old])
                else:
                    key = row.pop('file_key')
                    if not _relative_key(key):
                        _issue(issues, 'invalid_file_key', table, [old])
                    document_id = keys.get((project_id, key))
                    if document_id is None:
                        _issue(issues, 'missing_document_identity', table, [old])
                    row['document_id'] = document_id
            else:
                row['project_id'] = project_id
            if not canonical and project_id is None:
                _issue(issues, 'unmapped_project_folder', table, [old])
            elif table not in (STATUS, ASSIGNMENTS) and project_id not in projects:
                _issue(issues, 'missing_project_identity', table, [old])
            if table == GROUPS and not canonical:
                try:
                    members = json.loads(row.pop('file_keys'))
                    if not isinstance(members, list) or any(not _relative_key(key) for key in members):
                        raise ValueError()
                    for position, key in enumerate(members):
                        document = keys.get((project_id, key))
                        if document is None:
                            _issue(issues, 'missing_group_document_identity', table, [old])
                        mapped[MEMBERS].append({'group_id': row['id'], 'position': position, 'document_id': document})
                except (ValueError, TypeError, RecursionError):
                    _issue(issues, 'invalid_group_membership', table, [old])
            if table == GENERATIONS and (type(row['revision']) is not int or row['revision'] < 0):
                _issue(issues, 'invalid_tm_generation', table, [old])
            author = {STATUS: 'updated_by', ASSIGNMENTS: 'user_id', MEMORY: 'created_by'}.get(table)
            if author and row[author] is not None and row[author] not in users:
                _issue(issues, 'missing_file_resource_user', table, [old])
            mapped[table].append(row)
    if canonical:
        groups = {row['id']: row for row in mapped[GROUPS]}
        mapped[MEMBERS] = [dict(row) for row in conn.execute('SELECT * FROM ' + MEMBERS)]
        for row in mapped[MEMBERS]:
            group, document = groups.get(row['group_id']), documents.get(row['document_id'])
            if group is None or document is None or group['project_id'] != document['project_id']:
                _issue(issues, 'group_document_project_mismatch', MEMBERS, [row])
            if type(row['position']) is not int or row['position'] < 0:
                _issue(issues, 'invalid_group_member_position', MEMBERS, [row])
    return mapped


def membership_manifest(rows):
    valid = all(type(row['group_id']) is int and type(row['position']) is int for row in rows)
    ordered = sorted(rows, key=lambda row: (row['group_id'], row['position'])) if valid else sorted(rows, key=_hash)
    return {'count': len(ordered), 'ordered_rows_hash': _hash(ordered)}


def file_resource_identity_preflight(conn, *, canonical=False):
    """Read-only V27 migration or V28 relation report in the caller's snapshot."""
    from .migrations import MIGRATIONS
    from .project_identity_migration import HOST_TABLES
    issues = []
    source_version = 28 if canonical else 27
    try:
        ledger = [tuple(row) for row in conn.execute('SELECT version,name FROM schema_migrations ORDER BY version')]
    except sqlite3.DatabaseError:
        ledger = []
    if ledger != [(m.version, m.name) for m in MIGRATIONS[:source_version]]:
        _issue(issues, 'unsupported_ledger', 'schema_migrations', count=1)
    file_resource_schema_issues(conn, issues, canonical=canonical)
    result = {'version': 1, 'module': 'file_resource_identity', 'source_schema': source_version,
              'ledger_hash': _hash(ledger), 'ready': False, 'blockers': issues, 'invariants': {}}
    if any(issue['code'] == 'unsupported_file_resource_schema' for issue in issues):
        return result
    try:
        mapped = _prepare(conn, issues, canonical=canonical)
    except (sqlite3.DatabaseError, KeyError, TypeError, ValueError, AttributeError, RecursionError):
        _issue(issues, 'unsupported_file_resource_data', 'schema', count=1)
        return result
    for table, rows in mapped.items():
        result['invariants'][table] = {'count': len(rows), 'mapped_rows_hash': _hash(sorted(rows, key=_hash))}
    result['invariants']['membership'] = membership_manifest(mapped[MEMBERS])
    result['invariants']['sequences'] = {row['name']: row['seq'] for row in conn.execute(
        'SELECT name,seq FROM sqlite_sequence WHERE name IN (?,?)', (GROUPS, MEMORY))}
    # Everything outside the five rebuilt tables is evidence, not a second writer.
    preserved = {}
    for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
        table = row['name']
        if table not in HOST_TABLES:
            _issue(issues, 'unsupported_extension_table', 'schema', [table])
            continue
        if table not in (*TABLES, MEMBERS):
            rows = [dict(value) for value in conn.execute('SELECT * FROM ' + _identifier(table))]
            preserved[table] = {'count': len(rows), 'rows_hash': _hash(sorted(rows, key=_hash))}
    result['invariants']['preserved'] = preserved
    foreign_keys = [tuple(row) for row in conn.execute('PRAGMA foreign_key_check')]
    if foreign_keys:
        _issue(issues, 'foreign_key_violation', 'schema', foreign_keys)
    if [tuple(row) for row in conn.execute('PRAGMA integrity_check')] != [('ok',)]:
        _issue(issues, 'database_integrity', 'schema', count=1)
    result['ready'] = not issues
    return result


def file_resource_identity(conn, _):
    """Append-only V28. Create/copy/drop/rename only frozen, known tables."""
    from .migrations import MigrationError
    report = file_resource_identity_preflight(conn)
    if not report['ready']:
        codes = ', '.join(sorted({issue['code'] for issue in report['blockers']}))
        error = MigrationError('File resource identity migration blocked (' + codes +
                               '). Keep the original backup; reconcile the preflight report before retrying.')
        error.report = report
        raise error
    if conn.execute('PRAGMA foreign_keys').fetchone()[0] != 0:
        raise MigrationError('File resource identity requires the isolated FK-safe migration runner')
    mapped = _prepare(conn, [])
    for table in TABLES:
        conn.execute(TABLE_SQL[table].replace('CREATE TABLE ' + table, 'CREATE TABLE ' + table + '_v28', 1))
        rows = mapped[table]
        if rows:
            fields = list(rows[0])
            conn.executemany('INSERT INTO ' + table + '_v28(' + ','.join(fields) + ') VALUES (' + ','.join('?' for _ in fields) + ')',
                             [tuple(row[field] for field in fields) for row in rows])
        copied = [dict(row) for row in conn.execute('SELECT * FROM ' + table + '_v28')]
        if _hash(sorted(copied, key=_hash)) != report['invariants'][table]['mapped_rows_hash']:
            raise MigrationError('File resource identity row preservation invariant failed')
        conn.execute('DROP TABLE ' + table)
        conn.execute('ALTER TABLE ' + table + '_v28 RENAME TO ' + table)
    conn.execute(TABLE_SQL[MEMBERS])
    conn.executemany('INSERT INTO ' + MEMBERS + '(group_id,position,document_id) VALUES (?,?,?)',
                     [(row['group_id'], row['position'], row['document_id']) for row in mapped[MEMBERS]])
    actual_members = [dict(row) for row in conn.execute('SELECT * FROM ' + MEMBERS)]
    if membership_manifest(actual_members) != report['invariants']['membership']:
        raise MigrationError('File resource identity ordered membership preservation invariant failed')
    for table, high_water in report['invariants']['sequences'].items():
        conn.execute('UPDATE sqlite_sequence SET seq=MAX(seq,?) WHERE name=?', (high_water, table))
        if conn.execute('SELECT 1 FROM sqlite_sequence WHERE name=?', (table,)).fetchone() is None:
            conn.execute('INSERT INTO sqlite_sequence(name,seq) VALUES (?,?)', (table, high_water))
    for sql in TRIGGER_SQL.values():
        conn.execute(sql)
    for table, expected in report['invariants']['preserved'].items():
        rows = [dict(row) for row in conn.execute('SELECT * FROM ' + _identifier(table))]
        if {'count': len(rows), 'rows_hash': _hash(sorted(rows, key=_hash))} != expected:
            raise MigrationError('File resource identity historical evidence preservation invariant failed')
