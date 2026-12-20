"""V26 exact catalog mapping for ACL/roles; never creates or revives a project.

Reports contain counts and opaque row hashes, never folder names, usernames,
metadata, source text, SQL extensions or command payloads. The caller owns the
transaction/installation lease; these database checks are not a deployment
preflight or a filesystem/backup verification.
"""
from hashlib import sha256
import json
import re
import sqlite3
import unicodedata

from .legacy_schema import SCHEMA
from scriptneko.paths import components


ACCESS = 'translator_project_access'
ROLES = 'translator_user_project_roles'
TABLES = (ACCESS, ROLES)


def _hash(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                             separators=(',', ':'), default=lambda v: {'bytes': v.hex()}).encode()).hexdigest()


def _identifier(name):
    return '"' + name.replace('"', '""') + '"'


def _sql_signature(sql):
    # Only compare schemas. Never execute/rebuild arbitrary extension SQL.
    tokens = re.findall(r"'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|\w+|[^\s]", sql)
    return [token if token.startswith("'") else token.strip('"').lower() for token in tokens]


def _legacy_sql(table):
    match = re.search(r'CREATE TABLE IF NOT EXISTS ' + table + r' \(.*?\n    \);', SCHEMA, re.S)
    return match[0].replace('IF NOT EXISTS ', '').rstrip(';')


def _issue(issues, code, table, rows=(), count=None):
    rows = list(rows)
    issues.append({'code': code, 'table': table, 'count': len(rows) if count is None else count,
                   'row_hashes': [_hash(row) for row in rows[:100]]})


def _ledger(conn):
    from .migrations import MIGRATIONS
    expected = [(migration.version, migration.name) for migration in MIGRATIONS[:25]]
    try:
        actual = [tuple(row) for row in conn.execute('SELECT version,name FROM schema_migrations ORDER BY version')]
    except sqlite3.DatabaseError:
        actual = []
    return actual == expected, actual


def _schema_issues(conn, issues, expected=None):
    schema = conn.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchall()
    for table in TABLES:
        sql = next((row['sql'] for row in schema if row['type'] == 'table' and row['name'] == table), None)
        expected_sql = expected[table] if expected else _legacy_sql(table)
        if sql is None or _sql_signature(sql) != _sql_signature(expected_sql):
            _issue(issues, 'unsupported_acl_schema', table, count=1)
        extensions = [row['name'] for row in schema if row['tbl_name'] == table and row['type'] in ('trigger', 'index')]
        if extensions:
            _issue(issues, 'unsupported_acl_extensions', table, extensions)
    for row in schema:
        if row['type'] in ('view', 'trigger') and row['tbl_name'] not in TABLES:
            tokens = _sql_signature(row['sql'] or '')
            if any(table in tokens for table in TABLES):
                _issue(issues, 'unsupported_acl_dependents', 'schema', [row['name']])
        elif row['type'] == 'table' and row['name'] not in TABLES:
            references = [dict(fk) for fk in conn.execute('PRAGMA foreign_key_list(' + _identifier(row['name']) + ')')
                          if fk['table'] in TABLES]
            if references:
                _issue(issues, 'unsupported_acl_dependents', 'schema', [row['name']])


def access_preflight(conn):
    """Read-only V25 ACL check in the caller's stable database snapshot.

ready covers V26 ACL/roles only; unrelated history is checked by the complete
K07 report. No guesses, writes, new identifiers, commits or file access.
"""
    issues = []
    valid_ledger, ledger = _ledger(conn)
    if not valid_ledger:
        _issue(issues, 'unsupported_ledger', 'schema_migrations', count=1)
    _schema_issues(conn, issues)
    result = {'version': 1, 'module': 'project_access_identity', 'source_schema': 25,
              'ledger_hash': _hash(ledger), 'ready': False, 'blockers': issues, 'invariants': {}}
    if any(issue['code'] == 'unsupported_acl_schema' for issue in issues):
        return result
    projects = {row['folder']: dict(row) for row in conn.execute('SELECT id,folder,metadata FROM projects')}
    users = {row['id'] for row in conn.execute('SELECT id FROM translator_users')}
    referenced = set()
    for table in TABLES:
        rows = [dict(row) for row in conn.execute('SELECT * FROM ' + table)]
        unmapped = [row for row in rows if row['project_folder'] not in projects]
        # granted_by is historical provenance and has never had a user FK.
        invalid_users = [row for row in rows if row['user_id'] not in users]
        if unmapped:
            _issue(issues, 'unmapped_project_folder', table, unmapped)
        if invalid_users:
            _issue(issues, 'missing_acl_user', table, invalid_users)
        if table == ROLES:
            invalid_roles = [row for row in rows if row['role'] not in ('translator', 'editor', 'proofreader')]
            if invalid_roles:
                _issue(issues, 'invalid_project_role', table, invalid_roles)
        mapped = []
        for row in rows:
            folder = row.pop('project_folder')
            referenced.add(folder)
            if folder in projects:
                mapped.append(dict(row, project_id=projects[folder]['id']))
        result['invariants'][table] = {'count': len(rows), 'mapped_count': len(mapped),
                                       'mapped_rows_hash': _hash(sorted(mapped, key=_hash))}
    for folder in referenced & projects.keys():
        row = projects[folder]
        if not isinstance(row['id'], str) or not row['id']:
            _issue(issues, 'invalid_project_identity', 'projects', [row['id']])
        if row['metadata'] is not None:
            try:
                metadata = json.loads(row['metadata'])
                if not isinstance(metadata, dict) or metadata.get('folder') != folder:
                    raise ValueError()
            except (ValueError, TypeError):
                _issue(issues, 'project_metadata_mismatch', 'projects', [row['id']])
    sequence = conn.execute('SELECT seq FROM sqlite_sequence WHERE name=?', (ACCESS,)).fetchone()
    result['invariants']['access_sequence'] = sequence['seq'] if sequence else None
    result['ready'] = not issues
    return result


def project_access_identity(conn, _):
    """Atomic migration invoked under migrate()'s BEGIN IMMEDIATE transaction."""
    from .migrations import MigrationError
    report = access_preflight(conn)
    if not report['ready']:
        codes = ', '.join(sorted({issue['code'] for issue in report['blockers']}))
        error = MigrationError('Project access identity migration blocked (' + codes +
                               '). Keep the original backup; reconcile the preflight report before retrying.')
        error.report = report
        raise error
    conn.execute('''CREATE TABLE translator_project_access_v26 (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES translator_users(id) ON DELETE CASCADE,
        project_id TEXT NOT NULL REFERENCES projects(id),
        granted_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        granted_by INTEGER NOT NULL,
        UNIQUE(user_id,project_id))''')
    conn.execute('''INSERT INTO translator_project_access_v26(id,user_id,project_id,granted_at,granted_by)
        SELECT a.id,a.user_id,p.id,a.granted_at,a.granted_by FROM translator_project_access a
        JOIN projects p ON p.folder=a.project_folder COLLATE BINARY''')
    conn.execute('''CREATE TABLE translator_user_project_roles_v26 (
        user_id INTEGER NOT NULL REFERENCES translator_users(id) ON DELETE CASCADE,
        project_id TEXT NOT NULL REFERENCES projects(id),
        role TEXT NOT NULL CHECK(role IN ('translator','editor','proofreader')),
        PRIMARY KEY(user_id,project_id,role))''')
    conn.execute('''INSERT INTO translator_user_project_roles_v26(user_id,project_id,role)
        SELECT r.user_id,p.id,r.role FROM translator_user_project_roles r
        JOIN projects p ON p.folder=r.project_folder COLLATE BINARY''')
    for table in TABLES:
        mapped = [dict(row) for row in conn.execute('SELECT * FROM ' + table + '_v26')]
        invariant = report['invariants'][table]
        if len(mapped) != invariant['count'] or _hash(sorted(mapped, key=_hash)) != invariant['mapped_rows_hash']:
            raise MigrationError('Project access identity invariant failed; restore the original database backup.')
    for table in TABLES:
        conn.execute('DROP TABLE ' + table)
        conn.execute('ALTER TABLE ' + table + '_v26 RENAME TO ' + table)
    high_water = report['invariants']['access_sequence']
    if high_water is not None:
        conn.execute('UPDATE sqlite_sequence SET seq=MAX(seq,?) WHERE name=?', (high_water, ACCESS))
        if conn.execute('SELECT 1 FROM sqlite_sequence WHERE name=?', (ACCESS,)).fetchone() is None:
            conn.execute('INSERT INTO sqlite_sequence(name,seq) VALUES (?,?)', (ACCESS, high_water))
    for table in TABLES:
        if conn.execute('PRAGMA foreign_key_check(' + table + ')').fetchone():
            raise MigrationError('Project access identity foreign key check failed; reconcile the original backup.')


# The host-owned V25–V28 inventory is deliberately explicit. Extensions get an
# opaque schema fingerprint; they are never interpreted as project relations.
HOST_COLUMNS = {
    'attachment_cleanup': 'project_folder entry_id filename next_attempt attempts',
    'attachment_operations': 'actor_key operation_id fingerprint project_id entry_id project_folder file_key filename kind state result created_at event_pending next_attempt attempts',
    'avatar_adoption': 'version captured',
    'avatar_import_events': 'id import_id state details created_at',
    'avatar_imports': 'id project_id source_name evidence speaker expected_sha256 state issue',
    'browser_sessions': 'token_hash user_id stamp login_key expires_at revoked',
    'chat_operations': 'actor_key operation_id fingerprint result',
    'chat_outbox': 'id project_id recipient_id event payload attempts next_attempt',
    'comment_operations': 'actor_key operation_id fingerprint comment_id created_at',
    'context_adoption': 'version completed',
    'context_import_attempts': 'id project_id evidence issues created_at',
    'dialogue_query_clock': 'id epoch revision',
    'document_baselines': 'document_id source_hash output_hash recipe_hash snapshot',
    'document_import_plans': 'id actor_key document_id payload applied_result created_at',
    'document_workflow_revisions': 'document_id revision',
    'documents': 'id project_id file_key',
    'edit_operations': 'actor_key operation_id fingerprint result created_at',
    'edit_outbox': 'id project_id payload delivered_at attempts created_at',
    'event_deliveries': 'event_id receiver delivered_at attempts next_run error_code',
    'export_artifacts': 'id document_id source_hash output_hash revisions recipe created_at',
    'file_group_operations': 'actor_key operation_id fingerprint result created_at',
    'file_workflow_operations': 'actor_key operation_id fingerprint result created_at',
    'job_control_operations': 'operation_id actor_id job_id request_hash result created_at',
    'job_retention_operations': 'operation_id actor_id request_hash result created_at',
    'job_submission_operations': 'operation_id actor_id project_id request_hash result created_at',
    'legacy_glossary_v3': 'id project_folder term translation notes created_by created_at updated_at',
    'legacy_imports': 'name sha256 imported_at',
    'legacy_translation_memory_v3': 'id project_folder source_text target_text usage_count last_used_at created_by',
    'projects': 'id folder storage_key metadata created_at',
    'queue_adoption': 'version completed',
    'queue_pause_operations': 'operation_id actor_id revision result created_at',
    'queue_start_fence': 'id revision',
    'queue_start_items': 'operation_id position scope state error_code job_id',
    'queue_start_operations': 'operation_id actor_id state created_at',
    'schema_migrations': 'version name applied_at',
    'sqlite_sequence': 'name seq',
    'task_operations': 'actor_key operation_id fingerprint result created_at',
    'task_reads': 'actor_key task_id',
    'tm_generations': 'project_folder revision',
    'translation_attempts': 'id batch_id number state started_at finished_at error_code',
    'translation_baselines': 'project_id file_key payload',
    'translation_batches': 'id job_id position snapshot state result operation_id unit_count',
    'translation_jobs': 'id folder file_key project_id actor_id provider source_hash snapshot state cancel_requested lease_owner lease_until next_run error_code error_message created_at updated_at control_revision',
    'translator_chat_group_members': 'group_id user_id added_at',
    'translator_chat_group_messages': 'id group_id from_user_id body created_at',
    'translator_chat_group_reads': 'group_id user_id last_read_id',
    'translator_chat_groups': 'id project_folder name created_by created_at revision',
    'translator_chat_messages': 'id from_user_id to_user_id body is_read created_at',
    'translator_comments': 'id file_key unit_id user_id comment_text created_at',
    'translator_dialogue_files': 'id project_folder filename role status dialogue_count last_sync',
    'translator_dialogue_history': 'id dialogue_id user_id old_content new_content edited_at ip_address',
    'translator_dialogues': 'id project_folder dialogue_key speaker_id ns_tag bustup_tag voice_tag wait_tag report_tag lipsync_tag source_content target_content source_file target_file order_in_file last_edited_by last_modified is_locked',
    'translator_edit_history': 'id file_key unit_id user_id old_text new_text edited_at ip_address',
    'translator_editor_attachments': 'id entry_id project_folder file_key filename user_id created_at',
    'translator_editor_entries': 'id project_folder file_key unit_id source_text target_text speaker unit_order last_edited_by last_modified is_locked last_edited_ip lock_note entry_status revision',
    'translator_editor_file_groups': 'id project_folder group_name file_keys sort_order created_at revision',
    'translator_editor_file_group_members': 'group_id position document_id',
    'translator_editor_file_status': 'project_folder file_key status updated_by updated_at pipeline_status',
    'translator_editor_history': 'id entry_id user_id old_text new_text edited_at ip_address revision operation_id changes old_source_text new_source_text',
    'translator_editor_notifications': 'id user_id project_folder file_key entry_id unit_id from_user_id from_username message is_read created_at task_id',
    'translator_editor_sync_meta': 'project_folder file_key src_mtime out_mtime template_sig',
    'translator_file_assignments': 'project_folder file_key user_id assigned_by assigned_at',
    'translator_glossary': 'id project_folder term translation notes created_by created_at updated_at source_locale target_locale',
    ACCESS: 'id user_id project_folder granted_at granted_by',
    'translator_task_comments': 'id task_id user_id body created_at',
    'translator_tasks': 'id project_folder title body status category assigned_to assign_everyone file_key entry_id unit_id created_by created_at updated_at revision',
    'translator_translation_memory': 'id project_folder source_text target_text usage_count last_used_at created_by source_locale target_locale',
    ROLES: 'user_id project_folder role',
    'translator_user_roles': 'user_id role',
    'translator_users': 'id username password_hash role is_active created_at created_by',
}
HOST_TABLES = frozenset(HOST_COLUMNS)
V27_COLUMNS = {
    'translator_editor_entries': 'id document_id unit_id source_text target_text speaker unit_order last_edited_by last_modified is_locked last_edited_ip lock_note entry_status revision',
    'translator_comments': 'id kind entry_id document_id unit_id user_id comment_text created_at',
    'translator_edit_history': 'id document_id unit_id user_id old_text new_text edited_at ip_address',
}
V28_COLUMNS = {
    'translator_editor_file_status': 'document_id status updated_by updated_at pipeline_status',
    'translator_file_assignments': 'document_id user_id assigned_by assigned_at',
    'translator_editor_file_groups': 'id project_id group_name sort_order created_at revision',
    'translator_translation_memory': 'id project_id source_text target_text usage_count last_used_at created_by source_locale target_locale',
    'tm_generations': 'project_id revision',
}
V29_COLUMNS = {
    'translator_tasks': 'id project_id title body status category assigned_to assign_everyone document_id entry_id created_by created_at updated_at revision context_snapshot',
    'translator_editor_notifications': 'id user_id project_id document_id entry_id from_user_id from_username message is_read created_at task_id target_kind context_snapshot',
    'translator_chat_groups': 'id project_id name created_by created_at revision',
    'chat_outbox': HOST_COLUMNS['chat_outbox'],
    'translator_editor_attachments': 'id entry_id document_id filename user_id created_at',
    'attachment_operations': 'actor_key operation_id fingerprint project_id entry_id target_document_id storage_folder file_key filename kind state result created_at event_pending next_attempt attempts',
    'attachment_cleanup': 'project_id storage_folder entry_id filename next_attempt attempts',
}

JSON_COLUMNS = {
    'attachment_operations': ('result',), 'avatar_import_events': ('details',),
    'avatar_imports': ('evidence',), 'chat_operations': ('result',), 'chat_outbox': ('payload',),
    'context_import_attempts': ('evidence', 'issues'), 'document_baselines': ('snapshot',),
    'document_import_plans': ('payload', 'applied_result'), 'edit_operations': ('result',),
    'edit_outbox': ('payload',), 'export_artifacts': ('revisions', 'recipe'),
    'file_group_operations': ('result',), 'file_workflow_operations': ('result',),
    'job_control_operations': ('result',), 'job_retention_operations': ('result',),
    'job_submission_operations': ('result',), 'queue_pause_operations': ('result',),
    'queue_start_items': ('scope',), 'task_operations': ('result',),
    'translation_baselines': ('payload',), 'translation_batches': ('snapshot', 'result'),
    'translation_jobs': ('snapshot',), 'translator_editor_file_groups': ('file_keys',),
    'translator_editor_history': ('changes',),
}


def _relative_key(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 1024 or '\\' in value or re.search('[\ud800-\udfff]', value):
        return False
    try:
        components(value)  # Pure validation, including portable reserved names.
        return True
    except ValueError:
        return False


def _digest(value):
    return isinstance(value, str) and re.fullmatch('[a-f0-9]{64}', value) is not None


def _queue_scope(value):
    fields = {'project_id', 'folder', 'file_key', 'metadata_revision', 'job_id', 'revision', 'action', 'source_hash', 'error'}
    if not isinstance(value, dict) or set(value) != fields or not _digest(value['metadata_revision']):
        return False
    if value['error'] not in (None, 'input', 'changed') or (not _digest(value['source_hash']) and
                                                         not (value['source_hash'] is None and value['error'] is not None)):
        return False
    return (value['action'] == 'create' and value['job_id'] is None and value['revision'] is None) or \
        (value['action'] == 'resume' and isinstance(value['job_id'], str) and bool(value['job_id']) and
         type(value['revision']) is int and value['revision'] >= 0)


def _lookup(mapping, key):
    try:
        return mapping.get(key)
    except TypeError:
        return None


def _v26_access_preflight(conn):
    issues = []
    expected_access = '''CREATE TABLE translator_project_access (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES translator_users(id) ON DELETE CASCADE,
        project_id TEXT NOT NULL REFERENCES projects(id),
        granted_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        granted_by INTEGER NOT NULL,
        UNIQUE(user_id,project_id))'''
    expected_roles = '''CREATE TABLE translator_user_project_roles (
        user_id INTEGER NOT NULL REFERENCES translator_users(id) ON DELETE CASCADE,
        project_id TEXT NOT NULL REFERENCES projects(id),
        role TEXT NOT NULL CHECK(role IN ('translator','editor','proofreader')),
        PRIMARY KEY(user_id,project_id,role))'''
    _schema_issues(conn, issues, {ACCESS: expected_access, ROLES: expected_roles})
    invariants = {}
    if not any(issue['code'] == 'unsupported_acl_schema' for issue in issues):
        projects = {row['id']: dict(row) for row in conn.execute('SELECT id,folder,metadata FROM projects')}
        users = {row['id'] for row in conn.execute('SELECT id FROM translator_users')}
        for table in TABLES:
            rows = [dict(row) for row in conn.execute('SELECT * FROM ' + table)]
            missing_projects = [row for row in rows if row['project_id'] not in projects]
            missing_users = [row for row in rows if row['user_id'] not in users]
            if missing_projects:
                _issue(issues, 'missing_project_identity', table, missing_projects)
            if missing_users:
                _issue(issues, 'missing_acl_user', table, missing_users)
            if table == ROLES:
                invalid_roles = [row for row in rows if row['role'] not in ('translator', 'editor', 'proofreader')]
                if invalid_roles:
                    _issue(issues, 'invalid_project_role', table, invalid_roles)
            invariants[table] = {'count': len(rows), 'mapped_count': len(rows),
                                 'mapped_rows_hash': _hash(sorted(rows, key=_hash))}
        sequence = conn.execute('SELECT seq FROM sqlite_sequence WHERE name=?', (ACCESS,)).fetchone()
        invariants['access_sequence'] = sequence['seq'] if sequence else None
    return {'version': 1, 'module': 'project_access_identity', 'source_schema': 26,
            'ready': not issues, 'blockers': issues, 'invariants': invariants}


def identity_preflight(conn):
    """Complete read-only DB relation report for a V25–V31 backup snapshot.

The caller MUST hold a stable read transaction (or provide an immutable private
backup connection). This function never migrates, adopts, commits or opens
filesystem paths. ready describes DB relationships, not filesystem provenance,
offline ownership, verified backup readiness, or completion of K07b-f.
"""
    from .migrations import MIGRATIONS
    issues, observations = [], []
    schema = [dict(row) for row in conn.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')]
    tables = {row['name']: row for row in schema if row['type'] == 'table'}
    try:
        ledger = [tuple(row) for row in conn.execute('SELECT version,name FROM schema_migrations ORDER BY version')] if 'schema_migrations' in tables else []
    except sqlite3.DatabaseError:
        ledger = []
    version = len(ledger)
    if version not in (25, 26, 27, 28, 29, 30, 31) or ledger != [(m.version, m.name) for m in MIGRATIONS[:version]]:
        _issue(issues, 'unsupported_ledger', 'schema_migrations', count=1)
    inventory, data = {}, {}
    for table in sorted(tables):
        if table not in HOST_TABLES:
            _issue(issues, 'unsupported_extension_table', 'schema', [table])
            continue
        try:
            columns = list(conn.execute('PRAGMA table_info(' + _identifier(table) + ')'))
            keys = [row['name'] for row in sorted(columns, key=lambda row: row['pk']) if row['pk']]
            rows = [dict(row) for row in conn.execute('SELECT * FROM ' + _identifier(table))]
            # sqlite_sequence has no PK: its table name is its durable identity.
            if table == 'sqlite_sequence':
                keys = ['name']
            ids = [{key: row[key] for key in keys} if keys else _hash(row) for row in rows]
            inventory[table] = {'count': len(rows), 'ids_hash': _hash(sorted(ids, key=_hash)),
                                'rows_hash': _hash(sorted(rows, key=_hash))}
            expected = HOST_COLUMNS[table].replace('project_folder', 'project_id') if table in TABLES and version >= 26 else HOST_COLUMNS[table]
            if version >= 27 and table in V27_COLUMNS:
                expected = V27_COLUMNS[table]
            if version >= 28 and table in V28_COLUMNS:
                expected = V28_COLUMNS[table]
            if version >= 29 and table in V29_COLUMNS:
                expected = V29_COLUMNS[table]
            if version >= 30 and table == 'translation_jobs':
                expected += ' document_id source_context'
            if {column['name'] for column in columns} != set(expected.split()):
                _issue(issues, 'unsupported_host_columns', table, count=1)
            else:
                data[table] = rows
        except sqlite3.DatabaseError:
            _issue(issues, 'unreadable_host_table', table, count=1)
    expected_tables = HOST_TABLES if version >= 28 else HOST_TABLES - {'translator_editor_file_group_members'}
    for missing in sorted(expected_tables - tables.keys() - {'sqlite_sequence'}):
        _issue(issues, 'missing_host_table', missing, count=1)
    try:
        integrity = conn.execute('PRAGMA integrity_check').fetchall()
        integrity_ok = [tuple(row) for row in integrity] == [('ok',)]
        if not integrity_ok:
            _issue(issues, 'database_integrity', 'schema', [tuple(row) for row in integrity])
        foreign_keys = [tuple(row) for row in conn.execute('PRAGMA foreign_key_check')]
        if foreign_keys:
            _issue(issues, 'foreign_key_violation', 'schema', foreign_keys)
    except sqlite3.DatabaseError:
        integrity_ok, foreign_keys = False, [None]
        _issue(issues, 'database_integrity', 'schema', count=1)
    try:
        access = access_preflight(conn) if version == 25 else _v26_access_preflight(conn)
        issues.extend(access['blockers'])
    except (sqlite3.DatabaseError, KeyError, TypeError):
        access = {'ready': False, 'blockers': [], 'invariants': {}}
        _issue(issues, 'unreadable_acl_relations', 'schema', count=1)
    if version in (27, 28):
        from .document_identity_schema import document_schema_issues
        document_schema_issues(conn, issues, canonical=True)
    file_resources = None
    if version in (27, 28):
        from .file_resource_identity_schema import file_resource_identity_preflight
        try:
            file_resources = file_resource_identity_preflight(conn, canonical=version >= 28)
            issues.extend(file_resources['blockers'])
        except (sqlite3.DatabaseError, KeyError, TypeError):
            _issue(issues, 'unreadable_file_resource_relations', 'schema', count=1)
    collaboration = None
    if version in (28, 29):
        from .collaboration_identity_schema import collaboration_identity_preflight
        try:
            collaboration = collaboration_identity_preflight(conn, canonical=version == 29)
            issues.extend(collaboration['blockers'])
            observations.extend(collaboration['observations'])
        except (sqlite3.DatabaseError, KeyError, TypeError, ValueError):
            _issue(issues, 'unreadable_collaboration_relations', 'schema', count=1)
    if version >= 29:
        from .file_resource_identity_schema import file_resource_schema_issues, _prepare as prepare_files, membership_manifest
        file_issues = []
        file_resource_schema_issues(conn, file_issues, canonical=True)
        try:
            mapped_files = prepare_files(conn, file_issues, canonical=True)
            file_resources = {'ready': not file_issues, 'blockers': file_issues,
                              'invariants': {'membership': membership_manifest(mapped_files['translator_editor_file_group_members'])}}
        except (sqlite3.DatabaseError, KeyError, TypeError, ValueError):
            _issue(file_issues, 'unreadable_file_resource_relations', 'schema', count=1)
        issues.extend(file_issues)
    job_identity = None
    if version in (30, 31):
        from .job_identity_schema import job_identity_preflight
        from .collaboration_identity_schema import _prepare as prepare_collaboration, _chat_receipts
        job_identity = job_identity_preflight(conn, canonical=True)
        issues.extend(job_identity['blockers'])
        observations.extend(job_identity['observations'])
        collaboration_issues = []
        mapped = prepare_collaboration(conn, collaboration_issues, observations, canonical=True)
        mapped['chat_operations'] = _chat_receipts(conn, collaboration_issues, canonical=True)
        collaboration = {'ready': not collaboration_issues, 'blockers': collaboration_issues,
                         'invariants': {table: {'count': len(rows), 'mapped_rows_hash': _hash(sorted(rows, key=_hash))} for table, rows in mapped.items()}}
        issues.extend(collaboration_issues)
    projects = {row['id']: row for row in data.get('projects', [])}
    folders = {row['folder']: row['id'] for row in projects.values()}
    documents = {row['id']: row for row in data.get('documents', [])}
    document_keys = {(row['project_id'], row['file_key']): row['id'] for row in documents.values()}
    entries = {row['id']: row for row in data.get('translator_editor_entries', [])}
    tasks = {row['id']: row for row in data.get('translator_tasks', [])}
    jobs = {row['id']: row for row in data.get('translation_jobs', [])}
    groups = {row['id']: row for row in data.get('translator_chat_groups', [])}
    file_groups = {row['id']: row for row in data.get('translator_editor_file_groups', [])}
    comments = {row['id'] for row in data.get('translator_comments', [])}
    users = {row['id'] for row in data.get('translator_users', [])}

    def conflict(code, table, row):
        _issue(issues, code, table, [row])

    def project_for(table, row):
        identity = row.get('project_id')
        folder = row.get('project_folder', row.get('folder'))
        if version >= 30 and table == 'translation_jobs':
            folder = None  # Immutable source evidence, never a current project lookup.
        if identity is not None and _lookup(projects, identity) is None:
            conflict('missing_project_identity', table, row)
        if folder is not None and _lookup(folders, folder) is None:
            conflict('unmapped_project_folder', table, row)
        if identity is not None and folder is not None and _lookup(folders, folder) != identity:
            conflict('project_identity_mismatch', table, row)
        return identity if isinstance(identity, str) else _lookup(folders, folder)

    def document_for(table, row, identity, key, required=True):
        if not _relative_key(key):
            conflict('invalid_file_key', table, row)
            return None
        document = document_keys.get((identity, key))
        if required and document is None:
            conflict('missing_document_identity', table, row)
        return document

    def entry_destination(entry):
        if version >= 27:
            document = _lookup(documents, entry.get('document_id'))
            return (document['project_id'], document['file_key']) if document else (None, None)
        return folders.get(entry.get('project_folder')), entry.get('file_key')

    folded = {}
    for row in projects.values():
        if not isinstance(row['id'], str) or not row['id'] or not _relative_key(row['folder']) or '/' in row['folder']:
            conflict('invalid_project_identity', 'projects', row)
            continue
        if row['storage_key'] != row['folder'].casefold():
            conflict('project_storage_key_mismatch', 'projects', row)
        folded.setdefault(unicodedata.normalize('NFC', row['folder']).casefold(), []).append(row['id'])
        if row['metadata'] is not None:
            try:
                metadata = json.loads(row['metadata'])
                if not isinstance(metadata, dict) or metadata.get('folder') != row['folder']:
                    raise ValueError()
            except (ValueError, TypeError):
                conflict('project_metadata_mismatch', 'projects', row)
    for identities in folded.values():
        if len(identities) > 1:
            _issue(issues, 'project_folder_collision', 'projects', identities)
    folded_documents = {}
    for row in documents.values():
        if not isinstance(row['id'], str) or not row['id']:
            conflict('invalid_document_identity', 'documents', row)
        if _relative_key(row['file_key']):
            folded_documents.setdefault((row['project_id'], unicodedata.normalize('NFC', row['file_key']).casefold()), []).append(row['id'])
    for identities in folded_documents.values():
        if len(identities) > 1:
            _issue(issues, 'document_file_collision', 'documents', identities)

    document_tables = {'translator_editor_entries', 'translator_editor_sync_meta',
                       'translator_editor_file_status', 'translator_file_assignments',
                       'translator_editor_attachments', 'translation_jobs'}
    for table, rows in data.items():
        for row in rows:
            identity = project_for(table, row) if table != 'projects' and any(key in row for key in ('project_id', 'project_folder', 'folder')) else None
            if version >= 28 and table in ('translator_tasks', 'translator_editor_notifications', 'translator_editor_attachments',
                                           'attachment_operations', 'attachment_cleanup', 'translator_chat_groups', 'chat_outbox'):
                # Dedicated rules distinguish live targets from historical/path evidence.
                continue
            if version >= 30 and table == 'translation_jobs':
                continue  # Dedicated rules permit detached terminal history.
            if 'document_id' in row and not (version >= 27 and table == 'translator_comments' and row.get('kind') == 'editor' and row['document_id'] is None):
                doc = documents.get(row['document_id'])
                if doc is None:
                    conflict('missing_document_identity', table, row)
                elif identity is not None and doc['project_id'] != identity:
                    conflict('document_project_mismatch', table, row)
                elif identity is None:
                    identity = doc['project_id']
            if table == 'documents':
                document_for(table, row, identity, row['file_key'])
            elif table in document_tables:
                if not (version >= 27 and table == 'translator_editor_entries' or
                        version >= 28 and table in ('translator_editor_file_status', 'translator_file_assignments')):
                    document_for(table, row, identity, row['file_key'])
            elif table == 'translator_editor_file_group_members':
                group = file_groups.get(row['group_id'])
                if group is None or group['project_id'] != identity:
                    conflict('group_document_project_mismatch', table, row)
            elif table == 'translator_dialogue_files':
                document_for(table, row, identity, row['filename'])
            elif table == 'translator_dialogues':
                for field in ('source_file', 'target_file'):
                    if row[field]:
                        document_for(table, row, identity, row[field])
            elif table == 'translation_baselines':
                # Pre-import baselines intentionally have no artificial document.
                document_for(table, row, identity, row['file_key'], required=False)
            if table in ('translator_editor_attachments', 'attachment_operations', 'translator_tasks', 'translator_editor_notifications'):
                target = entries.get(row.get('entry_id'))
                if row.get('entry_id') is not None:
                    historical = table in ('translator_tasks', 'translator_editor_notifications') or table == 'attachment_operations' and row['state'] in ('complete', 'expired')
                    if target is None:
                        _issue(observations if historical else issues, 'historical_target_missing' if historical else 'missing_entry_identity', table, [row])
                    elif entry_destination(target)[0] != identity or row.get('file_key') is not None and row['file_key'] != entry_destination(target)[1]:
                        conflict('entry_destination_mismatch', table, row)
                    elif row.get('unit_id') is not None and row['unit_id'] != target['unit_id']:
                        conflict('entry_destination_mismatch', table, row)
                if row.get('file_key') is not None:
                    document_for(table, row, identity, row['file_key'],
                                 required=False if table in ('translator_tasks', 'translator_editor_notifications') else not historical if row.get('entry_id') is not None else True)
            if table == 'translator_editor_notifications' and row.get('task_id') is not None:
                task = tasks.get(row['task_id'])
                if task is None:
                    _issue(observations, 'historical_target_missing', table, [row])
                elif folders.get(task['project_folder']) != identity:
                    conflict('task_destination_mismatch', table, row)
            if table == 'attachment_cleanup':
                if not isinstance(row['entry_id'], int) or row['entry_id'] < 1 or not _relative_key(row['filename']) or '/' in row['filename']:
                    conflict('invalid_cleanup_provenance', table, row)
            if table in ('attachment_operations', 'translator_editor_attachments') and (not _relative_key(row['filename']) or '/' in row['filename']):
                conflict('invalid_attachment_location', table, row)
            if table in ('job_control_operations', 'queue_start_items') and row['job_id'] is not None and row['job_id'] not in jobs:
                conflict('missing_job_identity', table, row)
            if 'actor_key' in row:
                actor = row['actor_key']
                if isinstance(actor, str) and re.fullmatch('user:[1-9][0-9]*', actor):
                    if int(actor.split(':')[1]) not in users:
                        _issue(observations, 'historical_actor_missing', table, [row])
                elif not isinstance(actor, str) or not actor.startswith('guest:') or not actor[6:]:
                    conflict('invalid_actor_identity', table, row)
            if table.endswith('_operations') and 'actor_id' in row and row['actor_id'] not in users:
                _issue(observations, 'historical_actor_missing', table, [row])
            if table == 'comment_operations' and row['comment_id'] not in comments:
                _issue(observations, 'historical_target_missing', table, [row])
            if table in ('translator_edit_history', 'translator_comments'):
                if version >= 27:
                    if table == 'translator_comments':
                        if row['kind'] == 'editor':
                            if type(row['entry_id']) is not int or row['entry_id'] not in entries or row['document_id'] is not None or row['unit_id'] is not None:
                                conflict('unresolved_editor_comment', table, row)
                        elif row['kind'] != 'review' or row['entry_id'] is not None or not isinstance(row['unit_id'], str) or row['document_id'] is None:
                            conflict('invalid_comment_variant', table, row)
                    elif not isinstance(row['unit_id'], str):
                        conflict('invalid_history_unit', table, row)
                    continue
                key = row['file_key']
                if table == 'translator_comments' and key == '__editor__':
                    target = entries.get(int(row['unit_id'])) if isinstance(row['unit_id'], str) and re.fullmatch('[1-9][0-9]*', row['unit_id']) else None
                    if target is None:
                        conflict('unresolved_editor_comment', table, row)
                elif isinstance(key, str) and '/' in key:
                    folder, relative = key.split('/', 1)
                    if folder not in folders:
                        conflict('unmapped_project_folder', table, row)
                    document_for(table, row, folders.get(folder), relative)
                else:
                    conflict('unresolved_history_key', table, row)

    parsed = {}
    for table, columns in JSON_COLUMNS.items():
        for row in data.get(table, []):
            for column in columns:
                if version >= 28 and table == 'translator_editor_file_groups' and column == 'file_keys':
                    continue
                if row[column] is None:
                    continue
                try:
                    value = json.loads(row[column])
                    if not isinstance(value, (dict, list)):
                        raise ValueError()
                    parsed[(table, _hash(row), column)] = value
                except (ValueError, TypeError, RecursionError):
                    conflict('invalid_relation_json', table, row)

    def revisions(table, row, value, identity, key):
        if not isinstance(value, dict):
            conflict('invalid_revision_relation', table, row)
            return
        for entry_id, revision in value.items():
            if not isinstance(entry_id, str) or not re.fullmatch('[1-9][0-9]*', entry_id) or type(revision) is not int or revision < 0:
                conflict('invalid_revision_relation', table, row)
                continue
            entry = entries.get(int(entry_id))
            if entry is None:
                _issue(observations, 'historical_target_missing', table, [row])
            elif entry_destination(entry)[0] != identity or key is not None and entry_destination(entry)[1] != key:
                conflict('nested_revision_mismatch', table, row)

    def nested(table, row, value, inherited=None, expected_key=None, kind=None):
        # Only canonical relation-bearing public envelopes, not arbitrary content.
        if isinstance(value, list):
            for item in value:
                nested(table, row, item, inherited, expected_key, kind)
            return
        if not isinstance(value, dict):
            return
        if version >= 27 and kind == 'entry' and table in ('edit_operations', 'edit_outbox'):
            from .document_identity_schema import ENTRY_VALUES, snapshot_values_valid
            expected = set(ENTRY_VALUES) | {'project_id', 'document_id', 'file_key'}
            if table == 'edit_outbox':
                expected.add('folder')
            if set(value) != expected:
                conflict('unsupported_entry_snapshot', table, row)
            if not snapshot_values_valid(value):
                conflict('invalid_entry_snapshot', table, row)
        identity = project_for(table, value) if any(key in value for key in ('project_id', 'project_folder', 'folder')) else inherited
        if inherited is not None and identity is not None and identity != inherited:
            conflict('nested_project_mismatch', table, row)
        identity = identity if identity is not None else inherited
        key = value.get('file_key', expected_key)
        if expected_key is not None and key is not None and key != expected_key:
            conflict('nested_document_mismatch', table, row)
        if 'document_id' in value:
            doc = _lookup(documents, value['document_id'])
            if doc is None:
                if table == 'file_workflow_operations' and isinstance(value['document_id'], str) and value['document_id']:
                    _issue(observations, 'historical_target_missing', table, [row])
                else:
                    conflict('missing_nested_document', table, row)
            elif identity is not None and doc['project_id'] != identity:
                conflict('nested_document_mismatch', table, row)
            if doc is not None and 'file_key' in value and value['file_key'] != doc['file_key']:
                if table == 'file_workflow_operations':
                    _issue(observations, 'historical_location_changed', table, [row])
                else:
                    conflict('nested_document_mismatch', table, row)
        if 'file_key' in value and identity is not None and not _relative_key(value['file_key']):
            conflict('invalid_file_key', table, row)
        group_targets = file_groups if table == 'file_group_operations' else groups
        group_project = 'project_id' if table == 'file_group_operations' and version >= 28 or version >= 29 else 'project_folder'
        for target_kind, targets, project_field in (('entry', entries, 'project_folder'), ('task', tasks, 'project_id' if version >= 29 else 'project_folder'),
                                                     ('group', group_targets, group_project), ('job', jobs, 'project_id')):
            target_id = value.get(target_kind + '_id', value.get('id') if kind == target_kind else None)
            if target_id is not None:
                valid = isinstance(target_id, str) and bool(target_id) if target_kind == 'job' else type(target_id) is int and target_id > 0
                if not valid:
                    conflict('invalid_nested_identity', table, row)
                    continue
                target = _lookup(targets, target_id)
                if target is None:
                    _issue(observations, 'historical_target_missing', table, [row])
                else:
                    target_project = entry_destination(target)[0] if target_kind == 'entry' else target[project_field] if project_field == 'project_id' else folders.get(target[project_field])
                    target_key = entry_destination(target)[1] if target_kind == 'entry' else target.get('file_key')
                    if (identity is not None and target_project != identity or
                            key is not None and target_key is not None and target_key != key or
                            target_kind == 'entry' and 'unit_id' in value and value['unit_id'] != target['unit_id']):
                        conflict('nested_target_mismatch', table, row)
        if 'revisions' in value:
            revisions(table, row, value['revisions'], identity, key)
        relation_fields = ('entry', 'entries', 'job', 'group', 'groups', 'task', 'tasks', 'result', 'request')
        if table == 'file_workflow_operations':
            relation_fields += ('workflow',)
        for field in relation_fields:
            if field in value:
                field_kind = {'entries': 'entry', 'groups': 'group', 'tasks': 'task'}.get(field, field)
                nested(table, row, value[field], identity, key, field_kind)

    for table, rows in data.items():
        for row in rows:
            identity = row.get('project_id', folders.get(row.get('project_folder', row.get('folder'))))
            document = documents.get(row.get('document_id'))
            if identity is None and document is not None:
                identity = document['project_id']
            for column in JSON_COLUMNS.get(table, ()):
                value = parsed.get((table, _hash(row), column))
                if value is None:
                    continue
                if table == 'translator_editor_file_groups':
                    if not isinstance(value, list) or any(not _relative_key(key) for key in value):
                        conflict('invalid_group_membership', table, row)
                    else:
                        for key in value:
                            document_for(table, row, identity, key)
                elif table in ('queue_start_items', 'edit_outbox', 'chat_outbox', 'document_import_plans', 'document_baselines', 'export_artifacts', 'edit_operations',
                               'job_control_operations', 'job_submission_operations', 'file_group_operations', 'file_workflow_operations',
                               'job_retention_operations', 'queue_pause_operations', 'translation_jobs', 'translation_baselines',
                               'task_operations', 'chat_operations', 'attachment_operations'):
                    if table == 'export_artifacts' and column == 'revisions':
                        revisions(table, row, value, identity, document['file_key'] if document else None)
                    else:
                        nested(table, row, value, identity, document['file_key'] if document else row.get('file_key'))
                    if isinstance(value, dict) and document is not None and not (version >= 30 and table == 'translation_jobs') and (
                            'document_id' in value and value['document_id'] != document['id'] or
                            'file_key' in value and value['file_key'] != document['file_key']):
                        conflict('nested_document_mismatch', table, row)
                    if table == 'queue_start_items':
                        scope = {k:v for k,v in value.items() if k != 'document_id'} if version >= 30 and isinstance(value, dict) else value
                        if not _queue_scope(scope) or version >= 30 and (not isinstance(value, dict) or 'document_id' not in value):
                            conflict('invalid_queue_manifest', table, row)
                        if not isinstance(value, dict) or _lookup(projects, value.get('project_id')) is None or not _relative_key(value.get('file_key')):
                            conflict('invalid_queue_destination', table, row)
                        previous = _lookup(jobs, value.get('job_id')) if isinstance(value, dict) else None
                        if isinstance(value, dict) and value.get('job_id') is not None and (previous is None or
                                previous['project_id'] != value.get('project_id') or previous['file_key'] != value.get('file_key')):
                            conflict('queue_predecessor_mismatch', table, row)
                elif table == 'translation_batches' and column == 'snapshot':
                    job = jobs.get(row['job_id'])
                    nested(table, row, value, job['project_id'] if job else None, job['file_key'] if job else None)
                    request = value.get('request') if isinstance(value, dict) else None
                    if request is not None:
                        if not isinstance(request, dict) or job is None or request.get('project_id') != job['project_id'] or request.get('file_key') != job['file_key']:
                            conflict('batch_request_destination_mismatch', table, row)
                    # Retention-removed requests are never recreated or reported missing.

    # Counts include evidence-only orphan history and every durable receipt.
    project_mapping = sorted([{'id_hash': _hash(row['id']), 'folder_hash': _hash(row['folder']),
                               'retired': row['metadata'] is None} for row in projects.values()], key=_hash)
    document_mapping = sorted([{'id_hash': _hash(row['id']), 'project_hash': _hash(row['project_id']),
                                'file_hash': _hash(row['file_key'])} for row in documents.values()], key=_hash)
    invariants = {'tables': inventory, 'projects': {'count': len(projects),
                   'retired_count': sum(row['metadata'] is None for row in projects.values()),
                   'mapping_hash': _hash(project_mapping), 'mapping': project_mapping},
                  'documents': {'count': len(documents), 'mapping_hash': _hash(document_mapping), 'mapping': document_mapping},
                  'ledger_hash': _hash(ledger), 'schema_hash': _hash(schema)}
    if file_resources is not None and 'membership' in file_resources['invariants']:
        invariants['file_group_membership'] = file_resources['invariants']['membership']
    invariants['snapshot_hash'] = _hash(invariants)
    # Stable aggregation keeps large installation reports bounded without losing counts.
    def aggregate(values):
        grouped = {}
        for value in values:
            key = value['table'], value['code']
            target = grouped.setdefault(key, dict(value, count=0, row_hashes=[]))
            target['count'] += value['count']
            target['row_hashes'].extend(value['row_hashes'][:max(0, 100-len(target['row_hashes']))])
        return [grouped[key] for key in sorted(grouped)]
    blockers = aggregate(issues)
    return {'version': 1, 'module': 'project_identity', 'source_schema': version,
            'ready': not blockers, 'blockers': blockers, 'observations': aggregate(observations),
            'invariants': invariants, 'access': access,
            'file_resources': file_resources,
            'collaboration': collaboration,
            'job_identity': job_identity,
            'checks': {'integrity': 'ok' if integrity_ok else 'failed', 'foreign_keys': 'ok' if not foreign_keys else 'failed'}}
